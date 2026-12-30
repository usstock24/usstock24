"""部署前在網站資料夾產生每日文章頁（美股收盤總整理、美股一週回顧），並補上首頁的文章清單。

資料來自 data/articles/日期.json（make_longform.py 做好長影片時寫入，內容就是已通過數字檢查的旁白稿）。
用法：python scripts/build_articles.py _site
輸出：_site/daily/index.html、_site/daily/日期/index.html
環境變數：SITE_URL；CF_ANALYTICS_TOKEN（Cloudflare Web Analytics 的公開識別碼，沒設定就不加統計）。
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from slots import red_up  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ARTICLES = ROOT / "data" / "articles"
BASE = (os.environ.get("SITE_URL", "").strip().rstrip("/") or "https://usstock24.net")
BRAND = "美股觀測站 24H"
SUBSCRIBE = "https://www.youtube.com/@usstock24?sub_confirmation=1"
THREADS = "https://www.threads.com/@usstock24h"
FACEBOOK = "https://www.facebook.com/usstock24h"
CSS_VERSION = "20261222b"
HOME_MARK = "<!-- 文章清單 -->"
HOME_DATES = "<!-- 文章日期 -->"      # 首頁用來判斷哪天有文字版
HOME_HOLIDAYS = "<!-- 休市日 -->"     # 首頁的美股休市提示
HOME_COUNT = 4
PARAGRAPH_CHARS = 90   # 旁白每段兩百多字，網頁上拆成較短的段落


def load_articles() -> list[dict]:
    """新的在前。"""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(ARTICLES.glob("20*.json"), reverse=True)]


def day_label(iso: str) -> str:
    day = date.fromisoformat(iso)
    return f"{day.year} 年 {day.month} 月 {day.day} 日（{'一二三四五六日'[day.weekday()]}）"


def headline(article: dict) -> str:
    """例：12/12 美股收盤：博通大漲帶動費半反彈"""
    day = date.fromisoformat(article["date"])
    kind = "美股一週回顧" if article["kind"] == "weekly" else "美股收盤"
    return f"{day.month}/{day.day} {kind}：{article['title']}"


def lead(intro: str) -> str:
    """去掉開場的問候與日期，只留重點。"""
    text = re.sub(r"^早安，?(?:這裡是)?美股觀測站。", "", intro.strip())
    text = re.sub(r"^今天是\s*\d+\s*月\s*\d+\s*日\s*，?星期[一二三四五六日][，。]", "", text)
    text = re.sub(r"^(?:這是|歡迎收看)[^，。]{0,8}美股一週回顧[，。]", "", text)
    # 結尾的「我們一起來看」「一次幫你整理」是影片口語，文章不需要
    text = re.sub(r"([，。])[^，。]{0,6}(?:一起來?看|馬上來?看|整理給你|幫你整理|為你整理)[^，。]{0,8}[。！]?$", "。", text)
    return text.strip()


def paragraphs(text: str) -> str:
    out, current = [], ""
    for sentence in re.findall(r"[^。！？]+[。！？]?", text.strip()):
        current += sentence
        if len(current) >= PARAGRAPH_CHARS:
            out.append(current)
            current = ""
    if current:
        if out and len(current) < 30:
            out[-1] += current
        else:
            out.append(current)
    return "".join(f"<p>{escape(p.strip())}</p>" for p in out)


# 紅漲綠跌的起始日在 slots.py；RED_UP=1 可先產生新配色來檢查
RED_UP = red_up(datetime.now().astimezone()) or os.environ.get("RED_UP") == "1"


def change(value: float) -> str:
    tone = "up" if value > 0 else "down" if value < 0 else ""
    shown = f"{'▲ ' if value > 0 else '▼ ' if value < 0 else ''}{abs(value):.2f}%" if RED_UP else f"{value:+.2f}%"
    return f'<span class="{tone}">{shown}</span>'


def impacts_line(impacts: list[dict]) -> str:
    """重點新聞可能影響的個股或大盤；看不準方向的標「受影響」。舊文章沒有這個欄位。"""
    if not impacts:
        return ""
    word = {"up": ' <span class="up">▲ 可能漲</span>', "down": ' <span class="down">▼ 可能跌</span>', "unknown": " 受影響"}
    items = "".join(f'<li>{escape(i["name"])}{word.get(i["direction"], "")}</li>' for i in impacts)
    return f'<div class="impacts"><b>可能影響</b><ul>{items}</ul><small>依新聞內容推估，僅供參考</small></div>'


def analytics() -> str:
    token = os.environ.get("CF_ANALYTICS_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9a-f]{32}", token):
        return ""
    return f'<script src="/js/stats.js?v=20261222" data-token="{token}"></script>'


def page(title: str, description: str, path: str, body: str, image: str, data: list[dict] | None = None,
         kind: str = "website") -> str:
    url = f"{BASE}/{path}"
    tags = "".join(f'<meta property="{k}" content="{escape(v)}">\n' for k, v in {
        "og:type": kind, "og:site_name": BRAND, "og:locale": "zh_TW", "og:title": title,
        "og:description": description, "og:url": url, "og:image": image}.items())
    ld = "".join('<script type="application/ld+json">' + json.dumps(d, ensure_ascii=False).replace("</", "<\\/")
                 + "</script>\n" for d in data or [])
    return f"""<!DOCTYPE html>
<html lang="zh-Hant"{" class=" + chr(34) + "red-up" + chr(34) if RED_UP else ""}><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)}｜{BRAND}</title>
<meta name="description" content="{escape(description)}">
<link rel="canonical" href="{url}">
<link rel="icon" href="/favicon.png?v=2">
{tags}<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/css/article.css?v={CSS_VERSION}">
{ld}</head>
<body>
<header><a class="brand" href="/"><span class="logo" aria-hidden="true">↗</span>美股觀測站<b>24H</b></a><nav aria-label="主選單"><a href="/">即時行情</a><a href="/daily/">每日文章</a></nav></header>
<main>
{body}
</main>
<footer>內容由程式彙整公開行情與新聞、AI 協助整理，行情可能延遲，僅供參考，不構成投資建議。<br><a href="/">首頁</a> · <a href="/daily/">每日文章</a> · <a href="/privacy.html">隱私權政策</a> · <a href="/terms.html">服務條款</a></footer>
</body></html>
"""


def article_page(article: dict, newer: dict | None, older: dict | None) -> str:
    title, path = headline(article), f"daily/{article['date']}/"
    summary = lead(article["intro"])
    weekly = article["kind"] == "weekly"
    video = article.get("youtube")
    image = f"https://i.ytimg.com/vi/{video['id']}/maxresdefault.jpg" if video else f"{BASE}/share.png"

    body = [f'<p class="kicker">{escape(article["series"])}</p><h1>{escape(title).replace("：", "：<wbr>", 1)}</h1>',
            f'<p class="meta"><time datetime="{article["publishAt"]}">{day_label(article["date"])}</time>'
            f'・{escape(article["marketLabel"].split(" · ")[-1 if weekly else 0])}</p>',
            f'<div class="lead">{paragraphs(summary)}</div>']
    if video:
        minutes = max(1, round(article["seconds"] / 60))
        body.append(f'<a class="video" href="{escape(video["url"])}" data-id="{escape(video["id"])}" '
                    f'data-publish="{article["publishAt"]}" target="_blank" rel="noopener">'
                    f'<img src="https://i.ytimg.com/vi/{escape(video["id"])}/maxresdefault.jpg" '
                    f'data-fb="https://i.ytimg.com/vi/{escape(video["id"])}/hqdefault.jpg" onload="if(this.naturalWidth<=120&&this.dataset.fb){{this.src=this.dataset.fb;delete this.dataset.fb}}" onerror="if(this.naturalWidth<=120&&this.dataset.fb){{this.src=this.dataset.fb;delete this.dataset.fb}}" '
                    f'alt="{escape(article["title"])}" width="1280" height="720"><span>▶ 看影片版（約 {minutes} 分鐘）</span></a>')
    word = "上週漲跌" if weekly else "當日漲跌"
    rows = "".join(f'<tr><th scope="row">{escape(i["name"])}</th><td>{i["close"]:,.2f}</td><td>{change(i["change"])}</td></tr>'
                   for i in article["indices"])
    body.append(f'<h2>{"上週" if weekly else ""}美股四大指數</h2><table><thead><tr><th scope="col">指數</th>'
                f'<th scope="col">收盤</th><th scope="col">{word}</th></tr></thead><tbody>{rows}</tbody></table>'
                + paragraphs(article["indicesText"]))
    rows = "".join(f'<tr><th scope="row">{escape(m["name"])}</th><td>{m["price"]:,.2f}</td><td>{change(m["change"])}</td></tr>'
                   for m in article["movers"])
    body.append(f'<h2>{"上週" if weekly else ""}大型股漲跌</h2><table><thead><tr><th scope="col">個股</th>'
                f'<th scope="col">收盤（美元）</th><th scope="col">{"上週漲跌" if weekly else "當日漲跌"}</th></tr></thead>'
                f'<tbody>{rows}</tbody></table>' + paragraphs(article["stocksText"]))
    for section in [*article["news"], article["taiwan"], *article.get("more", [])]:  # more：新版影片的三則快訊
        if section is article["taiwan"] and article.get("calendar"):
            body.append(calendar_table(article["calendar"]) + paragraphs(article.get("calendarText", "")))
        points = "".join(f"<li>{escape(p)}</li>" for p in section["points"])
        source = section["source"]
        body.append(f'<h2>{escape(section["heading"])}</h2><ul class="points">{points}</ul>'
                    + impacts_line(section.get("impacts", []))
                    + paragraphs(section["narration"])
                    + (f'<p class="source">資料來源：{escape(source)}</p>' if source and source != "綜合整理" else ""))
    body.append(f'<h2>總結</h2>{paragraphs(article["closing"])}')
    body.append(f'<div class="follow"><p>週二到週日早上 7:30 更新，用台灣時間看懂美股。</p>'
                f'<a class="btn" href="{SUBSCRIBE}" target="_blank" rel="noopener">訂閱 YouTube</a>'
                f'<a class="btn plain" href="{THREADS}" target="_blank" rel="noopener">追蹤 Threads</a>'
                f'<a class="btn plain" href="{FACEBOOK}" target="_blank" rel="noopener">追蹤 Facebook</a></div>')
    links = [f'<a href="/daily/{a["date"]}/"><small>{word}</small>{escape(headline(a))}</a>'
             for word, a in (("上一篇", older), ("下一篇", newer)) if a]
    if links:
        body.append(f'<nav class="more" aria-label="其他文章">{"".join(links)}</nav>')
    body.append(VIDEO_SCRIPT)

    organization = {"@type": "Organization", "name": BRAND, "url": f"{BASE}/",
                    "logo": {"@type": "ImageObject", "url": f"{BASE}/favicon.png"}}
    data = [{"@context": "https://schema.org", "@type": "NewsArticle", "headline": title, "description": summary,
             "datePublished": article["publishAt"], "dateModified": article.get("updatedAt", article["publishAt"]),
             "image": [image], "inLanguage": "zh-Hant", "mainEntityOfPage": f"{BASE}/{path}",
             "author": organization, "publisher": organization}]
    return page(title, summary[:110], path, "\n".join(body), image, data, "article")


def calendar_table(calendar: dict) -> str:
    """一週回顧的「本週重點行事曆」表格。"""
    rows = "".join(
        f'<tr><th scope="row">{escape(day["date"])}（{escape(day["weekday"])}）{escape(e.get("time", ""))}</th>'
        f'<td>{"財報：" if e["kind"] == "財報" else ""}{escape(e["title"])}{" ★" if e.get("star") else ""}</td>'
        f'<td>{escape(e.get("forecast", "－") + "／" + e.get("previous", "－")) if e.get("forecast") or e.get("previous") else ""}</td></tr>'
        for day in calendar["days"] for e in day["events"])
    note = f'<p class="source">{escape(calendar["note"])}</p>' if calendar.get("note") else ""
    return (f'<h2>本週重點行事曆（{escape(calendar["range"])}）</h2><table><thead><tr><th scope="col">台灣時間</th>'
            f'<th scope="col">重點</th><th scope="col">預估／前值</th></tr></thead><tbody>{rows}</tbody></table>{note}')


VIDEO_SCRIPT = """<script>
for (const box of document.querySelectorAll('.video')) {
  if (Date.parse(box.dataset.publish) > Date.now()) { box.replaceWith(Object.assign(document.createElement('p'), {className: 'soon', textContent: '影片版早上 7:30 公開'})); continue; }
  box.addEventListener('click', event => {
    event.preventDefault();
    const frame = document.createElement('iframe');
    frame.src = 'https://www.youtube-nocookie.com/embed/' + box.dataset.id + '?autoplay=1&rel=0';
    frame.title = box.querySelector('img').alt; frame.allow = 'autoplay; encrypted-media; picture-in-picture'; frame.allowFullscreen = true;
    box.replaceWith(frame); frame.className = 'player';
  });
}
</script>"""


def listing(articles: list[dict]) -> str:
    return '<ul class="articles">' + "".join(
        f'<li><a href="/daily/{a["date"]}/">{escape(headline(a))}</a></li>' for a in articles) + "</ul>"


def us_holidays() -> list[str]:
    """接下來一年美股的平日休市日；日曆不能用時就不顯示假日提示。"""
    try:
        import exchange_calendars
        import pandas as pd

        today = pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
        cal = exchange_calendars.get_calendar("XNYS")
        end = min(today + pd.Timedelta(days=365), cal.last_session)
        days = pd.bdate_range(today - pd.Timedelta(days=2), end)
        return [d.date().isoformat() for d in days if not cal.is_session(d)]
    except Exception as error:  # noqa: BLE001
        print(f"警告：美股交易日曆讀取失敗（{error}），首頁不顯示假日提示。", file=sys.stderr)
        return []


def build(site: Path) -> int:
    articles = load_articles()
    for i, article in enumerate(articles):
        target = site / "daily" / article["date"] / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(article_page(article, articles[i - 1] if i else None,
                                       articles[i + 1] if i + 1 < len(articles) else None), encoding="utf-8")
    home = site / "index.html"
    section = ""
    if articles:
        body = ('<p class="kicker">每日文章</p><h1>美股收盤總整理與一週回顧</h1><p class="meta">週二到週六整理前一晚美股收盤，'
                "週日回顧一整週，並說明和台股的關係。</p>" + listing(articles))
        (site / "daily" / "index.html").write_text(
            page("美股收盤總整理與一週回顧", "每天早上用台灣時間整理美股收盤：四大指數、大型股漲跌、重點新聞，以及台股可以留意什麼。",
                 "daily/", body, f"{BASE}/share.png"), encoding="utf-8")
        section = ('<section class="panel article-list" aria-labelledby="articles-title"><div class="panel-head"><div>'
                   '<div class="eyebrow">每日文章</div><h2 id="articles-title">前幾天的重點</h2></div>'
                   '<a class="yt-btn" href="/daily/">全部文章</a></div>' + listing(articles[:HOME_COUNT]) + "</section>")
    html = home.read_text(encoding="utf-8")
    if HOME_MARK not in html:
        raise SystemExit(f"index.html 找不到 {HOME_MARK}")
    if RED_UP:
        html = html.replace('<html lang="zh-Hant">', '<html lang="zh-Hant" class="red-up">', 1)
    html = html.replace(HOME_MARK, section).replace(HOME_DATES, ",".join(a["date"] for a in articles[:30]))
    home.write_text(html.replace(HOME_HOLIDAYS, ",".join(us_holidays())), encoding="utf-8")
    missing = page("找不到這個網頁", "這個網址沒有內容。", "404.html",
                   '<p class="kicker">404</p><h1>找不到這個網頁</h1><p>網址可能打錯了，或內容已經移走。可以從這裡繼續看：</p>'
                   '<div class="follow"><a class="btn" href="/">回首頁看行情</a><a class="btn plain" href="/daily/">每日文章</a></div>'
                   + (listing(articles[:3]) if articles else ""), f"{BASE}/share.png")
    missing = re.sub(r'<link rel="canonical"[^>]*>', '<meta name="robots" content="noindex">', missing)
    (site / "404.html").write_text(missing, encoding="utf-8")

    beacon = analytics()
    if beacon:
        for path in [*site.glob("*.html"), *site.glob("daily/**/*.html")]:
            if path.name.startswith(("google", "threads-draft")):
                continue
            path.write_text(path.read_text(encoding="utf-8").replace("</body>", beacon + "</body>"), encoding="utf-8")
    print(f"已產生 {len(articles)} 篇文章頁" + ("，已加上流量統計" if beacon else ""))
    return 0


def save_article(script: dict, data: dict, record: dict, now: datetime) -> Path:
    """長影片做好後，把通過檢查的旁白稿存成文章資料。"""
    article = {
        "date": record["date"], "kind": data["kind"], "series": data["series"], "title": script["title"],
        "publishAt": record["publishAt"], "updatedAt": now.isoformat(timespec="seconds"), "seconds": record["seconds"],
        "marketLabel": data["marketLabel"], "moversLabel": data["moversLabel"],
        "indices": [{k: i[k] for k in ("name", "close", "change")} for i in data["indices"]],
        "movers": data["movers"], "intro": script["intro"], "indicesText": script["indices"],
        "stocksText": script["stocks"], "news": [{**s, "impacts": [{"name": i["name"], "direction": i["direction"]} for i in s.get("impacts", [])]} for s in script["news"]],
        "taiwan": script["taiwan"], "closing": script["closing"],
    }
    if script.get("more"):
        article["more"] = script["more"]
    if data.get("calendar"):
        article["calendar"], article["calendarText"] = data["calendar"], script.get("calendar", "")
    if record.get("youtube"):
        article["youtube"] = record["youtube"]
    ARTICLES.mkdir(parents=True, exist_ok=True)
    path = ARTICLES / f"{record['date']}.json"
    path.write_text(json.dumps(article, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    sys.exit(build(Path(sys.argv[1] if len(sys.argv) > 1 else "_site")))
