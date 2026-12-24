#!/usr/bin/env python3
"""發布前的行情核對：Yahoo 的漲跌要和第二個來源（Finnhub）對得上，對不上就不做影片。

2026/12/24 的長影片把費半 +1.75% 說成 -2.91%（Yahoo 漏了一天，拿錯前一天來比），所以加上這一道。
- 個股：收盤漲跌幅直接比。
- 四大指數：Finnhub 免費版沒有指數，改和追蹤它們的 ETF 比；容許的落差用 2024/12～2026/12 每天的實際差距訂出，兩年內沒有誤擋。
- 指數對不上、對不上的個股超過 2 檔、或第二個來源資料不足：整支不做。只有 1、2 檔個股對不上：那幾檔不列入。

    python3 scripts/crosscheck.py          # 用目前的 data/market.json 核對一次，印出結果
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import generate_report as g

ROOT = Path(__file__).resolve().parent.parent
# 指數名稱: (Yahoo 代號, ETF, 容許落差（百分點）)；大漲大跌的日子另外加上漲跌幅的 1/10
INDEX_ETF = {"標普 500": ("^GSPC", "SPY", 0.7), "那斯達克": ("^IXIC", "QQQ", 1.2),
             "道瓊": ("^DJI", "DIA", 0.5), "費城半導體": ("^SOX", "SOXX", 0.8)}
STOCK_GAP = 0.5      # 個股漲跌幅容許落差（百分點）
PRICE_GAP = 0.5      # 個股價格容許落差（%）
MAX_BAD_STOCKS = 2   # 超過這麼多檔對不上，代表整批資料有問題
MIN_STOCKS = 12      # 至少要有這麼多檔對得到第二個來源


class CheckError(g.ReportError):
    """行情對不上，不可以發布。"""


def last_session(now: datetime) -> tuple[str, str]:
    """最近一個已收盤的紐約交易日，以及它的下一個交易日。"""
    import pandas as pd
    nyse = g.calendar(g.US_CALENDAR)
    at = pd.Timestamp(now).tz_convert("UTC")
    days = nyse.sessions_in_range((at - pd.Timedelta(days=12)).date().isoformat(), at.date().isoformat())
    last = [day for day in days if nyse.session_close(day) <= at][-1]
    return str(last.date()), str(nyse.next_session(last).date())


def second_source(symbols: list[str]) -> dict[str, dict]:
    """Finnhub 報價：{代號: {price, prev, change, day}}；讀不到的不列。"""
    def fetch(symbol: str) -> tuple[str, dict | None]:
        for attempt in range(3):
            try:
                quote = g.finnhub_get("quote", {"symbol": symbol})
                if quote.get("c") and quote.get("pc") and quote.get("t"):
                    day = datetime.fromtimestamp(quote["t"], g.NEW_YORK).date().isoformat()
                    return symbol, {"price": quote["c"], "prev": quote["pc"], "day": day,
                                    "change": (quote["c"] / quote["pc"] - 1) * 100}
                return symbol, None
            except Exception as error:  # noqa: BLE001
                # 錯誤訊息可能帶有網址（含金鑰），只印類型
                print(f"警告：{symbol} 第二來源讀取失敗（{type(error).__name__}）", file=sys.stderr)
                time.sleep(3 * (attempt + 1))
        return symbol, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        return {symbol: quote for symbol, quote in pool.map(fetch, symbols) if quote}


def compare(indices: dict[str, float], stocks: dict[str, dict], second: dict[str, dict], day: str, following: str) -> list[str]:
    """回傳要排除的個股代號；整批不能用時丟出 CheckError。

    indices：{名稱: 當日漲跌幅}；stocks：{代號: {name, close, change}}，change 為 None 時只比收盤價。
    day 是最近一個收盤日，following 是下一個交易日（第二來源已經跳到盤前時，用它的前收價比）。
    """
    wrong, bad, checked = [], {}, 0
    for name, change in indices.items():
        _, etf, gap = INDEX_ETF[name]
        other = second.get(etf)
        if not other or other["day"] != day:
            continue
        if abs(change - other["change"]) > gap + 0.1 * max(abs(change), abs(other["change"])):
            wrong.append(f"{name}：我們 {change:+.2f}%，第二來源 {etf} {other['change']:+.2f}%")
    for code, item in stocks.items():
        other = second.get(code)
        if not other or other["day"] not in (day, following):
            continue
        checked += 1
        close = other["price"] if other["day"] == day else other["prev"]
        if abs(item["close"] / close - 1) * 100 > PRICE_GAP:
            bad[code] = f"{item['name']}：收盤價我們 {item['close']:.2f}，第二來源 {close:.2f}"
        elif other["day"] == day and item.get("change") is not None and abs(item["change"] - other["change"]) > STOCK_GAP:
            bad[code] = f"{item['name']}：我們 {item['change']:+.2f}%，第二來源 {other['change']:+.2f}%"
    if wrong or len(bad) > MAX_BAD_STOCKS:
        raise CheckError("行情和第二個來源對不上：" + "；".join([*wrong, *bad.values()]))
    if checked < min(MIN_STOCKS, len(stocks)):
        raise CheckError(f"第二個來源只對得到 {checked} 檔個股，無法核對行情。")
    if any(other["day"] == day for other in second.values()):
        missing = [name for name in indices if second.get(INDEX_ETF[name][1], {}).get("day") not in (day, following)]
        if missing:
            raise CheckError(f"第二個來源缺少 {'、'.join(missing)} 的資料，無法核對行情。")
    if bad:
        import alert
        text = "；".join(bad.values())
        print(f"警告：個股和第二來源對不上，這次不列入：{text}", file=sys.stderr)
        alert.add("個股行情", f"以下個股和第二個來源對不上，影片已自動略過這幾檔，其他內容照常發布。\n\n{text}")
    return list(bad)


def check_market(market: dict, now: datetime, second: dict | None = None) -> dict:
    """長影片用：核對 data/market.json，回傳拿掉可疑個股後的資料。"""
    day, following = last_session(now)
    indices = {}
    for name, history in zip(INDEX_ETF, market["indexHistory"]):
        if history[-1][0] != day:
            raise CheckError(f"{name}最後一天是 {history[-1][0]}，應該是 {day}。")
        indices[name] = (history[-1][4] / history[-2][4] - 1) * 100
    stocks = {row[0]: {"name": row[1], "close": row[2], "change": row[5]} for row in market["stocks"]}
    if second is None:
        second = second_source([*(etf for _, etf, _ in INDEX_ETF.values()), *stocks])
    drop = compare(indices, stocks, second, day, following)
    print(f"行情核對：四大指數和 {sum(code in second for code in stocks)} 檔個股已和第二來源核對（{day}）"
          + (f"，略過 {'、'.join(drop)}" if drop else "，全部相符") + "。")
    return {**market, "stocks": [row for row in market["stocks"] if row[0] not in drop]}


def check_catalog(catalog: dict[str, dict], now: datetime, second: dict | None = None) -> dict:
    """Shorts 用：核對美股指數與個股，回傳拿掉可疑個股後的行情清單。美股盤中不比（兩邊時間不同）。"""
    from update_market import SHARES

    codes = {yahoo: code for code, _, _, yahoo in SHARES}
    items = {symbol: catalog[symbol] for symbol in [*(row[0] for row in INDEX_ETF.values()), *codes] if symbol in catalog}
    if not items or any(item["status"] == "open" for item in items.values()):
        return catalog
    day, following = last_session(now)

    def item_day(item: dict) -> str:
        return datetime.fromtimestamp(item["time"], g.NEW_YORK).date().isoformat()

    indices, stocks = {}, {}
    for name, (symbol, _, _) in INDEX_ETF.items():
        if symbol in items:
            if item_day(items[symbol]) != day:
                raise CheckError(f"{name}最後一天是 {item_day(items[symbol])}，應該是 {day}。")
            indices[name] = items[symbol]["change"]
    stale = []
    for symbol, code in codes.items():
        item = items.get(symbol)
        if not item:
            continue
        if item["status"] == "pre":  # 盤前：漲跌是和昨晚收盤比，核對昨晚收盤價
            stocks[code] = {"name": item["name"], "close": item["prev"], "change": None}
        elif item_day(item) == day:
            stocks[code] = {"name": item["name"], "close": item["price"], "change": item["change"]}
        else:
            stale.append(symbol)
    if second is None:
        second = second_source([*(etf for _, etf, _ in INDEX_ETF.values()), *stocks])
    drop = compare(indices, stocks, second, day, following)
    symbols = {code: symbol for symbol, code in codes.items()}
    gone = {*(symbols[code] for code in drop), *stale}
    print(f"行情核對：{len(indices)} 個美股指數、{len(stocks)} 檔個股已和第二來源核對（{day}）"
          + (f"，略過 {'、'.join(sorted(gone))}" if gone else "，全部相符") + "。")
    return {symbol: item for symbol, item in catalog.items() if symbol not in gone}


def closed_changes(catalog: dict[str, dict]) -> dict[str, float]:
    """已收盤的美股指數與個股漲跌幅，檢查文字方向用。"""
    from update_market import SHARES

    names = {**{symbol: name for name, (symbol, _, _) in INDEX_ETF.items()}, **{yahoo: name for _, name, _, yahoo in SHARES}}
    return {name: catalog[symbol]["change"] for symbol, name in names.items()
            if symbol in catalog and catalog[symbol]["status"] == "closed"}


def main() -> int:
    g.load_env_file()
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data" / "market.json"
    market = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.now(timezone.utc)
    second = second_source([*(etf for _, etf, _ in INDEX_ETF.values()), *(row[0] for row in market["stocks"])])
    for (name, (_, etf, _)), history in zip(INDEX_ETF.items(), market["indexHistory"]):
        other = second.get(etf, {})
        print(f"{name} {history[-1][0]} {(history[-1][4] / history[-2][4] - 1) * 100:+.2f}%｜{etf} {other.get('day')} {other.get('change', 0):+.2f}%")
    for code, name, price, _, _, change in market["stocks"]:
        other = second.get(code)
        print(f"{name} {price:.2f} {change:+.2f}%｜" + (f"{other['day']} {other['price']:.2f} {other['change']:+.2f}%" if other else "第二來源沒有"))
    check_market(market, now, second)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except g.ReportError as error:
        print(f"錯誤：{error}", file=sys.stderr)
        sys.exit(1)
