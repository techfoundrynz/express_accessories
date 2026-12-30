"""The README examples with a fake firmware, and the Lisp framing against the native one."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "tests"))
from readme_example import run_example


class SsbmsTests(unittest.TestCase):
    def test_uart_example(self):
        run_example(self, "lib_ssbms", "example_uart.lisp", (0, 1))

    def test_ble_example(self):
        run_example(self, "lib_ssbms", "example_ble.lisp", (0, 2))

    @unittest.skipUnless(os.environ.get("LBM_TEST_RUNNER"), "Set LBM_TEST_RUNNER")
    def test_frames_match_native(self):
        program = (ROOT / "ssbms-frames.lisp").read_text().replace("ext-ssbms-", "lisp-ssbms-")
        program = program.replace("@const-start", "").replace("@const-end", "")
        program += (ROOT / "tests/frames.lisp").read_text()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frames.lisp"
            path.write_text(program)
            result = subprocess.run([os.environ["LBM_TEST_RUNNER"], "-h", "65536", str(path)],
                                    text=True, errors="replace", capture_output=True, timeout=30)
            self.assertIn("SUCCESS", result.stdout, (result.stdout + result.stderr)[-4000:])


if __name__ == "__main__":
    unittest.main()
