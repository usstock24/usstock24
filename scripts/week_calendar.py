#!/usr/bin/env python3
"""一週回顧用的「本週重點行事曆」：重要經濟數據、聯準會、大型股財報、休市日。

- 經濟數據：Forex Factory 的當週行事曆（有預估值與前值）。它只提供「當週」，週日早上可能還沒換到新的一週，
  所以只採用日期落在本週的事件；一件都沒有就改用下面 OFFICIAL 的官方公布日期（沒有預估值）。
- 財報：Finnhub，只列 COMPANIES 裡的公司。日期是美國日期；盤前盤後的標示不可靠，所以不用。
- 休市：交易所日曆（美股）與 slots.taiwan_session（台股）。
畫面的日期與數字都由這裡直接填，Claude 只寫旁白。任何來源失敗都只會少那一類，不會讓影片做不出來。

用法：python scripts/week_calendar.py [--now 2026-12-27T06:53:00+08:00]   # 印出結果檢查
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate_report as g  # noqa: E402
from slots import TAIPEI, taiwan_session  # noqa: E402

FEED = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
WEEKDAYS = "一二三四五六日"
MAX_EVENTS = 8
MAX_STARS = 3

# Forex Factory 的名稱 → (代號, 中文名稱, 重要度)；重要度 3 以上標星號，事件太多時從 1 開始刪
INDICATORS = {
    "CPI y/y": ("cpi", "消費者物價 CPI（年增）", 4),
    "Core CPI m/m": ("corecpi", "核心 CPI（月增）", 2),
    "Core PCE Price Index m/m": ("pce", "核心 PCE 物價（月增）", 3),
    "Non-Farm Employment Change": ("jobs", "非農就業人數", 4),
    "Unemployment Rate": ("unemployment", "失業率", 2),
    "Advance GDP q/q": ("gdp", "GDP 初值", 3),
    "Prelim GDP q/q": ("gdp", "GDP 修正值", 2),
    "Final GDP q/q": ("gdp", "GDP 終值", 2),
    "Core PPI m/m": ("ppi", "核心生產者物價 PPI（月增）", 2),
    "Retail Sales m/m": ("retail", "零售銷售（月增）", 2),
    "ISM Manufacturing PMI": ("ism", "ISM 製造業指數", 2),
    "ISM Services PMI": ("ismservices", "ISM 服務業指數", 2),
    "CB Consumer Confidence": ("confidence", "消費者信心指數", 1),
    "Prelim UoM Consumer Sentiment": ("sentiment", "密大消費者信心初值", 1),
    "JOLTS Job Openings": ("jolts", "JOLTS 職缺數", 1),
    "ADP Non-Farm Employment Change": ("adp", "ADP 民間就業人數", 1),
    "Unemployment Claims": ("claims", "初領失業金人數", 1),
    "Federal Funds Rate": ("fomc", "聯準會利率決議", 4),
    "FOMC Meeting Minutes": ("minutes", "聯準會會議紀錄", 2),
}
CHAIR = re.compile(r"^Fed Chair .*(?:Speaks|Testifies)")
FED = {"fomc", "minutes", "chair"}


def _dates(text: str) -> list[str]:
    return ["2027-" + day for day in text.split()]


# 官方公布日期（美東日期；2026/12/20 查自 BLS、BEA、Census、聯準會網站）。每年 12 月要補下一年度。
OFFICIAL = {
    "CPI y/y": ("08:30", _dates("01-13 02-11 03-10 04-13 05-12 06-10 07-14 08-11 09-14 10-14 11-10 12-10")),
    "Non-Farm Employment Change": ("08:30", _dates("01-08 02-05 03-05 04-02 05-07 06-04 07-02 08-06 09-03 10-08 11-05 12-03")),
    "Core PPI m/m": ("08:30", _dates("01-14 02-12 03-12 04-14 05-13 06-11 07-15 08-10 09-10 10-15 11-12 12-15")),
    "Core PCE Price Index m/m": ("08:30", _dates("01-28 02-25 03-31 04-29 05-27 06-25 07-29 08-25 09-30 10-28 11-24 12-22")),
    "Advance GDP q/q": ("08:30", _dates("01-28 04-29 07-29 10-28")),
    "Prelim GDP q/q": ("08:30", _dates("02-25 05-27 08-25 11-24")),
    "Final GDP q/q": ("08:30", _dates("03-31 06-25 09-30 12-22")),
    "Retail Sales m/m": ("08:30", _dates("01-15 02-17 03-16 04-16 05-14 06-16 07-16 08-16 09-16 10-15 11-16 12-15")),
    "Federal Funds Rate": ("14:00", _dates("01-27 03-17 04-28 06-09 07-28 09-15 10-27 11-17")),
}
# 聯準會規定：會議紀錄在利率決議三週後公布（2026 年 12 月會議的那份是 12/30）
OFFICIAL["FOMC Meeting Minutes"] = ("14:00", ["2026-12-30"] + [
    (date.fromisoformat(d) + timedelta(days=21)).isoformat() for d in OFFICIAL["Federal Funds Rate"][1]])

# 台灣投資人關心的公司；★ 的另外列在 BIG。網站追蹤的大型股（data/market.json）會自動加進來。
COMPANIES = {
    "ORCL": "甲骨文", "ADBE": "Adobe", "CRM": "Salesforce", "NFLX": "Netflix", "INTC": "英特爾", "QCOM": "高通",
    "TXN": "德州儀器", "AMAT": "應用材料", "LRCX": "科林研發", "KLAC": "科磊", "ASML": "艾司摩爾", "ARM": "安謀",
    "MRVL": "邁威爾", "DELL": "戴爾", "HPE": "慧與", "SMCI": "美超微", "VRT": "維諦", "ANET": "Arista", "CSCO": "思科",
    "IBM": "IBM", "PLTR": "Palantir", "CRWV": "CoreWeave", "SNDK": "晟碟", "WDC": "威騰電子", "STX": "希捷",
    "BAC": "美國銀行", "C": "花旗", "WFC": "富國銀行", "GS": "高盛", "MS": "摩根士丹利", "BLK": "貝萊德", "MA": "萬事達卡",
    "COST": "好市多", "HD": "家得寶", "TGT": "目標百貨", "NKE": "耐吉", "MCD": "麥當勞", "KO": "可口可樂", "PG": "寶僑",
    "DIS": "迪士尼", "UNH": "聯合健康", "JNJ": "嬌生", "BA": "波音", "CAT": "開拓重工", "FDX": "聯邦快遞",
    "DAL": "達美航空", "GM": "通用汽車", "F": "福特", "UBER": "Uber", "GEV": "奇異維諾瓦",
}
# 台積電法說會（台灣日期）：Finnhub 的日期不準，台積電官網公布後才填，例如 "2027-01-14"。
TSMC_CALLS: set[str] = set()
BIG = {"AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "AMD", "MU", "JPM"}
EARNINGS_PER_DAY = 4


def week_of(now: datetime) -> list[date]:
    """週日回傳隔天開始的週一到週五；其他天回傳當週。"""
    today = now.astimezone(TAIPEI).date()
    monday = today + timedelta(days=1) if today.weekday() == 6 else today - timedelta(days=today.weekday())
    return [monday + timedelta(days=i) for i in range(5)]


def amount(value: str | None) -> str | None:
    """「190K」→「19 萬」；百分比與指數照原樣。"""
    value = (value or "").strip()
    match = re.fullmatch(r"(-?[\d.]+)([KM])", value)
    if not match:
        return value or None
    number = float(match[1]) * {"K": 0.1, "M": 100}[match[2]]
    return f"{number:.2f}".rstrip("0").rstrip(".") + " 萬"


def indicator(title: str, at: datetime) -> tuple[str, str, int] | None:
    if CHAIR.match(title):
        return "chair", "聯準會主席談話", 2
    found = INDICATORS.get(title)
    if found and found[0] == "gdp":  # 1～3 月公布前一年第四季，以此類推
        quarter = "四一二三"[(at.month - 1) // 3]
        return "gdp", f"第{quarter}季 {found[1]}", found[2]
    return found


def feed() -> list[dict]:
    for attempt in range(3):
        try:
            request = urllib.request.Request(FEED, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except Exception as error:  # noqa: BLE001
            print(f"警告：經濟數據行事曆第 {attempt + 1} 次讀取失敗（{error}）", file=sys.stderr)
            time.sleep(5 * (attempt + 1))
    return []


def economic(week: list[date], rows: list[dict]) -> list[dict]:
    raw = []
    for row in rows:
        try:
            at = datetime.fromisoformat(row["date"]).astimezone(g.NEW_YORK)
        except (KeyError, ValueError):
            continue
        if row.get("country") == "USD" and week[0] <= at.date() <= week[-1]:
            raw.append((row.get("title", ""), at, row.get("forecast"), row.get("previous")))
    if raw:
        print(f"行事曆：經濟數據採用 Forex Factory（本週美國事件 {len(raw)} 件）")
    else:
        print("行事曆：Forex Factory 還沒有本週的資料，改用官方公布日期（不含預估值）")
        raw = [(title, datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=g.NEW_YORK), None, None)
               for title, (clock, days) in OFFICIAL.items() for day in days
               if week[0].isoformat() <= day <= week[-1].isoformat()]
    events = []
    for title, at, forecast, previous in raw:
        found = indicator(title, at)
        if not found:
            continue
        code, name, weight = found
        local = at.astimezone(TAIPEI)
        event = {"kind": "聯準會" if code in FED else "數據", "title": name, "weight": weight,
                 "day": local.date(), "time": f"{local:%H:%M}"}
        if amount(forecast):
            event["forecast"] = amount(forecast)
        if amount(previous):
            event["previous"] = amount(previous)
        events.append(event)
    return events


def earnings(week: list[date], stocks: list) -> list[dict]:
    names = {**COMPANIES, **{row[0]: row[1] for row in stocks}}
    events = []
    for day in week:  # 財報旺季一週超過一次查詢的筆數上限，所以一天查一次
        rows = g.finnhub_get("calendar/earnings", {"from": day.isoformat(), "to": day.isoformat()})["earningsCalendar"]
        found = {row["symbol"]: row.get("revenueEstimate") or 0 for row in rows or [] if row.get("date") == day.isoformat()}
        found.pop("TSM", None)  # 台積電用 TSMC_CALLS 的日期
        ranked = sorted((s for s in found if s in names), key=lambda s: (s not in BIG, -found[s]))
        if ranked:
            events.append({"kind": "財報", "day": day, "weight": 4 if len(BIG & set(ranked)) > 1 else 3 if BIG & set(ranked) else 1,
                           "title": "、".join(names[s] for s in ranked[:EARNINGS_PER_DAY])
                                    + (" 等" if len(ranked) > EARNINGS_PER_DAY else "")})
    return events


def us_holiday(day: date) -> str:
    return {1: "元旦" if day.day <= 3 else "金恩紀念日", 2: "總統日", 3: "耶穌受難日", 4: "耶穌受難日", 5: "陣亡將士紀念日",
            6: "六月節", 7: "獨立紀念日", 9: "勞動節", 11: "感恩節", 12: "耶誕節" if day.day < 30 else "元旦"}.get(day.month, "假日")


def holidays(week: list[date]) -> list[dict]:
    events = []
    cal = g.calendar(g.US_CALENDAR)
    us = [d for d in week if not cal.is_session(d.isoformat())]
    tw = [d for d in week if not taiwan_session(datetime(d.year, d.month, d.day, 12, tzinfo=TAIPEI))]
    for day in us:
        both = day in tw and len(tw) == 1
        events.append({"kind": "休市", "day": day, "weight": 3, "plain": True,
                       "title": f"美股休市（{us_holiday(day)}）" + ("、台股休市" if both else "")})
        if both:
            tw = []
    runs: list[list[date]] = []
    for day in tw:  # 連假合成一項
        if runs and day - runs[-1][-1] == timedelta(days=1):
            runs[-1].append(day)
        else:
            runs.append([day])
    for run in runs:
        until = f"（到 {run[-1].month}/{run[-1].day}）" if len(run) > 1 else ""
        events.append({"kind": "休市", "day": run[0], "weight": 3, "plain": True, "title": f"台股休市{until}"})
    for day in week:
        if day not in us:
            close = cal.session_close(day.isoformat()).to_pydatetime()
            if close.astimezone(g.NEW_YORK).hour < 16:
                local = close.astimezone(TAIPEI)
                events.append({"kind": "休市", "day": local.date(), "time": f"{local:%H:%M}", "weight": 2, "plain": True,
                               "title": f"美股提早收盤（{day.month}/{day.day} 交易日）"})
    return events


def build(now: datetime, stocks: list) -> dict | None:
    """回傳畫面用的行事曆；整週沒有任何事件就回傳 None（影片略過這一段）。"""
    week = week_of(now)
    events, note = economic(week, feed()), None
    try:
        reports = earnings(week, stocks)
        events += reports
        if not any(e["kind"] == "財報" for e in reports):
            note = "本週沒有大型股財報"
    except Exception as error:  # noqa: BLE001
        print(f"警告：財報行事曆讀取失敗（{type(error).__name__}）", file=sys.stderr)  # 錯誤訊息可能含金鑰，不印
    try:
        events += holidays(week)
    except Exception as error:  # noqa: BLE001
        print(f"警告：休市日讀取失敗（{error}）", file=sys.stderr)
    events += [{"kind": "台灣", "title": "台積電法說會", "time": "14:00", "day": d, "weight": 4}
               for d in week if d.isoformat() in TSMC_CALLS]
    tenth = [d for d in week if d.day == 10]
    if tenth:
        events.append({"kind": "台灣", "title": "上市櫃公司上月營收公布截止", "day": tenth[0], "weight": 2})
    events = sorted(events, key=lambda e: -e["weight"])[:MAX_EVENTS]
    if not events:
        return None
    starred = [id(e) for e in events if e["weight"] >= 3 and not e.get("plain")][:MAX_STARS]
    days = []
    for day in sorted({e["day"] for e in events}):
        todays = sorted((e for e in events if e["day"] == day), key=lambda e: (e.get("time") or "99", -e["weight"]))
        days.append({"date": f"{day.month}/{day.day}", "weekday": f"週{WEEKDAYS[day.weekday()]}", "events": [
            {**{k: e[k] for k in ("kind", "title", "time", "forecast", "previous") if e.get(k)},
             **({"star": True} if id(e) in starred else {})} for e in todays]})
    out = {"range": f"{week[0].month}/{week[0].day}～{week[-1].month}/{week[-1].day}", "days": days}
    if note:
        out["note"] = note
    elif any(e["kind"] == "財報" for e in events):
        out["note"] = "財報為美國日期"
    return out


def describe(calendar: dict) -> list[str]:
    """給 Claude 寫旁白用的文字。"""
    lines = [f"## 本週重點行事曆（{calendar['range']}，台灣時間；★ 是本週最重要的）"]
    for day in calendar["days"]:
        for e in day["events"]:
            extra = "".join(f"，{label} {e[key]}" for key, label in (("forecast", "市場預估"), ("previous", "前值")) if e.get(key))
            lines.append(f"{day['date']}（{day['weekday']}）{e.get('time', '')}｜{e['kind']}｜{e['title']}{extra}{' ★' if e.get('star') else ''}")
    if calendar.get("note"):
        lines.append(calendar["note"])
    return lines


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--now")
    args = parser.parse_args()
    g.load_env_file()
    market = json.loads((g.ROOT / "data" / "market.json").read_text(encoding="utf-8"))
    result = build(datetime.fromisoformat(args.now) if args.now else datetime.now(TAIPEI), market["stocks"])
    print("\n".join(describe(result)) if result else "本週沒有重點事件")
