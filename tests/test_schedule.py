import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import alert  # noqa: E402
import generate_report as g  # noqa: E402
import slots  # noqa: E402


def at(text: str) -> datetime:
    return datetime.fromisoformat(text + ":00+08:00")


class Afternoon(unittest.TestCase):
    def test_only_when_taiwan_trades(self):
        for slot, want in {"2026-12-24T14:00": "hourly", "2026-12-25T14:00": None, "2026-12-28T14:00": "hourly",
                           "2027-02-05T14:00": None, "2027-02-08T14:00": None}.items():
            self.assertEqual(g.slot_plan(at(slot)), want, slot)

    def test_other_slots_unchanged(self):
        for slot in ("2026-12-25T08:00", "2026-12-27T08:00", "2027-02-09T08:00"):
            self.assertEqual(g.slot_plan(at(slot)), "hourly", slot)

    def test_night_paused(self):
        self.assertEqual(g.slot_plan(at("2026-12-24T22:00")), "hourly")  # 以前的照舊，重做時才認得
        for slot in ("2026-12-28T22:00", "2027-02-08T22:00", "2027-06-01T21:00"):
            self.assertIsNone(g.slot_plan(at(slot)), slot)
        self.assertNotIn("22:00 Shorts", alert.overdue(at("2026-12-28T23:05")))
        self.assertEqual(slots.previous_key_slot(at("2026-12-29T08:00")), at("2026-12-28T14:00"))  # 早上那支要接著看 14:00 以後的新聞

    def test_sunday_every_week(self):
        for slot in ("2026-12-27T08:00", "2027-01-03T08:00", "2027-02-14T08:00", "2027-06-06T08:00"):
            self.assertEqual(g.slot_plan(at(slot)), "hourly", slot)
            self.assertEqual(slots.short_series(at(slot)), "下週重點", slot)
        for slot in ("2026-12-20T08:00", "2027-01-02T08:00", "2027-01-04T08:00", "2027-01-03T14:00"):
            self.assertFalse(slots.is_sunday_short(at(slot)), slot)
        self.assertIsNone(g.slot_plan(at("2027-01-03T14:00")))
        self.assertIn("08:00 Shorts", alert.overdue(at("2027-01-03T09:05")))  # 沒做出來要通知

    def test_no_missing_alert(self):
        self.assertNotIn("14:00 Shorts", alert.overdue(at("2026-12-25T15:05")))


if __name__ == "__main__":
    unittest.main()
