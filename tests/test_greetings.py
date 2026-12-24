import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import greetings  # noqa: E402
import make_longform as lf  # noqa: E402
import post_threads as pt  # noqa: E402

SCRIPT = {"intro": "", "indices": "", "stocks": "", "news": [], "taiwan": {"narration": ""}, "closing": ""}


def at(text: str) -> datetime:
    return datetime.fromisoformat(text + "+08:00")


class Greetings(unittest.TestCase):
    def test_days(self):
        for day, want in {"2026-12-24T14:00": "平安夜快樂", "2026-12-25T08:00": "聖誕快樂", "2026-12-28T08:00": None,
                          "2027-01-01T08:00": "新年快樂", "2027-02-06T08:00": "新春快樂", "2027-02-11T08:00": None}.items():
            self.assertEqual(greetings.greeting(at(day)), want, day)

    def test_longform_ending(self):
        ending = lambda day: dict(lf.narration_parts(SCRIPT, at(day)))["outro"]  # noqa: E731
        self.assertEqual(ending("2026-12-25T06:53"), lf.NOTICE + "聖誕快樂，記得看看聖誕襪裡有什麼驚喜喔！" + lf.OUTRO)
        self.assertEqual(ending("2026-12-23T06:53"), lf.NOTICE + lf.OUTRO)

    def test_texts(self):
        for label, say, post in [*greetings.YEARLY.values(), *greetings.DATES.values()]:
            self.assertLessEqual(len(say), 22, say)
            self.assertTrue(say.startswith(label) and label in post, label)

    def test_threads_post(self):
        draft = {"date": "2026-12-24", "slot": "2026-12-24T14:00:00+08:00", "posts": [{"body": "內文", "question": "會漲嗎？"}]}
        self.assertTrue(pt.compose({**draft, "greeting": "🎄 平安夜快樂"}, at("2026-12-24T14:01")).startswith("內文\n\n🎄 平安夜快樂\n\n會漲嗎？"))
        self.assertTrue(pt.compose(draft, at("2026-12-24T14:01")).startswith("內文\n\n會漲嗎？"))


if __name__ == "__main__":
    unittest.main()
