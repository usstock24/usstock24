import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import crosscheck  # noqa: E402
import make_longform as lf  # noqa: E402
import update_market as um  # noqa: E402

# 美光 2026/12/17～12/24：12/25 耶誕休市，那一週只到週四
MU = [[day, 0, 0, 0, close] for day, close in (("2026-12-17", 859.81), ("2026-12-18", 806.37), ("2026-12-21", 800.0),
                                                ("2026-12-22", 773.92), ("2026-12-23", 771.03), ("2026-12-24", 760.19))]


class Weekly(unittest.TestCase):
    def test_short_week_starts_from_last_friday(self):
        self.assertEqual(um.week_change(MU), -5.73)
        self.assertEqual(lf.week_bars(MU)[1], 806.37)  # 和四大指數同一個起算日

    def test_rows(self):
        row = ["MU", "美光", 760.19, -11.59, 850.0, -1.41]
        self.assertEqual(lf.weekly_rows({"stocks": [row], "stockWeeks": {"MU": -5.73}}), [["MU", "美光", 760.19, -5.73, 850.0, -1.41]])
        with self.assertRaises(crosscheck.CheckError):
            lf.weekly_rows({"stocks": [row]})


if __name__ == "__main__":
    unittest.main()
