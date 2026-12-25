#!/usr/bin/env python3
"""更新網頁上的四大指數卡片與市值前 20 大個股表，寫入 data/market.json。

資料來源：Yahoo Finance 公開圖表資料（免金鑰，約延遲 10–15 分鐘）。
- 四大指數：最近 3 個月日 K；盤中時最後一根是今天到目前為止的 K 線。
- 個股：最新價、當日漲跌（最新價對前一根日 K 收盤）、近 7 日漲跌（對 7 天前最後一個收盤）。
- 市值：免費資料沒有市值，以「最新價 × 流通股數」估算；股數由 2026/12/03 的市值快照反推，
  公司大量買回或增資後需要更新 SHARES。

每小時由整點快報排程順便執行（generate_report.py --prepare 開頭），也可以手動執行：
    python3 scripts/update_market.py
"""
from __future__ import annotations

import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
MARKET_FILE = ROOT / "data" / "market.json"
TAIPEI = ZoneInfo("Asia/Taipei")
NEW_YORK = ZoneInfo("America/New_York")

INDICES = ["^GSPC", "^IXIC", "^DJI", "^SOX"]  # 與 js/data.js 的 indices 順序相同

# (網頁代號, 中文名, 流通股數（十億股）, Yahoo 代號)
SHARES = [
    ("AAPL", "蘋果", 14.5308, "AAPL"),
    ("NVDA", "輝達", 24.1084, "NVDA"),
    ("GOOGL", "Alphabet", 12.3067, "GOOGL"),
    ("MSFT", "微軟", 7.4287, "MSFT"),
    ("AMZN", "亞馬遜", 10.8200, "AMZN"),
    ("TSM", "台積電 ADR", 5.1855, "TSM"),
    ("SPCX", "SpaceX", 13.5505, "SPCX"),
    ("TSLA", "特斯拉", 3.9552, "TSLA"),
    ("AVGO", "博通", 4.7663, "AVGO"),
    ("ANT", "Anthropic", 13.3840, "ANT"),
    ("META", "Meta", 2.5498, "META"),
    ("LLY", "禮來", 0.8915, "LLY"),
    ("BRK.B", "波克夏 B 股", 2.1237, "BRK-B"),
    ("WMT", "沃爾瑪", 7.9184, "WMT"),
    ("SKHY", "SK 海力士", 7.0517, "SKHY"),
    ("MU", "美光", 1.1349, "MU"),
    ("JPM", "摩根大通", 2.6556, "JPM"),
    ("AMD", "超微", 1.6553, "AMD"),
    ("V", "Visa", 1.8658, "V"),
    ("XOM", "埃克森美孚", 4.0792, "XOM"),
]


def chart(symbol: str, range_: str, interval: str = "1d") -> dict:
    query = urllib.parse.urlencode({"range": range_, "interval": interval})
    request = urllib.request.Request(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{query}",
        headers={"User-Agent": "Mozilla/5.0 (us-market-watch)"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)["chart"]["result"][0]


def fill_closes(symbol: str, result: dict, known: dict | None = None) -> None:
    """補上日線裡漏掉的收盤價（直接改 result）。

    Yahoo 有時會連續幾天漏給某一天的收盤價（2026/12/22 就是）。直接略過那一天，漲跌幅會變成和再前一天比，
    連漲跌方向都可能相反。依序用：最新成交價（漏的是最近一天）、known（之前存下的收盤）、
    5 分鐘線附的前一日收盤（要和 5 分鐘線對得起來）、5 分鐘線當天最後一筆。
    """
    meta, stamps = result["meta"], result.get("timestamp") or []
    closes = ((result.get("indicators", {}).get("quote") or [{}])[0]).get("close") or []
    zone = ZoneInfo(meta.get("exchangeTimezoneName") or "America/New_York")
    day_of = lambda stamp: datetime.fromtimestamp(stamp, zone).date().isoformat()  # noqa: E731
    days = [day_of(stamp) for stamp in stamps]
    if meta.get("regularMarketPrice") and meta.get("regularMarketTime"):
        for i, day in enumerate(days):
            if closes[i] is None and day == day_of(meta["regularMarketTime"]):
                closes[i] = meta["regularMarketPrice"]
    recent = (datetime.now(zone).date() - timedelta(days=25)).isoformat()
    holes = [i for i, day in enumerate(days) if closes[i] is None and day >= recent]
    for i in holes:
        closes[i] = (known or {}).get(days[i])
    holes = [i for i in holes if closes[i] is None]
    if not holes:
        return
    try:
        week = (datetime.now(zone).date() - timedelta(days=4)).isoformat()
        intraday = chart(symbol, "5d" if min(days[i] for i in holes) >= week else "1mo", "5m")
    except Exception as error:  # noqa: BLE001 - 補不到就維持缺值，由後面的檢查擋下
        print(f"警告：{symbol} 漏掉的收盤價補不到（{error}）", file=sys.stderr)
        return
    last = {}
    for stamp, close in zip(intraday.get("timestamp") or [], intraday["indicators"]["quote"][0].get("close") or []):
        if close:
            last[day_of(stamp)] = close
    for i in holes:
        rough, exact = last.get(days[i]), intraday["meta"].get("previousClose")
        is_previous = i == len(days) - 2
        closes[i] = exact if rough and exact and is_previous and abs(exact / rough - 1) < 0.005 else rough
        if closes[i]:
            print(f"注意：{symbol} {days[i]} 的收盤價 Yahoo 日線漏給，補上 {closes[i]:.2f}。", file=sys.stderr)


def daily_bars(symbol: str, range_: str, known: dict | None = None) -> tuple[list[list], dict]:
    """回傳 ([[美東日期, 開, 高, 低, 收], ...], meta)，略過沒有資料的日子。"""
    result = chart(symbol, range_)
    fill_closes(symbol, result, known)
    quote = result["indicators"]["quote"][0]
    bars = []
    for i, stamp in enumerate(result.get("timestamp") or []):
        values = [quote[key][i] for key in ("open", "high", "low", "close")]
        if values[3] is not None:  # 開高低也漏掉時用收盤價代替，不要讓那一天消失
            values = [values[3] if v is None else v for v in values]
        if None in values:
            continue
        day = datetime.fromtimestamp(stamp, NEW_YORK).date().isoformat()
        row = [day, *[round(v, 2) for v in values]]
        if bars and bars[-1][0] == day:
            bars[-1] = row
        else:
            bars.append(row)
    return bars, result["meta"]


def missing_sessions(days: list[str]) -> list[str]:
    """最近 10 根日線之間，有沒有漏掉美股交易日。"""
    import exchange_calendars
    recent = days[-10:]
    sessions = exchange_calendars.get_calendar("XNYS").sessions_in_range(recent[0], recent[-1])
    return [str(day.date()) for day in sessions if str(day.date()) not in recent]


def week_change(bars: list[list]) -> float | None:
    """整週漲跌幅：最後收盤對「那一週星期一之前」的最後收盤，和四大指數同一個基準（週五休市的那一週也正確）。"""
    last_day = datetime.fromisoformat(bars[-1][0]).date()
    monday = (last_day - timedelta(days=last_day.weekday())).isoformat()
    before = [bar for bar in bars if bar[0] < monday]
    return round((bars[-1][4] / before[-1][4] - 1) * 100, 2) if before else None


def main() -> int:
    now = datetime.now(timezone.utc)
    history, failures = [], []
    session = "收盤"
    try:
        saved = json.loads(MARKET_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    for symbol, old in zip(INDICES, saved.get("indexHistory") or [[]] * len(INDICES)):
        try:
            # 最後一根可能是盤中存的，不能當收盤價
            bars, meta = daily_bars(symbol, "3mo", {bar[0]: bar[4] for bar in old[:-1]})
            lost = missing_sessions([bar[0] for bar in bars])
            if lost:
                raise ValueError(f"缺少 {'、'.join(lost)} 的收盤價")
        except Exception as error:  # noqa: BLE001
            print(f"錯誤：{symbol} 讀取失敗（{error}），不更新 market.json。", file=sys.stderr)
            return 1
        history.append(bars)
        if symbol == "^GSPC":
            regular = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
            if regular.get("start", 0) <= now.timestamp() < regular.get("end", 0):
                session = "盤中"

    recent = [bar[0] for bar in history[0][-2:]]
    stocks, weeks = [], {}
    for code, name, shares, yahoo in SHARES:
        try:
            bars, _ = daily_bars(yahoo, "1mo")
        except Exception as error:  # noqa: BLE001
            failures.append(code)
            print(f"警告：{code} 讀取失敗（{error}）", file=sys.stderr)
            continue
        if [bar[0] for bar in bars[-2:]] != recent:  # 日期和大盤對不起來，漲跌幅會算錯
            failures.append(code)
            print(f"警告：{code} 最近兩天的收盤價不完整，略過。", file=sys.stderr)
            continue
        price, previous = bars[-1][4], bars[-2][4]
        last_day = datetime.fromisoformat(bars[-1][0]).date()
        week_ago = [bar for bar in bars if datetime.fromisoformat(bar[0]).date() <= last_day - timedelta(days=7)]
        base = (week_ago[-1] if week_ago else bars[0])[4]
        weeks[code] = week_change(bars)
        stocks.append([
            code, name, price,
            round((price / base - 1) * 100, 2),     # 近 7 日 %
            round(price * shares, 2),               # 市值（十億美元）
            round((price / previous - 1) * 100, 2),  # 當日 %
        ])

    if len(stocks) < len(SHARES) // 2:
        print("錯誤：大部分個股讀取失敗，不更新 market.json。", file=sys.stderr)
        return 1
    stocks.sort(key=lambda row: row[4], reverse=True)
    trading_day = min(bars[-1][0] for bars in history)  # 四個指數要是同一天
    shown = saved.get("date") or ""
    if trading_day < shown:
        print(f"警告：這次只抓到 {trading_day} 的行情，網站上已經是 {shown}，保留原本的。", file=sys.stderr)
        return 0
    updated = now.astimezone(TAIPEI)
    data = {
        "updatedAt": updated.replace(microsecond=0).isoformat(),
        "session": session,
        "date": trading_day,
        "label": f"{trading_day.replace('-', '/')} 美東{session} · 更新於 {updated:%m/%d %H:%M}",
        "indexHistory": history,
        "stocks": stocks,
        "stockWeeks": weeks,  # 一週回顧用的整週漲跌幅
        "missing": failures,
    }
    temp = MARKET_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(MARKET_FILE)
    print(f"行情已更新：{data['label']}，個股 {len(stocks)} 檔" + (f"，略過 {', '.join(failures)}" if failures else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
