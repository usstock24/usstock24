import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_threads_draft as d  # noqa: E402


def at(text: str) -> datetime:
    return datetime.fromisoformat(text + "+08:00")


class DraftDates(unittest.TestCase):
    def test_last_close(self):
        for now, want in {"2026-12-28T07:50": "上週四",  # 12/25 聖誕節休市
                          "2026-12-29T07:50": None, "2026-12-21T07:50": "上週五", "2026-12-27T07:50": "上週四", "2026-12-26T07:50": "週四",
                          "2027-01-04T07:50": "上週四",  # 元旦休市
                          "2026-11-27T07:50": "週三"}.items():  # 感恩節休市
            last = d.last_us_close(at(now))
            self.assertEqual(last and last[1], want, now)
            self.assertEqual(bool(d.close_note(at(now))), bool(want), now)

    def test_wrong_night(self):
        bad = "受到前一晚美股半導體下跌影響，今天台股半導體族群開盤可能承壓"  # 2026-12-28 真的寫錯的句子
        self.assertTrue(d.wrong_night("facebook", bad, at("2026-12-28T07:50")))
        self.assertFalse(d.wrong_night("facebook", bad, at("2026-12-29T07:50")))
        for ok in ("受到上週四美股半導體下跌影響，今天台股可能承壓", "川普昨晚表示不會簽署法案，美股上週四費半跌 0.90%",
                   "台股昨天收跌 1.20%"):
            self.assertFalse(d.wrong_night("facebook", ok, at("2026-12-28T07:50")), ok)


if __name__ == "__main__":
    unittest.main()
