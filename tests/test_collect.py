"""J5: collection on a SIMULATED board (synthetic motion of public strokes)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))

from magicwand.collect import Collector, make_plan, run_collection  # noqa: E402
from magicwand.datasets import PUBLIC_DIGITS, load_strokes, public_strokes  # noqa: E402
from magicwand.link import SampleStream, SerialLink  # noqa: E402
from magicwand.simulator import FakeUno, digit_motion  # noqa: E402


class PlanTest(unittest.TestCase):
    def test_plan_is_balanced_and_reproducible(self):
        plan = make_plan(list("0123456789"), 3, seed=7)
        self.assertEqual(sorted(plan), sorted(list("0123456789") * 3))
        self.assertEqual(plan, make_plan(list("0123456789"), 3, seed=7))
        self.assertEqual(sorted(plan[:10]), list("0123456789"))  # One of each per round.


@unittest.skipUnless(PUBLIC_DIGITS.is_dir(), "public digits not fetched (tools/fetch_upstream.py)")
class SimulatedCollectionTest(unittest.TestCase):
    def test_keep_retry_and_files(self):
        first = {}
        for stroke in public_strokes():
            first.setdefault(stroke["label"], stroke["points"])
        plan = ["1", "7"]
        # The simulated user draws 1, then 7 twice (first attempt discarded).
        motion = [m for label in ("1", "7", "7") for m in digit_motion(first[label], rest_after=3)]
        answers = iter(["keep", "retry", "keep"])
        fake = FakeUno(motion, max_frames=len(motion), realtime=True, speed=20)
        with tempfile.TemporaryDirectory() as directory:
            session = Path(directory)
            link = SerialLink(transport=fake).start()
            try:
                header = link.wait_header(timeout=2)
                collector = Collector(link, SampleStream(link, header), session, "simulation")
                kept = run_collection(collector, plan, lambda label, result: next(answers),
                                      stroke_timeout=2, max_timeouts=1)
            finally:
                link.close()
            self.assertEqual([k["label"] for k in kept], ["1", "7"])
            saved = json.loads((session / "strokes.json").read_text())
            self.assertEqual(saved["source"], "simulation")
            self.assertEqual(len(json.loads((session / "rejected.json").read_text())["strokes"]), 1)
            reloaded = list(load_strokes([session / "strokes.json"]))
            self.assertEqual([s["label"] for s in reloaded], ["1", "7"])
            self.assertGreater(len(reloaded[0]["points"]), 20)
        self.assertEqual(fake.shown[0], "TRACEZ UN 1")
        self.assertIn("A REFAIRE", fake.shown)


if __name__ == "__main__":
    unittest.main()
