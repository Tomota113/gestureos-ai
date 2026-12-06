"""Guided collection of your own digit strokes, for retraining.

    python -m magicwand.collect --port /dev/ttyACM0 --subject moi --reps 10

Each session gets its own directory, created exclusively (never overwritten):
  data/collected/<subject>/<session>/
    session.json   metadata (source, axes, Uno header, plan)
    serial.raw     every byte received from the Uno (raw provenance)
    strokes.json   kept strokes, magic_wand training format (+ extra fields)
    rejected.json  strokes you discarded, for traceability
strokes.json is rewritten atomically after each kept stroke, so an interrupted
session keeps everything recorded so far.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import time

from . import __version__
from .datasets import ROOT, points_to_json
from .link import AxisMap, SampleStream
from .live import add_common_arguments, describe_header, open_link, report_device_frame
from .protocol import command_show
from .recognizer import Recognizer

DEFAULT_OUT = ROOT / "data" / "collected"
SIMULATION_OUT = ROOT / "work" / "collected-simulation"


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_json_atomic(path, value):
    partial = path.with_suffix(".partial")
    with partial.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=1, ensure_ascii=False, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(partial, path)


def make_plan(labels, reps, seed):
    """Every label `reps` times, shuffled per round so no label is always first."""
    rng = random.Random(seed)
    plan = []
    for _ in range(reps):
        round_labels = list(labels)
        rng.shuffle(round_labels)
        plan += round_labels
    return plan


class Collector:
    def __init__(self, link, stream, session_dir, source, model=None):
        self.link = link
        self.source = source
        self.stream = stream
        self.session_dir = session_dir
        self.recognizer = Recognizer(model)
        self.kept = []
        self.rejected = []
        self.next_id = 0

    def lcd(self, text):
        self.link.send(command_show(self.next_id, text))
        self.next_id = (self.next_id + 1) % 65536

    def wait_stroke(self, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for sample, host_time in self.stream.drain(timeout=0.1):
                result = self.recognizer.push(sample, host_time)
                if result:
                    return result
        return None

    def settle(self):
        """Feeds the backlog accumulated during a prompt; strokes in it are ignored."""
        for sample, host_time in self.stream.drain(timeout=0.0):
            self.recognizer.push(sample, host_time)

    def record(self, label, result, decision):
        entry = {"index": len(self.kept), "label": label,
                 "strokePoints": points_to_json(result.points),
                 "t_detect_uno_s": result.t_detect, "recorded_utc": utc_now()}
        if result.prediction:
            entry["preview_label"] = result.prediction.label
            entry["preview_score"] = round(result.prediction.score, 4)
        if decision == "keep":
            self.kept.append(entry)
            write_json_atomic(self.session_dir / "strokes.json",
                              {"source": self.source, "strokes": self.kept})
        else:
            entry["index"] = len(self.rejected)
            self.rejected.append(entry)
            write_json_atomic(self.session_dir / "rejected.json",
                              {"source": self.source, "strokes": self.rejected})


def ask_console(label, result):
    preview = f", le modèle actuel voit « {result.prediction.label} »" if result.prediction else ""
    answer = input(f"  {len(result.points)} points{preview}. [Entrée] garder, r refaire, "
                   f"q quitter : ").strip().lower()
    return {"": "keep", "r": "retry", "q": "quit"}.get(answer, "retry")


def run_collection(collector, plan, ask, stroke_timeout=20.0, plot=None, max_timeouts=None):
    position = 0
    timeouts = 0
    while position < len(plan):
        label = plan[position]
        print(f"[{position + 1}/{len(plan)}] Tracez « {label} » puis immobilisez la baguette.")
        collector.lcd(f"TRACEZ UN {label}"[:16])
        result = collector.wait_stroke(stroke_timeout)
        if result is None:
            timeouts += 1
            if max_timeouts is not None and timeouts >= max_timeouts:
                break
            print("  Aucun tracé détecté, on recommence.")
            continue
        if plot:
            plot.show_result(result, f"à tracer : {label}")
            plot.refresh()
        decision = ask(label, result)
        if decision == "quit":
            break
        collector.record(label, result, "keep" if decision == "keep" else "reject")
        collector.lcd("OK" if decision == "keep" else "A REFAIRE")
        collector.settle()
        if decision == "keep":
            position += 1
    return collector.kept


def main(argv=None):
    parser = argparse.ArgumentParser(description="Record your own digit strokes")
    add_common_arguments(parser)
    parser.add_argument("--subject", required=True, help="Who draws (letters, digits, - or _)")
    parser.add_argument("--session", default=datetime.now().strftime("%Y%m%d_%H%M%S"))
    parser.add_argument("--labels", default="0,1,2,3,4,5,6,7,8,9")
    parser.add_argument("--reps", type=int, default=10, help="Strokes per label")
    parser.add_argument("--seed", type=int, default=None, help="Prompt order seed")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--preview-model", action="store_true",
                        help="Show what the current model sees (does not change labels)")
    parser.add_argument("--plot", action="store_true", help="Show each stroke in matplotlib")
    args = parser.parse_args(argv)

    for name in (args.subject, args.session):
        if not name or not all(c.isalnum() or c in "-_" for c in name):
            raise SystemExit("subject/session: letters, digits, - or _ only")
    labels = [label.strip() for label in args.labels.split(",") if label.strip()]
    out = args.out or (SIMULATION_OUT if args.simulate else DEFAULT_OUT)
    session_dir = out / args.subject / args.session
    session_dir.mkdir(parents=True, exist_ok=False)  # Never reuse a session.
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(2**31)
    plan = make_plan(labels, args.reps, seed)

    model = None
    if args.preview_model:
        from .model import DigitModel
        model = DigitModel()
    plot = None
    if args.plot:
        from .plot import LivePlot
        plot = LivePlot(model.labels if model else [str(d) for d in range(10)])

    source = "simulation" if args.simulate else "hardware"
    collector = None
    with (session_dir / "serial.raw").open("xb") as raw_log:
        link = open_link(args, raw_log=raw_log)
        try:
            header = link.wait_header(on_status=report_device_frame)
            print(describe_header(header))
            metadata = {
                "schema_version": 1, "tool": f"magicwand.collect {__version__}",
                "created_utc": utc_now(), "subject": args.subject, "session": args.session,
                "source": source,
                "axes": AxisMap(args.axes).spec, "labels": labels, "reps": args.reps,
                "plan_seed": seed, "reference_rate_hz": 119.0,
                "uno_header": {"rate_hz": header.rate_hz, "gyro_offset_lsb": header.gyro_offset,
                               "calibrated": header.calibrated}}
            (session_dir / "session.json").write_text(json.dumps(metadata, indent=1) + "\n")
            stream = SampleStream(link, header, AxisMap(args.axes))
            collector = Collector(link, stream, session_dir, source, model)
            run_collection(collector, plan, ask_console, plot=plot)
            collector.lcd("COLLECTE FINIE")
        except KeyboardInterrupt:
            pass
        finally:
            link.close()
    count = len(collector.kept) if collector else 0
    print(f"Session enregistrée dans {session_dir} ({count} tracés gardés, source {source}).")


if __name__ == "__main__":
    main()
