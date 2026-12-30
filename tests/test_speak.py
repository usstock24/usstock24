"""長影片旁白分組念：時間要接得上，漏念時要改回一段一段念。"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import focus_longform as focus  # noqa: E402
import make_longform as lf  # noqa: E402

TEXTS = ["一二三四五六七八九十。", "一二三四五。", "一二三四五六七八九十。"]


class Speak(unittest.TestCase):
    def run_with(self, sizes, bad_groups=False):
        calls = []

        def fake(texts, out):
            calls.append(len(texts))
            spans, chars, at = [], [], 0.0
            for text in texts:
                end = at + len(text) / 5
                spans.append((at, end))
                chars.append([at + i / 5 for i in range(len(text))])
                at = end
            if bad_groups and len(texts) > 1:
                spans[-1] = (spans[-1][0], spans[-1][0] + 0.1)  # 最後一段漏念
            subprocess.run([lf.mv.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=duration={at}", str(out)], check=True)
            return spans, chars

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lf.mv, "eleven_timed", fake):
            spans, times = lf.speak_parts(TEXTS, Path(tmp), Path(tmp) / "out.wav", sizes)
            total = lf.duration(Path(tmp) / "out.wav")
        self.assertEqual((len(spans), len(times)), (3, 3))
        self.assertTrue(all(a[1] <= b[0] + 0.01 for a, b in zip(spans, spans[1:])))
        self.assertGreaterEqual(total, spans[-1][1])
        for (start, _), chars in zip(spans, times):
            self.assertAlmostEqual(start, chars[0], places=3)
        return calls

    def test_one_by_one(self):
        self.assertEqual(self.run_with(None), [1, 1, 1])

    def test_grouped(self):
        self.assertEqual(self.run_with([2, 1]), [2, 1])

    def test_falls_back_when_words_are_missing(self):
        self.assertEqual(self.run_with([2, 1], bad_groups=True), [2, 2, 2, 1, 1, 1])

    def test_groups_cover_every_part(self):
        part = {"narration": "一"}
        script = {"hook": "一", "indices": "一", "what": part, "why": part, "views": part, "taiwan": part, "briefs": [part] * 3, "tonight": part}
        self.assertEqual([key for group in focus.GROUPS for key in group], [key for key, _ in focus.narration_parts(script)])


if __name__ == "__main__":
    unittest.main()
