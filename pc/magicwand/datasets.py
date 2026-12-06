"""Stroke JSON files in the format of the magic_wand training data.

Format (petewarden/magic_wand_digit_data, also written by collect.py):
  {"strokes": [{"index": 0, "label": "3",
                "strokePoints": [{"x": -0.0625, "y": 0.3125}, ...]}, ...]}
Coordinates are the int8 stroke points divided by 128.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLIC_DIGITS = ROOT / "data" / "external" / "magic_wand" / "digits"


def points_from_json(stroke_points):
    return [(max(-128, min(127, round(p["x"] * 128))), max(-128, min(127, round(p["y"] * 128))))
            for p in stroke_points]


def points_to_json(points):
    return [{"x": x / 128, "y": y / 128} for x, y in points]


def load_strokes(paths):
    """Yields dicts {label, points, source} from one or more JSON files/directories."""
    files = []
    for path in map(Path, paths):
        files += sorted(path.rglob("*.json")) if path.is_dir() else [path]
    for file in files:
        data = json.loads(file.read_text(encoding="utf-8"))
        for stroke in data.get("strokes", []):
            yield {"label": str(stroke["label"]), "points": points_from_json(stroke["strokePoints"]),
                   "source": f"{file}#{stroke.get('index', '?')}"}


def public_strokes():
    if not PUBLIC_DIGITS.is_dir():
        raise FileNotFoundError("Public digits missing: run python tools/fetch_upstream.py --digits")
    return list(load_strokes([PUBLIC_DIGITS]))
