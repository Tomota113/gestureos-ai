"""Accuracy (confusion matrix) and gesture -> LCD latency measurement.

Live, guided (prompts each digit, measures every stage of the latency):
    python -m magicwand.evaluate --port /dev/ttyACM0 --reps 5
Offline, on saved strokes (e.g. sessions held out from training):
    python -m magicwand.evaluate --offline data/collected/moi/20261210_101500

Latency stages of one live trial:
  motion end -> detection   Uno clock: last clearly moving sample -> sample that
                            closes the stroke (estimate; the magic_wand detector
                            needs a still period, so this dominates)
  detection -> send         PC: Uno sample received -> LCD command written
                            (resampling, stroke, raster, inference)
  send -> ack               serial out + LCD write on the Uno + serial back
Reports go to reports/evaluations/<time>/ (simulation: work/evaluations-simulation/).
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import statistics
import time

import numpy as np

from .collect import make_plan, utc_now
from .datasets import ROOT, load_strokes
from .link import AxisMap, SampleStream
from .live import (UNKNOWN_TEXT, LiveSession, add_common_arguments, describe_header, open_link,
                   report_device_frame)
from .model import DEFAULT_MODEL, NOTEBOOK_SCORE_THRESHOLD, DigitModel
from .protocol import Ack, command_ping, command_show
from .raster import rasterize_stroke

REPORTS = ROOT / "reports" / "evaluations"
SIMULATION_REPORTS = ROOT / "work" / "evaluations-simulation"


def confusion_matrix(expected, predicted, labels):
    """Rows: expected labels; columns: labels + UNKNOWN (rejected below threshold)."""
    columns = list(labels) + [UNKNOWN_TEXT]
    matrix = np.zeros((len(labels), len(columns)), dtype=int)
    for e, p in zip(expected, predicted):
        matrix[labels.index(e), columns.index(p if p in labels else UNKNOWN_TEXT)] += 1
    return matrix, columns


def accuracy_summary(trials, labels):
    expected = [t["expected"] for t in trials]
    shown = [t["predicted"] if t["accepted"] else UNKNOWN_TEXT for t in trials]
    matrix, columns = confusion_matrix(expected, shown, labels)
    total = len(trials)
    top1 = sum(t["predicted"] == t["expected"] for t in trials)
    accepted = [t for t in trials if t["accepted"]]
    correct_accepted = sum(t["predicted"] == t["expected"] for t in accepted)
    recall = {label: (int(matrix[i, i]), int(matrix[i].sum())) for i, label in enumerate(labels)}
    return {
        "trials": total,
        "top1_correct": top1,
        "top1_accuracy": top1 / total if total else None,
        "accepted": len(accepted),
        "rejected_as_unknown": total - len(accepted),
        "correct_among_accepted": correct_accepted,
        "accuracy_among_accepted": correct_accepted / len(accepted) if accepted else None,
        "per_label_correct_shown": recall,
        "confusion": {"rows_expected": labels, "columns_shown": columns,
                      "matrix": matrix.tolist()},
    }


def stats_ms(values):
    if not values:
        return None
    ordered = sorted(values)
    p90 = ordered[min(len(ordered) - 1, int(round(0.9 * (len(ordered) - 1))))]
    return {"n": len(values), "median_ms": round(statistics.median(values), 2),
            "p90_ms": round(p90, 2), "max_ms": round(ordered[-1], 2)}


def format_matrix(summary):
    conf = summary["confusion"]
    width = max(4, *(len(c) for c in conf["columns_shown"]))
    lines = ["réel \\ affiché " + " ".join(c.rjust(width) for c in conf["columns_shown"])]
    for label, row in zip(conf["rows_expected"], conf["matrix"]):
        lines.append(f"{label:>14} " + " ".join(str(v).rjust(width) for v in row))
    return "\n".join(lines)


def save_report(directory, report, plot=True):
    """Writes results.json, summary.md and confusion.png into an existing directory."""
    (directory / "results.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    summary = report["accuracy"]
    lines = [f"# Évaluation Magic Wand IA — {report['created_utc']}", "",
             f"- Source : **{report['source']}**", f"- Modèle : `{report['model']}` "
             f"(seuil {report['threshold']})", f"- Tracés : {summary['trials']}",
             f"- Top-1 : {summary['top1_correct']}/{summary['trials']}",
             f"- Rejetés (INCONNU) : {summary['rejected_as_unknown']}",
             f"- Exacts parmi acceptés : {summary['correct_among_accepted']}/{summary['accepted']}",
             "", "```", format_matrix(summary), "```"]
    for name, value in report.get("latency", {}).items():
        lines.append(f"- Latence {name} : {value}")
    for note in report.get("notes", []):
        lines.append(f"- Note : {note}")
    (directory / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        conf = summary["confusion"]
        matrix = np.array(conf["matrix"])
        figure, axis = plt.subplots(figsize=(6.5, 5.5))
        axis.imshow(matrix, cmap="Blues")
        axis.set_xticks(range(len(conf["columns_shown"])), conf["columns_shown"], rotation=45)
        axis.set_yticks(range(len(conf["rows_expected"])), conf["rows_expected"])
        axis.set_xlabel("affiché")
        axis.set_ylabel("demandé")
        axis.set_title(f"Matrice de confusion ({report['source']})")
        for (i, j), v in np.ndenumerate(matrix):
            if v:
                axis.text(j, i, str(v), ha="center", va="center")
        figure.tight_layout()
        figure.savefig(directory / "confusion.png", dpi=120)
        plt.close(figure)


def ping_baseline(link, stream, count=20, timeout=1.0):
    """Serial round trip without LCD write: P,<id> -> A,<id>."""
    acks = {}
    previous = stream.on_frame
    stream.on_frame = lambda frame, host_time: (
        acks.__setitem__(frame.id, host_time) if isinstance(frame, Ack) else None)
    rtts = []
    try:
        for command_id in range(count):
            sent = link.send(command_ping(60000 + command_id))
            deadline = time.monotonic() + timeout
            while 60000 + command_id not in acks and time.monotonic() < deadline:
                stream.drain(timeout=0.02)
            if 60000 + command_id in acks:
                rtts.append(1e3 * (acks[60000 + command_id] - sent))
    finally:
        stream.on_frame = previous
    return rtts


def run_live_trials(link, stream, model, plan, stroke_timeout=20.0, show_seconds=1.5):
    session = LiveSession(link, model, verbose=False)
    stream.on_frame = session.on_frame
    trials = []
    for number, label in enumerate(plan, 1):
        print(f"[{number}/{len(plan)}] Tracez « {label} »")
        link.send(command_show(50000 + number % 10000, f"TRACEZ UN {label}"[:16]))
        done_before = len(session.completed)
        deadline = time.monotonic() + stroke_timeout
        while len(session.completed) == done_before and time.monotonic() < deadline:
            for sample, host_time in stream.drain(timeout=0.05):
                if session.pending:  # A stroke is already waiting for its ack.
                    session.recognizer.push(sample, host_time)
                else:
                    session.handle(sample, host_time)
        if len(session.completed) == done_before:
            print("  pas de tracé détecté : essai compté comme manqué")
            trials.append({"expected": label, "predicted": None, "accepted": False,
                           "missed": True})
            session.pending.clear()
            continue
        result, text, host_send, host_ack = session.completed[-1]
        p = result.prediction
        trial = {"expected": label, "predicted": p.label, "score": round(p.score, 4),
                 "accepted": p.accepted, "shown": text, "points": len(result.points),
                 "missed": False,
                 "motion_end_to_detect_ms": round(1e3 * (result.t_detect - result.t_last_motion), 2),
                 "detect_to_send_ms": round(1e3 * (host_send - result.host_detect), 2),
                 "send_to_ack_ms": round(1e3 * (host_ack - host_send), 2)}
        trial["total_ms"] = round(trial["motion_end_to_detect_ms"] + trial["detect_to_send_ms"]
                                  + trial["send_to_ack_ms"], 2)
        trials.append(trial)
        print(f"  affiché « {text} » ({'OK' if p.label == label else 'ERREUR'}), "
              f"total ≈ {trial['total_ms']:.0f} ms")
        show_until = time.monotonic() + show_seconds
        while time.monotonic() < show_until:  # Let the result be read; ignore motion.
            for sample, host_time in stream.drain(timeout=0.05):
                session.recognizer.push(sample, host_time)
    return trials


def live_report(trials, labels, rtts, source, model, notes):
    measured = [t for t in trials if not t["missed"]]
    report = {
        "created_utc": utc_now(), "source": source, "model": str(model.path),
        "threshold": model.threshold, "labels": labels, "trials": trials,
        "missed": sum(t["missed"] for t in trials),
        "accuracy": accuracy_summary(
            [t if not t["missed"] else {**t, "predicted": UNKNOWN_TEXT} for t in trials], labels),
        "latency": {
            "fin du mouvement -> détection (estimée)": stats_ms(
                [t["motion_end_to_detect_ms"] for t in measured]),
            "détection -> envoi (PC)": stats_ms([t["detect_to_send_ms"] for t in measured]),
            "envoi -> accusé LCD": stats_ms([t["send_to_ack_ms"] for t in measured]),
            "total geste -> LCD (estimé)": stats_ms([t["total_ms"] for t in measured]),
            "ping série aller-retour": stats_ms(rtts)},
        "notes": notes}
    return report


def offline_report(paths, model, labels):
    trials = []
    sources = set()
    for stroke in load_strokes(paths):
        p = model.predict(rasterize_stroke(stroke["points"]))
        sources.add(stroke["source"].split("#")[0])
        trials.append({"expected": stroke["label"], "predicted": p.label,
                       "score": round(p.score, 4), "accepted": p.accepted,
                       "stroke": stroke["source"]})
    notes = ["Évaluation hors ligne sur des tracés enregistrés : pas de latence mesurée.",
             "Vérifiez que ces séances n'ont pas servi à entraîner le modèle évalué."]
    if any("external/magic_wand" in s for s in sources):
        notes.append("Tracés publics : la plupart ont entraîné le modèle officiel "
                     "(contrôle du pipeline, pas une précision).")
    return {"created_utc": utc_now(), "source": "offline", "model": str(model.path),
            "threshold": model.threshold, "labels": labels, "files": sorted(sources),
            "trials": trials, "accuracy": accuracy_summary(trials, labels), "notes": notes}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Accuracy and latency of Magic Wand IA")
    add_common_arguments(parser)
    parser.add_argument("--offline", nargs="+", type=Path, metavar="PATH",
                        help="Evaluate saved strokes.json files/directories instead")
    parser.add_argument("--model", default=str(DEFAULT_MODEL))
    parser.add_argument("--threshold", type=float, default=NOTEBOOK_SCORE_THRESHOLD)
    parser.add_argument("--labels", default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--reps", type=int, default=5, help="Trials per label (live)")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    labels = [label.strip() for label in args.labels.split(",") if label.strip()]
    model = DigitModel(args.model, threshold=args.threshold)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    if args.offline:
        report = offline_report(args.offline, model, labels)
        out = args.out or REPORTS / f"{stamp}-offline"
        out.mkdir(parents=True, exist_ok=False)
    else:
        if args.simulate:  # The simulated board draws the --simulate list in order.
            plan = [d.strip() for d in args.simulate.split(",") if d.strip()] * args.reps
            labels = sorted(set(labels) | set(plan))
        else:
            plan = make_plan(labels, args.reps, args.seed)
        out = args.out or (SIMULATION_REPORTS if args.simulate else REPORTS) / stamp
        out.mkdir(parents=True, exist_ok=False)  # Never overwrite an earlier report.
        with open(out / "serial.raw", "xb") as raw_log:
            link = open_link(args, raw_log=raw_log)
            try:
                header = link.wait_header(on_status=report_device_frame)
                print(describe_header(header))
                stream = SampleStream(link, header, AxisMap(args.axes))
                rtts = ping_baseline(link, stream)
                print(f"Ping série : médiane {statistics.median(rtts):.1f} ms" if rtts
                      else "Ping série : aucune réponse")
                trials = run_live_trials(link, stream, model, plan)
            finally:
                link.close()
        source = "simulation" if args.simulate else "hardware"
        notes = [f"Axes {AxisMap(args.axes).spec}; calibration Uno "
                 f"{'OK' if header.calibrated else 'échouée'}; trames perdues {stream.lost_frames}; "
                 f"lignes rejetées {link.bad_lines}."]
        if args.simulate:
            notes.append("SIMULATION : carte et mouvements synthétiques, pas une mesure matérielle.")
        report = live_report(trials, labels, rtts, source, model, notes)
    save_report(out, report)
    print(format_matrix(report["accuracy"]))
    print(f"Rapport : {out}")


if __name__ == "__main__":
    main()
