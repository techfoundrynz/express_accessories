"""Drive the real config library through a fake firmware (config_harness.c), as built for
each chip."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest import mock

import config_data

ROOT = Path(__file__).resolve().parents[1]
RUST = ROOT.parent / "c_libs/express/rust"
gen = config_data.gen_native

# Independent of conf/pin_caps.py
PINS = {
    "esp32": [*range(6), *range(12, 24), 25, 26, 27, *range(32, 40)],
    "esp32c3": range(22),
    "esp32c6": range(31),
    "esp32s3": [*range(22), *range(26, 49)],
    "esp32p4": range(55),
    "esp32s31": [*range(29), *range(30, 41), *range(42, 62)],
}

INVALID = "  print: facfg: invalid GPIO for this target: led_front_pin (use -1 to unassign)"
DEFAULTS = "  print: facfg: no stored config, using defaults"


@unittest.skipUnless(shutil.which("gcc") and shutil.which("cargo"), "Requires host C and Rust compilers")
class ConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.dir = Path(cls.tmp.name)
        cls.fields = gen.generate(cls.dir)
        cls.words = len(cls.stored(cls.wire(cls))) // 8
        with ThreadPoolExecutor() as pool:
            list(pool.map(cls.build, PINS))
        # A later version with two more settings
        more = [("new_speed", "", (gen.I, 25, 200, ""), 100, ""), ("new_theme", "", (gen.E, []), 1, "")]
        params = [*gen.iter_params(), *more]
        cls.newer = cls.dir / "newer"
        cls.newer.mkdir()
        with mock.patch.object(gen, "iter_params", lambda: params):
            gen.generate(cls.newer)
        cls.build("newer", "esp32s3", cls.newer)

    @classmethod
    def build(cls, name, target=None, config=None):
        target, config = target or name, config or cls.dir
        crate = ROOT / "native"
        out = crate / "target/tests" / name
        subprocess.run(["env", f"ESP_TARGET={target}", f"FA_CONFIG={config}", "cargo", "build", "--quiet",
                        "--locked", "--target-dir", str(out)], cwd=crate, check=True)
        subprocess.run(["gcc", "-g", "-O1", "-Wall", "-Wextra", "-fsanitize=address,undefined", f"-I{RUST}",
                        f"-I{ROOT.parent / 'c_libs'}", str(ROOT / "tests/config_harness.c"),
                        str(out / "debug/librust_lib.a"), "-lpthread", "-ldl", "-lm", "-o", str(config / target)],
                       check=True)

    def run_script(self, target, lines, config=None):
        config = config or self.dir
        result = subprocess.run([str(config / target), str(config / "config.bin")],
                                input="\n".join(lines) + "\n", text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        lines = result.stdout.splitlines()
        self.assertNotIn("init 0", result.stdout)
        # The same on every start and stop
        return [x for x in lines if not x.startswith(("init ", "  config added", "  print: facfg stopped"))]

    def results(self, target, lines):
        """Only what the extensions return"""
        return [line[3:] for line in self.run_script(target, lines) if line.startswith("-> ")]

    def wire(self, **values):
        """A config of zeros, with every pin unassigned"""
        data = bytearray((self.dir / "config.bin").read_bytes()[:4])
        for name, kind, _offset, default in self.fields:
            value = values.get(name, -1 if kind == gen.PIN else 0)
            data += struct.pack({gen.FLOAT: ">f", gen.BYTE: "B"}.get(kind, ">i"), value)
        return data.hex()

    def test_pins(self):
        names = [name for name, kind, *_ in self.fields if kind == gen.PIN]
        self.assertEqual(len(names), 17)
        values = [*range(-100, 101), "-2.0", "1.5", "9999.0", "inf", "-inf", "nan"]
        for target, pins in PINS.items():
            with self.subTest(target):
                script, expected = [], []
                for name in names:
                    current = None
                    for value in [-1, *values]:
                        script += [f"ext-facfg-set {name} {value}", f"ext-facfg-get {name}"]
                        ok = value == -1 or value in pins
                        current = value if ok else current
                        expected += ["t" if ok else "eval_error", f"i32 {current}"]
                self.assertEqual(self.results(target, script), expected)

    def test_values(self):
        samples = {gen.FLOAT: [("2.5", "float 2.5"), ("-7", "float -7")], gen.BYTE: [("200", "int 200"), ("257", "int 1")],
                   gen.INT: [("-2147483648", "i32 -2147483648"), ("70000", "i32 70000")]}
        script, expected = [], []
        for name, kind, *_ in self.fields:
            for value, result in samples.get(kind, []):
                script += [f"ext-facfg-set {name.replace('_', '-')} {value}", f"ext-facfg-get {name}"]
                expected += ["t", result]
        for bad, error in [("get nope", "eval"), ("get led", "eval"), ("get led-on2", "eval"), ("get 'x nope", "eval"), ("get", "type"),
                           ("get led-on led-on", "type"), ("set led-on", "type"), ("set led-on 'x", "type"),
                           ("set led-on text", "type"), ("set nope 1", "eval")]:
            script.append("ext-facfg-" + bad)
            expected.append(error + "_error")
        for target in PINS:
            self.assertEqual(self.results(target, script), expected, target)

    def test_symbols_are_remembered(self):
        steps = [
            # Unknown until used with its name
            ("ext-facfg-set can-id 5", "t"), ("ext-facfg-set led-on 1", "t"),
            ("ext-facfg-get 'can-id", "nil"), ("ext-facfg-get 'can-id can-id", "i32 5"),
            ("ext-facfg-get 'can-id", "i32 5"), ("ext-facfg-get 'led-on", "nil"),
            ("ext-facfg-get 'led-on led-on", "int 1"), ("ext-facfg-get 'led-on", "int 1"),
            ("ext-facfg-set can-id 6", "t"), ("ext-facfg-get 'can-id", "i32 6"),
            # A failed name is not remembered
            ("ext-facfg-get 'x nope", "eval_error"), ("ext-facfg-get 'x", "nil"),
            # Numbers that do not fit still work with the name
            ("ext-facfg-get '0 can-id", "i32 6"), ("ext-facfg-get '0", "nil"),
            ("ext-facfg-get '262143 can-id", "i32 6"), ("ext-facfg-get '262143", "nil"),
            ("ext-facfg-get '327679 can-id", "i32 6"), ("ext-facfg-get '327679", "nil"),
            ("ext-facfg-get '327678 can-id", "i32 6"), ("ext-facfg-get '327678", "i32 6"),
            ("ext-facfg-get 5", "eval_error"), ("ext-facfg-get can-id 'x", "type_error"),
            ("ext-facfg-get 'x can-id can-id", "type_error"),
            # Forgotten on a restart, when symbols can be numbered differently
            ("reload", None), ("ext-facfg-get 'led-on", "nil"),
        ]
        for target in PINS:
            self.assertEqual(self.results(target, [step for step, _ in steps]),
                             [result for _, result in steps if result], target)

    def test_every_field_has_its_own_place(self):
        values = {name: i % 100 + 1 if kind != gen.PIN else i % 6 for i, (name, kind, *_) in enumerate(self.fields)}
        script = [f"ext-facfg-set {name} {value}" for name, value in values.items()]
        self.assertEqual(self.run_script("esp32", script + ["read"])[-1], self.wire(**values))

    def test_vesc_tool(self):
        for target, pins in PINS.items():
            with self.subTest(target):
                good, bad = self.wire(can_id=99, led_front_pin=max(pins)), self.wire(led_front_pin=max(pins) + 1)
                steps = [
                    ("xml", ["786d6c"]),
                    ("ext-facfg-changed", ["-> nil"]),
                    (f"write {good}", [f"  store {self.words} words", "write 1"]),
                    ("read", [good]),
                    ("stored", [self.stored(good)]),
                    ("ext-facfg-changed", ["-> t"]),
                    ("ext-facfg-changed", ["-> nil"]),
                    # Rejected as a whole
                    (f"write {bad}", [INVALID, "write 0"]),
                    (f"write 00000000{good[8:]}", ["write 0"]),
                    ("read", [good]),
                    ("ext-facfg-changed", ["-> nil"]),
                    ("reload", []),
                    ("ext-facfg-get can-id", ["-> i32 99"]),
                ]
                self.check(target, steps)

    def test_other_versions_keep_the_settings(self):
        def read(stored, config=None):
            return self.run_script("esp32s3", [f"stored {stored}", "reload", "read"], config)[1:]
        settings = self.wire(can_id=7, led_mode=9)[:gen.STORED_LEN * 2]
        old = f"{gen.STORED_SIGNATURE:08x}" + settings[8:] + "0000"
        # From 4.4, alone or with something else behind it
        full = self.split(can_id=7, led_mode=9, led_mode_rear=9, led_color_front=0xFF0000)
        for stored in old, old + "12345678" * 9:
            self.assertEqual(read(stored), [full])
            self.assertEqual(read(stored, self.newer), [full + "0000006401"])
        new = full[len(settings):]
        # What any version stores starts with just what 4.4 would store
        now = self.run_script("esp32s3", [f"write {settings + new}", "stored"])[-1]
        newer = self.run_script("esp32s3", [f"write {settings + new}0000003203", "stored"], self.newer)[-1]
        self.assertEqual([now[:len(old)], newer[:len(old)]], [old, old])
        self.assertEqual(read(now, self.newer), [settings + new + "0000006401"])
        self.assertEqual(read(newer), [settings + new])
        self.assertEqual(read(newer, self.newer), [settings + new + "0000003203"])

    def split(self, speed=100, **values):
        """What a config of zeros from 4.5.0 or before becomes, except for these values"""
        both = {"led_color_front": 0xFFFFFF, "led_color_idle_front": 0xFFFFFF, "led_color_startup_front": 0xFFFFFF,
                "led_color_rear": 0xFF0000, "led_color_idle_rear": 0xFF0000, "led_color_startup_rear": 0xFF0000}
        for name in "", "_idle", "_startup":
            both["led_effect_speed" + name] = speed
        return self.wire(**{**both, "led_mode_footpad": 5, "led_mode_button": 5, "led_color_footpad": 0xFFFFFF,
                            "led_color_button": 0xFFFFFF, "led_brake_light_hard_amps": -25, "lock_sensitivity": 1,
                            "lock_volume": 1, **values})

    def test_modes_of_older_versions(self):
        """Each mode becomes the patterns and colors that it was."""
        white, red, green, blue = 0xFFFFFF, 0xFF0000, 0x00FF00, 0x0000FF
        solid, battery, rainbow, strobe, rave, knight_rider, felony = 0, 1, 5, 6, 7, 9, 10
        front, rear, effect = 0x123456, 0x654321, 0xABCDEF  # 4.5.0 only
        modes = {
            0: (solid, solid, white, red), 1: (battery, battery, white, red), 2: (solid, solid, 0x00FFFF, 0xFF00FF),
            3: (solid, solid, blue, green), 4: (solid, solid, 0xFFFF00, green), 5: (rainbow, rainbow, white, red),
            6: (strobe, strobe, white, white), 7: (rave, rave, white, red), 8: (solid, rave, white, red),
            9: (knight_rider, knight_rider, effect, effect), 10: (felony, felony, white, red),
            11: (solid, solid, front, rear), 12: (solid, solid, white, red)}
        in_4_4 = {**modes, 9: (knight_rider, knight_rider, red, red), 11: (rainbow, rainbow, white, red)}
        names = [[x.format(state) for x in ("led_mode{}", "led_mode{}_rear", "led_color{}_front", "led_color{}_rear")]
                 for state in ("", "_idle", "_startup")]
        names[0][2:] = ["led_color_front", "led_color_rear"]
        newer = struct.pack(">iBiii", 50, 3, front, rear, effect)
        script, expected = [], []
        for n in modes:
            for version, table, rest, shared in (("4.4", in_4_4, b"", {}), ("4.5.0", modes, newer, {"speed": 50})):
                picks = [n, (n + 1) % 13, (n + 2) % 13]
                button = n % 2
                old = self.stored(self.wire(can_id=7, led_mode_button=button, **{x[0]: m for x, m in zip(names, picks)}))
                old = old[:(gen.STORED_LEN + 2) * 2]
                if rest:
                    old += (struct.pack("<I", 0xFA450000 | len(rest)) + rest + bytes(3)).hex()
                values = {name: value for x, m in zip(names, picks) for name, value in zip(x, table[m])}
                script += [f"stored {old}", "reload", "read"]
                expected.append(self.split(can_id=7, led_mode_button=battery if button else rainbow, **shared, **values))
        for target in "esp32", "esp32s3":
            self.assertEqual(self.run_script(target, script)[1:], expected)
        # Once stored by this version they stay
        now = self.wire(led_mode=11, led_mode_idle=2, led_mode_startup=8)
        self.assertEqual(self.run_script("esp32s3", [f"stored {self.stored(now)}", "reload", "read"])[1:], [now])

    def test_the_stored_part_never_changes(self):
        """Fails when a setting of 4.3 and 4.4 is moved, renamed or has another kind."""
        layout = [f"{name} {kind}" for name, kind, offset, _ in self.fields if offset < gen.STORED_LEN]
        self.assertEqual(hashlib.sha256("\n".join(layout).encode()).hexdigest()[:16], "e103b6d282d76d5a")

    def test_storage(self):
        for target, pins in PINS.items():
            with self.subTest(target):
                defaults = self.run_script(target, ["defaults"])[-1]
                bad = self.wire(can_id=7, led_front_pin=max(pins) + 1)
                self.check(target, [
                    # Another layout
                    (f"stored {'00' * 304}", []),
                    ("reload", [DEFAULTS]),
                    ("read", [defaults]),
                    ("fail", []),
                    ("ext-facfg-store", [f"  store {self.words} words fails", "  print: facfg: eeprom write failed", "-> nil"]),
                    ("ext-facfg-set can-id 5", ["-> t"]),
                    ("ext-facfg-restore", [f"  store {self.words} words", "-> t"]),
                    ("stored", [self.stored(defaults)]),
                    ("ext-facfg-changed", ["-> t"]),
                    # Invalid pins from before stay visible and stored, but are not used
                    (f"stored {self.stored(bad)}", []),
                    ("reload", [INVALID]),
                    ("read", [bad]),
                    ("ext-facfg-get led-front-pin", ["-> i32 -1"]),
                    ("ext-facfg-get can-id", ["-> i32 7"]),
                    ("ext-facfg-store", [INVALID, "-> nil"]),
                ])

    @staticmethod
    def stored(wire):
        old, new = bytes.fromhex(wire)[4:gen.STORED_LEN], bytes.fromhex(wire)[gen.STORED_LEN:]
        return (gen.STORED_SIGNATURE.to_bytes(4, "big") + old + b"\0\0" + struct.pack("<I", 0xFA450000 | len(new))
                + new + bytes(-len(new) % 4)).hex()

    def check(self, target, steps):
        expected = [DEFAULTS] + [line for _command, lines in steps for line in lines]
        self.assertEqual(self.run_script(target, [command for command, _lines in steps]), expected)

    def test_defaults_only_use_pins_of_the_chip(self):
        for target, pins in PINS.items():
            expected = b"".join(
                default if kind != gen.PIN or struct.unpack(">i", default)[0] in pins else b"\xff" * 4
                for _name, kind, _offset, default in self.fields).hex()
            self.assertEqual([line[8:] for line in self.run_script(target, ["defaults", "read"])[1:]],
                             [expected] * 2, target)


if __name__ == "__main__":
    unittest.main()
