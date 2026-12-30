"""The README example with a fake firmware."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from readme_example import run_example


class BleClientTests(unittest.TestCase):
    def test_example(self):
        run_example(self, "lib_ble_client")


if __name__ == "__main__":
    unittest.main()
