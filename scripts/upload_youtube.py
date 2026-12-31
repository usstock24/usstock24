#!/usr/bin/env python3
"""把整點快報短影音上傳到 YouTube（Shorts）。

第一次使用（只需一次，會開瀏覽器請你登入並按「允許」）：
    python3 scripts/upload_youtube.py --auth

之後：
    python3 scripts/upload_youtube.py --slot 2026-12-08T07     # 上傳指定整點
    python3 scripts/upload_youtube.py --print --slot 2026-12-08T07  # 只印出標題與說明（手動上傳用）
    python3 scripts/upload_youtube.py --auto --slot ...         # 排程用：尚未授權或已上傳就略過

說明：
- 上傳每日三報（scripts/slots.py）。公開時間還沒到時先設為「私人」並預約在整點自動公開；在那之前可到 YouTube Studio
  攔下有問題的影片。整點已過才上傳（例如手動補跑）就直接公開。
- 自動上傳的整點由 YOUTUBE_UPLOAD_HOURS 決定（預設重點時段，依夏令／冬令調整；all＝每個整點），
  美股休市日每天固定的那一則一律上傳。
- 每日三報都會通知訂閱者（YouTube 每天能推播的次數有限，正好三次）。
- 憑證：OAuth 用戶端檔放在 .secrets/youtube-client.json，登入後的權杖存在 .secrets/youtube-token.json，
  兩者都不可提交到 git。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
from datetime import datetime, timezone
from pathlib import Path

warnings.filterwarnings("ignore")  # macOS 內建 Python 3.9 的版本提醒，不影響上傳

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from slots import TAIPEI, is_us_open_slot, published_longform, key_series, short_series  # noqa: E402 - 每日重點時段
REPORTS_FILE = ROOT / "data" / "reports.json"
SECRETS = ROOT / ".secrets"
CLIENT_FILE = SECRETS / "youtube-client.json"
TOKEN_FILE = SECRETS / "youtube-token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

# 一般整點的系列名稱（台灣時間；美股時段以冬令時間為準）。重點時段改用 slots.key_series 的名稱。
SERIES = {
    0: "美股盤中", 1: "美股盤中", 2: "美股盤中", 3: "美股盤中", 4: "美股尾盤", 5: "美股收盤",
    6: "美股盤後", 7: "早安美股", 8: "台股開盤前", 9: "台股開盤", 10: "台股盤中", 11: "台股盤中",
    12: "台股盤中", 13: "台股尾盤", 14: "台股收盤", 15: "亞股收盤", 16: "歐股開盤", 17: "歐股盤中",
    18: "歐股盤中", 19: "美股盤前", 20: "美股盤前", 21: "美股盤前", 22: "美股盤前", 23: "美股開盤",
}


def parse_upload_hours(value: str) -> set[int] | None:
    """YOUTUBE_UPLOAD_HOURS：main（預設）＝重點時段；all＝每個整點；或用逗號列出台灣時間整點，例如 7,9,14。"""
    value = value.strip().lower()
    if value in ("", "main"):
        return None  # 依 slots.key_series 判斷，會隨夏令／冬令調整
    if value == "all":
        return set(range(24))
    return {int(part) for part in value.split(",") if part.strip()}


def us_holiday(slot: datetime) -> bool:
    """今晚美股休市就不上傳「美股開盤前重點」；判斷不了照常上傳。"""
    try:
        import generate_report as g
        return not g.us_trading_day(slot)
    except Exception:  # noqa: BLE001
        return False


def should_upload(slot: datetime) -> bool:
    if UPLOAD_HOURS is None:
        return key_series(slot) is not None and not (is_us_open_slot(slot) and us_holiday(slot))
    return slot.astimezone(TAIPEI).hour in UPLOAD_HOURS


# 自動上傳哪些整點（排程用）。可在 GitHub 的 Variables 設定 YOUTUBE_UPLOAD_HOURS 切換，不用改程式。
UPLOAD_HOURS = parse_upload_hours(os.environ.get("YOUTUBE_UPLOAD_HOURS", "main"))
PUBLISH_AT_SLOT = True   # 整點還沒到：先設私人，預約整點自動公開；False 則一律私人、手動公開
CATEGORY_NEWS = "25"     # YouTube 類別：新聞與政治
THREADS_URL = "https://www.threads.com/@usstock24h"  # 會加到說明欄
FACEBOOK_URL = "https://www.facebook.com/usstock24h"  # 會加到說明欄
SITE_URL = os.environ.get("SITE_URL", "")  # 網站網址（雲端排程由 GitHub 設定帶入），會加到說明欄
TAGS = ["美股", "美股快報", "美股盤勢", "台股", "美股期貨", "財經新聞", "Shorts"]


def load_report(slot: str) -> tuple[dict, dict]:
    data = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))
    for report in data["reports"]:
        if report["slot"].startswith(slot):
            return data, report
    sys.exit(f"錯誤：找不到整點 {slot} 的快報。")


def privacy(slot: datetime) -> str:
    """整點還沒到就先私人（預約公開）；已過整點且開啟自動公開就直接公開。"""
    if not PUBLISH_AT_SLOT or slot > datetime.now(timezone.utc):
        return "private"
    return "public"


def metadata(report: dict) -> dict:
    slot = datetime.fromisoformat(report["slot"])
    series = short_series(slot) or report.get("theme") or SERIES.get(slot.astimezone(TAIPEI).hour, "美股快報")
    title = f"{report['title']}｜{series} {slot:%m/%d %H:%M} #Shorts"
    lines = [
        report["market"],
        "",
        f"{report['news']}（來源：{report['source']}）",
        "",
        f"觀察重點：{report['watch']}",
        *([f"一句話結論：{report['conclusion']}"] if report.get("conclusion") else []),
        "",
        f"⏰ 台灣時間 {slot:%Y/%m/%d %H:%M}",
        "📊 每日快報：早上 8 點、下午 2 點（台股休市日暫停）、週日早上 8 點「下週重點」；完整分析看長影片：週二到週日早上 7:30（前一晚美股休市則暫停）",
    ]
    longform = published_longform(slot)  # 08:00、14:00：已上架的長影片放說明欄最上面
    if longform:
        label = "上週完整回顧（一週回顧）" if longform["when"] == "昨天" else "完整分析看今早長影片"
        lines = [f"🎬 {label}：{longform['youtube']['url']}", "", *lines]
    if SITE_URL:
        lines.append(f"🌐 網站（行情每小時更新）：{SITE_URL}")
    lines.append(f"🧵 Threads（每天一個重點）：{THREADS_URL}")
    lines.append(f"👍 Facebook 粉絲專頁：{FACEBOOK_URL}")
    lines += [
        "",
        "⚠️ 本影片僅描述市場狀況與新聞，不構成投資建議，也不推薦買賣特定有價證券。",
        "",
        "#美股 #美股快報 #台股 #Shorts",
    ]
    status = {"privacyStatus": privacy(slot), "selfDeclaredMadeForKids": False}
    if status["privacyStatus"] == "private" and PUBLISH_AT_SLOT:
        status["publishAt"] = slot.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "snippet": {
            "title": title[:100],
            "description": "\n".join(lines)[:4900],
            "tags": TAGS,
            "categoryId": CATEGORY_NEWS,
            "defaultLanguage": "zh-TW",
            "defaultAudioLanguage": "zh-TW",
        },
        "status": status,
    }


def credentials(interactive: bool, force_login: bool = False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = None
    if TOKEN_FILE.exists() and not force_login:  # --auth 一律重新登入，取得新的授權
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            save_token(creds)
            return creds
        except Exception as error:  # noqa: BLE001 - 權杖失效就要重新登入
            if not interactive:
                sys.exit(f"錯誤：YouTube 授權已失效（{error}），請執行 python3 scripts/upload_youtube.py --auth")
    if not interactive:
        return None
    if not CLIENT_FILE.exists():
        sys.exit(f"錯誤：找不到 {CLIENT_FILE.relative_to(ROOT)}，請先從 Google Cloud 下載 OAuth 用戶端檔。")
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_FILE), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", open_browser=True)
    save_token(creds)
    return creds


def save_token(creds) -> None:
    SECRETS.mkdir(exist_ok=True)
    TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")
    os.chmod(TOKEN_FILE, 0o600)


def upload(report: dict, creds) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    media = MediaFileUpload(str(ROOT / report["video"]), mimetype="video/mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=metadata(report), media_body=media,
                                      notifySubscribers=key_series(datetime.fromisoformat(report["slot"])) is not None)
    response = None
    while response is None:
        _, response = request.next_chunk()
    set_cover(youtube, response["id"], ROOT / report["video"])
    return response["id"]


COVER_AT = 2.2  # 秒：開場標題與數字卡動畫已跑完（約 1.8 秒），還沒切到下一段


def set_cover(youtube, video_id: str, video: Path) -> bool:
    """把 Shorts 開場畫面設成封面；不設的話 YouTube 會自己挑中段（常是「看點」那段），和標題對不上。"""
    from googleapiclient.http import MediaFileUpload

    ffmpeg = shutil.which("ffmpeg") or shutil.which("ffmpeg", path="/opt/homebrew/bin:/usr/local/bin")
    if not ffmpeg:
        print("警告：找不到 ffmpeg，Shorts 封面沒有設定。")
        return False
    with tempfile.TemporaryDirectory(prefix="short-cover-") as tmp:
        cover = Path(tmp) / "cover.jpg"
        try:
            subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", str(COVER_AT), "-i", str(video),
                            "-frames:v", "1", "-q:v", "3", str(cover)], check=True)
        except Exception as error:  # noqa: BLE001 - 封面失敗不影響影片
            print(f"警告：Shorts 封面截圖失敗（{error}）")
            return False
        # 剛上傳的影片偶爾還在處理，設封面會失敗（12/16 22:00 就沒設上），所以隔一下重試
        for attempt in range(1, 4):
            try:
                youtube.thumbnails().set(videoId=video_id,
                                         media_body=MediaFileUpload(str(cover), mimetype="image/jpeg")).execute()
                break
            except Exception as error:  # noqa: BLE001 - 封面失敗不影響影片
                print(f"警告：Shorts 封面第 {attempt} 次設定失敗（{error}）")
                if attempt == 3:
                    return False
                time.sleep(30 * attempt)
    print(f"YouTube：已設定封面（開場 {COVER_AT} 秒的畫面）")
    return True


LONG_TAGS = ["美股", "美股收盤", "美股盤後", "美股懶人包", "台股", "財經新聞", "聯準會", "那斯達克", "標普500", "費城半導體"]


# 上傳後馬上設的封面，YouTube 會收下，但影片還在處理時不會套用到 Shorts 頁面（12/17～12/31 的 Shorts 都沒套用）。
# 所以處理完之後要再設一次：上傳滿 3 分鐘、100 分鐘內的，每次排程都重設（重複設沒有影響）。
RECOVER_FROM, RECOVER_UNTIL = 3, 100  # 分鐘


def cover_due(reports: list[dict], now: datetime) -> list[dict]:
    """剛上傳不久、需要再設一次封面的 Shorts。"""
    due = []
    for report in reports:
        uploaded = (report.get("youtube") or {}).get("uploadedAt")
        if uploaded and report.get("video"):
            age = (now - datetime.fromisoformat(uploaded)).total_seconds() / 60
            if RECOVER_FROM <= age <= RECOVER_UNTIL:
                due.append(report)
    return due


def recover() -> int:
    due = [r for r in cover_due(json.loads(REPORTS_FILE.read_text(encoding="utf-8"))["reports"], datetime.now(timezone.utc))
           if (ROOT / r["video"]).exists()]
    creds = credentials(interactive=False) if due else None
    if creds is None:
        print("Shorts 封面：沒有需要補設的影片。" if not due else "Shorts 封面：尚未授權，略過。")
        return 0
    from googleapiclient.discovery import build
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    done = [set_cover(youtube, r["youtube"]["id"], ROOT / r["video"]) for r in due]
    print(f"Shorts 封面：處理完後補設 {sum(done)}／{len(done)} 支")
    return 0 if all(done) else 1


def upload_longform(video: Path, thumb: Path, script: dict, chapters: list, day: datetime, publish: datetime, creds,
                    notify: bool = True, series: str = "美股收盤總整理") -> str:
    """每日橫式長影片：預約 publish 公開、附章節與縮圖、通知訂閱者。"""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    lines = [script["intro"], "", "📌 本集章節"]
    lines += [f"{t // 60}:{t % 60:02d} {name}" for t, name in chapters]
    lines += ["", "📊 早上 7:30 更新：週二到週六「美股收盤總整理」、週日「美股一週回顧」；"
              "平日另有早上 8 點、下午 2 點的快報 Shorts，週日早上 8 點有「下週重點」Shorts。"]
    if SITE_URL:
        lines.append(f"📝 本集文字版：{SITE_URL}/daily/{day:%Y-%m-%d}/")
        lines.append(f"🌐 網站（行情每小時更新）：{SITE_URL}")
    lines.append(f"🧵 Threads（每天一個重點）：{THREADS_URL}")
    lines.append(f"👍 Facebook 粉絲專頁：{FACEBOOK_URL}")
    lines += ["", "⚠️ 本影片僅描述市場狀況與新聞，不構成投資建議，也不推薦買賣特定有價證券。",
              "", "#美股 #美股收盤 #台股"]
    status = {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    if publish > datetime.now(timezone.utc):
        status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                  "publishAt": publish.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    body = {
        "snippet": {
            "title": f"{script['title']}｜{series} {day:%m/%d}"[:100],
            "description": "\n".join(lines)[:4900],
            "tags": LONG_TAGS,
            "categoryId": CATEGORY_NEWS,
            "defaultLanguage": "zh-TW",
            "defaultAudioLanguage": "zh-TW",
        },
        "status": status,
    }
    youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
    media = MediaFileUpload(str(video), mimetype="video/mp4", chunksize=-1, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media, notifySubscribers=notify)
    response = None
    while response is None:
        _, response = request.next_chunk()
    video_id = response["id"]
    try:
        youtube.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumb), mimetype="image/png")).execute()
    except Exception as error:  # noqa: BLE001 - 縮圖失敗不影響影片
        print(f"警告：縮圖設定失敗（{error}）", file=sys.stderr)
    return video_id


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--auth", action="store_true", help="登入 Google 並授權上傳（第一次使用）")
    parser.add_argument("--slot", help="整點，例如 2026-12-08T07（預設最新一則）")
    parser.add_argument("--print", action="store_true", help="只印出標題與說明，不上傳")
    parser.add_argument("--auto", action="store_true", help="排程用：尚未授權或已上傳就略過")
    parser.add_argument("--force", action="store_true", help="已上傳過也再上傳一次")
    parser.add_argument("--cover", type=Path, metavar="MP4", help="只替已上傳的這則 Shorts 補設封面（用這個影片檔的開場畫面）")
    parser.add_argument("--recover", action="store_true", help="排程用：替剛上傳、已處理完的 Shorts 再設一次封面")
    args = parser.parse_args()

    if args.recover:
        return recover()

    if args.auth:
        credentials(interactive=True, force_login=True)
        print("YouTube 授權完成（已重新登入並取得新的授權）。")
        if not args.slot:
            return 0

    data = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))
    slot = args.slot or max(r["slot"] for r in data["reports"])[:13]
    data, report = load_report(slot)
    if args.cover:
        if not report.get("youtube"):
            sys.exit("錯誤：這則快報還沒上傳到 YouTube。")
        creds = credentials(interactive=False)
        if creds is None:
            sys.exit("錯誤：尚未授權（請執行 python3 scripts/upload_youtube.py --auth）。")
        from googleapiclient.discovery import build
        youtube = build("youtube", "v3", credentials=creds, cache_discovery=False)
        return 0 if set_cover(youtube, report["youtube"]["id"], args.cover) else 1
    if args.print:
        meta = metadata(report)
        print(f"標題：\n{meta['snippet']['title']}\n\n說明：\n{meta['snippet']['description']}")
        return 0
    hour = datetime.fromisoformat(report["slot"]).hour
    daily = os.environ.get("REPORT_PLAN") == "daily"  # 美股休市日每天固定的那一則，一律上傳
    if args.auto and not should_upload(datetime.fromisoformat(report["slot"])) and not daily:
        print(f"YouTube：{hour:02d}:00 不在上傳時段（YOUTUBE_UPLOAD_HOURS），略過。")
        return 0
    if report.get("youtube") and not args.force:
        print(f"YouTube：已上傳過（{report['youtube']['url']}），略過。")
        return 0
    if not report.get("video") or not (ROOT / report["video"]).exists():
        print("YouTube：這則快報還沒有影片，略過。")
        return 0 if args.auto else 1
    creds = credentials(interactive=False)
    if creds is None:
        print("YouTube：尚未授權，略過（請執行 python3 scripts/upload_youtube.py --auth）。")
        return 0 if args.auto else 1

    meta_status = metadata(report)["status"]
    shown = "預約 " + datetime.fromisoformat(report["slot"]).strftime("%H:%M") + " 公開" if "publishAt" in meta_status else meta_status["privacyStatus"]
    video_id = upload(report, creds)
    url = f"https://youtube.com/shorts/{video_id}"
    # 重新讀取再寫入，避免蓋掉上傳期間的其他更新。
    data = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))
    for item in data["reports"]:
        if item["slot"] == report["slot"]:
            item["youtube"] = {"id": video_id, "url": url, "privacy": meta_status["privacyStatus"],
                               "publishAt": meta_status.get("publishAt"),
                               "uploadedAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat()}
    temp = REPORTS_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(REPORTS_FILE)
    print(f"YouTube：已上傳（{shown}）{url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
