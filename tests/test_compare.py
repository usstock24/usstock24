"""美股和台股不能互比；但「比較特別」這類說法不是對比（2026-12-31 新版長影片因此被誤擋）。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import compare  # noqa: E402

FINE = [
    "台積電的角色比較特別，不管是輝達的晶片，還是大客戶自己設計的專用晶片，多半都靠台積電代工，客戶之間誰搶到訂單，對台積電的影響相對小。",
    "台積電的角色比較特別，不管是輝達的晶片，還是大客戶自己設計的專用晶片，多半都靠台積電代工，訂單不論流向哪一邊，台積電都有機會接到，所以方向比較難判斷。",
    "輝達的晶片多半由台積電代工生產，所以這次的消息對台積電是好是壞比較難判斷，今天可能影響它的表現。",
]
BAD = {
    "台股跌得比費半還深。": "比",
    "台積電跌得比較深，費半昨晚跌 1.49%。": "比",
    "台股重挫，美股昨晚卻反彈。": "卻",
    "台積電 ADR 和台積電方向相反。": "方向相反",
    "原油重挫 5%，那斯達克卻小漲。": "卻",
}


class Compare(unittest.TestCase):
    def test_degree_words_are_fine(self):
        for text in FINE:
            self.assertIsNone(compare.mixed(text), text)

    def test_real_comparisons_are_named(self):
        for text, word in BAD.items():
            self.assertIn(f"字眼「{word}」", compare.mixed(text) or "", text)


if __name__ == "__main__":
    unittest.main()
