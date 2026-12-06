"""Downloads the pinned upstream magic_wand assets and extracts the .tflite model.

- Model: tensorflow/tflite-micro-arduino-examples@7948b85e, magic_wand_model_data.cpp
  (only a C array is published upstream; no .tflite file).
- Public digit strokes: petewarden/magic_wand_digit_data@8170591 (the dataset of
  the official training notebook).

Every download is checked against a pinned SHA-256 before use. Files go to
data/external/magic_wand/ (not versioned); the model is written to models/.
Usage: python tools/fetch_upstream.py [--model] [--digits]   (default: both)
"""
import argparse
import hashlib
from pathlib import Path
import re
import sys
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / "data" / "external" / "magic_wand"
MODEL_PATH = ROOT / "models" / "magic_wand_digits.tflite"
TFLM_COMMIT = "7948b85e020470a30a83bf00e10fc43b486bfcba"
MODEL_SOURCE = (f"https://raw.githubusercontent.com/tensorflow/tflite-micro-arduino-examples/"
                f"{TFLM_COMMIT}/examples/magic_wand/magic_wand_model_data.cpp")
MODEL_SOURCE_SHA256 = "e17f3df297e6a8528e018f443eb3a546737878f6ca82b557d9ebf1b135c06f4c"
DIGITS_COMMIT = "8170591863f9addca27b1a963263f7c7bed33f41"
DIGITS_URL = f"https://github.com/petewarden/magic_wand_digit_data/archive/{DIGITS_COMMIT}.zip"
DIGITS_SHA256 = "7d9c0cb4a9f39521e33100ed00dc46c949abcfc17b60e093722365cf44de7bfa"
DIGITS_DIR = EXTERNAL / "digits"


def download(url, destination, sha256):
    if not destination.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        partial = destination.with_suffix(destination.suffix + ".partial")
        with urllib.request.urlopen(url, timeout=60) as response, partial.open("wb") as out:
            out.write(response.read())
        partial.rename(destination)
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    if digest != sha256:
        raise SystemExit(f"SHA-256 mismatch for {destination}: {digest}")
    return destination


def model_bytes_from_c_array(source_text):
    """Parses the xxd-style array g_magic_wand_model_data[] into bytes."""
    match = re.search(r"g_magic_wand_model_data\[\]\s*=\s*\{(.*?)\};", source_text, re.S)
    if not match:
        raise ValueError("Model array not found")
    data = bytes(int(h, 16) for h in re.findall(r"0x([0-9a-fA-F]{2})", match.group(1)))
    if data[4:8] != b"TFL3":
        raise ValueError("Not a TFLite flatbuffer (missing TFL3 identifier)")
    return data


def fetch_model():
    source = download(MODEL_SOURCE, EXTERNAL / "magic_wand_model_data.cpp", MODEL_SOURCE_SHA256)
    data = model_bytes_from_c_array(source.read_text(encoding="utf-8"))
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    if MODEL_PATH.exists() and MODEL_PATH.read_bytes() != data:
        raise SystemExit(f"{MODEL_PATH} exists with different content; not overwritten")
    MODEL_PATH.write_bytes(data)
    print(f"{MODEL_PATH} ({len(data)} bytes, sha256 {hashlib.sha256(data).hexdigest()})")


def fetch_digits():
    archive = download(DIGITS_URL, EXTERNAL / "magic_wand_digit_data.zip", DIGITS_SHA256)
    DIGITS_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            if name.endswith(".json"):
                (DIGITS_DIR / Path(name).name).write_bytes(zf.read(name))
    print(f"{DIGITS_DIR}: {len(list(DIGITS_DIR.glob('*.json')))} JSON files")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", action="store_true")
    parser.add_argument("--digits", action="store_true")
    args = parser.parse_args(argv)
    both = not (args.model or args.digits)
    if args.model or both:
        fetch_model()
    if args.digits or both:
        fetch_digits()


if __name__ == "__main__":
    sys.exit(main())
