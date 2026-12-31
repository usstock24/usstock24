"""「可能影響」卡片的台股股價：日期或價格對不上就不顯示。"""
import sys
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import taiwan_prices as tp  # noqa: E402

at = lambda text: datetime.fromisoformat(text + ":00+08:00")  # noqa: E731
LISTED = lambda day: [{"Date": day, "Code": "2408", "Name": "南亞科", "ClosingPrice": "283.50", "Change": "-4.0000"},  # noqa: E731
                      {"Date": day, "Code": "2327", "Name": "國巨*", "ClosingPrice": "338.50", "Change": "X0.00"}]
OTC = [{"Date": "1151230", "SecuritiesCompanyCode": "8299", "CompanyName": "群聯", "Close": "1805.00", "Change": "+20.00"}]
INDEX = [{"Date": "1151230", "TAIEX": "39075.91", "Change": "301.47"}]


class Prices(unittest.TestCase):
    def run_lookup(self, names, now="2026-12-31T06:53", day="1151230", yahoo=None):
        yahoo = {"2408.TW": 283.5, "8299.TWO": 1805.0, "^TWII": 39075.91} if yahoo is None else yahoo
        rows = {tp.LISTED: LISTED(day), tp.OTC: OTC, tp.INDEX: INDEX}
        with mock.patch.object(tp, "read", side_effect=rows.get), \
                mock.patch.object(tp.g, "daily_closes", side_effect=lambda s: (None, {date(2026, 12, 30): yahoo[s]})):
            return tp.lookup(names, at(now))

    def test_prices(self):
        self.assertEqual(self.run_lookup(["南亞科", "群聯", "加權指數"]), {
            "南亞科": {"price": 283.5, "change": -1.39, "label": "昨"},
            "群聯": {"price": 1805.0, "change": 1.12, "label": "昨"},
            "加權指數": {"price": 39075.91, "change": 0.78, "label": "昨"}})

    def test_not_shown_when_unsure(self):
        self.assertEqual(self.run_lookup(["南亞科"], day="1151229"), {})                      # 還是前一天的資料
        self.assertEqual(self.run_lookup(["南亞科"], yahoo={"2408.TW": 270.0}), {})           # 兩邊不同
        self.assertEqual(self.run_lookup(["國巨", "記憶體族群"]), {})                          # 除權息註記、不是個股
        self.assertIn("南亞科", self.run_lookup(["南亞科"], yahoo={}))                          # Yahoo 讀不到就用官方資料
        with mock.patch.object(tp, "read", side_effect=OSError("x")):
            self.assertEqual(tp.lookup(["南亞科"], at("2026-12-31T06:53")), {})

    def test_last_session_and_label(self):
        self.assertEqual(tp.last_session(at("2026-12-31T06:53")), "2026-12-30")
        self.assertEqual(tp.last_session(at("2027-01-01T06:53")), "2026-12-31")
        self.assertEqual(tp.last_session(at("2027-01-05T06:53")), "2027-01-04")
        self.assertEqual(self.run_lookup(["南亞科"], now="2026-12-31T06:53")["南亞科"]["label"], "昨")


if __name__ == "__main__":
    unittest.main()
