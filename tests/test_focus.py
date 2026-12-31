"""新版平日長影片：哪天起用、做不出來要退回舊版、休市日說法、網站文章頁。"""
import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_articles  # noqa: E402
import focus_longform as focus  # noqa: E402
import generate_report as g  # noqa: E402
import make_longform as lf  # noqa: E402

SCRIPT = json.loads((Path(__file__).parent / "focus_script.json").read_text(encoding="utf-8"))
at = lambda text: datetime.fromisoformat(text + ":00+08:00")  # noqa: E731
THU, NEW_YEAR, SAT, SUN = at("2026-12-31T06:53"), at("2027-01-01T06:53"), at("2027-01-09T06:53"), at("2027-01-03T06:53")


class Focus(unittest.TestCase):
    def test_start_day(self):
        self.assertFalse(lf.use_focus(at("2026-12-30T06:53"), "daily"))
        self.assertTrue(lf.use_focus(THU, "daily"))
        self.assertTrue(lf.use_focus(datetime.fromisoformat("2026-12-30T22:53:00+00:00"), "daily"))  # 雲端用 UTC
        self.assertFalse(lf.use_focus(SUN, "weekly"))
        self.assertFalse(lf.use_focus(THU, "daily", "old"))

    def produce(self, error, **kwargs):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(focus, "build_script", side_effect=error), \
                mock.patch.object(lf, "build_script", return_value=({"title": "舊版"}, {})) as old, \
                mock.patch.object(lf, "narration_parts", return_value=[]), mock.patch.object(lf.alert, "add") as self.alert, \
                mock.patch.object(lf, "render", return_value=(1, [])), mock.patch.object(lf, "chapters", return_value=[]):
            return lf.produce(THU, "daily", Path(tmp) / "a.mp4", Path(tmp) / "a.png", **kwargs)[0], old

    def test_falls_back_to_old(self):
        script, _ = self.produce(RuntimeError("腳本 5 次都未通過檢查"))
        self.assertEqual(script["title"], "舊版")
        self.alert.assert_called_once()

    def test_wrong_market_data_stops_both(self):
        with self.assertRaises(g.ReportError):
            self.produce(g.ReportError("行情對不上"))

    def closed_problems(self, now, **changes):
        script = copy.deepcopy(SCRIPT)
        for key, text in changes.items():
            script[key]["narration"] = text
        data = {"changes": {}, "indices": []}
        return [p for p in focus.validate(script, "", data, now) if "休市" in p]

    def test_slightly_long_is_accepted_later(self):
        script, data = copy.deepcopy(SCRIPT), {"changes": {}, "indices": []}
        long = lambda n, slack: (script["briefs"][2].update(narration="字" * n),  # noqa: E731
                                 any("brief2 的旁白" in p for p in focus.validate(script, "", data, THU, slack)))[1]
        self.assertTrue(long(102, 0))
        self.assertFalse(long(102, focus.SLACK))
        self.assertTrue(long(115, focus.SLACK))
        script["briefs"][2]["narration"] = "上漲 98.76%。" + "字" * 60
        self.assertTrue(any("98.76" in p for p in focus.validate(script, "", data, THU, focus.SLACK)))  # 數字照樣要核對

    def test_closed_days(self):
        taiwan, tonight = {"taiwan": "今天可能影響台灣的南亞科。"}, {"tonight": "今晚看美光。"}
        self.assertFalse(self.closed_problems(THU, **taiwan, **tonight))
        for day in (NEW_YEAR, SAT):  # 元旦和週六：台股休市，當晚美股也休市
            self.assertTrue(self.closed_problems(day, **taiwan))
            self.assertTrue(self.closed_problems(day, **tonight))
            self.assertIn(focus.TAIWAN_CLOSED, focus.system_prompt(day))
            self.assertIn(focus.US_CLOSED, focus.system_prompt(day))
            self.assertEqual(focus.tonight_label(day), "接下來看什麼")
        self.assertNotIn("休市", focus.system_prompt(THU).replace(lf.RULES, ""))
        self.assertEqual(focus.tonight_label(THU), "今晚看什麼")

    def test_article_page(self):
        data = {"kind": "daily", "series": "美股收盤總整理", "marketLabel": "2026/12/30 美東收盤 · 更新於 06:50", "moversLabel": "",
                "indices": [{"name": "標普 500", "close": 1.0, "change": -0.3}], "movers": [{"code": "MU", "name": "美光", "price": 712.35, "change": -4.54}]}
        record = {"date": "2026-12-31", "publishAt": "2026-12-31T07:30:00+08:00", "seconds": 280}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(build_articles, "ARTICLES", Path(tmp)):
            article = json.loads(build_articles.save_article(focus.as_article(SCRIPT), data, record, THU).read_text(encoding="utf-8"))
        html = build_articles.article_page(article, None, None)
        for text in [SCRIPT[k]["heading"] for k in ("what", "why", "views", "taiwan")] + [b["heading"] for b in SCRIPT["briefs"]]:
            self.assertIn(f"<h2>{text}</h2>", html)
        self.assertNotIn("這裡是美股觀測站", html)
        self.assertNotIn("<p></p>", html)
        self.assertIn("可能跌", html)


if __name__ == "__main__":
    unittest.main()
