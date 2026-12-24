"""行情檢查的固定測試；資料是 2026/12/24 早上真的報錯的那份行情。執行：python -m unittest discover -s tests"""
import copy
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import alert  # noqa: E402
import crosscheck as cc  # noqa: E402
import direction  # noqa: E402
import make_longform as lf  # noqa: E402

NOW = datetime.fromisoformat("2026-12-24T06:55:00+08:00")
DAY, FOLLOWING = "2026-12-23", "2026-12-24"


def load(name):
    return json.loads((ROOT / "tests" / "fixtures" / f"market-2026-12-24-{name}.json").read_text(encoding="utf-8"))


RIGHT, WRONG = load("right"), load("wrong")


def second(day=DAY):
    """模擬第二個來源：以正確行情為準，ETF 和指數差一點點。"""
    quotes = {row[0]: {"price": row[2], "prev": row[2] / (1 + row[5] / 100), "change": row[5], "day": day} for row in RIGHT["stocks"]}
    for (_, etf, _), change in zip(cc.INDEX_ETF.values(), (0.80, 1.31, 0.63, 1.92)):
        quotes[etf] = {"price": 100, "prev": 100, "change": change, "day": day}
    return quotes


def catalog(market, status="closed"):
    stamp = datetime.fromisoformat("2026-12-23T16:00:00-05:00").timestamp()
    items = {}
    for (name, (symbol, _, _)), history in zip(cc.INDEX_ETF.items(), market["indexHistory"]):
        items[symbol] = {"name": name, "price": history[-1][4], "prev": history[-2][4], "time": stamp, "status": "closed",
                         "change": (history[-1][4] / history[-2][4] - 1) * 100}
    for code, name, price, _, _, change in market["stocks"]:
        items[code.replace(".", "-")] = {"name": name, "price": price, "prev": price / (1 + change / 100), "time": stamp,
                                         "status": status, "change": change}
    return items


class TestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(alert, "FILE", Path(folder.name) / "alerts.json")
        patch.start()
        self.addCleanup(patch.stop)


class SecondSource(TestCase):
    def test_right_data_passes(self):
        self.assertEqual(len(cc.check_market(RIGHT, NOW, second())["stocks"]), len(RIGHT["stocks"]))
        self.assertFalse(alert.FILE.exists())

    def test_wrong_data_is_blocked(self):
        with self.assertRaises(cc.CheckError) as caught:
            cc.check_market(WRONG, NOW, second())
        self.assertIn("費城半導體", str(caught.exception))
        self.assertIn("輝達", str(caught.exception))

    def test_wrong_data_is_blocked_for_shorts(self):
        with self.assertRaises(cc.CheckError):
            cc.check_catalog(catalog(WRONG), NOW, second())
        self.assertEqual(len(cc.check_catalog(catalog(RIGHT), NOW, second())), 24)

    def test_wrong_index_alone_is_blocked(self):
        market = copy.deepcopy(RIGHT)
        market["indexHistory"][3] = WRONG["indexHistory"][3]
        with self.assertRaises(cc.CheckError):
            cc.check_market(market, NOW, second())

    def test_one_bad_stock_is_dropped(self):
        market = copy.deepcopy(RIGHT)
        market["stocks"][3][5] = -0.45
        left = cc.check_market(market, NOW, second())["stocks"]
        self.assertEqual(len(left), len(RIGHT["stocks"]) - 1)
        self.assertIn("個股行情", alert.FILE.read_text(encoding="utf-8"))

    def test_no_second_source_is_blocked(self):
        for quotes in ({}, second("2026-12-22"), {k: v for k, v in second().items() if k != "SOXX"}):
            with self.assertRaises(cc.CheckError):
                cc.check_market(RIGHT, NOW, quotes)

    def test_old_data_is_blocked(self):
        market = copy.deepcopy(RIGHT)
        market["indexHistory"] = [history[:-1] for history in market["indexHistory"]]
        with self.assertRaises(cc.CheckError):
            cc.check_market(market, NOW, second())

    def test_before_the_open_compares_last_close(self):
        evening = datetime.fromisoformat("2026-12-24T21:45:00+08:00")
        quotes = second(FOLLOWING)
        for row in RIGHT["stocks"]:  # 盤前：前收價是昨晚收盤
            quotes[row[0]].update(prev=row[2], price=row[2] * 1.02)
        items = catalog(RIGHT, "pre")
        for row in RIGHT["stocks"]:
            items[row[0].replace(".", "-")]["prev"] = row[2]
        self.assertEqual(len(cc.check_catalog(items, evening, quotes)), 24)
        for row in RIGHT["stocks"][:4]:
            items[row[0].replace(".", "-")]["prev"] = row[2] * 0.96
        with self.assertRaises(cc.CheckError):
            cc.check_catalog(items, evening, quotes)


class Direction(unittest.TestCase):
    changes = {"標普 500": 0.82, "那斯達克": 1.14, "道瓊": 0.65, "費城半導體": 1.75, "輝達": 4.36, "特斯拉": -1.2}

    def test_wrong_direction(self):
        for text in ("晶片股重挫 美中休兵延半年", "費半重挫", "昨晚輝達小幅收跌", "四大指數齊跌", "特斯拉逆勢大漲"):
            self.assertTrue(direction.problems("title", text, self.changes), text)

    def test_fine(self):
        for text in ("美中休兵延長 輝達大漲 費半反彈", "費半重挫後反彈", "費半上週重挫", "輝達盤後走低", "費半會不會拉回？",
                     "道瓊終結五連跌", "油價急跌", "四大指數同步收漲", "特斯拉下跌，輝達大漲"):
            self.assertEqual(direction.problems("title", text, self.changes), [], text)


class Alerts(TestCase):
    def run_alert(self, issues, done):
        calls = []

        def gh(*args):
            calls.append(args)
            return json.dumps(issues) if args[1] == "list" else ""

        with mock.patch.object(alert, "gh", gh), mock.patch.object(alert, "overdue", lambda now: {}), \
                mock.patch.object(alert, "longform_done", lambda day: done), \
                mock.patch.dict("os.environ", {"GITHUB_REPOSITORY": "owner/repo"}), mock.patch.object(sys, "argv", ["alert.py"]):
            alert.main()
        return [call[1] for call in calls if call[1] != "list"]

    def test_open_once_then_close(self):
        title = alert.title_for("長影片", datetime.now(alert.TAIPEI))
        self.assertEqual(self.run_alert([], False), [])
        alert.add("長影片", "原因")
        self.assertEqual(self.run_alert([], False), ["create"])
        opened = [{"number": 1, "title": title, "state": "OPEN"}]
        self.assertEqual(self.run_alert(opened, False), [])
        self.assertEqual(self.run_alert(opened, True), ["close"])

    def test_windows(self):
        with mock.patch.object(lf, "read_longform", lambda: {"videos": []}):
            for clock, due in (("06:53", True), ("07:35", False), ("07:46", True), ("08:50", True), ("09:10", False)):
                now = datetime.fromisoformat(f"2026-12-24T{clock}:00+08:00")
                self.assertEqual(lf.daily_due(now) is None, due, clock)
            self.assertIn("長影片", alert.overdue(datetime.fromisoformat("2026-12-24T09:46:00+08:00")))
            # 週一前一晚美股休市，本來就沒有長影片，不可以誤報
            self.assertNotIn("長影片", alert.overdue(datetime.fromisoformat("2026-12-28T09:46:00+08:00")))


if __name__ == "__main__":
    unittest.main()
