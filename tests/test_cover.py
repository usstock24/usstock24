"""Shorts 封面要在 YouTube 處理完之後再設一次。"""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import upload_youtube as up


class CoverDue(unittest.TestCase):
    def test_only_recent_and_processed(self):
        now = datetime(2026, 12, 31, 5, 53, tzinfo=timezone.utc)
        made = lambda minutes: {"video": "videos/a.mp4", "youtube": {"id": str(minutes), "uploadedAt": (now - timedelta(minutes=minutes)).isoformat()}}  # noqa: E731
        reports = [made(1), made(5), made(70), made(300), {"video": "videos/b.mp4"}, {"youtube": None}]
        self.assertEqual([r["youtube"]["id"] for r in up.cover_due(reports, now)], ["5", "70"])


if __name__ == "__main__":
    unittest.main()
