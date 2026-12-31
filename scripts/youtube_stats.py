#!/usr/bin/env python3
"""讀 YouTube 成效：觀看、留下來看的比例、平均看多久、第 3 秒與第 10 秒還剩多少人、從哪裡看到。

只能讀，不能改影片；和自動上傳用不同的授權。只在自己的電腦用，結果存在 stats/（不提交到 git）。

    python3 scripts/youtube_stats.py --auth                 登入一次（選「美股觀測站 24H」）
    python3 scripts/youtube_stats.py                        12/21 以後的公開影片
    python3 scripts/youtube_stats.py --since 2026-12-29     指定起始日

觀看數是即時的，其他數字由 YouTube 統計，通常晚兩三天。「留下來看」是 engagedViews ÷ views，
和 YouTube 工作室的「續看比率」相近但不保證相同，只用在 Shorts。曝光與點閱率 YouTube 沒有開放讀取，要到工作室看。
有人重複播放、看完比例超過 100% 的影片，不列入各組的平均看、看完比例、第 3 秒和第 10 秒。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import warnings
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

warnings.filterwarnings("ignore")  # macOS 內建 Python 3.9 的版本提醒

ROOT = Path(__file__).resolve().parent.parent
CLIENT_FILE = ROOT / ".secrets" / "youtube-client.json"
TOKEN_FILE = ROOT / ".secrets" / "youtube-stats-token.json"
OUT = ROOT / "stats"
CHANNEL = "UCnLFWumJuM7z2AFHWjtySKw"
SCOPES = ["https://www.googleapis.com/auth/yt-analytics.readonly", "https://www.googleapis.com/auth/youtube.readonly"]
TAIPEI = timezone(timedelta(hours=8))
FIRST_DAY = "2026-12-08"
METRICS = ["views", "engagedViews", "averageViewDuration", "averageViewPercentage", "likes", "shares", "subscribersGained"]
SOURCES = {"SHORTS": "Shorts 動態", "YT_SEARCH": "YouTube 搜尋", "YT_CHANNEL": "頻道頁", "EXT_URL": "外部連結", "NO_LINK_OTHER": "直接或不明",
           "SUBSCRIBER": "訂閱與首頁", "RELATED_VIDEO": "推薦影片", "NOTIFICATION": "通知", "YT_OTHER_PAGE": "其他 YouTube 頁面", "PLAYLIST": "播放清單",
           "SHORTS_CONTENT_LINKS": "Shorts 裡的連結", "HASHTAGS": "主題標籤"}
SHORT_MAX = 180      # 秒；超過就是長影片
NEW_LONG_MAX = 330   # 新版長影片約 4 分半；退回舊版時約 6 到 7 分鐘
# Shorts 各階段的起始日：12/29 起 08:00 用台股開場並加大音量，12/31 起旁白換成 Hsin-Yi
PERIODS = [(date(2026, 12, 31), "12/31 起 Hsin-Yi"), (date(2026, 12, 29), "12/29–12/30 Lucy"), (date(2026, 12, 21), "12/21–12/28 Lucy")]


def group(published: datetime, length: int) -> tuple[str, str]:
    """影片屬於哪一組：(類型, 階段)。published 是公開時間。"""
    at = published.astimezone(TAIPEI)
    if length > SHORT_MAX:
        if at.weekday() == 6:
            return "長影片 一週回顧", ""
        return "長影片 收盤總整理", "新版" if at.date() >= date(2027, 1, 1) and length <= NEW_LONG_MAX else "舊版"
    kind = "Shorts 週日" if at.weekday() == 6 else f"Shorts {at.hour:02d}:00" if at.hour in (8, 14) else "Shorts 其他時段"
    return kind, next((name for start, name in PERIODS if at.date() >= start), "12/20 以前")


def seconds(text: str) -> int:
    hours, minutes, secs = (int(x or 0) for x in re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text).groups())
    return hours * 3600 + minutes * 60 + secs


def at_second(curve: list[dict], sec: float, length: int) -> float | None:
    """第 sec 秒還在看的比例；有人重播時會超過 1。"""
    near = min(curve, key=lambda p: abs(p["elapsedVideoTimeRatio"] * length - sec), default=None)
    return near and round(near["audienceWatchRatio"], 3)


def average(rows: list[dict], value) -> float | None:
    """依已統計的觀看數加權平均；沒有資料回傳 None。"""
    pairs = [(value(r), r["views"]) for r in rows if r.get("views") and value(r) is not None]
    total = sum(n for _, n in pairs)
    return sum(v * n for v, n in pairs) / total if total else None


def kept(row: dict) -> float | None:
    """留下來看的比例；長影片的 engagedViews 意思不同，不算。"""
    if row["kind"].startswith("長影片") or not row.get("views") or row.get("engagedViews") is None:
        return None
    return row["engagedViews"] / row["views"]


def replayed(row: dict) -> bool:
    return (row.get("averageViewPercentage") or 0) > 100


def summary(rows: list[dict]) -> list[dict]:
    """每一組的支數與加權平均。"""
    out = []
    for key in sorted({(r["kind"], r["period"]) for r in rows}):
        mine = [r for r in rows if (r["kind"], r["period"]) == key]
        once = [r for r in mine if not replayed(r)]
        out.append({"kind": key[0], "period": key[1], "videos": len(mine), "now": sum(r["now"] for r in mine), "views": sum(r.get("views") or 0 for r in mine),
                    "kept": average(mine, kept), "seconds": average(once, lambda r: r.get("averageViewDuration")),
                    "at3": average(once, lambda r: r.get("at3")), "at10": average(once, lambda r: r.get("at10")),
                    "watched": average(once, lambda r: r.get("averageViewPercentage")), "subs": sum(r.get("subscribersGained") or 0 for r in mine)})
    return out


def problem(error: Exception) -> str:
    text = str(error)
    if any(word in text for word in ("accessNotConfigured", "has not been used", "SERVICE_DISABLED")):
        api = "YouTube Analytics API" if "nalytics" in text else "YouTube Data API"
        return f"還沒啟用 {api}，啟用後等一兩分鐘再試。"
    return "YouTube 沒有回應資料：" + re.sub(r"https?://\S+", "", text)[:300]


def services(creds):
    from googleapiclient.discovery import build
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    items = youtube.channels().list(part="snippet,contentDetails", mine=True).execute().get("items", [])
    if [item["id"] for item in items] != [CHANNEL]:
        name = items[0]["snippet"]["title"] if items else "（沒有頻道）"
        sys.exit(f"登入的頻道是「{name}」，不是美股觀測站，請重新執行 --auth 並選對頻道。")
    return youtube, items[0]["contentDetails"]["relatedPlaylists"]["uploads"], build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)


def query(analytics, metrics: list[str], **extra) -> list[dict]:
    result = analytics.reports().query(ids="channel==MINE", startDate=FIRST_DAY, endDate=str(datetime.now(TAIPEI).date()),
                                       metrics=",".join(metrics), **extra).execute()
    names = [column["name"] for column in result.get("columnHeaders", [])]
    return [dict(zip(names, row)) for row in result.get("rows") or []]


def save_token(creds) -> None:
    with os.fdopen(os.open(TOKEN_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        file.write(creds.to_json())


def auth() -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", timeout_seconds=1500, success_message="授權完成，可以關掉這個分頁，回到 Claude。")
    _, _, analytics = services(creds)
    save_token(creds)
    print("授權完成：美股觀測站 24H")
    left = flow.oauth2session.token.get("refresh_token_expires_in")
    if left:
        print(f"注意：這次授權大約 {int(left) // 86400} 天後會到期。")
    query(analytics, ["views"])
    print("成效資料可以讀取，回到 Claude 說「授權好了」。")


def connect():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    if not TOKEN_FILE.exists():
        sys.exit("還沒授權，請先執行 python3 scripts/youtube_stats.py --auth")
    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if not creds.valid:
        creds.refresh(Request())
    return services(creds)


def when(video: dict) -> datetime:
    return datetime.fromisoformat(video["snippet"]["publishedAt"].replace("Z", "+00:00")).astimezone(TAIPEI)


def public_videos(youtube, uploads: str, since: date) -> list[dict]:
    ids, page = [], None
    while True:
        result = youtube.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50, pageToken=page).execute()
        ids += [item["contentDetails"]["videoId"] for item in result["items"]]
        page = result.get("nextPageToken")
        if not page:
            break
    found = []
    for start in range(0, len(ids), 50):
        found += youtube.videos().list(part="snippet,status,statistics,contentDetails", id=",".join(ids[start:start + 50])).execute()["items"]
    return [v for v in found if v["status"]["privacyStatus"] == "public" and when(v).date() >= since]


def collect(since: date) -> dict:
    youtube, uploads, analytics = connect()
    videos = public_videos(youtube, uploads, since)
    stats: dict[str, dict] = {}
    for start in range(0, len(videos), 50):
        chosen = "video==" + ",".join(v["id"] for v in videos[start:start + 50])
        stats.update({row["video"]: row for row in query(analytics, METRICS, dimensions="video", filters=chosen)})
    rows = []
    for video in videos:
        length, row = seconds(video["contentDetails"]["duration"]), stats.get(video["id"], {})
        curve = query(analytics, ["audienceWatchRatio"], dimensions="elapsedVideoTimeRatio", filters="video==" + video["id"]) if row.get("views") else []
        kind, period = group(when(video), length)
        rows.append({"id": video["id"], "title": video["snippet"]["title"], "kind": kind, "period": period, "published": when(video).isoformat(),
                     "length": length, "cover": kind.startswith("長") or "shortsAspectRatio" in video["snippet"]["thumbnails"], "now": int(video["statistics"].get("viewCount", 0)), **{k: row.get(k) for k in METRICS},
                     "at3": at_second(curve, 3, length), "at10": at_second(curve, 10, length), "curve": curve})
    rows.sort(key=lambda r: r["published"], reverse=True)
    sources = query(analytics, ["views", "averageViewPercentage"], dimensions="insightTrafficSourceType")
    return {"time": f"{datetime.now(TAIPEI):%Y-%m-%d %H:%M}", "since": str(since), "videos": rows, "groups": summary(rows),
            "sources": sorted(sources, key=lambda s: -s["views"])}


def show(data: dict) -> None:
    pct = lambda x: "－" if x is None else f"{x * 100:.0f}%"  # noqa: E731
    num = lambda x, unit="": "－" if x is None else f"{x:.0f}{unit}"  # noqa: E731
    print(f"{data['time']}　觀看是即時數字，其他由 YouTube 統計（晚兩三天）\n")
    print("各組（依已統計觀看數加權；第 3、10 秒略超過 100% 是有人重播）\n類型｜階段｜支數｜觀看｜已統計｜留下來看｜平均看｜看完比例｜第3秒｜第10秒｜新訂閱")
    for g in data["groups"]:
        print("｜".join([g["kind"], g["period"] or "－", str(g["videos"]), str(g["now"]), str(g["views"]), pct(g["kept"]), num(g["seconds"], "秒"),
                         num(g["watched"], "%"), pct(g["at3"]), pct(g["at10"]), str(g["subs"])]))
    print("\n公開｜類型｜觀看｜已統計｜留下來看｜平均看｜看完比例｜第3秒｜第10秒｜新訂閱｜標題")
    for r in data["videos"]:
        print("｜".join([f"{datetime.fromisoformat(r['published']):%m/%d %H:%M}", r["kind"], str(r["now"]), num(r["views"]), pct(kept(r)),
                         num(r["averageViewDuration"], "秒"), num(r["averageViewPercentage"], "%"), pct(r["at3"]), pct(r["at10"]),
                         num(r["subscribersGained"]), r["title"][:24]]))
    missing = [r for r in data["videos"] if not r.get("cover", True)]
    if missing:
        print(f"\n⚠️ 封面沒有套用到 Shorts 頁面：{len(missing)} 支（最近一支 {datetime.fromisoformat(missing[0]['published']):%m/%d %H:%M}）")
    print("\n從哪裡看到（全部影片）")
    for s in data["sources"]:
        print(f"{SOURCES.get(s['insightTrafficSourceType'], s['insightTrafficSourceType'])}：{s['views']} 次，平均看完 {s['averageViewPercentage']:.0f}%")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--auth", action="store_true", help="登入並授權（只需一次）")
    parser.add_argument("--since", type=date.fromisoformat, default=date(2026, 12, 21), help="只看這天以後公開的影片")
    args = parser.parse_args()
    from googleapiclient.errors import HttpError
    try:
        if args.auth:
            return auth()
        data = collect(args.since)
    except HttpError as error:
        sys.exit(problem(error))
    OUT.mkdir(exist_ok=True)
    (OUT / f"{datetime.now(TAIPEI):%Y%m%d-%H%M}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    show(data)


if __name__ == "__main__":
    main()
