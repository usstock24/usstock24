#!/usr/bin/env python3
"""把近幾天長影片的 YouTube 封面存進網站，給 threads-draft.html 下載來發貼文（外站圖片無法直接按鈕下載）。

  python scripts/post_images.py _site     # 部署網站時執行，存成 _site/img/post/YYYY-MM-DD.jpg

抓不到的先略過，下一次每小時部署會再試；失敗不影響網站部署。
"""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from slots import TAIPEI  # noqa: E402

DAYS = 3


def main() -> int:
    out = Path(sys.argv[1]) / "img" / "post"
    out.mkdir(parents=True, exist_ok=True)
    since = (datetime.now(TAIPEI).date() - timedelta(days=DAYS)).isoformat()
    saved = 0
    for video in json.loads((ROOT / "data" / "longform.json").read_text(encoding="utf-8"))["videos"]:
        video_id = (video.get("youtube") or {}).get("id")
        if video["date"] < since or not video_id:
            continue
        try:
            with urllib.request.urlopen(f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg", timeout=15) as response:
                (out / f"{video['date']}.jpg").write_bytes(response.read())
            saved += 1
        except OSError as error:
            print(f"警告：{video['date']} 的封面抓不到（{error}），下次再試。", file=sys.stderr)
    print(f"貼文圖片：存了 {saved} 張。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
