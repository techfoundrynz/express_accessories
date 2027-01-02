"""Run core startup without an adapter, and exercise the bundled provider lifecycle."""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class VehicleTests(unittest.TestCase):
    def run_lisp(self, adapter, test):
        if not os.environ.get("LBM_TEST_RUNNER"):
            self.skipTest("Set LBM_TEST_RUNNER")
        files = [ROOT / "lib/utils.lisp", ROOT / "lib/settings-vars.lisp",
                 ROOT / "lib/settings.lisp", ROOT / "lib/vehicle.lisp",
                 ROOT / "lib/bms-vars.lisp", ROOT / "lib/bms.lisp",
                 ROOT / "lib/bms-backend.lisp", ROOT.parent / "lib_ssbms/ssbms.lisp",
                 ROOT.parent / "lib_ssbms/ssbms-uart.lisp",
                 ROOT.parent / "lib_ssbms/ssbms-ble.lisp", ROOT / "lib/adapters/ssbms.lisp",
                 ROOT / "lib/lighting-control.lisp", ROOT / "lib/can.lisp",
                 ROOT / "lib/tones.lisp", ROOT / "lib/lock.lisp",
                 ROOT.parent / "lib_esp_led_strip_rs/esp_led_defs.lisp",
                 ROOT / "lib/led-vars.lisp", ROOT / "lib/led.lisp",
                 ROOT / "tests/led_fake.lisp",
                 ROOT.parent / "lib_pubmote/pubmote-consts.lisp", ROOT / "lib/commands.lisp"]
        if adapter:
            files.append(ROOT / "lib/adapters/refloat.lisp")
        program = "\n".join(p.read_text() for p in files)
        # Test the real setup/init, but replace hardware loading and thread
        # launching below. No GPIO, radio, CAN bus or real device is involved.
        main = (ROOT / "float_accessories.lisp").read_text()
        program += "\n" + main[main.index("(defun main ()"):main.rindex("@const-end")]
        program += "\n" + (ROOT / "tests/vehicle_setup.lisp").read_text()
        program += "\n" + (ROOT / "tests" / test).read_text()
        program = program.replace("@const-start", "").replace("@const-end", "")
        program = program.replace("(ext-esp_led-", "(test-led-")
        for old, new in [("systime", "test-clock"), ("secs-since", "test-age"),
                         ("sysinfo", "test-sysinfo"), ("send-data", "test-send"),
                         ("can-cmd", "test-can-cmd"), ("event-enable", "test-event"),
                         ("yield", "test-yield"),
                         ("ext-facfg-store", "test-store")]:
            program = program.replace("(" + old + " ", "(" + new + " ")
            program = program.replace("(" + old + ")", "(" + new + ")")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vehicle.lisp"
            path.write_text(program)
            result = subprocess.run([os.environ["LBM_TEST_RUNNER"], "-h", "131072", str(path)],
                                    text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 1, (result.stdout + result.stderr)[:5000])
            self.assertIn("SUCCESS", result.stdout, result.stdout + result.stderr)

    def test_standalone_without_adapter_import(self):
        self.run_lisp(False, "vehicle_standalone.lisp")

    def test_standalone_with_adapter_disabled(self):
        self.run_lisp(True, "vehicle_standalone.lisp")

    def test_esc_knows_all_names_of_the_tone_player(self):
        source = (ROOT / "lib/adapters/refloat.lisp").read_text()
        parts = dict(re.findall(r'\(def refloat-tones-([\w-]+) "((?:[^"\\]|\\.)*)"\)', source))
        names = (parts.pop("names") + parts.pop("names-2")).split('\\"')[1].split()
        builtin = """! != " * + - / < = > abs and bitwise-and buflen bufget-u8 canmsg-recv def eq
            foc-play-tone fn get-duty get-remote-state get-rpm if ix let not or pow secs-since setq shr
            sleep spawn systime t timeout var nil""".split()
        used = set(re.findall(r"[a-z][\w-]*", " ".join(parts.values())))
        self.assertEqual(used - set(builtin), set(names) - {"cnd"})

    def test_alarm_of_the_lock_has_no_new_names(self):
        source = (ROOT / "lib/adapters/refloat.lisp").read_text()
        alarm = " ".join(re.findall(r'\(def refloat-alarm-\d "([^"]*)"\)', source))
        builtin = "spawn fn loop x timeout-reset if abs get-duty foc-play-tone bitwise-and sleep setq".split()
        self.assertEqual(set(re.findall(r"[a-z][\w-]*", alarm)), set(builtin))

    def test_lock(self):
        self.run_lisp(True, "lock.lisp")

    def test_refloat_discovery_parsing_and_disable(self):
        self.run_lisp(True, "vehicle_refloat.lisp")
