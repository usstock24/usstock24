"""YouTube 成效的分組與加權平均。"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import youtube_stats as ys  # noqa: E402

at = lambda text: datetime.fromisoformat(text + ":00+08:00")  # noqa: E731


class Stats(unittest.TestCase):
    def test_groups(self):
        self.assertEqual(ys.group(at("2026-12-28T08:00"), 40), ("Shorts 08:00", "12/21–12/28 Lucy"))
        self.assertEqual(ys.group(at("2026-12-30T14:00"), 40), ("Shorts 14:00", "12/29–12/30 Lucy"))
        self.assertEqual(ys.group(at("2027-01-04T08:00"), 40), ("Shorts 08:00", "12/31 起 Hsin-Yi"))
        self.assertEqual(ys.group(at("2026-12-27T08:00"), 40)[0], "Shorts 週日")
        self.assertEqual(ys.group(datetime.fromisoformat("2026-12-31T00:00:00+00:00"), 40)[0], "Shorts 08:00")  # YouTube 給的是 UTC
        self.assertEqual(ys.group(at("2026-12-31T07:30"), 406), ("長影片 收盤總整理", "舊版"))
        self.assertEqual(ys.group(at("2027-01-01T07:30"), 257), ("長影片 收盤總整理", "新版"))
        self.assertEqual(ys.group(at("2027-01-05T07:30"), 400), ("長影片 收盤總整理", "舊版"))  # 退回舊版
        self.assertEqual(ys.group(at("2027-01-03T07:30"), 400)[0], "長影片 一週回顧")

    def test_weighted(self):
        base = {"kind": "Shorts 08:00", "period": "x", "now": 1, "averageViewDuration": 10, "averageViewPercentage": 50, "at3": 0.5, "at10": None, "subscribersGained": 1}
        rows = [{**base, "views": 300, "engagedViews": 90}, {**base, "views": 100, "engagedViews": 70}, {**base, "views": None, "engagedViews": None}]
        found = ys.summary(rows)[0]
        self.assertEqual((found["videos"], found["views"], found["kept"], found["at10"], found["subs"]), (3, 400, 0.4, None, 3))
        self.assertIsNone(ys.summary(rows[2:])[0]["kept"])
        rows.append({**base, "views": 1000, "engagedViews": 1000, "averageViewPercentage": 384, "averageViewDuration": 130})  # 有人重複播放
        found = ys.summary(rows)[0]
        self.assertEqual((found["views"], found["watched"], found["seconds"]), (1400, 50, 10))
        self.assertIsNone(ys.kept({**rows[0], "kind": "長影片 一週回顧"}))

    def test_seconds(self):
        self.assertEqual([ys.seconds(t) for t in ("PT45S", "PT6M46S", "PT1H2S")], [45, 406, 3602])
        self.assertEqual(ys.at_second([{"elapsedVideoTimeRatio": 0.1, "audienceWatchRatio": 0.6}, {"elapsedVideoTimeRatio": 0.5, "audienceWatchRatio": 0.3}], 3, 30), 0.6)


if __name__ == "__main__":
    unittest.main()
