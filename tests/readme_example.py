"""Runs the README example of a Lisp library with a fake firmware, so the library is tested alone."""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
IMPORT = re.compile(r'\(import "([^"]+)" \'([^)\s]+)\)')
EVAL = re.compile(r"\(read-eval-program ([^)\s]+)\)")


def example(library, blocks):
    """The Lisp from the README, with its imports replaced by the files."""
    code = re.findall(r"```clj\n(.*?)```", (ROOT / library / "README.md").read_text(encoding="utf-8"), re.DOTALL)
    code = "\n".join(code[i] for i in blocks or range(len(code)))
    files = dict((tag, path) for path, tag in IMPORT.findall(code))
    load = lambda m: (ROOT / library / files[m.group(1)]).read_text()
    return EVAL.sub(load, IMPORT.sub("", code))


def run_example(test, library, checks="example.lisp", blocks=None):
    """checks: the fake firmware and what to expect. blocks: which code blocks of the README to run, all by default."""
    if not os.environ.get("LBM_TEST_RUNNER"):
        test.skipTest("Set LBM_TEST_RUNNER")
    firmware, checks = (ROOT / library / "tests" / checks).read_text().split("; ---- The example runs here ----\n")
    program = firmware + example(library, blocks) + "\n" + checks
    program = program.replace("@const-start", "").replace("@const-end", "")
    # Built in, and a quoted name only calls a function of the firmware
    program = program.replace("(event-register-handler ", "(test-register-handler ")
    program = program.replace("'log-config-field", "log-config-field")
    # The runner has the native ones of Float Accessories
    program = program.replace("ext-ssbms-", "test-ssbms-")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "example.lisp"
        path.write_text(program)
        result = subprocess.run([os.environ["LBM_TEST_RUNNER"], "-h", "65536", str(path)],
                                text=True, errors="replace", capture_output=True, timeout=30)
        test.assertIn("SUCCESS", result.stdout, (result.stdout + result.stderr)[-4000:])
