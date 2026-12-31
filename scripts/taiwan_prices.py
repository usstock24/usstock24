"""台股收盤價：長影片「可能影響」卡片上的股價與漲跌幅。

用證交所、櫃買中心公布的全部個股收盤（名稱直接對得上），再和 Yahoo 核對收盤價。
日期不是最近一個已收盤的交易日、名稱對不上，或兩邊價格不同，就不顯示那一檔的價格；不影響影片製作。
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import generate_report as g  # noqa: E402

LISTED = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
OTC = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
INDEX = "https://openapi.twse.com.tw/v1/exchangeReport/FMTQIK"
INDEX_NAMES = {"加權指數", "台股加權指數", "台股加權", "台股", "大盤", "台股大盤"}
SAME_NAME = {"世界先進": "世界", "日月光": "日月光投控", "台灣大哥大": "台灣大"}
CLOSE_ENOUGH = 0.005


def plain(name: str) -> str:
    """國巨*、譜瑞-KY 這類註記不影響比對。"""
    return re.sub(r"(-KY|\*|\s)", "", name.replace("臺", "台"))


def last_session(now: datetime) -> str:
    """最近一個已收盤的台股交易日（YYYY-MM-DD）。"""
    import pandas as pd
    calendar, at = g.calendar("XTAI"), pd.Timestamp(now).tz_convert("UTC")
    days = calendar.sessions_in_range((at - pd.Timedelta(days=20)).date().isoformat(), at.date().isoformat())
    return str([day for day in days if calendar.session_close(day) <= at and str(day.date()) not in g.TAIWAN_EXTRA_CLOSED][-1].date())


def read(url: str) -> list[dict]:
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (us-market-watch)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def quote(close: str, change: str) -> dict | None:
    """收盤價與漲跌幅；沒有成交或除權息註記（X）時回傳 None。"""
    try:
        price, moved = float(close.replace(",", "")), float(change)
    except (AttributeError, ValueError):
        return None
    return {"price": price, "change": round(moved / (price - moved) * 100, 2)} if price > 0 and price > moved else None


def official(names: list[str], day: str) -> dict[str, dict]:
    """名稱 → 官方收盤價、漲跌幅、Yahoo 代號。"""
    roc = f"{int(day[:4]) - 1911}{day[5:7]}{day[8:]}"
    want, found = {SAME_NAME.get(plain(name), plain(name)): name for name in names if name not in INDEX_NAMES}, {}
    for name in names:
        if name in INDEX_NAMES:
            for row in read(INDEX):
                if row["Date"] == roc and (hit := quote(row["TAIEX"], row["Change"])):
                    found[name] = {**hit, "symbol": "^TWII"}
    for url, code, title, close, suffix in ((LISTED, "Code", "Name", "ClosingPrice", ".TW"), (OTC, "SecuritiesCompanyCode", "CompanyName", "Close", ".TWO")):
        if all(name in found for name in want.values()):
            break
        for row in read(url):
            name = want.get(plain(row[title]))
            if name and name not in found and row["Date"] == roc and len(row[code]) == 4 and (hit := quote(row[close], row["Change"])):
                found[name] = {**hit, "symbol": row[code] + suffix}
    return found


def lookup(names: list[str], now: datetime) -> dict[str, dict]:
    """名稱 → {price, change, label}；label 是「昨」或日期。讀不到、對不上的不會在結果裡。"""
    try:
        day = last_session(now)
        found = official(names, day)
    except Exception as error:  # noqa: BLE001  價格是輔助資訊，讀不到就不顯示
        print(f"警告：台股收盤價讀取失敗（{type(error).__name__}：{error}），卡片不顯示股價。", file=sys.stderr)
        return {}
    out, date = {}, datetime.fromisoformat(day).date()
    label = "昨" if (now.astimezone(g.TAIPEI).date() - date).days == 1 else f"{date.month}/{date.day}"
    for name in names:
        hit = found.get(name)
        if not hit:
            print(f"警告：找不到「{name}」{day} 的收盤價，卡片不顯示股價。", file=sys.stderr)
            continue
        try:
            other = g.daily_closes(hit["symbol"])[1].get(date)
        except Exception as error:  # noqa: BLE001
            other = None
            print(f"警告：{name} 的 Yahoo 收盤價讀取失敗（{type(error).__name__}），只用官方資料。", file=sys.stderr)
        if other and abs(other / hit["price"] - 1) > CLOSE_ENOUGH:
            print(f"警告：{name} 的收盤價對不上（官方 {hit['price']}、Yahoo {other:.2f}），卡片不顯示股價。", file=sys.stderr)
            continue
        out[name] = {"price": hit["price"], "change": hit["change"], "label": label}
        print(f"台股收盤：{name} {hit['price']}（{hit['change']:+.2f}%，{day}{'，已和 Yahoo 核對' if other else ''}）", file=sys.stderr)
    return out
