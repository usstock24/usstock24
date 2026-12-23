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


def chart(symbol: str, range_: str) -> dict:
    query = urllib.parse.urlencode({"range": range_, "interval": "1d"})
    request = urllib.request.Request(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{query}",
        headers={"User-Agent": "Mozilla/5.0 (us-market-watch)"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)["chart"]["result"][0]


def daily_bars(result: dict) -> list[list]:
    """回傳 [[美東日期, 開, 高, 低, 收], ...]，略過沒有資料的日子。

    收盤後 Yahoo 有時會漏給最近一天的收盤價（開高低都有），這時改用同一份資料裡
    同一天的最新成交價，不然網站會退回前一天的行情。
    """
    quote = result["indicators"]["quote"][0]
    meta = result.get("meta") or {}
    latest, latest_day = meta.get("regularMarketPrice"), None
    if latest is not None and meta.get("regularMarketTime"):
        latest_day = datetime.fromtimestamp(meta["regularMarketTime"], NEW_YORK).date().isoformat()
    bars = []
    for i, stamp in enumerate(result.get("timestamp") or []):
        values = [quote[key][i] for key in ("open", "high", "low", "close")]
        day = datetime.fromtimestamp(stamp, NEW_YORK).date().isoformat()
        if values[3] is None and day == latest_day:
            values[3] = latest
        if None in values:
            continue
        row = [day, *[round(v, 2) for v in values]]
        if bars and bars[-1][0] == day:
            bars[-1] = row
        else:
            bars.append(row)
    return bars


def main() -> int:
    now = datetime.now(timezone.utc)
    history, failures = [], []
    session = "收盤"
    for symbol in INDICES:
        try:
            result = chart(symbol, "3mo")
        except Exception as error:  # noqa: BLE001
            print(f"錯誤：{symbol} 讀取失敗（{error}），不更新 market.json。", file=sys.stderr)
            return 1
        history.append(daily_bars(result))
        if symbol == "^GSPC":
            regular = (result["meta"].get("currentTradingPeriod") or {}).get("regular") or {}
            if regular.get("start", 0) <= now.timestamp() < regular.get("end", 0):
                session = "盤中"

    stocks = []
    for code, name, shares, yahoo in SHARES:
        try:
            bars = daily_bars(chart(yahoo, "1mo"))
        except Exception as error:  # noqa: BLE001
            failures.append(code)
            print(f"警告：{code} 讀取失敗（{error}）", file=sys.stderr)
            continue
        if len(bars) < 2:
            failures.append(code)
            continue
        price, previous = bars[-1][4], bars[-2][4]
        last_day = datetime.fromisoformat(bars[-1][0]).date()
        week_ago = [bar for bar in bars if datetime.fromisoformat(bar[0]).date() <= last_day - timedelta(days=7)]
        base = (week_ago[-1] if week_ago else bars[0])[4]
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
    try:
        shown = json.loads(MARKET_FILE.read_text(encoding="utf-8"))["date"]
    except (OSError, ValueError, KeyError):
        shown = ""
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
        "missing": failures,
    }
    temp = MARKET_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(MARKET_FILE)
    print(f"行情已更新：{data['label']}，個股 {len(stocks)} 檔" + (f"，略過 {', '.join(failures)}" if failures else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
