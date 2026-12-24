#!/usr/bin/env python3
"""出問題時通知：各程式先用 add() 記下來，排程最後一步執行本檔，在 GitHub 開一則 Issue（GitHub 會寄信給存放庫主人）。

- 同一天同一件事只開一則；影片後來做好了就自動留言並關閉。
- 另外檢查「該出的影片有沒有出」：不管什麼原因沒做出來，過了補做時間都會通知。
    python3 scripts/alert.py            # 需要 GH_TOKEN、GITHUB_REPOSITORY
    python3 scripts/alert.py --test     # 開一則測試通知
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / ".cache" / "alerts.json"
TAIPEI = ZoneInfo("Asia/Taipei")
MARK = "⚠️"


def add(what: str, detail: str) -> None:
    """記下一件要通知的事；what 是短名稱（例如「長影片」「08:00 Shorts」）。"""
    try:
        items = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
        items[what] = detail
        FILE.parent.mkdir(exist_ok=True)
        FILE.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError) as error:
        print(f"警告：通知記錄失敗（{error}）", file=sys.stderr)


def title_for(what: str, now: datetime) -> str:
    return f"{MARK} {now.astimezone(TAIPEI):%m/%d} {what}"


def load(name: str) -> dict:
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def short_done(slot: datetime) -> bool:
    return any(report["slot"] == slot.isoformat() for report in load("reports.json")["reports"])


def longform_done(day: str) -> bool:
    return any(video["date"] == day for video in load("longform.json")["videos"])


def overdue(now: datetime) -> dict[str, str]:
    """過了補做時間還沒出來的影片。"""
    import generate_report as g
    import make_longform as lf

    local, found = now.astimezone(TAIPEI), {}
    if (9, 5) <= (local.hour, local.minute) < (13, 0) and lf.not_expected(now) is None:
        found["長影片"] = "今天早上的長影片沒有做出來，已經過了自動補做的時間（09:00）。"
    for back in range(1, 4):
        slot = local.replace(minute=0, second=0, microsecond=0) - timedelta(hours=back)
        if g.slot_plan(slot) and not short_done(slot):
            found[f"{slot:%H:%M} Shorts"] = f"{slot:%H:%M} 的 Shorts 沒有做出來。"
    return found


def finished(title: str, now: datetime) -> bool:
    """這則通知說的影片，後來是不是已經做好了。"""
    local = now.astimezone(TAIPEI)
    for day in (local, local - timedelta(days=1)):
        if title == title_for("長影片", day):
            return longform_done(day.date().isoformat())
        for hour in range(24):
            if title == title_for(f"{hour:02d}:00 Shorts", day):
                return short_done(day.replace(hour=hour, minute=0, second=0, microsecond=0))
    return False


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True, timeout=60).stdout


def open_issue(title: str, body: str) -> None:
    repo = os.environ["GITHUB_REPOSITORY"]
    owner = repo.split("/")[0]
    run = os.environ.get("GITHUB_RUN_ID")
    link = f"\n\n執行紀錄：https://github.com/{repo}/actions/runs/{run}" if run else ""
    gh("issue", "create", "-R", repo, "--title", title, "--assignee", owner, "--body", f"@{owner} {body}{link}")
    print(f"通知：已開 Issue「{title}」")


def main() -> int:
    now = datetime.now(TAIPEI)
    if "--test" in sys.argv:
        open_issue(title_for("測試通知", now), "這是測試：以後行情對不上、影片被擋下或沒有做出來時，會像這樣通知你。收到信就代表設定成功，可以直接關閉。")
        return 0
    repo = os.environ["GITHUB_REPOSITORY"]
    pending = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    try:
        for what, detail in overdue(now).items():
            pending.setdefault(what, detail)
    except Exception as error:  # noqa: BLE001 - 檢查漏做失敗時，仍要送出已記下的通知
        print(f"警告：檢查漏做的影片失敗（{type(error).__name__}: {error}）", file=sys.stderr)
    issues = json.loads(gh("issue", "list", "-R", repo, "--state", "all", "--limit", "50", "--json", "number,title,state"))
    seen = {issue["title"] for issue in issues}
    for what, detail in pending.items():
        title = title_for(what, now)
        if title not in seen and not finished(title, now):
            open_issue(title, detail)
    for issue in issues:
        if issue["state"] == "OPEN" and issue["title"].startswith(MARK) and finished(issue["title"], now):
            gh("issue", "close", str(issue["number"]), "-R", repo, "--comment", "已恢復：影片後來順利做好並發布，不用處理。")
            print(f"通知：「{issue['title']}」已恢復，關閉。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
