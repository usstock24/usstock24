import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_longform as lf  # noqa: E402


class Impacts(unittest.TestCase):
    def test_change_only_from_verified_prices(self):
        found = lf.shown_impacts([{"name": "輝達", "direction": "down", "reason": "x"}, {"name": "南亞科", "direction": "up", "reason": "x"}],
                                 {"changes": {"輝達": 0.72}})
        self.assertEqual(found, [{"name": "輝達", "direction": "down", "change": 0.72}, {"name": "南亞科", "direction": "up"}])


if __name__ == "__main__":
    unittest.main()
