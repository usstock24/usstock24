#!/usr/bin/env python3
"""自動發 Threads：時間到了發「重點版」草稿（含影片連結），收盤後把「猜漲跌」答案回覆在同一則貼文底下。

  python scripts/post_threads.py            # 排程用；沒有授權或 THREADS_AUTO 不是 on 就略過
  python scripts/post_threads.py --check    # 檢查授權：讀帳號、建立一則不發佈的草稿容器，不會公開任何東西
  python scripts/post_threads.py --dry-run  # 只印出會發什麼，不需要授權

- 授權（長效 token）放在 GitHub Secret THREADS_TOKEN，60 天到期；程式每週更新一次。更新後的 token 若和原本不同，
  就用原本那組當密碼加密，存成 data/threads-token.enc。換新授權時直接更新 Secret，舊的加密檔會自動作廢。
- 發文前先讀帳號最近的貼文：同一則草稿已經發過（程式或本人手動發的，任一版）就不重複發，只記下來，之後照樣回覆答案。
- 紀錄存回 data/threads.json：draft.threads＝{index, id, url}、post.answer.replied。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from slots import MORNING_HOUR, TAIPEI  # noqa: E402

DATA = ROOT / "data"
DRAFT_FILE, TOKEN_FILE, TOKEN_STATE = DATA / "threads.json", DATA / "threads-token.enc", DATA / "threads-token.json"
API = "https://graph.threads.com"
LIMIT = 500
WAIT_MAX = timedelta(minutes=20)   # 草稿提早做好時，最多等這麼久到公開時間
LATE_MAX = timedelta(hours=3)      # 超過這麼久就不補發
ANSWER_MAX = timedelta(hours=24)
ANSWER_HOURS = range(7, 23)        # 美股清晨收盤，答案等早上再回
REFRESH_EVERY = timedelta(days=7)
MAIN = 0                           # 自動發「重點版」


class ThreadsError(Exception):
    pass


# ---------- 授權 ----------

def openssl(args: list[str], data: bytes, key: str) -> bytes | None:
    result = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-a", "-A", *args, "-pass", "env:TOKEN_KEY"],
                            input=data, capture_output=True, env={**os.environ, "TOKEN_KEY": key})
    return result.stdout if result.returncode == 0 else None


def current_token(secret: str) -> str:
    if TOKEN_FILE.exists():
        plain = openssl(["-d"], TOKEN_FILE.read_bytes(), secret)
        try:
            if plain and re.fullmatch(r"[\w\-.|]+", plain.decode()):
                return plain.decode()
        except UnicodeDecodeError:
            pass
    return secret  # 沒有更新過，或 Secret 已換成新的授權


def refresh(secret: str, token: str, now: datetime) -> str:
    """每週更新一次；失敗只警告，離到期還有好幾週可以再試。"""
    try:
        state = json.loads(TOKEN_STATE.read_text(encoding="utf-8"))
        last = datetime.fromisoformat(state["refreshedAt"])
    except (OSError, ValueError, KeyError):
        last = None
    if last and now - last < REFRESH_EVERY:
        return token
    try:
        found = call("GET", "/refresh_access_token", token, {"grant_type": "th_refresh_token"}, version="")
    except ThreadsError as error:  # 剛產生不到 24 小時的授權還不能更新，屬於正常
        print(f"警告：Threads 授權這次沒有更新（{error}）。", file=sys.stderr)
        return token
    fresh = found["access_token"]
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::add-mask::{fresh}")
    if fresh != secret:
        TOKEN_FILE.write_bytes(openssl(["-salt"], fresh.encode(), secret) or b"")
    expires = now + timedelta(seconds=int(found.get("expires_in", 0)))
    TOKEN_STATE.write_text(json.dumps({"refreshedAt": now.isoformat(timespec="seconds"), "expiresAt": expires.isoformat(timespec="seconds")}) + "\n", encoding="utf-8")
    print(f"Threads 授權已更新，有效到 {expires.astimezone(TAIPEI):%Y/%m/%d}。")
    return fresh


# ---------- API ----------

def call(method: str, path: str, token: str, params: dict, version: str = "/v1.0") -> dict:
    """錯誤訊息只帶 Meta 回傳的說明，不含網址與 token。"""
    body = urllib.parse.urlencode({**params, "access_token": token})
    url = f"{API}{version}{path}"
    request = (urllib.request.Request(f"{url}?{body}") if method == "GET" else
               urllib.request.Request(url, data=body.encode(), method="POST"))
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        try:
            detail = json.load(error).get("error", {})
            message = f"{detail.get('code')}：{detail.get('message')}"
        except (ValueError, AttributeError):
            message = "沒有說明"
        raise ThreadsError(f"HTTP {error.code}，{message}".replace(token, "***")) from None
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        raise ThreadsError(f"連線失敗（{type(error).__name__}）") from None


def create(token: str, text: str, **extra: str) -> str:
    if len(text) > LIMIT:
        raise ThreadsError(f"文字有 {len(text)} 字，超過 {LIMIT} 字")
    return call("POST", "/me/threads", token, {"media_type": "TEXT", "text": text, **extra})["id"]


def publish(token: str, text: str, **extra: str) -> str:
    container = create(token, text, **extra)
    for _ in range(12):
        time.sleep(5)
        status = call("GET", f"/{container}", token, {"fields": "status,error_message"})
        if status.get("status") == "FINISHED":
            return call("POST", "/me/threads_publish", token, {"creation_id": container})["id"]
        if status.get("status") in ("ERROR", "EXPIRED"):
            raise ThreadsError(f"貼文處理失敗（{status.get('error_message')}）")
    raise ThreadsError("貼文處理逾時，這次沒有發佈")


# ---------- 內容 ----------

def read(name: str, key: str) -> list[dict]:
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))[key]
    except (OSError, ValueError, KeyError):
        return []


def slot_of(draft: dict) -> str:
    """舊草稿沒有 slot 欄位，都是早上那則。"""
    return draft.get("slot") or f"{draft['date']}T{MORNING_HOUR:02d}:00:00+08:00"


def due_at(draft: dict) -> datetime:
    """貼文時間：影片公開後一分鐘。"""
    if draft.get("kind") == "weekly":
        return datetime.fromisoformat(f"{draft['date']}T07:31:00+08:00")
    return datetime.fromisoformat(slot_of(draft)) + timedelta(minutes=1)


def links_for(draft: dict, at: datetime) -> list[str]:
    """和 threads-draft.html 的 findLinks 相同：早上放長影片＋Shorts，下午與晚上只放 Shorts。"""
    def live(youtube: dict | None, publish_at: str | None) -> bool:
        return bool(youtube and youtube.get("url")) and not (publish_at and datetime.fromisoformat(publish_at.replace("Z", "+00:00")) > at)

    weekly, day, found = draft.get("kind") == "weekly", draft["date"], []
    date = datetime.fromisoformat(f"{day}T12:00:00+08:00")
    if weekly or datetime.fromisoformat(slot_of(draft)).astimezone(TAIPEI).hour < 12:
        if weekly:
            want, recap, lead = day, True, "完整的一週回顧在這支影片，本週美股和台股要看什麼也整理在裡面 👇"
        elif date.weekday() == 0:
            want, recap, lead = (date - timedelta(days=1)).date().isoformat(), True, "上週完整回顧看這支一週回顧影片 👇"
        elif date.weekday() == 6:
            want, recap, lead = day, True, "上週完整回顧看今早的一週回顧影片 👇"
        else:
            want, recap, lead = day, False, "完整分析看今早的長影片 👇"
        video = next((v for v in read("longform.json", "videos") if v["date"] == want and (v.get("series") == "美股一週回顧") == recap), None)
        if video and live(video.get("youtube"), video.get("publishAt")):
            found.append(f"{lead}\n{video['youtube']['url']}")
    if not weekly:
        report = next((r for r in read("reports.json", "reports") if r["slot"] == slot_of(draft)), None)
        youtube = (report or {}).get("youtube")
        if live(youtube, (youtube or {}).get("publishAt")):
            found.append(f"重點看這則 Shorts 👇\n{youtube['url']}")
    return found


def compose(draft: dict, at: datetime) -> str:
    post = draft["posts"][MAIN]
    return "\n\n".join([post["body"], *([draft["greeting"]] if draft.get("greeting") else []), post["question"], *links_for(draft, at)])


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def already(draft: dict, recent: list[dict]) -> dict | None:
    """帳號上已經有這則草稿（任一版）就回傳紀錄；用內文開頭比對，所以本人加了看法也認得出來。"""
    for index, post in enumerate(draft["posts"]):
        head = squash(post["body"])[:30]
        for item in recent:
            if head and head in squash(item.get("text")):
                return {"index": index, "id": item["id"], "url": item.get("permalink"), "at": item.get("timestamp")}
    return None


# ---------- 流程 ----------

def save(drafts: list[dict]) -> None:
    DRAFT_FILE.write_text(json.dumps({"drafts": drafts}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def recent_posts(token: str, path: str) -> list[dict]:
    return call("GET", path, token, {"fields": "id,text,permalink,timestamp", "limit": "40"}).get("data", [])


def reply_answers(token: str, drafts: list[dict], now: datetime) -> None:
    waiting = [(d, d["posts"][d["threads"]["index"]]) for d in drafts if d.get("threads")]
    waiting = [(d, p) for d, p in waiting if p.get("answer") and not p["answer"].get("replied")
               and now - datetime.fromisoformat(p["answer"]["at"]) < ANSWER_MAX]
    if not waiting or now.astimezone(TAIPEI).hour not in ANSWER_HOURS:
        return
    mine = [squash(r.get("text")) for r in recent_posts(token, "/me/replies")]
    for draft, post in waiting:
        text = post["answer"]["text"]
        # 整段文字（含日期）相同才算回覆過，包括本人手動貼的；同樣的題目不同天會再出現
        if not any(squash(text) in r for r in mine):
            publish(token, text, reply_to_id=draft["threads"]["id"])
            print(f"Threads：已公布答案（{post['question']}）")
        post["answer"]["replied"] = True
        save(drafts)


def post_due(token: str, drafts: list[dict], now: datetime) -> None:
    waiting = [d for d in drafts if not d.get("threads") and -WAIT_MAX <= now - due_at(d) <= LATE_MAX]
    for draft in sorted(waiting, key=due_at):
        pause = (due_at(draft) - datetime.now(timezone.utc)).total_seconds()
        if pause > 0:
            print(f"Threads：等 {pause / 60:.0f} 分鐘到影片公開。", flush=True)
            time.sleep(pause)
        found = already(draft, recent_posts(token, "/me/threads"))
        if found:
            print("Threads：這則已經在帳號上，不重複發。")
        else:
            post_id = publish(token, compose(draft, datetime.now(timezone.utc)), topic_tag=draft["posts"][MAIN]["topic"])
            found = {"index": MAIN, "id": post_id, "auto": True, "at": datetime.now(TAIPEI).isoformat(timespec="seconds")}
            draft["threads"] = found
            save(drafts)  # 先記下來，後面讀網址失敗也不會重複發
            print(f"Threads：已發文（{draft['title']}）")
            try:
                found["url"] = call("GET", f"/{post_id}", token, {"fields": "permalink"}).get("permalink")
            except ThreadsError:
                pass
        draft["threads"] = found
        save(drafts)


def find_manual(token: str, drafts: list[dict], now: datetime) -> None:
    """最近幾天本人手動發的貼文也記下來，答案才知道要回在哪裡。"""
    missing = [d for d in drafts if not d.get("threads") and timedelta(0) < now - due_at(d) < timedelta(days=7)
               and any(p.get("guess") for p in d["posts"])]
    if not missing:
        return
    recent = recent_posts(token, "/me/threads")
    for draft in missing:
        found = already(draft, recent)
        if found:
            draft["threads"] = found
    save(drafts)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="檢查授權，不發佈")
    parser.add_argument("--dry-run", action="store_true", help="印出會發的內容")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    drafts = read("threads.json", "drafts")
    if args.dry_run:
        for draft in drafts:
            text = compose(draft, now)
            print(f"===== {due_at(draft):%m/%d %H:%M}（{len(text)} 字，主題 {draft['posts'][MAIN]['topic']}）\n{text}\n")
        return 0
    secret = os.environ.get("THREADS_TOKEN", "").strip()
    if not secret or not (args.check or os.environ.get("THREADS_AUTO") == "on"):
        print("Threads 自動發文：尚未授權或沒有開啟，略過。")
        return 0
    token = current_token(secret)
    try:
        if args.check:
            me = call("GET", "/me", token, {"fields": "id,username"})
            create(token, "授權檢查（這則不會發佈）", topic_tag="美股")
            posts, _ = recent_posts(token, "/me/threads"), recent_posts(token, "/me/replies")
            print(f"授權正常：@{me['username']}，可以建立貼文，讀到最近 {len(posts)} 則貼文。沒有發佈任何內容。")
            return 0
        token = refresh(secret, token, now)
        find_manual(token, drafts, now)
        reply_answers(token, drafts, now)
        post_due(token, drafts, now)
    except ThreadsError as error:
        print(f"::error::Threads 自動發文失敗：{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
