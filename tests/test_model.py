"""J3: pretrained model contract and pipeline sanity check on public strokes."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))

from magicwand.raster import rasterize_stroke  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DIGITS = ROOT / "data" / "external" / "magic_wand" / "digits"

try:
    from magicwand.model import DEFAULT_MODEL, DigitModel
    DigitModel()
    MODEL_AVAILABLE = True
except ImportError:
    MODEL_AVAILABLE = False


def public_strokes():
    for path in sorted(DIGITS.glob("*.json")):
        for item in json.loads(path.read_text())["strokes"]:
            yield item["label"], [(round(p["x"] * 128), round(p["y"] * 128))
                                  for p in item["strokePoints"]]


@unittest.skipUnless(MODEL_AVAILABLE, "tensorflow / ai-edge-litert not installed")
class ModelTest(unittest.TestCase):
    def test_contract_and_input_validation(self):
        model = DigitModel()
        self.assertEqual(DEFAULT_MODEL.stat().st_size, 30880)
        prediction = model.predict(np.full((32, 32, 3), -128, dtype=np.int8))
        self.assertEqual(len(prediction.scores), 10)
        self.assertAlmostEqual(sum(prediction.scores), 1.0, delta=0.05)
        with self.assertRaises(ValueError):
            model.predict(np.zeros((32, 32, 3), dtype=np.uint8))

    @unittest.skipUnless(DIGITS.is_dir(), "public digits not fetched (tools/fetch_upstream.py)")
    def test_pipeline_sanity_on_public_strokes(self):
        """Most of these strokes trained the model: a wiring check, not an accuracy claim."""
        model = DigitModel()
        results = [model.predict(rasterize_stroke(points)).label == label
                   for label, points in public_strokes()]
        self.assertEqual(len(results), 1000)
        self.assertGreater(sum(results) / len(results), 0.95)


if __name__ == "__main__":
    unittest.main()
