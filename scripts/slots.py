"""每天四個重點時段（加長版短影音、YouTube 一天四支），會依夏令／冬令時間自動調整。

▸ 07:00 美股收盤懶人包（台灣時間固定）
▸ 14:00 台股收盤與美股期貨（台灣時間固定）
▸ 歐股開盤：倫敦當地 09:00，台灣時間夏令 16:00、冬令 17:00
▸ 美股開盤前重點：紐約當地 09:00，台灣時間夏令 21:00、冬令 22:00

歐洲與美國切換夏令時間的日期不同（相差約一到三週），各自依當地時間計算。
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo("Asia/Taipei")
LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")


def key_series(slot: datetime) -> str | None:
    """這個整點是重點時段就回傳系列名稱，否則回傳 None。"""
    if slot.astimezone(TAIPEI).hour == 7:
        return "美股收盤懶人包"
    if slot.astimezone(TAIPEI).hour == 14:
        return "台股收盤與美股期貨"
    if slot.astimezone(LONDON).hour == 9:
        return "歐股開盤"
    if slot.astimezone(NEW_YORK).hour == 9:
        return "美股開盤前重點"
    return None


def key_hours(day: datetime) -> list[str]:
    """某一天四個重點時段的台灣時間，例如 ['07:00', '14:00', '17:00', '22:00']。"""
    base = day.astimezone(TAIPEI).replace(minute=0, second=0, microsecond=0)
    return [f"{hour:02d}:00" for hour in range(24) if key_series(base.replace(hour=hour))]
