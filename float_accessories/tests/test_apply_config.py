"""apply-config stops loops that no longer answer in time, and waits for slow ones."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ApplyConfigTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("LBM_TEST_RUNNER"), "Set LBM_TEST_RUNNER")
    def test_stop_timeouts(self):
        files = ["lib/utils.lisp", "lib/settings-vars.lisp", "lib/settings.lisp", "tests/apply_config.lisp"]
        program = "\n".join((ROOT / path).read_text() for path in files)
        program = program.replace("@const-start", "").replace("@const-end", "")
        for old, new in [("systime", "test-clock"), ("secs-since", "test-age"), ("yield", "test-yield")]:
            program = program.replace("(" + old + " ", "(" + new + " ").replace("(" + old + ")", "(" + new + ")")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apply.lisp"
            path.write_text(program)
            result = subprocess.run([os.environ["LBM_TEST_RUNNER"], "-h", "65536", str(path)],
                                    text=True, errors="replace", capture_output=True, timeout=30)
            self.assertIn("SUCCESS", result.stdout, (result.stdout + result.stderr)[-4000:])


if __name__ == "__main__":
    unittest.main()
