"""Builds the native reference harness from the vendored magic_wand sources."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
THIRD_PARTY = ROOT / "third_party" / "magic_wand"
HARNESS = ROOT / "tests" / "native" / "magic_wand_reference_harness.cpp"


def extract_ino_core(ino_text):
    """Returns the body of the anonymous namespace of magic_wand.ino."""
    start = ino_text.index("namespace {\n") + len("namespace {\n")
    end = ino_text.index("}  // namespace\n")
    return ino_text[start:end]


def build_reference(directory):
    directory = Path(directory)
    core = directory / "ino_core.inc"
    core.write_text(extract_ino_core((THIRD_PARTY / "magic_wand.ino").read_text()))
    binary = directory / "magic_wand_reference"
    subprocess.run(["g++", "-std=c++17", "-O1", "-w", f"-I{directory}", f"-I{THIRD_PARTY}",
                    str(HARNESS), str(THIRD_PARTY / "rasterize_stroke.cpp"), "-o", str(binary)],
                   check=True, capture_output=True, text=True)
    return binary


def run_reference(binary, lines, mode=None):
    args = [str(binary)] + ([mode] if mode else [])
    result = subprocess.run(args, input="\n".join(lines) + "\n", capture_output=True,
                            text=True, check=True)
    return result.stdout.splitlines()
