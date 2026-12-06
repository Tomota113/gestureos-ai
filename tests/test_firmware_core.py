"""Builds and runs the native tests of the Uno firmware core (needs g++)."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "firmware" / "uno" / "lib" / "wand_core"
TEST_SOURCE = ROOT / "tests" / "native" / "wand_core_test.cpp"


def build_native_test(directory):
    binary = Path(directory) / "wand_core_test"
    sources = [str(TEST_SOURCE), *map(str, sorted(CORE.glob("*.cpp")))]
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", f"-I{CORE}",
                    *sources, "-o", str(binary)], check=True, capture_output=True, text=True)
    return binary


@unittest.skipUnless(shutil.which("g++"), "g++ not available")
class FirmwareCoreTest(unittest.TestCase):
    def test_native_suite(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([str(build_native_test(directory))],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
