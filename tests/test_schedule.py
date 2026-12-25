import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import alert  # noqa: E402
import generate_report as g  # noqa: E402


def at(text: str) -> datetime:
    return datetime.fromisoformat(text + ":00+08:00")


class Afternoon(unittest.TestCase):
    def test_only_when_taiwan_trades(self):
        for slot, want in {"2026-12-24T14:00": "hourly", "2026-12-25T14:00": None, "2026-12-28T14:00": "hourly",
                           "2027-02-05T14:00": None, "2027-02-08T14:00": None}.items():
            self.assertEqual(g.slot_plan(at(slot)), want, slot)

    def test_other_slots_unchanged(self):
        for slot in ("2026-12-25T08:00", "2026-12-27T08:00", "2026-12-28T22:00", "2027-02-08T22:00", "2027-02-09T08:00"):
            self.assertEqual(g.slot_plan(at(slot)), "hourly", slot)

    def test_no_missing_alert(self):
        self.assertNotIn("14:00 Shorts", alert.overdue(at("2026-12-25T15:05")))


if __name__ == "__main__":
    unittest.main()
