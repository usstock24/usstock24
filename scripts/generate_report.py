#!/usr/bin/env python3
"""更新行情，並在每日三報的時段（scripts/slots.py）產生一則快報，寫入 data/reports.json。

每小時執行一次，不是三報時段就只更新行情。三報的選題、腳本與檢查在 scripts/quick_short.py；
下面第 3、4 步的舊版寫法只剩 --mock、--prepare 測試使用。
  1. 以台灣時間算出這次的整點（slot）。該整點已有快報就直接結束。
  2. 從 Finnhub 取市場新聞（只取整點前 6 小時內、尚未用過的）與 ETF 報價，並從 Yahoo Finance 取亞股、台股、歐股、美股期貨與指數行情。
  3. 請 Claude 依這些資料寫成一則繁體中文快報（固定 JSON 格式）。
  4. 檢查：引用的新聞必須在候選清單中；文中每個數字都要出現在原始資料裡。
  5. 通過才寫入；最近 48 則保留在檔案中，網頁顯示最近 24 則。

環境變數：
  FINNHUB_API_KEY    Finnhub 金鑰（https://finnhub.io）
  ANTHROPIC_API_KEY  Claude API 金鑰（本機也可先執行 `ant auth login`）

測試（不呼叫任何 API）：
  python3 scripts/generate_report.py --mock tests/fixtures --now 2026-12-04T18:05:00+08:00 --dry-run
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from slots import AFTERNOON_HOUR, MORNING_HOUR, TAIWAN_EXTRA_CLOSED, is_sunday_short, is_us_open_slot, key_series, previous_key_slot, slot_at, taiwan_session  # 每日重點時段（同一資料夾）
from update_market import fill_closes  # 補上 Yahoo 漏掉的收盤價

ROOT = Path(__file__).resolve().parent.parent
REPORTS_FILE = ROOT / "data" / "reports.json"
PENDING_FILE = ROOT / ".cache" / "pending.json"  # 兩段模式暫存，不提交到 git
TAIPEI = ZoneInfo("Asia/Taipei")

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")  # 可用 CLAUDE_MODEL 改成 claude-sonnet-5-5 省一半費用
NEWS_WINDOW_HOURS = 6     # 只採用執行前幾小時內的新聞
PREPARE_FROM_MINUTE = 30  # 在這個分鐘數之後執行，就產生下一個整點的快報
MAX_CANDIDATES = 25       # 最多給 Claude 幾則候選新聞
SUMMARY_CHARS = 400       # 每則摘要最多給幾個字元
KEEP_REPORTS = 48         # reports.json 保留的快報數
TONES = ["偏多", "中性", "偏空"]   # 描述市場氣氛，不是買賣建議
NARRATION_PARTS = ["intro", "market", "news", "watch"]  # 短影音四段旁白，對應影片四個畫面
# 旁白字數：提示裡給 Claude 的「目標」比檢查用的「容許範圍」窄，模型算字數常差個幾十字，
# 留緩衝才不會為了超出幾個字就整則重寫（每次重寫都要再付一次 API 費用）。
NARRATION_CHARS = (140, 290)       # 一般版容許範圍（約 45～55 秒）
NARRATION_CHARS_LONG = (130, 235)  # 重點版容許範圍（約 45 秒）：上傳 YouTube 的重點時段與休市日 09:00 那則
PART_TARGETS = {                   # 提示裡各段的目標字數
    "normal": {"intro": (12, 18), "market": (70, 100), "news": (40, 60), "watch": (40, 60)},
    "long": {"intro": (12, 18), "market": (35, 50), "news": (65, 90), "watch": (40, 55)},
}
LONG_MARKET_MAX = 70               # 重點版的 market 只講這件事的市場反應
LONG_PART_MIN = {"news": 45}
TITLE_MAX_KEY = 24                 # 重點版標題字數上限（提示寫 20，留一點緩衝）
TAIWAN_WORDS = ["台股", "台積電", "台灣", "台幣", "加權指數", "供應鏈"]  # 重點版開頭要帶到台股影響
LONG_NEWS_WINDOW_HOURS = 12        # 重點版的候選新聞範圍
RECAP_MAX_REPORTS = 10             # 重點版最多參考前面幾則快報
SCREEN_POINT_MAX = 36              # 影片新聞畫面每條重點的字數上限（提示寫 28，留一點緩衝）
# 觀察重點與旁白不得出現的買賣建議用語（避免構成投資建議）。
BANNED_WORDS = ["買入", "買進", "賣出", "加碼", "減碼", "布局", "進場", "出場", "抄底", "停損", "停利", "目標價", "建議買", "建議賣",
                # 台灣和美國的漲跌顏色相反，文字只寫漲、跌
                "收紅", "收黑", "收綠", "翻紅", "翻黑", "翻綠", "全紅", "全黑", "全綠", "一片紅", "一片綠", "紅盤", "黑盤"]

# 一般新聞量少且常混入國際新聞，所以另外抓這些大型股的公司新聞（摘要較完整）。
COMPANY_NEWS_SYMBOLS = ["NVDA", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "TSM", "MU"]

# 用 ETF 報價代表四大指數（Finnhub 免費方案不提供指數本身）。
QUOTES = [
    ("SPY", "標普 500 ETF（SPY）"),
    ("QQQ", "那斯達克 100 ETF（QQQ）"),
    ("DIA", "道瓊 ETF（DIA）"),
    ("SOXX", "半導體 ETF（SOXX）"),
]

# 全球行情（Yahoo Finance 公開圖表資料，免金鑰、約延遲 10–15 分鐘）。
# 美股期貨幾乎 23 小時交易，用來追蹤美股休市時段（盤後、夜盤、亞洲與歐洲時段）的動向。
WORLD = [
    ("亞洲", "^TWII", "台股加權指數"),
    ("亞洲", "^N225", "日經 225"),
    ("亞洲", "^KS11", "韓國綜合指數"),
    ("亞洲", "^HSI", "恒生指數"),
    ("亞洲", "000001.SS", "上證指數"),
    ("歐洲", "^STOXX50E", "歐洲斯托克 50"),
    ("歐洲", "^GDAXI", "德國 DAX"),
    ("歐洲", "^FTSE", "英國富時 100"),
    ("美股期貨（近 23 小時交易）", "ES=F", "標普 500 期貨"),
    ("美股期貨（近 23 小時交易）", "NQ=F", "那斯達克 100 期貨"),
    ("美股期貨（近 23 小時交易）", "YM=F", "道瓊期貨"),
    ("美股指數", "^GSPC", "標普 500 指數"),
    ("美股指數", "^IXIC", "那斯達克綜合指數"),
    ("美股指數", "^DJI", "道瓊工業指數"),
    ("美股指數", "^SOX", "費城半導體指數"),
    ("資金動向（債券、匯率、原物料、加密貨幣）", "^TNX", "美國 10 年期公債殖利率（%）"),
    ("資金動向（債券、匯率、原物料、加密貨幣）", "DX-Y.NYB", "美元指數"),
    ("資金動向（債券、匯率、原物料、加密貨幣）", "TWD=X", "美元兌新台幣"),
    ("資金動向（債券、匯率、原物料、加密貨幣）", "GC=F", "黃金期貨（美元／盎司）"),
    ("資金動向（債券、匯率、原物料、加密貨幣）", "CL=F", "西德州原油期貨（美元／桶）"),
    ("資金動向（債券、匯率、原物料、加密貨幣）", "BTC-USD", "比特幣（美元）"),
    ("資金動向（債券、匯率、原物料、加密貨幣）", "^VIX", "VIX 恐慌指數"),
    ("美股盤前盤後", "SPY", "標普 500 ETF（SPY）"),
    ("美股盤前盤後", "QQQ", "那斯達克 100 ETF（QQQ）"),
]
NEW_YORK = ZoneInfo("America/New_York")

SYSTEM_PROMPT = """你是台灣財經網站「美股 24 小時觀測站」的編輯，負責每小時寫一則美股快報。

寫作規則：
- 使用繁體中文與台灣慣用語（例如「標普 500」「那斯達克」「殖利率」「財測」）。
- 只能使用使用者提供的新聞與報價資料。不得加入資料裡沒有的數字、公司、事件或推測的原因。
- 從候選新聞中挑一則對美股投資人最重要、最新的作為本則主題，並在 news_id 填入它的編號。與美股、總經、利率、匯率、原物料或大型企業無關的新聞（例如社會新聞、與市場無關的國際新聞）一律不選；個股評價、選股推薦類文章也盡量不選。
- title：18 字以內（重點版依【這一支只講一件事】的寫法），以最抓人的數字或事件開頭（例如「費半重挫 4.69% 輝達領跌」），影片開場第一句就念標題，要讓人想看下去；不要和前幾小時用同樣的句型。
- market（盤勢追蹤）：一到兩句，依資料開頭的【本時段重點】決定要講哪些市場，不要每次都只講美股前一交易日收盤：
  - 亞洲時段：以台股、日韓、港陸股市為主，再用美股期貨說明美股目前動向。
  - 歐洲開盤時段：以歐股開盤與亞股收盤為主，加上美股期貨。
  - 美股盤前：以美股期貨、盤前 ETF 與歐股盤中為主。
  - 美股盤中：以美股四大指數為主。
  - 美股盤後與夜盤：以美股收盤、盤後與期貨為主。
  每個市場都要說清楚是交易中、已收盤、盤前或盤後（依資料中的狀態），數字照抄資料。美股期貨幾乎 23 小時交易，美股休市時用期貨描述美股動向。
- news：一到兩句摘要所選新聞，標明消息來源，數字照抄資料。
- tone：描述目前市場氣氛，只能是「偏多」「中性」「偏空」之一。沒有明確依據時用「中性」。這是對盤勢的描述，不是買賣建議。
- watch（觀察重點）：一句話，說明接下來市場會關注什麼、什麼情況代表什麼意義（例如「若就業數據優於預期，升息預期可能升溫」）。只描述市場，不告訴讀者該怎麼操作：不得出現買入、賣出、加碼、減碼、布局、進場、出場、停損、目標價等字眼，不保證報酬。
- narration（短影音旁白，長度依資料開頭的【旁白長度】，四段合計字數必須在指定範圍內）：寫給語音朗讀的口語稿，四段分別對應影片畫面：
  - intro：開場一句「台灣時間 X 點，市場快報。」（影片會自動改成先念標題、再念時間與時段名稱，不必重複標題內容）
  - market：盤勢追蹤，口語化，數字照抄資料。
  - news：新聞重點，說出消息來源。
  - watch：觀察重點，最後加上「以上內容僅供參考，不構成投資建議。」
  旁白同樣只能使用資料中的數字，不用括號、網址或英文縮寫的解釋。
  旁白不要重複：標題會在開場念出來，後面每一段都要講新的資訊，不重述前面（含標題）已說過的事件或結論。
  同一個數字（例如 4.85%、39018.97）在標題與旁白中只能出現一次；標題已說過的數字，盤勢段改說其他市場或改用不含該數字的描述。
  news 不要再講 market 已說過的盤勢；watch 直接講接下來要看什麼，不複述前面的新聞或數字。
- screen_points（影片新聞畫面上的條列文字）：重點版必填 2 到 3 條，依 narration.news 講到的順序，每條是這件事的一個重點，
  不超過 28 字，不要寫消息來源（例如「聯準會升息一碼，暗示還會再升」），數字照抄資料。一般版給空陣列 []。
- watch_points（影片觀察重點畫面上的條列文字）：重點版必填 1 到 3 條，依 narration.watch 講到的順序，
  旁白提到的每個事件或觀察點都要有一條（含時間點，例如「今晚 21:30 美國 CPI，高於預期恐壓抑科技股」），
  每條不超過 28 字，數字照抄資料。不要放免責聲明。一般版給空陣列 []。
- 所有百分比保留資料中的小數位數；不要自行換算或四捨五入出新的數字。
- 用「漲」「跌」表示方向時，數字前不要再加正負號（寫「漲 0.89%」，不寫「漲 +0.89%」）。
- 中文與英文、數字之間加一個半形空格（例如「OpenAI 報告」「標普 500」）。"""

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "news_id": {"type": "integer"},
        "title": {"type": "string"},
        "market": {"type": "string"},
        "news": {"type": "string"},
        "tone": {"type": "string", "enum": TONES},
        "watch": {"type": "string"},
        "narration": {
            "type": "object",
            "properties": {part: {"type": "string"} for part in NARRATION_PARTS},
            "required": NARRATION_PARTS,
            "additionalProperties": False,
        },
        "screen_points": {"type": "array", "items": {"type": "string"}},
        "watch_points": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["news_id", "title", "market", "news", "tone", "watch", "narration", "screen_points", "watch_points"],
    "additionalProperties": False,
}


class ReportError(Exception):
    """無法產生合格快報時拋出；排程會以非零狀態結束，不寫入檔案。"""


# ---------- 時間 ----------

def current_slot(now: datetime) -> datetime:
    """取台灣時間的整點（無條件捨去）。"""
    local = now.astimezone(TAIPEI)
    return local.replace(minute=0, second=0, microsecond=0)


def target_slot(now: datetime) -> datetime:
    """這次要產生哪個整點的快報。

    排程在每小時 40 分左右執行，提前寫好「下一個整點」的快報，網頁到整點才顯示。
    若在前半小時執行（例如 App 關閉後補跑），就補產生「目前這個整點」的快報。
    """
    slot = current_slot(now)
    return slot_at(slot + timedelta(hours=1)) if now.astimezone(TAIPEI).minute >= PREPARE_FROM_MINUTE else slot


def iso_utc(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def taipei_label(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, TAIPEI).strftime("%m/%d %H:%M")


# ---------- 資料來源 ----------

def finnhub_get(path: str, params: dict) -> object:
    key = os.environ.get("FINNHUB_API_KEY")
    if not key:
        raise ReportError("缺少環境變數 FINNHUB_API_KEY")
    query = urllib.parse.urlencode({**params, "token": key})
    request = urllib.request.Request(
        f"https://finnhub.io/api/v1/{path}?{query}",
        headers={"User-Agent": "us-market-watch/1.0"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def load_inputs(mock_dir: Path | None, slot: datetime) -> tuple[list[dict], dict]:
    if mock_dir:
        news = json.loads((mock_dir / "news.json").read_text(encoding="utf-8"))
        quotes = json.loads((mock_dir / "quotes.json").read_text(encoding="utf-8"))
        return news, quotes
    news = list(finnhub_get("news", {"category": "general"}))
    day_to = slot.astimezone(timezone.utc).date()
    day_from = day_to - timedelta(days=1)
    for symbol in COMPANY_NEWS_SYMBOLS:
        news += finnhub_get("company-news", {"symbol": symbol, "from": day_from.isoformat(), "to": day_to.isoformat()})
    quotes = {symbol: finnhub_get("quote", {"symbol": symbol}) for symbol, _ in QUOTES}
    return news, quotes


def pick_candidates(news: list[dict], cutoff: datetime, used_urls: set[str],
                    window_hours: int = NEWS_WINDOW_HOURS, limit: int = MAX_CANDIDATES) -> list[dict]:
    end = int(cutoff.timestamp())
    start = end - window_hours * 3600
    fresh = [
        item for item in news
        if start <= item.get("datetime", 0) <= end
        and item.get("url") and item["url"] not in used_urls
        and item.get("headline")
    ]
    fresh.sort(key=lambda item: item["datetime"], reverse=True)
    unique, seen = [], set()
    for item in fresh:  # 同一篇報導常同時出現在多檔個股的新聞裡
        key = (item["url"], item["headline"].strip().lower())
        if key[0] in seen or key[1] in seen:
            continue
        seen.update(key)
        unique.append(item)
    return unique[:limit]


def describe_quotes(quotes: dict, now: datetime) -> list[str]:
    lines = []
    for symbol, label in QUOTES:
        quote = quotes.get(symbol) or {}
        if not quote.get("c"):
            continue
        when = quote.get("t")
        stamp = taipei_label(when) if when else "時間不明"
        age_hours = (now.timestamp() - when) / 3600 if when else None
        status = "盤中" if age_hours is not None and age_hours < 1 else "最近一次報價（非盤中）"
        lines.append(
            f"{label}：{quote['c']:.2f} 美元，漲跌 {quote['d']:+.2f}（{quote['dp']:+.2f}%），"
            f"前收 {quote['pc']:.2f}；報價時間 {stamp}（台灣時間，{status}）"
        )
    return lines


AS_OF: datetime | None = None  # 測試用：--now 指定過去的時間時，行情只看到那個時間為止


def yahoo_chart(symbol: str) -> dict:
    query = urllib.parse.urlencode({"range": "5d" if AS_OF else "1d", "interval": "5m", "includePrePost": "true"})
    request = urllib.request.Request(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{query}",
        headers={"User-Agent": "Mozilla/5.0 (us-market-watch)"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        result = json.load(response)["chart"]["result"][0]
    meta = result["meta"]
    closes = (result.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    last = [(t, c) for t, c in zip(result.get("timestamp") or [], closes) if c]
    if AS_OF:
        return chart_as_of(meta, last)
    return {
        "price": meta.get("regularMarketPrice"),
        "prev": meta.get("previousClose") or meta.get("chartPreviousClose"),
        "time": meta.get("regularMarketTime"),
        "period": meta.get("currentTradingPeriod") or {},
        "last": last[-1] if last else None,  # 含盤前盤後的最後一筆
    }


def chart_as_of(meta: dict, bars: list[tuple]) -> dict:
    """測試用：從近 5 天的 5 分鐘線還原 AS_OF 當時看到的行情。"""
    at = AS_OF.timestamp()
    tz = ZoneInfo(meta.get("exchangeTimezoneName") or "UTC")
    current = meta.get("currentTradingPeriod") or {}
    shift = (AS_OF.astimezone(tz).date() - datetime.fromtimestamp(current["regular"]["start"], tz).date()).days * 86400
    period = {key: {"start": span["start"] + shift, "end": span["end"] + shift} for key, span in current.items()}
    clock = lambda stamp: datetime.fromtimestamp(stamp, tz).strftime("%H:%M")  # noqa: E731
    opens, closes_at = clock(current["regular"]["start"]), clock(current["regular"]["end"])
    all_day = current["regular"]["end"] - current["regular"]["start"] > 20 * 3600
    bars = [(t + 300, c) for t, c in bars if t + 300 <= at]
    regular = [(t, c) for t, c in bars if all_day or opens < clock(t) <= closes_at]
    if not regular:
        return {}
    return {"price": regular[-1][1], "prev": None, "time": int(regular[-1][0]), "period": period, "last": bars[-1]}


def daily_closes(symbol: str) -> tuple[ZoneInfo, dict]:
    """近一個月每個交易日的收盤（畫走勢線用）。"""
    query = urllib.parse.urlencode({"range": "2mo", "interval": "1d"})
    request = urllib.request.Request(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?{query}",
        headers={"User-Agent": "Mozilla/5.0 (us-market-watch)"},
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        result = json.load(response)["chart"]["result"][0]
    fill_closes(symbol, result)
    tz = ZoneInfo(result["meta"].get("exchangeTimezoneName") or "UTC")
    rows = (result.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
    return tz, {datetime.fromtimestamp(stamp, tz).date(): close for stamp, close in zip(result.get("timestamp") or [], rows) if close}


TWSE_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"


def taiwan_closes(symbols: list[str], day: str) -> dict[str, dict]:
    """證交所公布的當日收盤（Yahoo 的台股約慢 20 分鐘，13:45 抓到的還不是收盤價）。day 格式 YYYYMMDD；讀不到回傳空的。"""
    codes = {"tse_t00.tw" if symbol == "^TWII" else f"tse_{symbol.lower()}": symbol for symbol in symbols}
    query = urllib.parse.urlencode({"json": "1", "delay": "0", "ex_ch": "|".join(codes)})
    try:
        request = urllib.request.Request(f"{TWSE_URL}?{query}", headers={"User-Agent": "Mozilla/5.0 (us-market-watch)"})
        with urllib.request.urlopen(request, timeout=15) as response:
            rows = json.load(response).get("msgArray") or []
    except Exception as error:  # noqa: BLE001 - 讀不到就等 Yahoo 的收盤價
        print(f"警告：證交所收盤價讀取失敗（{error}）", file=sys.stderr)
        return {}
    found = {}
    for row in rows:
        symbol = codes.get(f"tse_{row.get('ch', '')}")
        try:
            price, prev = float(row["z"]), float(row["y"])
        except (KeyError, ValueError):  # 還沒有成交價時是「-」
            continue
        if symbol and row.get("d") == day and row.get("t", "") >= "13:30:00" and price > 0 and prev > 0:
            at = datetime.strptime(f"{row['d']} {row['t']}", "%Y%m%d %H:%M:%S").replace(tzinfo=TAIPEI)
            found[symbol] = {"price": price, "prev": prev, "time": int(at.timestamp())}
    return found


def wait_for_market_data(slot: datetime) -> None:
    """等到該有的行情出來再製作：週一早上等美股期貨恢復交易，下午等台股收盤價。最多等到公開前幾分鐘。"""
    local = slot.astimezone(TAIPEI)
    if local.hour == 14 and taiwan_session(slot):
        start, limit = slot - timedelta(minutes=20), slot + timedelta(minutes=5)
        closed = (slot - timedelta(minutes=30)).timestamp()
        ready = lambda: bool(taiwan_closes(["^TWII"], f"{local:%Y%m%d}")) or (yahoo_chart("^TWII").get("time") or 0) >= closed  # noqa: E731
        what = "台股收盤價"
    else:
        return
    while True:
        wait = (start - datetime.now(timezone.utc)).total_seconds()
        if wait > 0:
            print(f"等{what}，{wait / 60:.0f} 分鐘後開始。", flush=True)
            time.sleep(wait)
        try:
            if ready():
                return
        except Exception as error:  # noqa: BLE001
            print(f"警告：確認{what}時讀取失敗（{error}）", file=sys.stderr)
        if datetime.now(timezone.utc) >= limit:
            print(f"警告：等不到{what}，用目前的資料製作。", file=sys.stderr)
            return
        time.sleep(45)


def session_day(symbol: str, timestamp: int, tz: ZoneInfo):
    """這個時間屬於哪個交易日。美股期貨與美元指數從紐約傍晚開始算下一個交易日。"""
    shift = 6 if symbol.endswith("=F") or symbol == "DX-Y.NYB" else 0
    return (datetime.fromtimestamp(timestamp, tz) + timedelta(hours=shift)).date()


INDEX_FUTURES = {"ES=F": ("ES", "CME"), "NQ=F": ("NQ", "CME"), "YM=F": ("YM", "CBT")}


def futures_contract(symbol: str, day) -> str | None:
    """美股指數期貨的當季合約代號（例如 NQH27.CME）。

    Yahoo 的 NQ=F 在 3、6、9、12 月第三個星期五換約；換約後拿新合約的現價去比舊合約的結算價會差好幾 %
    （2026/12/21 那斯達克期貨實際約漲 0.3%，卻算成漲 3.17%）。所以前收一律用同一口合約自己的收盤價。
    """
    if symbol not in INDEX_FUTURES:
        return None
    root, exchange = INDEX_FUTURES[symbol]
    year, month = day.year, day.month
    while True:
        if month % 3 == 0:
            first = date(year, month, 1)
            third_friday = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
            if third_friday > day:  # 到期日當天 Yahoo 就已換成下一口
                return f"{root}{'HMUZ'[month // 3 - 1]}{year % 100:02d}.{exchange}"
        month += 1
        if month > 12:
            year, month = year + 1, 1


def previous_close(symbol: str, market_time: int) -> float | None:
    """自己從歷史資料找「前一個交易日收盤」。

    Yahoo 的 previousClose 有時會落後一個交易日（2026/12/8 台股實際漲 0.23%，卻算成跌 4.85%），不能直接用。
    以日線為準，再用 5 分鐘線確認前一個交易日是哪天；日線還沒更新時改用 5 分鐘線最後一筆。
    兩種資料對不起來就回傳 None（這個市場這次不報漲跌，寧可不講也不要講錯）。
    """
    def closes(span: str, interval: str, source: str = symbol) -> tuple[dict, ZoneInfo]:
        query = urllib.parse.urlencode({"range": span, "interval": interval})
        request = urllib.request.Request(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(source)}?{query}",
            headers={"User-Agent": "Mozilla/5.0 (us-market-watch)"},
        )
        with urllib.request.urlopen(request, timeout=15) as response:
            result = json.load(response)["chart"]["result"][0]
        if interval == "1d" and source not in INDEX_FUTURES and not source.endswith("=F"):
            fill_closes(source, result)
        tz = ZoneInfo(result["meta"].get("exchangeTimezoneName") or "UTC")
        rows = (result.get("indicators", {}).get("quote") or [{}])[0].get("close") or []
        # 日線的時間是交易日當天開盤（期貨是當天零時），不需要位移；5 分鐘線才要換算交易日。
        by_day = {}
        for stamp, close in zip(result.get("timestamp") or [], rows):
            if close:
                day = session_day(symbol, stamp, tz) if interval != "1d" else datetime.fromtimestamp(stamp, tz).date()
                by_day[day] = close
        return by_day, tz

    daily, tz = closes("1mo", "1d")
    today = session_day(symbol, market_time, tz)
    contract = futures_contract(symbol, today)
    if contract:  # 換約週也要和同一口合約比
        try:
            daily, _ = closes("1mo", "1d", contract)
            intraday, _ = closes("5d", "5m", contract)
        except Exception as error:  # noqa: BLE001
            print(f"警告：{symbol} 讀不到當季合約 {contract}（{error}），這次不報漲跌。", file=sys.stderr)
            return None
    else:
        intraday, _ = closes("5d", "5m")
    days = [day for day in {*daily, *intraday} if day < today and day.weekday() < 5 or (symbol == "BTC-USD" and day < today)]
    if not days:
        return None
    last_day = max(days)
    exact, rough = daily.get(last_day), intraday.get(last_day)
    if exact and rough:
        # 期貨的日線是結算價、5 分鐘線是最後成交價，正常就會差一點；現貨指數兩者應該幾乎相同。
        tolerance = 0.015 if symbol in INDEX_FUTURES else 0.03 if symbol.endswith("=F") else 0.01
        return exact if abs(exact / rough - 1) < tolerance else None
    return exact or rough


def load_world(mock_dir: Path | None) -> dict:
    """抓全球行情；個別代號失敗就略過，不影響快報。"""
    if mock_dir:
        path = mock_dir / "world.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    world = {}
    for _, symbol, _ in WORLD:
        try:
            quote = yahoo_chart(symbol)
            if quote.get("time"):
                stale, quote["prev"] = quote["prev"], previous_close(symbol, quote["time"])
                if quote["prev"] is None:
                    print(f"警告：{symbol} 前一交易日收盤對不起來，這次不報漲跌。", file=sys.stderr)
                elif stale and abs(stale / quote["prev"] - 1) > 0.002:
                    print(f"注意：{symbol} 的前收 Yahoo 給 {stale:.2f}，改用 {quote['prev']:.2f}。", file=sys.stderr)
            world[symbol] = quote
        except Exception as error:  # noqa: BLE001 - 單一行情失敗不應中斷
            print(f"警告：{symbol} 行情讀取失敗（{error}）", file=sys.stderr)
    return world


# ── 交易日曆：美股休市日（週末、美國假日）只在其他市場交易時段每小時更新，外加每天一則 ──
US_CALENDAR = "XNYS"
OTHER_CALENDARS = ["XTAI", "XTKS", "XKRX", "XHKG", "XSHG", "XLON", "XETR"]  # 台、日、韓、港、陸、英、德
DAILY_HOUR = 9               # 美股休市日固定在台灣時間這個整點發一則
DAILY_NEWS_WINDOW_HOURS = 24  # 休市日那一則的新聞範圍放寬，避免週末找不到新聞
WEEKEND_NEWS_WINDOW_HOURS = 60  # 週一早上「週末重點」涵蓋整個週末
ARCHIVE_FILE = ROOT / "data" / "archive.json"  # 重點時段快報多留幾天，給週日的一週回顧長影片用
KEEP_ARCHIVE_DAYS = 10
_calendars: dict = {}


def calendar(code: str):
    if code not in _calendars:
        import exchange_calendars
        _calendars[code] = exchange_calendars.get_calendar(code)
    return _calendars[code]


def us_trading_day(slot: datetime) -> bool:
    """以紐約日期判斷：那一天美股有沒有開盤（台灣時間約當天下午到隔天中午）。"""
    return calendar(US_CALENDAR).is_session(slot.astimezone(NEW_YORK).date().isoformat())


def other_markets_open(slot: datetime) -> list[str]:
    """整點前一小時內（含整點）有在交易的非美股市場；收盤後的第一個整點也算，方便做收盤整理。"""
    import pandas as pd

    moment = pd.Timestamp(slot.astimezone(timezone.utc))
    open_codes = []
    day = slot.astimezone(TAIPEI).date()
    for code in OTHER_CALENDARS:
        try:
            cal = calendar(code)
            sessions = cal.sessions_in_range(pd.Timestamp(day - timedelta(days=1)), pd.Timestamp(day + timedelta(days=1)))
        except Exception as error:  # noqa: BLE001 - 某個市場的日曆還沒更新到今年，就只看其他市場
            print(f"警告：{code} 交易日曆無法使用（{str(error)[:80]}），略過這個市場。", file=sys.stderr)
            continue
        for session in sessions:
            if code == "XTAI" and session.date().isoformat() in TAIWAN_EXTRA_CLOSED:
                continue
            if cal.session_open(session) <= moment and cal.session_close(session) > moment - pd.Timedelta(hours=1):
                open_codes.append(code)
                break
    return open_codes


def slot_plan(slot: datetime) -> str | None:
    """這個時段要不要做快報：每日三報（slots.key_series）才做，其他整點只更新行情，回傳 None。

    美股開盤前那一則只在今晚美股有開盤時做；下午 14:00 只在台股有開盤時做；
    早上只要美股或其他主要市場有交易就做。
    週一早上固定一則。日曆套件出問題時一律照常產生，不讓快報中斷。
    """
    if not key_series(slot):
        return None
    local = slot.astimezone(TAIPEI)
    if (local.weekday() == 0 and local.hour == MORNING_HOUR) or is_sunday_short(slot):
        return "hourly"
    if local.hour == AFTERNOON_HOUR and not taiwan_session(slot):
        return None  # 台股休市沒有收盤可講，日股、陸股這時也還沒收盤（使用者 2026-12-25 決定不做）
    try:
        if us_trading_day(slot) or (not is_us_open_slot(slot) and other_markets_open(slot)):
            return "hourly"
    except Exception as error:  # noqa: BLE001 - 日曆失效時寧可多做，不要漏做
        print(f"警告：交易日曆讀取失敗（{error}），照常產生快報。", file=sys.stderr)
        return "hourly"
    return None


# 一般整點輪流用不同單元，避免每小時都是同一套「盤勢→新聞→觀察」。重點時段（slots.key_series）不套用。
THEMES = {
    "盤中快訊": "聚焦現在正在交易、變動最大的市場：誰漲最多、誰跌最多、和一小時前比有什麼變化。新聞選最新發生、正在影響盤面的事。",
    "個股焦點": "以一檔個股為主角：從「大型股當日漲跌」或新聞中挑漲跌最大、且有原因可講的一檔，說明漲跌幅、原因，以及對台灣供應鏈或相關產業的意義。news 與 narration.news 都以這檔個股為主。",
    "數字看盤": "挑出這段期間最關鍵的一個數字（優先選交易中的市場或資金動向，例如殖利率、VIX、油價、匯率、交易中的指數或期貨），把它講透：這個數字代表什麼、和資料中其他市場的關係、為什麼重要。title 以這個數字開頭。",
    "資金動向": "以「資金動向」資料為主：美債殖利率、美元指數、新台幣匯率、黃金、原油、比特幣、VIX，說明資金往哪裡去、反映什麼市場情緒；股市只簡短帶過。",
    "台股連動": "從台灣投資人的角度：台積電 ADR、費城半導體、美股期貨與新台幣匯率，對台股今天走勢代表什麼；台股交易中就講台股盤中表現與相關族群。",
    "今晚行事曆": "預告今晚到明天凌晨（台灣時間）的重要事件：經濟數據、財報、央行官員談話、美股開盤，說出資料中有的時間，以及市場在看什麼。資料沒有明確時間就用「今晚」「明天」，不要自己編時間。",
    "盤前焦點": "美股盤前：期貨、盤前 ETF，以及「美股大型股盤前漲跌」中變動最大的個股與原因，預告今晚開盤可能的焦點。",
}
HOUR_THEMES = {  # 台灣時間整點 → 單元（以冬令時間為準；夏令時遇到重點時段自動讓位）
    0: "盤中快訊", 1: "個股焦點", 2: "數字看盤", 3: "資金動向", 4: "盤中快訊", 5: "個股焦點", 6: "數字看盤",
    8: "台股連動", 9: "盤中快訊", 10: "資金動向", 11: "數字看盤", 12: "台股連動", 13: "盤中快訊",
    15: "今晚行事曆", 16: "盤中快訊", 17: "數字看盤", 18: "今晚行事曆", 19: "盤前焦點", 20: "資金動向",
    21: "盤前焦點", 22: "盤中快訊", 23: "盤中快訊",
}
NEEDS_US_SESSION = {"盤中快訊", "盤前焦點"}


def theme_for(slot: datetime) -> str | None:
    """一般整點的單元；重點時段與美股休市日每天那一則回傳 None（維持原本寫法）。"""
    if key_series(slot):
        return None
    theme = HOUR_THEMES.get(slot.astimezone(TAIPEI).hour)
    if theme in NEEDS_US_SESSION and session_focus(slot).startswith(("週末", "美股今天休市")):
        theme = "數字看盤" if theme == "盤中快訊" else "資金動向"
    return theme


def premarket_lines(limit: int = 8) -> list[str]:
    """盤前焦點用：美股大型股的盤前價格（Yahoo，含盤前盤後）與前收比較，取變動最大的幾檔。"""
    try:
        from update_market import SHARES
    except Exception:  # noqa: BLE001
        return []
    rows = []
    for code, name, _, yahoo in SHARES:
        try:
            quote = yahoo_chart(yahoo)
        except Exception:  # noqa: BLE001
            continue
        last, base = quote.get("last"), quote.get("price")
        if not (last and base):
            continue
        change = (last[1] / base - 1) * 100
        rows.append((abs(change), f"{name}（{code}）：盤前 {last[1]:.2f} 美元，較前收 {base:.2f} {change:+.2f}%；"
                                  f"報價時間 {taipei_label(int(last[0]))}（台灣時間）"))
    rows.sort(reverse=True)
    return ["### 美股大型股盤前漲跌（盤前焦點用）", *[text for _, text in rows[:limit]]] if rows else []


def theme_note(slot: datetime) -> str:
    theme = theme_for(slot)
    if not theme:
        return ""
    return (f"【本時段單元：{theme}】{THEMES[theme]}"
            "單元決定這一則的主角與角度；market、news、watch 與旁白都要配合單元，不要寫成一般的盤勢總覽。"
            "注意：已收盤或未開盤市場的行情數字（例如美股收盤後的指數與大型股當日漲跌）只能寫在 title 與文字欄，"
            "narration 各段一律不能念出這些數字；旁白改講交易中的市場、資金動向，或新聞裡的其他資訊（原因、影響、時間）。")


def session_focus(slot: datetime) -> str:
    """依整點（換算成紐約時間，自動處理夏令時間）決定本時段要講哪些市場。"""
    ny = slot.astimezone(NEW_YORK)
    minutes = ny.hour * 60 + ny.minute
    tw = slot.astimezone(TAIPEI)
    tw_hour = tw.hour
    # 週末：美股週五收盤後到美股期貨週日晚間（約台灣週一 07 點）重新開盤前。
    if (tw.weekday() == 5 and tw_hour >= 7) or tw.weekday() == 6 or (tw.weekday() == 0 and tw_hour < 7):
        if is_sunday_short(slot):
            return "週日早上：全球股市與美股期貨都休市。這支是下週預告，不是盤勢回顧，只講下週最重要的一件事。"
        return "週末休市：全球股市與美股期貨休市，回顧上週美股收盤並說明本週焦點。"
    if tw.weekday() == 0 and tw_hour < 12:  # 紐約還是週日：期貨剛恢復交易，不是美國假日
        return ("週一早上：美股期貨剛恢復交易、台股與亞股準備開盤或剛開盤。以上週五美股收盤為主（台股今天才第一次反應）；期貨波動大或週末有重大事件時才以它們為主；"
                "美股今晚才開盤，不要寫「美股今天休市」。")
    try:
        us_open = us_trading_day(slot)
    except Exception:  # noqa: BLE001
        us_open = True
    if not us_open:
        return ("美股今天休市（美國假日）：以有開盤的台股、亞股或歐股為主，"
                "並回顧美股前一個交易日收盤；休市日不要描述美股盤中走勢。")
    if ny.weekday() < 5 and 9 * 60 + 30 <= minutes < 16 * 60:
        return "美股盤中：以美股四大指數為主，可簡短帶到期貨或歐股收盤。"
    if ny.weekday() < 5 and 4 * 60 <= minutes < 9 * 60 + 30:
        return "美股盤前：以美股期貨、盤前 ETF 為主，並帶到歐股盤中表現。"
    if 7 <= tw_hour < 15:
        return "亞洲時段：以台股、日韓、港陸股市為主，加上美股期貨（近 23 小時交易）與前一晚美股收盤。"
    if 15 <= tw_hour:
        return "歐洲開盤時段：以歐股開盤與亞股收盤為主，加上美股期貨。"
    return "美股盤後與夜盤：以美股收盤、盤後價格與期貨為主。"


def describe_world(world: dict, now: datetime) -> list[str]:
    lines, group_now = [], None
    now_ts = now.timestamp()
    for group, symbol, label in WORLD:
        quote = world.get(symbol) or {}
        regular = (quote.get("period") or {}).get("regular") or {}
        if group == "美股盤前盤後":
            # 只在盤前、盤後時段列出 ETF 延長交易價格（夜盤沒有公開報價）。
            period = quote.get("period") or {}
            last = quote.get("last")
            session = None
            for key, name in (("pre", "盤前"), ("post", "盤後")):
                span = period.get(key) or {}
                if span.get("start", 0) <= now_ts < span.get("end", 0):
                    session = name
            if not (session and last and quote.get("price")):
                continue
            # 盤前與盤後都和「最近一次正式收盤」比。盤前若用 previousClose 會多算前一天的漲跌。
            base = quote["price"]
            if not base:
                continue
            price, change = last[1], last[1] - base
            text = (f"{label}：{session} {price:.2f} 美元，較{'收盤' if session == '盤後' else '前收'} {base:.2f} "
                    f"{'上漲' if change >= 0 else '下跌'} {abs(change):.2f}（{abs(change) / base * 100:.2f}%）；"
                    f"報價時間 {taipei_label(int(last[0]))}（台灣時間）")
        else:
            price, prev = quote.get("price"), quote.get("prev")
            if not price or not prev:
                continue
            if regular.get("start", 0) <= now_ts < regular.get("end", 0):
                status = "交易中"
            elif now_ts >= regular.get("end", 0):
                status = "今日已收盤"
            else:
                status = "尚未開盤（數字為上一個交易日收盤）"
            change = price - prev
            text = (f"{label}：{price:.2f}，{'上漲' if change >= 0 else '下跌'} {abs(change):.2f}"
                    f"（{abs(change) / prev * 100:.2f}%），前收 {prev:.2f}；{status}；"
                    f"報價時間 {taipei_label(quote['time']) if quote.get('time') else '不明'}（台灣時間）")
        if group != group_now:
            lines.append(f"### {group}")
            group_now = group
        lines.append(text)
    return lines


# ---------- Claude ----------

def clip(text: str | None) -> str:
    text = (text or "").strip()
    return text if len(text) <= SUMMARY_CHARS else text[:SUMMARY_CHARS] + "⋯"


def is_long_form(slot: datetime) -> bool:
    """重點時段（見 scripts/slots.py，依夏令／冬令調整）與美股休市日每天那一則做重點版。"""
    if key_series(slot):
        return True
    try:
        return slot_plan(slot) == "daily"
    except Exception:  # noqa: BLE001
        return False


def narration_range(slot: datetime) -> tuple[int, int]:
    return NARRATION_CHARS_LONG if is_long_form(slot) else NARRATION_CHARS


KEY_BRIEFS = {  # 重點時段 → 這一支要講的那一件事
    "美股收盤與台股開盤前重點": "昨晚美股最重要的一件事，以及它對今天台股（台積電、半導體、相關族群或新台幣）的意義。",
    "週末重點與台股開盤前重點": "週末最重要的一件消息，以及它對今天台股開盤的意義；不要寫成美股昨晚收盤。",
    "美股收盤重點": "昨晚美股收盤最重要的一件事與原因。今天台股不開盤，不要講台股開盤或今天台股怎麼走。",
    "台股收盤與美股期貨": "今天台股收盤最重要的一件事：漲跌多少、資料裡有的原因是什麼，以及今晚美股要看哪一個訊號。",
    "週末重點": "週末最重要的一件消息，以及它對本週市場的意義；不要寫成美股昨晚收盤。",
    "亞股盤勢與美股期貨": "今天亞股或美股期貨最重要的一件事與原因，以及今晚美股要看哪一個訊號。",
    "今日焦點": "今天最值得講的一個故事：一家公司、一個產業或一個事件，說清楚發生什麼事、為什麼重要、和台灣投資人或供應鏈有什麼關係。不要寫成盤勢總覽。",
    "美股開盤前重點": "今晚美股開盤前最需要知道的一件事，以及明天台股可以觀察什麼。",
}


def needs_taiwan_angle(slot: datetime) -> bool:
    """重點時段要從台股影響切入；台股當天休市就不硬講。"""
    return key_series(slot) is not None and taiwan_session(slot)


def key_note(slot: datetime) -> str:
    """重點版（上傳 YouTube 的那幾支）的寫法：一支只講一件事，從台股影響切入。"""
    brief = KEY_BRIEFS.get(key_series(slot) or "", "過去一天最重要的一件事與它的影響。")
    note = (f"【這一支只講一件事】{brief}"
            "先從候選新聞與資料最後的「前幾小時的快報重點」裡選出最重要的一件，整支影片都圍繞它，其他消息一律不提。"
            "title（20 字以內）：像在回答觀眾「這跟我有什麼關係」，把最重要的事實和影響放在一起，可以用問句"
            "（例如「費半大漲 4.49% 台積電跟得上嗎」「台股為什麼重挫 4.75%」）；不要只堆兩個數字，也不要誇大或預言漲跌。"
            "market：一兩句說這件事反映在市場上的漲跌幅，最多講兩個市場，只念百分比，不念點位或價格。"
            "news：說清楚發生什麼事、為什麼，標明消息來源；原因只能用資料裡有的，資料沒寫原因就不要猜。"
            "watch：只講一個接下來最該看的訊號，以及不同結果代表什麼；資料有明確時間才說時間。")
    if needs_taiwan_angle(slot):
        note += ("title 或 market 的第一句要直接提到台股、台積電、台灣供應鏈或新台幣，讓台灣觀眾馬上知道和自己的關係。"
                 "對台股的影響要用資料裡的事實連起來（例如台股、費半的漲跌幅，或同產業的關係），"
                 "用「可以觀察」「市場會關注」這類說法，不要斷言台股會漲或會跌。")
    elif key_series(slot):
        note += "台股今天休市，不要描述台股今天的走勢。"
    try:
        if slot.astimezone(TAIPEI).hour >= 14 and not us_trading_day(slot):
            note += "今晚美股休市（美國假日），不要說今晚美股開盤或請觀眾看今晚美股，改講下一個要看的訊號。"
    except Exception:  # noqa: BLE001
        pass
    return note


def length_note(slot: datetime) -> str:
    long_form = is_long_form(slot)
    targets = PART_TARGETS["long" if long_form else "normal"]
    total = (sum(low for low, _ in targets.values()), sum(high for _, high in targets.values()))
    parts = "、".join(f"{part} {low}～{high} 字" for part, (low, high) in targets.items())
    series = key_series(slot)
    theme = f"本則是每日重點時段「{series}」，會上傳 YouTube。" if series else ""
    note = (f"{theme}【旁白長度】{'重點版，約 45 秒' if long_form else '一般版，約 45 秒'}。"
            f"各段目標：{parts}，四段合計約 {total[0]}～{total[1]} 字。"
            "字數以字元計算：中文字、標點、空格、數字與英文字母每個都算一字（例如 38556.98 算 8 字）。"
            "寧可短一點也不要超過，內容寫不下就刪掉次要的細節。")
    if not long_form:
        note += ("一般版的旁白只講現在正在交易的市場：行情資料中標示「交易中」的指數與期貨。"
                 "標示「今日已收盤」「尚未開盤」或「非盤中」的收盤行情不要念，收盤行情留給重點版講。"
                 "如果目前沒有任何市場在交易，market 用一兩句帶過即可（例如美股休市、期貨暫停交易），"
                 "篇幅留給新聞與觀察重點。這條只限旁白；網頁文字欄位 market 照常寫。")
    if long_form:
        note += key_note(slot)
    return note


def stock_mover_lines(limit: int = 8) -> list[str]:
    """重點版的個股焦點用：美國大型股最近一個交易日漲跌最大的幾檔（data/market.json）。"""
    try:
        market = json.loads((ROOT / "data" / "market.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    movers = sorted(market.get("stocks", []), key=lambda row: abs(row[5]), reverse=True)[:limit]
    if not movers:
        return []
    return [f"### 大型股當日漲跌（{market.get('label', '')}，個股焦點用）",
            *[f"{name}（{code}）：{price:.2f} 美元，當日 {day:+.2f}%" for code, name, price, _, _, day in movers]]


def recap_lines(slot: datetime, reports: list[dict]) -> list[str]:
    """重點版要彙整的前幾小時快報：上一個重點時段（含）之後到這個整點之前；休市日那則看前 24 小時。"""
    start = previous_key_slot(slot) if key_series(slot) else None
    start = start or slot - timedelta(hours=24)
    picked = [r for r in reports if start.isoformat() <= r["slot"] < slot.isoformat()]
    picked = sorted(picked, key=lambda r: r["slot"])[-RECAP_MAX_REPORTS:]
    if not picked:
        return []
    lines = [f"### 前幾小時的快報重點（{start.astimezone(TAIPEI):%m/%d %H:%M} 起，從中挑最重要的一件）"]
    for report in picked:
        at = datetime.fromisoformat(report["slot"]).astimezone(TAIPEI)
        lines.append(f"{at:%m/%d %H:%M}｜{report.get('title', '')}｜新聞（{report.get('source', '')}）：{report.get('news', '')}"
                     f"｜觀察：{report.get('watch', '')}")
    return lines


RECENT_FOR_DEDUP = 3          # 一般整點要避開前幾則快報的主題
TITLE_SIMILARITY_MAX = 0.5    # 標題字元重疊比例超過這個值就視為重複
_recent_reports: list[dict] = []


def set_recent_reports(slot: datetime, reports: list[dict]) -> None:
    """記下這個整點之前最近幾則快報，給提示詞與重複檢查用。"""
    global _recent_reports
    earlier = sorted([r for r in reports if r["slot"] < slot.isoformat()], key=lambda r: r["slot"], reverse=True)
    if is_long_form(slot):  # 重點版只和前幾支重點版比（YouTube 上看得到的那幾支）
        earlier = [r for r in earlier if key_series(datetime.fromisoformat(r["slot"]))]
    _recent_reports = earlier[:RECENT_FOR_DEDUP]


def recent_note(slot: datetime) -> str:
    if not _recent_reports:
        return ""
    lines = [f"## {'前幾支上傳 YouTube 的影片' if is_long_form(slot) else '前幾小時已發布的快報'}（這一則不要重複）"]
    for report in _recent_reports:
        at = datetime.fromisoformat(report["slot"]).astimezone(TAIPEI)
        lines.append(f"{at:%H:%M}｜標題：{report.get('title', '')}｜新聞：{report.get('news', '')}")
    lines.append("規則：主角新聞與標題不能和上面相同或只是換句話說。同一件事只有在出現新發展（新數字、新的市場反應、新的消息）"
                 "時才能再講，而且要直接講新進展，不要重述舊內容；否則換一則新聞或換一個角度（依本時段單元）。")
    return "\n".join(lines) + "\n\n"


def bigrams(text: str) -> set[str]:
    text = re.sub(r"[\s，、。：；！？「」（）%.\d]", "", text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def title_too_similar(title: str) -> str | None:
    mine = bigrams(title)
    for report in _recent_reports:
        other = bigrams(report.get("title", ""))
        if mine and other and len(mine & other) / len(mine | other) > TITLE_SIMILARITY_MAX:
            return report.get("title", "")
    return None


def build_prompt(slot: datetime, now: datetime, candidates: list[dict], quote_lines: list[str]) -> str:
    news_lines = []
    for index, item in enumerate(candidates):
        news_lines.append(
            f"[{index}] {item.get('source', '未知來源')}｜{taipei_label(item['datetime'])}（台灣時間）\n"
            f"標題：{item['headline']}\n摘要：{clip(item.get('summary')) or '（無摘要）'}"
        )
    return (
        f"本則快報的整點：{slot.strftime('%Y/%m/%d %H:%M')}（台灣時間）\n"
        f"資料截至：{now.astimezone(TAIPEI).strftime('%Y/%m/%d %H:%M')}（台灣時間），快報會在整點發布\n"
        f"{length_note(slot)}\n{theme_note(slot)}\n\n"
        f"{recent_note(slot)}"
        "## 行情\n" + ("\n".join(quote_lines) or "（無報價資料）") +
        "\n\n## 候選新聞（編號在方括號內）\n" + "\n\n".join(news_lines)
    )


def ask_claude(prompt: str, feedback: str | None) -> dict:
    import anthropic  # 只在真正呼叫時載入，模擬測試不需要安裝

    content = prompt if not feedback else f"{prompt}\n\n## 上一版未通過檢查，請修正\n{feedback}"
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=12000,  # 含思考過程；只依實際用量計費，上限高一點避免輸出被截斷
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        # 模型婉拒時由伺服器自動改用合適的模型重試。
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise ReportError("Claude 婉拒產生這則快報")
    if response.stop_reason == "max_tokens":
        raise ReportError("Claude 輸出被截斷")
    text = "".join(block.text for block in response.content if block.type == "text")
    return json.loads(text)


def load_mock_answer(mock_dir: Path) -> dict:
    return json.loads((mock_dir / "claude_answer.json").read_text(encoding="utf-8"))


# ---------- 檢查 ----------

# 指數或產品名稱裡的固定數字（如「標普 500」「那斯達克 100」「24 小時」），不算引用數據。
ALWAYS_ALLOWED = {"500", "100", "30", "24"}
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


# 「2 個」「3 項」「第 2 則」這類計數不是行情數字，檢查時略過（只限 1～12 的整數）。
COUNTS = re.compile(r"(?<![\d.,])(?:[1-9]|1[0-2])\s?(?=個|項|則|件|檔|家|大|種|點(?![\d])|週|天|日|月|年)")
FORM_NAMES = re.compile(r"(?<![A-Za-z0-9])(?:10-[QK]|8-K|20-F|6-K|S-1|13F)(?![A-Za-z0-9])", re.IGNORECASE)


def numbers_in(text: str) -> set[str]:
    found = set()
    text = FORM_NAMES.sub(" ", text)  # 申報文件名稱（例如 10-Q）裡的數字不是行情數字
    text = COUNTS.sub(" ", text)
    for match in NUMBER.findall(text):
        value = match.replace(",", "")
        found.add(value)
        if "." in value:
            found.add(value.rstrip("0").rstrip("."))
    return found


def closed_numbers(quote_lines: list[str], other_text: str) -> set[str]:
    """只出現在已收盤、未開盤或非盤中行情裡的數字（含小數）；一般版旁白不念這些。"""
    open_lines = [line for line in quote_lines if "交易中" in line]
    closed_lines = [line for line in quote_lines if line not in open_lines and not line.startswith(("【", "#"))]
    closed = {n for n in numbers_in("\n".join(closed_lines)) if "." in n}
    return closed - numbers_in("\n".join(open_lines)) - numbers_in(other_text)


def validate(answer: dict, candidates: list[dict], source_text: str,
             chars: tuple[int, int] = NARRATION_CHARS, long_form: bool = False,
             closed: set[str] | None = None, taiwan_angle: bool = False) -> list[str]:
    problems = []
    news_id = answer.get("news_id")
    if not isinstance(news_id, int) or not 0 <= news_id < len(candidates):
        problems.append(f"news_id {news_id!r} 不在候選新聞編號範圍內")
    if answer.get("tone") not in TONES:
        problems.append(f"tone 必須是 {TONES} 之一")
    narration = answer.get("narration") if isinstance(answer.get("narration"), dict) else {}
    texts = {field: answer.get(field, "") for field in ("title", "market", "news", "watch")}
    texts.update({f"narration.{part}": narration.get(part, "") for part in NARRATION_PARTS})
    allowed = numbers_in(source_text) | ALWAYS_ALLOWED
    for field, text in texts.items():
        if not isinstance(text, str) or not text.strip():
            problems.append(f"{field} 是空的")
            continue
        for number in numbers_in(text):
            if number not in allowed:
                problems.append(f"{field} 中的數字「{number}」在原始資料裡找不到")
        if field == "watch" or field.startswith("narration."):
            for word in BANNED_WORDS:
                if word in text:
                    problems.append(f"{field} 出現買賣建議用語「{word}」，請改成只描述市場")
    # 旁白不重複：標題會在開場念出來，同一個數值（含小數點或 % 的數字）在標題與旁白中只能出現一次。
    spoken = [("title", answer.get("title", ""))] + [(f"narration.{part}", narration.get(part, "")) for part in NARRATION_PARTS]
    first_seen = {}
    for field, text in spoken:
        if not isinstance(text, str):
            continue
        for number in re.findall(r"\d[\d,]*\.\d+%?|\d+%", text):
            if number in first_seen and first_seen[number] != field:
                problems.append(f"{field} 重複了 {first_seen[number]} 已念過的「{number}」，旁白請講新的資訊")
            first_seen.setdefault(number, field)
    total = sum(len(narration.get(part, "")) for part in NARRATION_PARTS)
    if total > chars[1]:
        counts = "、".join(f"{part} {len(narration.get(part, ''))} 字" for part in NARRATION_PARTS)
        problems.append(f"旁白共 {total} 字（{counts}），超過上限 {chars[1]} 字，請刪減至少 {total - chars[1] + 20} 字，"
                        "優先刪次要的細節，其他內容維持不變")
    elif total < chars[0]:
        problems.append(f"旁白共 {total} 字，少於下限 {chars[0]} 字，請補充至少 {chars[0] - total + 20} 字的新資訊")
    if closed and not long_form:
        for part in NARRATION_PARTS:
            spoken_closed = sorted(numbers_in(narration.get(part, "")) & closed)
            if spoken_closed:
                problems.append(f"一般版的 narration.{part} 念了已收盤或未開盤市場的行情（{'、'.join(spoken_closed)}），"
                                "收盤行情留給重點版，旁白只講交易中的市場")
    similar = title_too_similar(answer.get("title", ""))
    if similar:
        problems.append(f"title 和前面的「{similar}」太像，請換一則新聞或換一個角度，標題要明顯不同")
    if long_form and len(answer.get("title", "")) > TITLE_MAX_KEY:
        problems.append(f"title 有 {len(answer['title'])} 字，不可超過 {TITLE_MAX_KEY} 字")
    if taiwan_angle and not any(w in f"{answer.get('title', '')}{narration.get('market', '')}" for w in TAIWAN_WORDS):
        problems.append("title 或 narration.market 要提到台股、台積電、台灣供應鏈或新台幣，讓台灣觀眾知道和自己的關係")
    if long_form:
        for field, part in (("screen_points", "news"), ("watch_points", "watch")):
            points = answer.get(field) if isinstance(answer.get(field), list) else []
            fewest = 1 if field == "watch_points" else 2  # 觀察重點只講一個訊號，一條也可以
            if not fewest <= len(points) <= 3:
                problems.append(f"重點版的 {field} 要有 {fewest} 到 3 條（目前 {len(points)} 條），對應旁白 {part} 講到的每個重點")
            for index, point in enumerate(points):
                if not isinstance(point, str) or not point.strip():
                    problems.append(f"{field} 第 {index + 1} 條是空的")
                elif len(point) > SCREEN_POINT_MAX:
                    problems.append(f"{field} 第 {index + 1} 條有 {len(point)} 字，不可超過 {SCREEN_POINT_MAX} 字")
                else:
                    for number in numbers_in(point):
                        if number not in allowed:
                            problems.append(f"{field} 第 {index + 1} 條的數字「{number}」在原始資料裡找不到")
        if len(narration.get("market", "")) > LONG_MARKET_MAX:
            problems.append(f"重點版的 narration.market 不可超過 {LONG_MARKET_MAX} 字，只念重點漲跌幅，篇幅移到 news 與 watch")
        levels = re.findall(r"\d[\d,]*\.\d+(?!\d|%)", narration.get("market", ""))
        if levels:
            problems.append(f"重點版的 narration.market 只念漲跌幅（%），不要念點位或價格：{'、'.join(levels)}")
        for part, minimum in LONG_PART_MIN.items():
            if len(narration.get(part, "")) < minimum:
                problems.append(f"重點版的 narration.{part} 至少要 {minimum} 字")
    return problems


# ---------- 主程式 ----------

def read_reports() -> dict:
    if REPORTS_FILE.exists():
        return json.loads(REPORTS_FILE.read_text(encoding="utf-8"))
    return {"updatedAt": None, "reports": []}


def write_reports(data: dict) -> None:
    temp = REPORTS_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(REPORTS_FILE)


def load_env_file() -> None:
    """讀取專案根目錄的 .env（KEY=VALUE），不覆蓋已設定的環境變數。.env 不可提交到 git。"""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def build_report(slot: datetime, candidates: list[dict], quote_lines: list[str], answer: dict) -> tuple[dict | None, list[str]]:
    """檢查 Claude 的回答；通過就回傳快報，否則回傳問題清單。"""
    news_id = answer.get("news_id")
    chosen = candidates[news_id] if isinstance(news_id, int) and 0 <= news_id < len(candidates) else None
    source_text = "\n".join(quote_lines) + "\n" + (
        f"{chosen['headline']}\n{clip(chosen.get('summary'))}\n{taipei_label(chosen['datetime'])}" if chosen else ""
    ) + "\n" + slot.strftime("%m/%d %H:%M %Y") + f" {slot.month}/{slot.day} {slot.hour} {slot.hour % 12 or 12}"
    news_text = f"{chosen['headline']}\n{clip(chosen.get('summary'))}" if chosen else ""
    problems = validate(answer, candidates, source_text, narration_range(slot), is_long_form(slot),
                        closed_numbers(quote_lines, news_text), needs_taiwan_angle(slot))
    if problems:
        return None, problems
    return {
        "slot": slot.isoformat(),
        "published": iso_utc(chosen["datetime"]),
        "approx": False,
        "source": chosen.get("source") or "Finnhub",
        "url": chosen["url"],
        "title": answer["title"].strip(),
        "market": answer["market"].strip(),
        "news": answer["news"].strip(),
        "tone": answer["tone"],
        "watch": answer["watch"].strip(),
        "narration": {part: answer["narration"][part].strip() for part in NARRATION_PARTS},
        **({"theme": theme_for(slot)} if theme_for(slot) else {}),
        **({"screenPoints": [p.strip() for p in answer.get("screen_points") or []]}
           if is_long_form(slot) and answer.get("screen_points") else {}),
        **({"watchPoints": [p.strip() for p in answer.get("watch_points") or []]}
           if is_long_form(slot) and answer.get("watch_points") else {}),
    }, []


def save_report(report: dict, now: datetime, dry_run: bool, make_video: bool = True) -> None:
    data = read_reports()
    others = [item for item in data["reports"] if item["slot"] != report["slot"]]
    reports = sorted([report, *others], key=lambda item: item["slot"], reverse=True)[:KEEP_REPORTS]
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if dry_run:
        print("（--dry-run：未寫入檔案）")
        return
    write_reports({"updatedAt": now.astimezone(TAIPEI).replace(microsecond=0).isoformat(), "reports": reports})
    print(f"已寫入 {REPORTS_FILE.relative_to(ROOT)}，共 {len(reports)} 則。")
    archive_report(report)
    if make_video:
        render_video(report["slot"])


def archive_report(report: dict) -> None:
    """重點時段的快報另存到 data/archive.json，保留 KEEP_ARCHIVE_DAYS 天（reports.json 只留兩天）。"""
    slot = datetime.fromisoformat(report["slot"])
    if not key_series(slot):
        return
    try:
        items = json.loads(ARCHIVE_FILE.read_text(encoding="utf-8"))["reports"] if ARCHIVE_FILE.exists() else []
    except Exception:  # noqa: BLE001
        items = []
    keep = {k: report[k] for k in ("slot", "title", "market", "news", "source", "watch") if k in report}
    keep["series"] = key_series(slot)
    cutoff = (slot - timedelta(days=KEEP_ARCHIVE_DAYS)).isoformat()
    items = sorted([keep, *[i for i in items if i["slot"] != keep["slot"] and i["slot"] >= cutoff]],
                   key=lambda i: i["slot"], reverse=True)
    ARCHIVE_FILE.write_text(json.dumps({"reports": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def update_market() -> None:
    """執行 scripts/update_market.py；失敗只印警告，不影響快報。"""
    try:
        result = subprocess.run([sys.executable, str(ROOT / "scripts" / "update_market.py")],
                                capture_output=True, text=True, timeout=180)
        lines = (result.stdout if result.returncode == 0 else result.stderr).strip().splitlines()
        print(lines[-1] if lines else "行情更新：沒有輸出", file=sys.stderr)
    except subprocess.TimeoutExpired:
        print("行情更新：超過 3 分鐘未完成，略過。", file=sys.stderr)


def upload_youtube(slot: str) -> None:
    """重點時段的影片上傳 YouTube（預約整點公開），其他整點由 upload_youtube.py 略過；尚未授權或失敗都不影響快報。"""
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "upload_youtube.py"), "--auto", "--slot", slot[:13]],
            capture_output=True, text=True, timeout=600,
        )
    except subprocess.TimeoutExpired:
        print("YouTube：上傳超過 10 分鐘未完成，略過。")
        return
    lines = (result.stdout if result.returncode == 0 else result.stderr or result.stdout).strip().splitlines()
    # 封面結果和警告也印出來，排程紀錄才查得到封面有沒有設上
    for line in lines[:-1]:
        if "封面" in line:
            print(line)
    print(lines[-1] if lines else "YouTube：沒有輸出")


def render_video(slot: str) -> None:
    """快報寫入後接著做短影音。影片失敗不影響快報（網頁會改用文字播放）。"""
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "make_video.py"), "--slot", slot[:13], "--force"],
            capture_output=True, text=True, timeout=600,
        )
    except subprocess.TimeoutExpired:
        print("短影音：超過 10 分鐘未完成，略過（快報已寫入）。")
        return
    if result.returncode == 0:
        for line in result.stderr.splitlines():
            if line.startswith(("旁白", "警告")):  # 用了哪個聲音、音量多少，留在執行紀錄裡
                print(line)
        print("短影音：" + result.stdout.strip().splitlines()[-1])
        upload_youtube(slot)
    else:
        tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
        print("短影音：產生失敗，快報已寫入。" + " / ".join(tail))


def main() -> int:
    parser = argparse.ArgumentParser(description="產生一則整點快報")
    parser.add_argument("--now", help="指定現在時間（ISO 8601，測試用）")
    parser.add_argument("--mock", type=Path, help="從資料夾讀取 news.json、quotes.json（與 claude_answer.json），不呼叫 API")
    parser.add_argument("--dry-run", action="store_true", help="只顯示結果，不寫入檔案")
    parser.add_argument("--force", action="store_true", help="該整點已有快報時仍重新產生")
    parser.add_argument("--show-prompt", action="store_true", help="只抓資料並印出要給 Claude 的內容，不呼叫 Claude、不寫入")
    parser.add_argument("--prepare", action="store_true",
                        help="兩段模式第 1 步：抓資料、存到 .cache/pending.json，印出寫作規則與資料（給 Claude 訂閱排程用）")
    parser.add_argument("--answer", type=Path,
                        help="兩段模式第 2 步：讀取 Claude 寫好的 JSON 檔，檢查後寫入 data/reports.json")
    parser.add_argument("--no-video", action="store_true", help="寫入快報後不產生短影音")
    args = parser.parse_args()
    load_env_file()
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if args.now and not args.mock and datetime.now(timezone.utc) - now > timedelta(minutes=30):
        global AS_OF
        AS_OF = now

    if args.answer:
        if not PENDING_FILE.exists():
            raise ReportError("找不到 .cache/pending.json，請先執行 --prepare")
        pending = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
        answer = json.loads(args.answer.read_text(encoding="utf-8"))
        slot = datetime.fromisoformat(pending["slot"])
        set_recent_reports(slot, read_reports()["reports"])
        report, problems = build_report(slot, pending["candidates"], pending["quote_lines"], answer)
        if problems:
            print("未通過檢查，請修正後再執行一次：", *problems, sep="\n  - ", file=sys.stderr)
            return 1
        save_report(report, now, args.dry_run, make_video=not args.no_video)
        if not args.dry_run:
            PENDING_FILE.unlink()
        return 0

    # 每小時順便更新網頁的指數卡片與個股表（即使這個整點不必寫快報）。
    if not (args.mock or args.dry_run or args.show_prompt or args.now):
        update_market()

    slot = target_slot(now)
    data = read_reports()
    if not (args.now or args.force) and slot_plan(slot) is None:
        # 這個整點不必做：檢查剛過的那個時段是不是漏做了（例如前幾次執行都失敗），漏了就補。
        missed = slot_at(slot - timedelta(hours=1))
        if missed < now and slot_plan(missed) and not any(r["slot"] == missed.isoformat() for r in data["reports"]):
            print(f"補做 {missed:%m/%d %H:%M} 的快報。")
            slot = missed
    slot_iso = slot.isoformat()
    existing = [report for report in data["reports"] if report["slot"] != slot_iso]
    if len(existing) != len(data["reports"]) and not args.force:
        print(f"NOTHING_TO_DO：{slot_iso} 已有快報，略過。")
        return 0

    plan = "hourly" if (args.force or args.mock) else slot_plan(slot)
    if plan is None:
        print(f"NOTHING_TO_DO：{slot_iso} 不是每日三報的時段或市場休市，只更新行情。")
        return 0

    if not (args.now or args.force):
        wait_for_market_data(slot)
        now = datetime.now(timezone.utc)

    news, quotes = load_inputs(args.mock, slot)
    used_urls = {report["url"] for report in existing[:24]}
    cutoff = min(slot, now.astimezone(TAIPEI))
    os.environ["REPORT_PLAN"] = plan  # 傳給上傳程式：休市日每天固定的那一則一律上傳 YouTube
    long_form = is_long_form(slot)
    window = DAILY_NEWS_WINDOW_HOURS if plan == "daily" else (LONG_NEWS_WINDOW_HOURS if long_form else NEWS_WINDOW_HOURS)
    if slot.astimezone(TAIPEI).weekday() == 0 and slot.astimezone(TAIPEI).hour == MORNING_HOUR:
        window = WEEKEND_NEWS_WINDOW_HOURS
    if is_sunday_short(slot):
        # 試做還沒到的週日時，新聞只到現在為止，範圍要往前補
        early = max(0, (now - datetime.now(timezone.utc)).total_seconds() / 3600)
        window = WEEKEND_NEWS_WINDOW_HOURS + round(early)
    candidates = pick_candidates(news, cutoff, used_urls, window)
    if not candidates:
        print(f"NOTHING_TO_DO：{slot_iso} 前 {window} 小時沒有新的新聞，這個整點不產生快報。")
        return 0

    set_recent_reports(slot, existing)
    if key_series(slot) and not (args.mock or args.prepare):
        import quick_short

        report = quick_short.generate(slot, now, candidates, load_world(None), _recent_reports, args.show_prompt)
        if report:
            save_report(report, now, args.dry_run, make_video=not args.no_video)
        return 0
    recap = recap_lines(slot, existing) if long_form else []
    theme = theme_for(slot)
    if long_form or theme in ("個股焦點", "數字看盤", "台股連動"):
        recap = [*stock_mover_lines(), *recap]
    if theme == "盤前焦點" or (long_form and session_focus(slot).startswith("美股盤前")):
        recap = [*premarket_lines(), *recap]
    quote_lines = [f"【本時段重點】{session_focus(slot)}", *describe_world(load_world(args.mock), now),
                   "### 美股 ETF（Finnhub）", *describe_quotes(quotes, now), *recap]
    prompt = build_prompt(slot, now, candidates, quote_lines)
    if args.show_prompt:
        print(prompt)
        return 0

    if args.prepare:
        PENDING_FILE.parent.mkdir(exist_ok=True)
        PENDING_FILE.write_text(json.dumps(
            {"slot": slot_iso, "candidates": candidates, "quote_lines": quote_lines},
            ensure_ascii=False, indent=2), encoding="utf-8")
        schema = json.dumps(OUTPUT_SCHEMA, ensure_ascii=False)
        print(f"# 寫作規則\n{SYSTEM_PROMPT}\n\n# 輸出格式（只輸出符合這個 JSON Schema 的 JSON）\n{schema}\n\n# 資料\n{prompt}")
        return 0

    # 一段模式：直接呼叫 Claude API。
    problems = []
    for attempt in range(3):  # 旁白字數偶爾超出範圍，多給一次修正機會
        feedback = "\n".join(problems) if problems else None
        answer = load_mock_answer(args.mock) if args.mock else ask_claude(prompt, feedback)
        report, problems = build_report(slot, candidates, quote_lines, answer)
        if not problems:
            break
        print(f"第 {attempt + 1} 次產生未通過檢查：", *problems, sep="\n  - ", file=sys.stderr)
        if args.mock:
            break
    if problems:
        raise ReportError("快報未通過檢查，這個整點不寫入。")
    save_report(report, now, args.dry_run, make_video=not args.no_video)
    return 0


if __name__ == "__main__":
    # 改用匯入的模組執行，quick_short.py 匯入 generate_report 時才會是同一份（共用設定與最近快報）。
    import generate_report

    try:
        sys.exit(generate_report.main())
    except generate_report.ReportError as error:
        print(f"錯誤：{error}", file=sys.stderr)
        sys.exit(1)
