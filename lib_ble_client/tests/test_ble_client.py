"""The README example with a fake firmware."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from readme_example import run_example


class BleClientTests(unittest.TestCase):
    def test_example(self):
        run_example(self, "lib_ble_client")

    def test_addresses_keep_all_bits(self):
        # The test runner has 64 bits, so it does not see that bufget-i32 only
        # keeps 28 bits on the ESP32.
        source = (Path(__file__).resolve().parents[1] / "ble-client.lisp").read_text(encoding="utf-8")
        self.assertNotIn("(bufget-i32", source)


if __name__ == "__main__":
    unittest.main()
