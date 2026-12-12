"""每天三個重點時段（加長版短影音，彙整前幾個小時的重點，並通知 YouTube 訂閱者）。

▸ 07:00 美股收盤與台股開盤前重點（台灣時間固定；週一改為「週末重點與台股開盤前重點」、週六改為「美股收盤重點」）
▸ 14:00 台股收盤與美股期貨（台灣時間固定）
▸ 美股開盤前重點：紐約當地 09:00，台灣時間夏令 21:00、冬令 22:00（自動依美國夏令時間調整）
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
NEW_YORK = ZoneInfo("America/New_York")


def key_series(slot: datetime) -> str | None:
    """這個整點是重點時段就回傳系列名稱，否則回傳 None。"""
    if slot.astimezone(TAIPEI).hour == 7:
        # 週一早上前一晚沒有美股，改成整理週末消息；週六台股不開盤，不講台股開盤
        weekday = slot.astimezone(TAIPEI).weekday()
        return {0: "週末重點與台股開盤前重點", 5: "美股收盤重點"}.get(weekday, "美股收盤與台股開盤前重點")
    if slot.astimezone(TAIPEI).hour == 14:
        return "台股收盤與美股期貨"
    if slot.astimezone(NEW_YORK).hour == 9:
        return "美股開盤前重點"
    return None


def previous_key_slot(slot: datetime, max_hours: int = 24) -> datetime | None:
    """往前找上一個重點時段（不含自己），用來決定加長版要彙整哪段期間。"""
    from datetime import timedelta

    for back in range(1, max_hours + 1):
        earlier = slot - timedelta(hours=back)
        if key_series(earlier):
            return earlier
    return None


def key_hours(day: datetime) -> list[str]:
    """某一天重點時段的台灣時間，例如 ['07:00', '14:00', '22:00']。"""
    base = day.astimezone(TAIPEI).replace(minute=0, second=0, microsecond=0)
    return [f"{hour:02d}:00" for hour in range(24) if key_series(base.replace(hour=hour))]
