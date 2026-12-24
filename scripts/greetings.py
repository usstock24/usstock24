"""特殊節日的祝福：長影片與 Shorts 的最後一句口播，結尾畫面也會顯示。沒有節日就回傳 None，結尾和平常一樣。

國曆節日每年自動有；農曆與「第幾個星期日」的節日每年日期不同，寫在 DATES，年底要補下一年。
"""
from __future__ import annotations

from datetime import datetime

from slots import TAIPEI

YEARLY = {"12-24": "平安夜快樂", "12-25": "聖誕快樂", "12-31": "跨年快樂", "01-01": "新年快樂", "08-08": "父親節快樂"}
DATES = {
    "2027-02-05": "除夕團圓快樂",
    **{f"2027-02-{day:02d}": "新春快樂" for day in range(6, 11)},  # 初一到初五
    "2027-02-20": "元宵節快樂",
    "2027-05-09": "母親節快樂",
    "2027-06-09": "端午節快樂",
    "2027-09-15": "中秋節快樂",
}


def greeting(at: datetime) -> str | None:
    """影片公開那天（台灣日期）的祝福，例如「聖誕快樂」。"""
    day = at.astimezone(TAIPEI).date().isoformat()
    return DATES.get(day) or YEARLY.get(day[5:])


def spoken(at: datetime) -> str:
    """接在片尾口播後面的那一句；沒有節日是空字串。"""
    text = greeting(at)
    return f"祝大家{text}！" if text else ""
