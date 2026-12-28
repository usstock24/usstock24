import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import make_video as mv  # noqa: E402


@unittest.skipUnless(shutil.which("ffmpeg"), "沒有 ffmpeg")
class Loudness(unittest.TestCase):
    def test_quiet_voice_is_raised(self):
        """2026-12-16 換成 Lucy 後旁白只有約 -31 LUFS，比別人的影片小聲很多。"""
        with tempfile.TemporaryDirectory() as tmp:
            for level in ("0.02", "0.5"):  # 太小聲、太大聲都要調到同一個音量
                quiet, out = Path(tmp, "a.wav"), Path(tmp, "b.wav")
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=500:duration=4:sample_rate=44100,volume={level}",
                                str(quiet)], check=True)
                mv.finish_audio(quiet, out, 5.0)
                self.assertAlmostEqual(mv.loudness(out), mv.LOUDNESS, delta=1.5)
                seconds = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                                         check=True, capture_output=True, text=True).stdout
                self.assertAlmostEqual(float(seconds), 5.0, places=2)


if __name__ == "__main__":
    unittest.main()
