"""每日三報：每天三個時段各做一支 Shorts（約 35～42 秒、一支只回答一個問題，最後一句話結論並引導看長影片），同時放在網站。
網站的指數與個股行情仍每小時更新，但不再每小時寫快報。

▸ 早上 07:00：昨晚美股發生什麼事，今天台股要注意什麼（週六與台股休市日只講美股）
  週一改為 07:30：美股期貨 07:00 左右才恢復交易，確認週末有沒有重大變化再做；平常以上週五美股收盤為主（台股週一才第一次反應）
▸ 下午 14:00：台股收盤與美股期貨
▸ 美股開盤前：紐約當地 09:00，台灣時間夏令 21:00、冬令 22:00（自動依美國夏令時間調整）
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
NEW_YORK = ZoneInfo("America/New_York")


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


def key_series(slot: datetime) -> str | None:
    """這個整點是重點時段就回傳系列名稱，否則回傳 None。"""
    if slot.astimezone(TAIPEI).hour == 7:
        # 週一早上前一晚沒有美股，改成整理週末消息；週六台股不開盤，不講台股開盤
        weekday = slot.astimezone(TAIPEI).weekday()
        if weekday == 0:
            return "週末重點與台股開盤前重點" if taiwan_session(slot) else "週末重點"
        return "美股收盤與台股開盤前重點" if taiwan_session(slot) else "美股收盤重點"
    if slot.astimezone(TAIPEI).hour == 14:
        return "台股收盤與美股期貨" if taiwan_session(slot) else "亞股盤勢與美股期貨"
    if slot.astimezone(NEW_YORK).hour == 9:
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
            "美股收盤重點": "美股收盤"}.get(series, series)


def slot_at(hour_start: datetime) -> datetime:
    """這個小時的快報在幾分公開：週一早上是 07:30，其他都是整點。"""
    local = hour_start.astimezone(TAIPEI).replace(minute=0, second=0, microsecond=0)
    return local.replace(minute=30) if local.weekday() == 0 and local.hour == 7 else local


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
    """某一天重點時段的台灣時間，例如 ['07:00', '14:00', '22:00']。"""
    base = day.astimezone(TAIPEI).replace(minute=0, second=0, microsecond=0)
    return [f"{slot_at(base.replace(hour=hour)):%H:%M}" for hour in range(24) if key_series(base.replace(hour=hour))]
