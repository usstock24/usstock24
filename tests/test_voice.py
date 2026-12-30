"""2026-12-31 起旁白換成 Hsin-Yi，長影片和 Shorts 都要換到。"""
import os
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_longform as lf  # noqa: E402
import make_video as mv  # noqa: E402


class Stop(Exception):
    pass


def chosen(at: str, voice: str = mv.LUCY) -> str:
    with mock.patch.dict(os.environ, {"ELEVENLABS_VOICE_ID": voice}):
        mv.choose_voice(datetime.fromisoformat(at))
        return os.environ["ELEVENLABS_VOICE_ID"]


class Voice(unittest.TestCase):
    def test_switch_day(self):
        self.assertEqual(chosen("2026-12-30T14:00:00+08:00"), mv.LUCY)
        self.assertEqual(chosen("2026-12-31T06:53:00+08:00"), mv.HSIN_YI)
        self.assertEqual(chosen("2026-12-30T22:53:00+00:00"), mv.HSIN_YI)  # 雲端用 UTC，台灣已是 12/31
        self.assertEqual(chosen("2027-01-03T08:00:00+08:00"), mv.HSIN_YI)

    def test_other_voice_is_kept(self):
        self.assertEqual(chosen("2027-01-03T08:00:00+08:00", "abc"), "abc")

    def test_dram(self):
        self.assertEqual(mv.spoken_text("生產DRAM的南亞科，DRAM 漲 3%"), "生產D RAM的南亞科，D RAM漲百分之三")
        lines = ["DRAM還會漲，", "NAND會跌。"]
        spoken = mv.spoken_text("".join(lines))
        shown = mv.caption_timing("".join(lines), 300, 300, [i * 0.2 for i in range(len(spoken))], lines)
        self.assertEqual([c["text"] for c in shown], lines)  # 字幕仍是 DRAM
        self.assertEqual(shown[1]["from"], round(spoken.index("NAND") * 0.2 * mv.FPS))

    def used(self, run) -> list[str]:
        """實際送給 ElevenLabs 的聲音。"""
        paths = []

        def request(path, body=None):
            paths.append(path)
            raise Stop

        env = {"ELEVENLABS_VOICE_ID": mv.LUCY, "ELEVENLABS_API_KEY": "x", "ELEVENLABS_HOURS": "all"}
        with mock.patch.dict(os.environ, env), mock.patch.object(mv, "eleven_request", request), \
                mock.patch.object(mv, "load_env_file"):
            run()
        return paths

    def test_longform_uses_it(self):
        part = {"heading": "a", "source": "b", "points": [], "narration": "測試。"}
        script = {"title": "t", "intro": "早安。", "indices": "一。", "stocks": "二。", "news": [], "taiwan": part, "closing": "三。"}

        data = {"kind": "daily", "series": "", "marketLabel": "", "moversLabel": "", "indices": [], "movers": []}

        def run():
            with self.assertRaises(Stop):
                lf.render(script, data, datetime.fromisoformat("2026-12-31T06:53:00+08:00"), Path("/dev/null"))
        self.assertIn(mv.HSIN_YI, self.used(run)[0])

    def test_short_uses_it(self):
        report = {"slot": "2026-12-31T08:00:00+08:00", "title": "t"}

        def run():
            with mock.patch.object(mv, "pick_report", return_value=report), mock.patch.object(mv, "narration_for", return_value={"intro": "早安。"}), \
                    mock.patch.object(mv, "speak", side_effect=Stop), mock.patch.object(sys, "argv", ["x", "--out", "/tmp/voice-test.mp4"]):
                with self.assertRaises(Stop):
                    mv.main()
        self.assertIn(mv.HSIN_YI, self.used(run)[0])


if __name__ == "__main__":
    unittest.main()
