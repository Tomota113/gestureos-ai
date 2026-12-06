"""J3: the Python port must match the compiled TFLM magic_wand reference."""
import json
import math
from pathlib import Path
import random
import shutil
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))

from magicwand.raster import rasterize_stroke  # noqa: E402
from magicwand.stroke import REFERENCE_RATE_HZ, Resampler, StrokeTracker  # noqa: E402
from tests.reference import build_reference, run_reference  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DIGITS = ROOT / "data" / "external" / "magic_wand" / "digits"


def synthetic_session(seed):
    """SYNTHETIC IMU stream (119 Hz): rests, strokes, a too-small and a too-short move."""
    rng = random.Random(seed)
    tilt = [rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), 1.0]
    norm = math.sqrt(sum(v * v for v in tilt))
    gravity = [v / norm for v in tilt]
    lines = []

    def emit(gyro, extra=(0.0, 0.0, 0.0)):
        accel = [g + e + rng.gauss(0, 0.003) for g, e in zip(gravity, extra)]
        noisy = [w + rng.gauss(0, 0.3) for w in gyro]
        lines.append(" ".join(f"{v:.6f}" for v in accel + noisy))

    def rest(n):
        for _ in range(n):
            emit((0.4, -0.2, 0.1))  # Constant drift, as on a real gyroscope.

    def stroke(seconds, amplitude):
        n = int(seconds * REFERENCE_RATE_HZ)
        fy, fz, phase = rng.uniform(0.7, 2.0), rng.uniform(0.7, 2.0), rng.uniform(0, math.pi)
        for i in range(n):
            t = i / REFERENCE_RATE_HZ
            emit((rng.gauss(0, 5), amplitude * math.sin(2 * math.pi * fy * t + phase),
                  amplitude * math.cos(2 * math.pi * fz * t)),
                 extra=(0.2 * math.sin(7 * t), 0.1 * math.cos(5 * t), 0.0))

    rest(300)
    stroke(0.9, 220)
    rest(150)
    stroke(1.6, 160)
    rest(150)
    stroke(0.9, 25)    # Moves, but too small a stroke.
    rest(150)
    stroke(0.12, 400)  # Too short.
    rest(150)
    stroke(3.5, 200)   # Longer than the 320-sample stroke limit.
    rest(200)
    return lines


def python_strokes(lines):
    tracker = StrokeTracker()
    found = []
    for index, line in enumerate(lines):
        values = [float(v) for v in line.split()]
        points = tracker.update(values[:3], values[3:])
        if points is not None:
            found.append((index, points))
    return found


def parse_reference_strokes(output):
    found = []
    for line in output:
        _, index, count, *values = line.split()
        found.append((int(index), list(zip(map(int, values[0::2]), map(int, values[1::2])))))
    return found


@unittest.skipUnless(shutil.which("g++"), "g++ not available")
class ReferenceComparisonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.binary = build_reference(cls.directory.name)

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def assert_same_rasters(self, strokes):
        lines = [" ".join([str(len(s))] + [str(v) for p in s for v in p]) for s in strokes]
        expected = run_reference(self.binary, lines, "raster")
        for stroke, reference in zip(strokes, expected):
            ours = rasterize_stroke(stroke).reshape(-1)
            np.testing.assert_array_equal(ours, np.array(reference.split(), dtype=np.int8))

    def test_raster_matches_reference_bit_for_bit(self):
        rng = random.Random(1)
        strokes = [[(0, 0)], [(-128, 127), (127, -128)], [(5, 5), (5, 5), (5, 5)]]
        for _ in range(60):
            n = rng.randint(2, 160)
            x = y = 0
            stroke = []
            for _ in range(n):
                x = max(-128, min(127, x + rng.randint(-12, 12)))
                y = max(-128, min(127, y + rng.randint(-12, 12)))
                stroke.append((x, y))
            strokes.append(stroke)
        self.assert_same_rasters(strokes)

    @unittest.skipUnless(DIGITS.is_dir(), "public digits not fetched (tools/fetch_upstream.py)")
    def test_raster_matches_reference_on_public_strokes(self):
        strokes = []
        for path in sorted(DIGITS.glob("*.json")):
            for item in json.loads(path.read_text())["strokes"][:10]:
                strokes.append([(round(p["x"] * 128), round(p["y"] * 128))
                                for p in item["strokePoints"]])
        self.assert_same_rasters(strokes)

    def test_stroke_detection_matches_reference(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                lines = synthetic_session(seed)
                expected = parse_reference_strokes(run_reference(self.binary, lines))
                ours = python_strokes(lines)
                self.assertEqual([i for i, _ in ours], [i for i, _ in expected])
                self.assertGreaterEqual(len(ours), 2)
                for (_, a), (_, b) in zip(ours, expected):
                    self.assertEqual(len(a), len(b))
                    # float64 (Python) vs float32 (reference): +/-1 LSB at most.
                    diff = np.abs(np.array(a, dtype=int) - np.array(b, dtype=int))
                    self.assertLessEqual(int(diff.max()), 1)
                    self.assertLessEqual(int(np.count_nonzero(diff)), max(2, len(a) // 50))


class ResamplerTest(unittest.TestCase):
    def test_linear_resampling_to_119_hz(self):
        resampler = Resampler(rate=119.0)
        out = []
        for k in range(101):  # 1 s at 100 Hz of a linear ramp.
            t = k / 100
            out += resampler.push(t, (t, 0, 0), (100 * t, 0, 0))
        self.assertEqual(len(out), 120)  # t = 0 .. 119/119 inclusive
        for k, (accel, gyro) in enumerate(out):
            self.assertAlmostEqual(accel[0], k / 119)
            self.assertAlmostEqual(gyro[0], 100 * k / 119)

    def test_gap_restarts_grid_and_non_increasing_is_dropped(self):
        resampler = Resampler(rate=119.0, max_gap=0.05)
        resampler.push(0.0, (0, 0, 1), (0, 0, 0))
        self.assertEqual(resampler.push(0.0, (0, 0, 1), (0, 0, 0)), [])
        self.assertEqual(resampler.dropped, 1)
        self.assertEqual(len(resampler.push(0.2, (0, 0, 1), (0, 0, 0))), 1)
        self.assertEqual(resampler.gaps, 1)


if __name__ == "__main__":
    unittest.main()
