"""J6: accuracy/latency reporting. Live part runs on a SIMULATED board."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))

from magicwand.datasets import PUBLIC_DIGITS, points_to_json, public_strokes  # noqa: E402
from magicwand.evaluate import accuracy_summary, confusion_matrix, stats_ms  # noqa: E402
from magicwand.link import SampleStream, SerialLink  # noqa: E402
from magicwand.simulator import FakeUno, digit_motion  # noqa: E402
from tests.test_model import MODEL_AVAILABLE  # noqa: E402

LABELS = list("0123456789")


class SummaryTest(unittest.TestCase):
    def test_confusion_and_rates(self):
        trials = [
            {"expected": "1", "predicted": "1", "accepted": True},
            {"expected": "1", "predicted": "7", "accepted": True},
            {"expected": "7", "predicted": "7", "accepted": False},  # Shown as INCONNU.
            {"expected": "7", "predicted": "7", "accepted": True},
        ]
        summary = accuracy_summary(trials, LABELS)
        self.assertEqual(summary["top1_correct"], 3)
        self.assertEqual(summary["rejected_as_unknown"], 1)
        self.assertEqual(summary["correct_among_accepted"], 2)
        matrix = summary["confusion"]["matrix"]
        self.assertEqual(matrix[1][1], 1)
        self.assertEqual(matrix[1][7], 1)
        self.assertEqual(matrix[7][10], 1)   # INCONNU column
        self.assertEqual(matrix[7][7], 1)
        self.assertEqual(sum(map(sum, matrix)), 4)
        _, columns = confusion_matrix([], [], LABELS)
        self.assertEqual(columns[-1], "INCONNU")

    def test_latency_stats(self):
        self.assertIsNone(stats_ms([]))
        stats = stats_ms([10.0, 20.0, 30.0, 40.0, 1000.0])
        self.assertEqual(stats["median_ms"], 30.0)
        self.assertEqual(stats["max_ms"], 1000.0)


@unittest.skipUnless(MODEL_AVAILABLE and PUBLIC_DIGITS.is_dir(),
                     "needs tensorflow and the public digits (tools/fetch_upstream.py)")
class EvaluationRunTest(unittest.TestCase):
    def setUp(self):
        from magicwand.model import DigitModel
        self.model = DigitModel()
        self.first = {}
        for stroke in public_strokes():
            self.first.setdefault(stroke["label"], stroke["points"])

    def test_offline_report(self):
        from magicwand.evaluate import offline_report, save_report
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "strokes.json"
            strokes = [{"index": i, "label": label, "strokePoints": points_to_json(self.first[label])}
                       for i, label in enumerate("147")]
            path.write_text(json.dumps({"source": "test", "strokes": strokes}))
            report = offline_report([path], self.model, LABELS)
            self.assertEqual(report["accuracy"]["trials"], 3)
            self.assertEqual(report["accuracy"]["top1_correct"], 3)
            save_report(Path(directory), report)
            self.assertTrue((Path(directory) / "confusion.png").stat().st_size > 0)
            self.assertIn("Top-1 : 3/3", (Path(directory) / "summary.md").read_text())

    def test_simulated_live_trials_and_latency(self):
        from magicwand.evaluate import live_report, ping_baseline, run_live_trials
        plan = ["1", "4"]
        motion = [m for label in plan for m in digit_motion(self.first[label], rest_after=3)]
        fake = FakeUno(motion, realtime=True, speed=20)
        link = SerialLink(transport=fake).start()
        try:
            header = link.wait_header(timeout=2)
            stream = SampleStream(link, header)
            rtts = ping_baseline(link, stream, count=5)
            trials = run_live_trials(link, stream, self.model, plan, stroke_timeout=3,
                                     show_seconds=0.05)
        finally:
            link.close()
        self.assertEqual(len(rtts), 5)
        self.assertEqual([t["missed"] for t in trials], [False, False])
        self.assertEqual([t["predicted"] for t in trials], plan)
        for trial in trials:
            for key in ("motion_end_to_detect_ms", "detect_to_send_ms", "send_to_ack_ms"):
                self.assertGreaterEqual(trial[key], 0)
        report = live_report(trials, LABELS, rtts, "simulation", self.model, ["SIMULATION"])
        self.assertEqual(report["accuracy"]["top1_correct"], 2)
        self.assertEqual(report["latency"]["envoi -> accusé LCD"]["n"], 2)
        self.assertIn("TRACEZ UN 1", fake.shown)


if __name__ == "__main__":
    unittest.main()
