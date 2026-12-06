"""J5: the Colab notebook is valid and rasterizes exactly like the PC."""
import ast
import json
from pathlib import Path
import random
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pc"))

from magicwand.raster import rasterize_stroke  # noqa: E402

NOTEBOOK = ROOT / "notebooks" / "retrain_magic_wand.ipynb"


class NotebookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        cls.code = ["".join(c["source"]) for c in cls.notebook["cells"] if c["cell_type"] == "code"]

    def test_structure_and_syntax(self):
        self.assertEqual(self.notebook["nbformat"], 4)
        for source in self.code:
            ast.parse(source)
        self.assertIn("EPOCHS = 30", self.code[0])
        self.assertTrue(any('get("source") == "simulation"' in c for c in self.code))
        self.assertTrue(any('(1.0, -128)' in c for c in self.code))

    def test_rasterizer_is_identical_to_pc(self):
        cell = next(c for c in self.code if "def rasterize_stroke" in c)
        namespace = {"np": np}
        exec(cell, namespace)  # noqa: S102 - our own notebook cell
        rng = random.Random(3)
        for _ in range(30):
            stroke = [(rng.randint(-128, 127), rng.randint(-128, 127))
                      for _ in range(rng.randint(2, 160))]
            np.testing.assert_array_equal(namespace["rasterize_stroke"](stroke),
                                          rasterize_stroke(stroke))


if __name__ == "__main__":
    unittest.main()
