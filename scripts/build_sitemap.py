"""部署前在網站資料夾產生 sitemap.xml 與 robots.txt，讓搜尋引擎找到網站的頁面。

用法：python scripts/build_sitemap.py _site
網址取自環境變數 SITE_URL（預設 https://usstock24.net）。
首頁的更新時間用最新一則快報的整點；其他頁面用 git 最後修改時間。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
PAGES = [  # （檔名, 網址路徑, 更新頻率, 優先度）
    ("index.html", "", "hourly", "1.0"),
    ("privacy.html", "privacy.html", "yearly", "0.2"),
    ("terms.html", "terms.html", "yearly", "0.2"),
]


def latest_report_time() -> str | None:
    try:
        reports = json.loads((ROOT / "data/reports.json").read_text(encoding="utf-8"))["reports"]
        now = datetime.now(timezone.utc)
        published = [datetime.fromisoformat(r["slot"]) for r in reports]
        published = [t for t in published if t <= now]  # 預約中、還沒公開的不算
        return max(published).isoformat() if published else None
    except Exception:  # noqa: BLE001
        return None


def git_time(name: str) -> str | None:
    try:
        out = subprocess.run(["git", "log", "-1", "--format=%cI", "--", name], cwd=ROOT,
                             capture_output=True, text=True, check=True).stdout.strip()
        return out or None
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    site = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
    base = os.environ.get("SITE_URL", "").strip().rstrip("/") or "https://usstock24.net"
    entries = []
    for name, path, freq, priority in PAGES:
        if not (site / name).exists():
            continue
        when = (latest_report_time() if name == "index.html" else None) or git_time(name)
        lastmod = f"\n    <lastmod>{escape(when)}</lastmod>" if when else ""
        entries.append(f"  <url>\n    <loc>{escape(base)}/{path}</loc>{lastmod}\n"
                       f"    <changefreq>{freq}</changefreq>\n    <priority>{priority}</priority>\n  </url>")
    articles = sorted((ROOT / "data" / "articles").glob("20*.json"), reverse=True)
    for path in articles:  # 每日文章（build_articles.py 產生）
        when = json.loads(path.read_text(encoding="utf-8"))["updatedAt"]
        if path == articles[0]:
            entries.append(f"  <url>\n    <loc>{escape(base)}/daily/</loc>\n    <lastmod>{escape(when)}</lastmod>\n"
                           "    <changefreq>daily</changefreq>\n    <priority>0.8</priority>\n  </url>")
        entries.append(f"  <url>\n    <loc>{escape(base)}/daily/{path.stem}/</loc>\n    <lastmod>{escape(when)}</lastmod>\n"
                       "    <changefreq>yearly</changefreq>\n    <priority>0.7</priority>\n  </url>")
    (site / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(entries) + "\n</urlset>\n",
        encoding="utf-8")
    (site / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n", encoding="utf-8")
    print(f"已產生 sitemap.xml（{len(entries)} 頁）與 robots.txt：{base}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
