"""每日三報：每天三個時段各做一支 Shorts（約 30～36 秒、一支只回答一個問題，最後一句話結論並請觀眾訂閱），同時放在網站。
網站的指數與個股行情仍每小時更新，但不再每小時寫快報。

▸ 早上 08:00：昨晚美股發生什麼事，今天台股要注意什麼（週六與台股休市日只講美股）
  07:30 的長影片已經上架，Shorts 結尾引導去看；週一美股期貨 07:00 恢復交易，以上週五美股收盤為主（台股週一才第一次反應）
▸ 週日 08:00：下週重點（下週最重要的一件事；一件重要的事都沒有就不做）
▸ 下午 14:00：台股收盤與美股期貨
▸ 美股開盤前（2026-12-25 起暫停，見 NIGHT_PAUSED_FROM）：紐約當地 09:00，台灣時間夏令 21:00、冬令 22:00（自動依美國夏令時間調整）
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
NEW_YORK = ZoneInfo("America/New_York")
RED_UP_FROM = datetime(2026, 12, 22, 18, tzinfo=TAIPEI)  # 這個時間起網站、長影片與 Shorts 一起改用紅漲綠跌加 ▲▼（台灣習慣）；之前維持綠漲紅跌
MORNING_HOUR = 8  # 早上那支 Shorts（07:30 長影片上架後半小時）
AFTERNOON_HOUR = 14
NIGHT_PAUSED_FROM = datetime(2026, 12, 25, 18, tzinfo=TAIPEI)  # 這個時間起先不做「美股開盤前」那支（使用者決定，續看比率低）；要恢復就改成 None
SUNDAY_FROM = datetime(2026, 12, 27, tzinfo=TAIPEI)  # 這天起每週日 08:00 做一支「下週重點」（12/27 試做成效好，使用者決定固定）；要停就改成 None
SUNDAY_SERIES = "下週台股重點"
LONGFORM_FILE = Path(__file__).resolve().parent.parent / "data" / "longform.json"


# 日曆套件還沒收錄的台股休市日（依證交所公告；2025 年修法新增行憲紀念日等假日）。證交所公布新年度行事曆後要補。
TAIWAN_EXTRA_CLOSED = {
    "2026-12-25",
    "2027-02-02", "2027-02-03", "2027-04-06", "2027-04-30", "2027-09-28", "2027-10-11", "2027-10-25",
    "2027-12-24", "2027-12-31",
}
_taiwan_days: dict = {}


def taiwan_session(slot: datetime) -> bool:
    """這個整點的台灣日期台股有沒有開盤；日曆不能用時就當作週一到週五有開。"""
    day = slot.astimezone(TAIPEI).date()
    if day not in _taiwan_days:
        try:
            import exchange_calendars
            is_open = bool(exchange_calendars.get_calendar("XTAI").is_session(day.isoformat()))
        except Exception:  # noqa: BLE001
            is_open = day.weekday() < 5
        _taiwan_days[day] = is_open and day.isoformat() not in TAIWAN_EXTRA_CLOSED
    return _taiwan_days[day]


def red_up(moment: datetime) -> bool:
    """這個時間點的漲跌顏色是不是紅漲綠跌。"""
    return moment >= RED_UP_FROM


def is_sunday_short(slot: datetime) -> bool:
    local = slot.astimezone(TAIPEI)
    return local.weekday() == 6 and local.hour == MORNING_HOUR and SUNDAY_FROM is not None and slot >= SUNDAY_FROM


def key_series(slot: datetime) -> str | None:
    """這個整點是重點時段就回傳系列名稱，否則回傳 None。"""
    if is_sunday_short(slot):
        return SUNDAY_SERIES
    if slot.astimezone(TAIPEI).hour == MORNING_HOUR:
        # 週一早上前一晚沒有美股，改成整理週末消息；週六台股不開盤，不講台股開盤
        weekday = slot.astimezone(TAIPEI).weekday()
        if weekday == 0:
            return "週末重點與台股開盤前重點" if taiwan_session(slot) else "週末重點"
        return "美股收盤與台股開盤前重點" if taiwan_session(slot) else "美股收盤重點"
    if slot.astimezone(TAIPEI).hour == 14:
        return "台股收盤與美股期貨" if taiwan_session(slot) else "亞股盤勢與美股期貨"
    if slot.astimezone(NEW_YORK).hour == 9 and not (NIGHT_PAUSED_FROM and slot >= NIGHT_PAUSED_FROM):
        return "美股開盤前重點"
    return None


def short_series(slot: datetime) -> str | None:
    """影片畫面與 YouTube 標題用的短名稱。"""
    series = key_series(slot)
    if not series:
        return None
    if "台股開盤前" in series:
        return "台股開盤前"
    return {"台股收盤與美股期貨": "台股收盤", "亞股盤勢與美股期貨": "亞股收盤", "美股開盤前重點": "美股開盤前",
            "美股收盤重點": "美股收盤", SUNDAY_SERIES: "下週重點"}.get(series, series)


def slot_at(hour_start: datetime) -> datetime:
    """這個小時的快報在幾分公開：目前都是整點（以前週一早上是 07:30）。"""
    return hour_start.astimezone(TAIPEI).replace(minute=0, second=0, microsecond=0)


def published_longform(slot: datetime) -> dict | None:
    """08:00 與 14:00 的 Shorts 要引導看的「已上架」長影片。

    今天 07:30 有長影片就用它（when＝今早）；週一沒有長影片，改用週日的一週回顧（when＝昨天）。
    以 data/longform.json 的實際紀錄為準（做失敗就不會引導）。22:00 或找不到時回傳 None，改預告下一支。
    """
    local = slot.astimezone(TAIPEI)
    if local.hour not in (MORNING_HOUR, AFTERNOON_HOUR) or (local.hour, local.minute) < (7, 30):
        return None
    try:
        videos = json.loads(LONGFORM_FILE.read_text(encoding="utf-8"))["videos"]
    except (OSError, ValueError, KeyError):
        return None

    def find(day: str, series: str | None = None) -> dict | None:
        return next((v for v in videos if v.get("date") == day and v.get("youtube")
                     and (series is None or v.get("series") == series)), None)

    found = find(local.date().isoformat())
    if found:
        return {**found, "when": "今早"}
    if local.weekday() == 0:
        found = find((local.date() - timedelta(days=1)).isoformat(), "美股一週回顧")
        if found:
            return {**found, "when": "昨天"}
    return None


def is_us_open_slot(slot: datetime) -> bool:
    """是不是「美股開盤前重點」那個整點（美股休市日當晚不上傳）。"""
    return key_series(slot) == "美股開盤前重點"


def previous_key_slot(slot: datetime, max_hours: int = 24) -> datetime | None:
    """往前找上一個重點時段（不含自己），用來決定重點版要參考哪段期間。"""
    from datetime import timedelta

    for back in range(1, max_hours + 1):
        earlier = slot - timedelta(hours=back)
        if key_series(earlier):
            return earlier
    return None


def key_hours(day: datetime) -> list[str]:
    """某一天重點時段的台灣時間，例如 ['08:00', '14:00', '22:00']。"""
    base = day.astimezone(TAIPEI).replace(minute=0, second=0, microsecond=0)
    return [f"{slot_at(base.replace(hour=hour)):%H:%M}" for hour in range(24) if key_series(base.replace(hour=hour))]
