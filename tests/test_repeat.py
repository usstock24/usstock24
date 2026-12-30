"""08:00 Shorts 不重複前一支（2026-12-29、12-30 兩支畫面標題一模一樣）。"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import quick_short as q  # noqa: E402

NAMES = {"2408.TW": ("南亞科", 6.48), "2330.TW": ("台積電", 0.94), "MU": ("美光", -4.54), "NVDA": ("輝達", 2.0), "^SOX": ("費城半導體", -1.94)}
CATALOG = {symbol: {"symbol": symbol, "name": name, "change": change} for symbol, (name, change) in NAMES.items()}


def slot(text: str) -> datetime:
    return datetime.fromisoformat(text + ":00+08:00")


def report(at: str, title: str, headline: str, value: str, note: str, hero: str) -> dict:
    cards = [{"label": "今天先看", "value": value, "note": note}, {"label": hero, "value": "-1.83%", "note": "昨晚收盤"}]
    return {"slot": f"{at}:00+08:00", "title": title, "quick": {"scenes": [{"headline": headline, "visual": {"kind": "contrast", "cards": cards}}]}}


def answer(title: str, headline: str, value: str, note: str, symbol: str) -> dict:
    cards = [{"symbol": "", "label": "今天先看", "value": value, "note": note}, {"symbol": symbol, "label": "美股", "value": "", "note": ""}]
    return {"title": title, "parts": {"intro": {"headline": headline, "visual": {"kind": "contrast", "cards": cards}}}}


PAST = [report("2026-12-29T14:00", "台股大漲", "台積電小漲\n台股怎麼大漲？", "台積電", "", "台股加權"),
        report("2026-12-29T08:00", "台股看南亞科？美光昨晚跌 1.83%", "南亞科今天\n會有壓力嗎？", "南亞科", "南亞科 昨天收 270 元", "美光")]
SAME = answer("台股今天看南亞科？美光跌 4.54%", "南亞科今天\n會有壓力嗎？", "記憶體", "南亞科 昨天收 287.5 元", "MU")
NEW = answer("台積電今天守得住嗎？費半跌 1.94%", "台積電今天\n守得住 2140？", "台積電", "昨天收 2140 元", "^SOX")
DAY = slot("2026-12-30T08:00")


class Repeat(unittest.TestCase):
    def test_real_repeat_is_rejected(self):
        self.assertEqual(len(q.repeat_problems(SAME, DAY, PAST, CATALOG, 0)), 2)

    def test_later_tries_keep_only_the_headline_rule(self):
        found = q.repeat_problems(SAME, DAY, PAST, CATALOG, q.REPEAT_TRIES)
        self.assertEqual(len(found), 1)
        self.assertIn("headline", found[0])

    def test_big_move_may_repeat_the_lead(self):
        big = {**CATALOG, "MU": {**CATALOG["MU"], "change": -9.0}}
        self.assertEqual(len(q.repeat_problems(SAME, DAY, PAST, big, 0)), 1)

    def test_new_subject_passes(self):
        self.assertEqual(q.repeat_problems(NEW, DAY, PAST, CATALOG, 0), [])

    def test_same_index_reason_passes(self):
        past = [report("2026-12-29T08:00", "台股看鴻海？", "鴻海今天\n接得上嗎？", "鴻海", "", "費城半導體")]
        self.assertEqual(q.repeat_problems(NEW, DAY, past, CATALOG, 0), [])

    def test_other_slots_unchanged(self):
        for at in ("2026-12-30T14:00", "2027-01-03T08:00", "2027-01-01T08:00"):  # 14:00、週日、台股休市
            self.assertEqual(q.repeat_problems(SAME, slot(at), PAST, CATALOG, 0), [], at)

    def test_note_names_the_last_one(self):
        note = q.repeat_note(DAY, PAST, CATALOG)
        self.assertIn("南亞科", note)
        self.assertIn("美光", note)
        self.assertEqual(q.repeat_note(DAY, [], CATALOG), "")


if __name__ == "__main__":
    unittest.main()
