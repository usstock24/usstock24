#!/usr/bin/env python3
"""雲端排程用：把網站上還在使用、但這次執行環境裡沒有的短影音，從已上線的網站抓回 videos/。

GitHub Actions 每次都是全新的機器。影片平常靠快取保留；快取被清掉時，
就用這支程式從線上網站（環境變數 SITE_URL）補回來，重新部署時影片才不會消失。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORTS_FILE = ROOT / "data" / "reports.json"


def main() -> int:
    site = os.environ.get("SITE_URL", "").rstrip("/")
    # 搬到雲端前在本機做的影片，一次性放在 GitHub Release（videos-seed），網站上沒有時從這裡補。
    seed = os.environ.get("VIDEO_SEED_URL", "").rstrip("/")
    (ROOT / "videos").mkdir(exist_ok=True)
    if not site or not REPORTS_FILE.exists():
        print("沒有 SITE_URL 或快報資料，略過補抓影片。")
        return 0
    reports = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))["reports"]
    missing = [r["video"] for r in reports if r.get("video") and not (ROOT / r["video"]).exists()]
    fetched = 0
    for video in missing:
        target = ROOT / video
        if not target.resolve().is_relative_to((ROOT / "videos").resolve()):
            continue  # 只寫進 videos/
        sources = [f"{site}/{video}"] + ([f"{seed}/{Path(video).name}"] if seed else [])
        for url in sources:
            try:
                with urllib.request.urlopen(url, timeout=60) as response:
                    target.write_bytes(response.read())
                fetched += 1
                break
            except Exception:  # noqa: BLE001
                continue
        else:
            print(f"抓不到 {video}", file=sys.stderr)
    print(f"影片：缺 {len(missing)} 支，從網站補回 {fetched} 支。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
