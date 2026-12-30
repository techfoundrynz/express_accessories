"""Each Lisp library works alone: its README example is the only other code, on a fake firmware."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
IMPORT = re.compile(r'\(import "([^"]+)" \'([^)\s]+)\)')
EVAL = re.compile(r"\(read-eval-program ([^)\s]+)\)")


def example(library):
    """The Lisp from the README, with its imports replaced by the files."""
    code = "\n".join(re.findall(r"```clj\n(.*?)```", (ROOT / library / "README.md").read_text(encoding="utf-8"), re.DOTALL))
    files = dict((tag, path) for path, tag in IMPORT.findall(code))
    load = lambda m: (ROOT / library / files[m.group(1)]).read_text()
    return EVAL.sub(load, IMPORT.sub("", code))


class LibraryTests(unittest.TestCase):
    def run_example(self, library):
        if not os.environ.get("LBM_TEST_RUNNER"):
            self.skipTest("Set LBM_TEST_RUNNER")
        firmware, checks = (ROOT / library / "tests/example.lisp").read_text().split("; ---- The example runs here ----\n")
        program = firmware + example(library) + "\n" + checks
        program = program.replace("@const-start", "").replace("@const-end", "")
        # Built in, and a quoted name only calls a function of the firmware
        program = program.replace("(event-register-handler ", "(test-register-handler ")
        program = program.replace("'log-config-field", "log-config-field")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "example.lisp"
            path.write_text(program)
            result = subprocess.run([os.environ["LBM_TEST_RUNNER"], "-h", "65536", str(path)],
                                    text=True, errors="replace", capture_output=True, timeout=30)
            self.assertIn("SUCCESS", result.stdout, (result.stdout + result.stderr)[-4000:])

    def test_ble_client(self):
        self.run_example("lib_ble_client")

    def test_pubmote(self):
        self.run_example("lib_pubmote")

    def test_sdlog(self):
        self.run_example("lib_sdlog")


if __name__ == "__main__":
    unittest.main()
