"""The Board Lock card: what it makes of the state from the board."""
import shutil
import subprocess
import unittest
from pathlib import Path

from test_boot_ui import function

QML = (Path(__file__).resolve().parents[1] / "ui.qml.in").read_text(encoding="utf-8")


class LockUiTests(unittest.TestCase):
    def test_state_from_the_board(self):
        node = shutil.which("node") or shutil.which("node.exe")
        if not node:
            self.skipTest("Requires Node.js")
        text = next(line for line in QML.splitlines() if "var str = data.toString()" in line)
        program = "const receive = (data) => {\n" + text + "\napplyLockState(str) };" + function(QML, "applyLockState") + function(QML, "sendLock") + '''
const assert = require('assert');
var lockState = 255, boardLocked = false, sent = [];
const sendCode = (code) => sent.push(code);
const lockSensitivity = { popup: { visible: false }, currentIndex: 1 }, lockStrength = { popup: { visible: false }, currentIndex: 1 };
const apply = (str) => { receive(str + '\\0'); return [lockState, boardLocked, lockSensitivity.currentIndex, lockStrength.currentIndex]; };
assert.deepEqual(apply('lock-state 0 2 0'), [0, false, 2, 0]);
assert.deepEqual(apply('lock-state 5 2 0'), [5, false, 2, 0]);    // Changing: the button keeps its text
for (const state of [1, 2, 3, 5, 7, 255]) assert.deepEqual(apply('lock-state ' + state + ' 1 1'), [state, true, 1, 1]);
lockStrength.popup.visible = true;                                // Not while choosing
assert.deepEqual(apply('lock-state 4 0 2'), [4, false, 0, 1]);
sendLock('(lock-set 1)');
assert.deepEqual(sent, ['f\\x01(lock-set 1)']);
'''
        result = subprocess.run([node, "-"], input=program.encode(), capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors="replace"))


if __name__ == "__main__":
    unittest.main()
