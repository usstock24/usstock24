#!/usr/bin/env python3
"""替網站上的每則 Shorts 做封面圖：videos/YYYY-MM-DD-HHMM.mp4 旁邊放同名 .jpg。

網站的 Shorts 卡片與播放器直接顯示這張圖，不必先下載影片才看得到畫面（iPhone、iPad 也一定看得到）。
取影片第 COVER_AT 秒的畫面，和 YouTube 上設定的封面（upload_youtube.py）同一格。
已經有封面的跳過；影片已刪掉的封面一併刪除。雲端排程每次執行都會跑，新影片與舊影片都會補齊。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIDEOS = ROOT / "videos"
COVER_AT = 2.2  # 秒：與 upload_youtube.py 的 COVER_AT 相同，開場標題與數字卡動畫已跑完
WIDTH = 540     # 網站卡片最寬約 340px，540 在高解析螢幕上也清楚，檔案約 40KB


def main() -> int:
    if not VIDEOS.is_dir():
        print("沒有 videos/，略過 Shorts 封面。")
        return 0
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("找不到 ffmpeg，略過 Shorts 封面。", file=sys.stderr)
        return 0
    made = failed = removed = 0
    for video in sorted(VIDEOS.glob("*.mp4")):
        cover = video.with_suffix(".jpg")
        if cover.exists() and cover.stat().st_mtime >= video.stat().st_mtime:
            continue
        temp = cover.with_suffix(".tmp.jpg")
        result = subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", str(COVER_AT), "-i", str(video),
                                 "-frames:v", "1", "-vf", f"scale={WIDTH}:-2", "-q:v", "4", str(temp)],
                                capture_output=True, text=True)
        if result.returncode == 0 and temp.exists() and temp.stat().st_size > 0:
            temp.replace(cover)
            made += 1
        else:
            temp.unlink(missing_ok=True)
            failed += 1
            print(f"警告：{video.name} 封面製作失敗（{result.stderr.strip()[:200]}）", file=sys.stderr)
    for cover in VIDEOS.glob("*.jpg"):
        if not cover.with_suffix(".mp4").exists():
            cover.unlink()
            removed += 1
    print(f"Shorts 封面：新做 {made} 張、失敗 {failed} 張、刪除 {removed} 張。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
