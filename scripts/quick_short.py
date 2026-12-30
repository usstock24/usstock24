"""每日三報的 Shorts（約 30～36 秒）：一支只回答一個問題，畫面以大數字、走勢線與漲跌長條為主。

- Claude 只負責選題、寫標題與旁白，並指定每個畫面要放哪個行情「代號」。
- 畫面上的價格、漲跌幅、走勢與資料時間都由程式依代號填入，Claude 不能自己寫，避免圖表數字出錯。
- 旁白裡的每個數字都要能在資料中找到；寫漲跌幅時方向也要和行情一致。

由 generate_report.py 呼叫；影片由 make_video.py 用 video/src/QuickShort.tsx 輸出。
"""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import alert
import compare
import crosscheck
import direction
import generate_report as g
import greetings
from slots import MORNING_HOUR, TAIPEI, is_sunday_short, key_series, taiwan_session

PARTS = ["intro", "market", "news", "watch"]  # 沿用快報原本的旁白欄位名稱，網站沒有影片時也能朗讀
END = "conclusion"        # 最後一個畫面：一句話結論（Claude 寫）＋一個訂閱理由（程式固定產生）
PART_NAMES = {"intro": "開場", "market": "發生什麼事", "news": "跟你有什麼關係", "watch": "接下來看什麼"}
CHARS = (85, 155)         # 四段旁白加結論（不含程式加的片尾約 20 字）；提示寫 95～130
CONCLUSION_MAX = 28
INTRO_MAX = 30            # 開場要在 5 秒內講完
TITLE_MAX = 24
HOOK_WIDTH = 8.3          # 開場大標每行最多幾個全形字寬（英數字算 0.6）
HEAD_WIDTH = 10.5         # 其他畫面標題每行寬度
CARD_LABEL_WIDTH = 6.0
CARD_VALUE_WIDTH = 4.0
CARD_NOTE_WIDTH = 21.0
HISTORY_DAYS = 15
KINDS = ["contrast", "line", "bars"]

# 台股權值股與常被美股消息帶動的個股（名稱、Yahoo 代號）
TAIWAN_STOCKS = [
    ("2330.TW", "台積電"), ("2454.TW", "聯發科"), ("2317.TW", "鴻海"), ("2308.TW", "台達電"), ("2382.TW", "廣達"),
    ("3711.TW", "日月光投控"), ("2303.TW", "聯電"), ("2408.TW", "南亞科"), ("2881.TW", "富邦金"), ("6505.TW", "台塑化"),
]
SKIP_WORLD = {"^TNX", "SPY", "QQQ"}  # 殖利率的漲跌幅容易誤解、ETF 和指數重複，不放進圖表
WORLD_NAMES = {"TWD=X": "美元兌新台幣", "GC=F": "黃金期貨", "CL=F": "西德州原油", "BTC-USD": "比特幣", "^VIX": "VIX 恐慌指數",
               "^GSPC": "標普 500", "^IXIC": "那斯達克", "^DJI": "道瓊工業", "^SOX": "費城半導體", "^TWII": "台股加權"}
WORLD_UNITS = {"TWD=X": "元", "GC=F": "美元", "CL=F": "美元", "BTC-USD": "美元"}

BRIEFS = {
    "morning": "今天台股先看哪裡？昨晚美股發生什麼事，為什麼會牽動它？",
    "morning_closed": "昨晚美股發生什麼事？（今天台股不開盤，不要講今天台股怎麼走）",
    "monday": "今天台股先看哪裡？最近一次美股收盤為什麼會牽動它？（台股上週五收盤後美股才開盤，所以今天是台股第一次反應上週五美股的盤勢，通常會延續。"
              "主角是上週五美股收盤；週末有重大事件時才改以事件為主角。上一個美股交易日不是昨晚，要寫「上週五」）",
    "monday_closed": "上週五美股怎麼收盤，本週市場要注意什麼？（今天台股不開盤；週末有重大事件時才改以事件為主角。上一個美股交易日不是昨晚，要寫「上週五」）",
    "afternoon": "台股今天為什麼漲或跌，哪個指標或權值股最能說明？接著今晚美股看什麼？（昨晚美股的漲跌可以當作背景，美股漲說「可能帶動」、跌說「可能拖累」；原因只用資料裡有的；資料沒有原因就講清楚表現，不要猜）",
    "afternoon_closed": "今天亞股或美股期貨最重要的一件事是什麼？（今天台股休市，不要講台股今天的走勢）",
    "sunday": "下週哪一天、哪一件事最可能影響台股？（從「下週行事曆」挑一件最重要的當主角，不要逐條念完；只有一件也沒關係。"
              "講清楚三件事：什麼時候（台灣時間）、那是什麼（用一般人聽得懂的話）、台股可能在哪一天反應。"
              "上週行情最多用一句當背景。不預測結果，也不預測漲跌；方向不明時說「可能影響」）",
    "evening": "美股快開盤了，今晚的主角是誰？明天台股可以觀察什麼？（美股還沒開盤，只能講盤前與期貨，不要寫成已經開盤）",
}

SYSTEM = """你是台灣財經頻道「美股觀測站 24H」的短影音編劇。觀眾是台灣的上班族投資人，正在滑手機，前 2 秒決定要不要看下去。
請依資料寫一支 30 到 35 秒的直式短影音，整支只回答一個問題、只講一件事。

## 選題
- 從候選新聞挑一則當主角（news_id），要和行情資料接得起來：最好的題目是「一個數字很突出」、「同一個市場、同一天裡的反差」（例如博通大漲但道瓊收跌）、「事件和市場反應有反差」（先確認照常理真的相反，例如油價下跌對股市通常是好消息，股市上漲就不是反差），或「直接影響台灣投資人」。
- 不選社會新聞、選股推薦、個股評等，以及和市場無關的國際新聞。
- 資料中的「前幾支影片」已講過的事不要再當主角，除非有新數字或新發展。

## 結構（parts 依序為 intro、market、news、watch，最後是 conclusion）
1. intro 開場：一句話直接講結果或反差，25 字以內。不要報時間、不要打招呼、不要說「市場快報」「帶你看」。
   好的例子：「伊朗說五艘油輪觸雷，油價卻幾乎沒動。」「台積電財報創高，股價卻跌了。」
   多數觀眾 1 秒內就滑走，所以開場畫面固定用 contrast：第 2 張卡是主角，會用整塊紅或綠底、最大的字顯示，
   要放這支影片最突出的數字（填 symbol，或 value 裡有數字）；第 1 張卡是對照的背景，會縮小。
   intro 的 headline 要讓人想知道答案：第 2 行寫成問句，以「？」結尾，例如「台股收漲\n南亞科卻重挫？」「財報創高\n美光怎麼跌了？」。
   問的事情後面一定要講到；資料沒有原因時不要問「為什麼」。
2. market 發生什麼事：一到兩句，講最關鍵的數字和資料裡有的原因。
3. news 跟你有什麼關係：一到兩句，把這件事連到台股、台積電、相關族群或新台幣（台股當天休市時，改成連到本週市場）。
4. watch 接下來看什麼：給一個明確、看得到結果的觀察點（哪個價位、哪個數據、哪家公司），一句就好。
5. conclusion 結論：一句話回答這支影片的問題，22 字以內，讓觀眾看完有收穫，例如「今天是台積電撐住大盤，多數個股其實沒跟上。」
   要把前面的事實收成一個判斷，不要只重複數字，也不要加入前面沒講過的事；只總結已經發生的事，不預測漲跌、不給建議。
   前面不要寫「結論」「總結」；也不要寫訂閱、長影片或免責聲明，這些由程式加在最後。
五段合計 95 到 130 字（標點、數字、英文字母都算一字）。句子要短，像跟朋友講話，不要新聞稿口吻；後面不重複前面講過的內容。

{COMPARE_RULES}

## 每段的畫面
- headline：兩行大字，換行用 \\n。intro 每行最多 8 個字，其他每行最多 10 個字。寫重點或疑問，不要寫「盤勢追蹤」這種分類名稱。
  英文與數字約算半個字；不要在一個詞中間換行。headline 要和旁白互補，四段都不一樣。
- visual：選一種最能說明這段的畫面，至少要用兩種不同的畫面。
  - contrast：上下兩張對比卡片（cards 剛好 2 張），適合 intro。卡片有兩種寫法：
    (a) symbol 填行情代號，程式會自動填入漲跌幅與時間；label 寫名稱（6 字內），value 與 note 留空字串。
    (b) symbol 留空字串，value 寫很短的事實（4 字內，例如「5 艘」「升 1 碼」），label 說明它是什麼（6 字內），note 寫補充或消息來源（20 字內）。
  - line：一檔行情的大數字加近 15 日走勢，symbols 剛好 1 個。
  - bars：2 到 3 檔行情的漲跌長條，symbols 依重要性排列。適合比較；匯率不要和股票指數放在一起（美元兌新台幣上漲代表新台幣貶值，觀眾會看反）。
- symbols 與 symbol 只能用「行情」裡列出的代號（例如 CL=F、2330.TW）。用不到的欄位給空陣列。
- 同一個畫面（contrast 或 bars）裡的代號，「比較組」必須相同。唯一例外：contrast 第一張放昨晚收盤的美股、第二張放今天的台股，
  畫面會用箭頭表示先後順序；旁白只能說可能帶動（美股漲）或拖累（美股跌）台股，不能比幅度。
- 畫面上的行情要和那段旁白講的是同一件事。
- conclusion 只需要 narration 和 headline（兩行，每行最多 10 個字，是結論的精簡版），沒有 visual。

## 其他欄位（網站與 YouTube 說明用）
- title：20 字以內，當作 YouTube 標題。把事實和懸念放一起，不要誇大（例如「傳五艘油輪觸雷 油價卻沒動？」）。
- market、news、watch：各一到兩句完整的書面文字，分別是盤勢、新聞摘要（標明消息來源）、觀察重點。
- tone：「偏多」「中性」「偏空」，描述市場氣氛；沒有明確依據用「中性」。

## 正確性（最重要）
- 只能用資料裡的數字、公司、事件與原因。資料沒寫原因就不要猜，也不要把同時發生的兩件事說成因果。
- 資料沒有原因時，直接講表現就好；不要寫「資料未說明原因」這類給編輯看的話，觀眾和讀者看不到資料。
- 不要用一檔股票代表整個族群：同一天至少兩檔同族群的股票同方向，或新聞明確這樣說，才能寫「記憶體股」「金融股」「權值股」怎麼了；只有一檔時直接寫公司名。加問號也一樣。
- 說法有爭議或只有單方說法時，要說明是誰說的。
- 漲跌幅照抄資料，保留小數，不要自行計算。指數不要念點位，只講漲跌幅；個股、原油、黃金、匯率可以講價格。
- 日期用語依每檔行情標示的時間（例如「上週五收盤」「昨晚收盤」「今早 07:13」），不要把昨天的數字說成今天。
- 用「漲」「跌」表示方向時，數字前不加正負號。
- 只描述市場，不給買賣建議，不斷言會漲或會跌；不得出現買進、賣出、加碼、減碼、布局、進場、出場、停損、目標價等字眼。
- 名稱寫清楚：寫「美股期貨」「那斯達克期貨」「聯準會」，不要寫「美期」「那指」「Fed」。
- 不要用「翻紅」「翻黑」「收紅」「收綠」這類顏色說法（台灣和美國的漲跌顏色相反），改說「轉漲」「收漲」「收跌」。
- 星期六、日說的「下週」是即將開始的那一週；星期一到五說的「本週」是當週，各欄位用法要一致。
- 使用繁體中文與台灣用語；中文與英文、數字之間加一個半形空格。""".replace("{COMPARE_RULES}", compare.RULES)

_CARD = {
    "type": "object",
    "properties": {key: {"type": "string"} for key in ("symbol", "label", "value", "note")},
    "required": ["symbol", "label", "value", "note"], "additionalProperties": False,
}
_PART = {
    "type": "object",
    "properties": {
        "narration": {"type": "string"},
        "headline": {"type": "string"},
        "visual": {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": KINDS},
                           "symbols": {"type": "array", "items": {"type": "string"}},
                           "cards": {"type": "array", "items": _CARD}},
            "required": ["kind", "symbols", "cards"], "additionalProperties": False,
        },
    },
    "required": ["narration", "headline", "visual"], "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "news_id": {"type": "integer"},
        "title": {"type": "string"},
        "parts": {"type": "object", "properties": {part: _PART for part in PARTS}, "required": PARTS, "additionalProperties": False},
        "conclusion": {"type": "object", "properties": {"narration": {"type": "string"}, "headline": {"type": "string"}},
                       "required": ["narration", "headline"], "additionalProperties": False},
        "market": {"type": "string"},
        "news": {"type": "string"},
        "watch": {"type": "string"},
        "tone": {"type": "string", "enum": g.TONES},
    },
    "required": ["news_id", "title", "parts", "conclusion", "market", "news", "watch", "tone"],
    "additionalProperties": False,
}


# ---------- 行情 ----------

def when_label(symbol: str, stamp: int, status: str, now: datetime) -> str:
    """這個報價是什麼時候的，用台灣觀眾看得懂的說法。"""
    local, at = now.astimezone(TAIPEI), datetime.fromtimestamp(stamp, TAIPEI)
    if status == "open":
        part = "今早" if at.hour < 12 else "今天" if at.hour < 18 else "今晚"
        return f"{part if at.date() == local.date() else f'{at:%m/%d}'} {at:%H:%M}"
    if status == "pre":
        return f"盤前 {at:%H:%M}"
    day = at.date()
    if at.hour < 9:  # 美股收盤是台灣清晨，算前一天的交易日
        day -= timedelta(days=1)
    gap = (local.date() - day).days
    if gap == 0:
        return "今天收盤"
    if gap == 1:
        return "昨晚收盤" if at.hour < 9 else "昨天收盤"
    weekday = "一二三四五六日"[day.weekday()]
    monday = local.date() - timedelta(days=local.weekday())
    return f"{'上' if day < monday else ''}週{weekday}收盤"


def in_session(quote: dict, key: str, now: datetime) -> bool:
    span = (quote.get("period") or {}).get(key) or {}
    return span.get("start", 0) <= now.timestamp() < span.get("end", 0)


def make_item(symbol: str, name: str, unit: str, quote: dict, now: datetime) -> dict | None:
    """整理成圖表用的一檔行情；前收對不起來或資料不全就不用。"""
    price, prev, stamp = quote.get("price"), quote.get("prev"), quote.get("time")
    if not (price and prev and stamp):
        return None
    status = "closed"
    fresh = now.timestamp() - stamp < 45 * 60
    last = quote.get("last")
    if in_session(quote, "regular", now) and fresh:
        status = "open"
    elif in_session(quote, "pre", now) and last and last[0] > stamp:
        status, stamp, price, prev = "pre", int(last[0]), last[1], price  # 盤前和最近一次收盤比
    digits = 0 if price >= 10000 or (symbol.endswith(".TW") and price >= 100 and float(price).is_integer()) else 2
    return {"symbol": symbol, "name": name, "unit": unit, "digits": digits, "price": round(price, 2),
            "change": round((price / prev - 1) * 100, 2), "prev": round(prev, 2), "time": stamp, "status": status,
            "when": when_label(symbol, stamp, status, now)}


def load_catalog(world: dict, now: datetime) -> dict[str, dict]:
    """可以放上畫面的行情：全球指數與期貨、美國大型股、台股權值股。"""
    from update_market import SHARES

    catalog = {}
    for _, symbol, label in g.WORLD:
        if symbol in SKIP_WORLD:
            continue
        name = WORLD_NAMES.get(symbol) or re.sub(r"（.*?）", "", label)
        item = make_item(symbol, name, WORLD_UNITS.get(symbol, "點"), world.get(symbol) or {}, now)
        if item:
            catalog[symbol] = item

    stocks = [(yahoo, name, "美元") for _, name, _, yahoo in SHARES] + [(code, name, "元") for code, name in TAIWAN_STOCKS]

    def fetch(entry: tuple[str, str, str]) -> dict | None:
        symbol, name, unit = entry
        try:
            quote = g.yahoo_chart(symbol)
            if quote.get("time"):
                quote["prev"] = g.previous_close(symbol, quote["time"])
            return make_item(symbol, name, unit, quote, now)
        except Exception as error:  # noqa: BLE001 - 個別股票讀不到就不放進清單
            print(f"警告：{symbol} 行情讀取失敗（{error}）", file=sys.stderr)
            return None

    with ThreadPoolExecutor(max_workers=6) as pool:
        for item in pool.map(fetch, stocks):
            if item:
                catalog[item["symbol"]] = item
    return with_taiwan_close(catalog, now)


def with_taiwan_close(catalog: dict[str, dict], now: datetime) -> dict[str, dict]:
    """台股收盤後一律用證交所公布的收盤價；拿不到而 Yahoo 又還沒更新到收盤的，就不列出來（寧可不講也不要講錯）。"""
    local = now.astimezone(TAIPEI)
    if not taiwan_session(now) or f"{local:%H:%M}" < "13:30":
        return catalog
    symbols = [symbol for symbol in ["^TWII", *[code for code, _ in TAIWAN_STOCKS]] if symbol in catalog]
    official = {} if g.AS_OF else g.taiwan_closes(symbols, f"{local:%Y%m%d}")
    closing = local.replace(hour=13, minute=30, second=0, microsecond=0).timestamp()
    for symbol in symbols:
        if symbol in official:
            item, quote = catalog[symbol], official[symbol]
            item.update(price=round(quote["price"], 2), prev=round(quote["prev"], 2), time=quote["time"], status="closed",
                        change=round((quote["price"] / quote["prev"] - 1) * 100, 2), when=when_label(symbol, quote["time"], "closed", now))
        elif catalog[symbol]["time"] < closing - (600 if g.AS_OF else 60):
            print(f"警告：{symbol} 還沒有今天的收盤價，這次不列出。", file=sys.stderr)
            del catalog[symbol]
    return catalog


def number(item: dict, value: float | None = None) -> str:
    return f"{item['price'] if value is None else value:.{0 if item['digits'] == 0 and item['price'] < 10000 else 2}f}"


def catalog_lines(catalog: dict[str, dict]) -> list[str]:
    names = {"open": "交易中", "pre": "盤前", "closed": "已收盤"}
    lines = []
    for item in catalog.values():
        change = item["change"]
        move = "平盤" if change == 0 else f"{'漲' if change > 0 else '跌'} {abs(change):.2f}%"
        lines.append(f"{item['symbol']}｜{item['name']}｜{number(item)} {item['unit']}｜{move}｜前收 {number(item, item['prev'])}"
                     f"｜{item['when']}（{names[item['status']]}）｜{compare.basis(item)}")
    return lines


def history(item: dict) -> list[float]:
    """近 15 個交易日收盤，最後一點是目前價格。"""
    tz, rows = g.daily_closes(item["symbol"])
    today = g.session_day(item["symbol"], item["time"], tz)
    closes = [close for day, close in sorted(rows.items()) if day < today]
    return [round(value, 4) for value in [*closes[-(HISTORY_DAYS - 1):], item["price"]]]


# ---------- 提示詞 ----------

def brief(slot: datetime) -> str:
    local, tw_open = slot.astimezone(TAIPEI), taiwan_session(slot)
    if is_sunday_short(slot):
        return BRIEFS["sunday"]
    if local.hour == MORNING_HOUR:
        key = "monday" if local.weekday() == 0 else "morning"
    else:
        key = "afternoon" if local.hour == 14 else "evening"
    return BRIEFS[key if tw_open or key == "evening" else f"{key}_closed"]


SUNDAY_NOTE = """這是週日的「下週預告」，寫法和平日不同：
- 「下週」指明天開始的這一週，全片都用「下週」，不要寫「本週」。行情都是上週最後一個交易日的收盤，照「時間」欄的說法寫。
- title 要有「下週」和事件名稱，寫成問句或留懸念（例如「下週台股看哪天？聯準會紀錄要來了」）。
- intro 直接說出日期和什麼事，日期要唸出幾月幾日加星期（例如「12 月 31 日週四凌晨 3 點」），不要只說「下週四」，觀眾會搞不清是哪一天；headline 第 2 行用問句（例如「下週台股\n最該注意哪天？」）。
- intro 的 contrast 第 1 張卡放背景（例如「元旦休市」），第 2 張卡 value 只寫幾日（例如「31 日」，不要用斜線），label 寫事件短名稱，note 寫月份、星期與台灣時間（例如「12 月 31 日週四 台灣時間凌晨 3 點」）。
- market 用一句話講這件事是什麼，不要用「細節」「內容」這種空泛的詞當畫面大字；畫面大字要是觀眾想知道的事。market 的畫面用一檔行情的走勢（優先台股加權），不要用「每月」「新增」這種沒有數字的 contrast 卡片。
- news 說明這件事為什麼會牽動台股，用一般人聽得懂的話；可以用一檔行情當畫面。
- watch 給觀察點：台股哪一天會第一次反應、可以看哪一檔或哪個指數。要注意時間先後：台灣凌晨公布的事，台股是當天早上開盤反應；隔天遇到休市時說「元旦前只有這一天能反應」，不要說成台股永遠只有一天反應；晚上公布的，是下一個交易日反應。
- news_id 選和這個主題最有關的新聞（例如聯準會、利率、物價、晶片）；新聞只能當背景，沒有直接相關就不要硬說有關。
- 新聞說某個市場走強或走弱，但行情裡它是持平或相反時，不要寫那句，也不要放那張圖；news 的畫面優先用台股加權或費城半導體。"""

TAIWAN_FIRST_NOTE = """這是台股開盤前的 08:00，開場要從台股切入，美股是原因（優先於上面的寫法與例子）：
- 整支回答的問題是「今天台股先看哪裡、為什麼」。先說今天台股最值得看的一個族群或一檔（用台灣觀眾熟悉的名稱，例如台積電、記憶體、AI 伺服器），再用美股最近一次收盤說明為什麼。
- 主角要從資料推得出來：美股收盤裡最突出的那一檔或那個指數，對到台灣同產業的公司；對不起來就選台積電或台股加權。
- title 開頭就要有「台股」或台灣公司名，後面放美股的事實或數字（例如「台股今天看記憶體？美光收跌 1.41%」「台積電今天守得住 2120 元？」），不要每天用同一個問句。
- intro 旁白：第一句就講今天台股看什麼，接著用美股的一個數字當理由（例如「今天台股先看記憶體，美光上週四又跌了 1.41%。」）。
- intro 的 headline 第 1 行寫「台股今天」「今天台股」或台灣公司名，第 2 行是問句，問法要跟著當天的事實寫，每天都不同，不要用「先看哪裡？」「會有壓力嗎？」這種哪天都能用的句子。
- intro 的 contrast 第 1 張卡 symbol 留空，label 寫「今天先看」，value 寫看什麼（4 字內，例如「記憶體」「台積電」），note 寫台股的對象與最近收盤（例如「南亞科 上週四收 300 元」）；
  第 2 張卡是主角，symbol 填當作理由的那檔美股或美股指數，程式會帶入漲跌幅。
- market 講美股發生什麼事（數字與資料裡有的原因），news 講為什麼和這個台股族群有關，旁白要出現「台股」，畫面優先用那檔台股的走勢（line）；watch 給今天看得到結果的觀察點，畫面不要和 news 用同一張走勢圖，改用 contrast 寫出觀察價位或事件。
- 台股今天還沒開盤：只能說「先看」「可以留意」「有機會跟漲」「可能承壓」，不要說今天會漲或會跌，也不要寫成台股已經有反應。"""

REPEAT_TRIES = 2  # 前幾次寫稿要求換主角；之後放行，避免當天真的只有這件大事時整支做不出來
REPEAT_BIG_MOVE = 7.0  # 主角的美股漲跌達到這個百分比，連兩天講同一檔也合理


def taiwan_first(slot: datetime) -> bool:
    return slot.astimezone(TAIPEI).hour == MORNING_HOUR and not is_sunday_short(slot) and taiwan_session(slot)


def morning_openings(slot: datetime, recent: list[dict]) -> list[dict]:
    """之前 08:00 那幾支的開場，由新到舊（週日的下週重點不算）。"""
    found = []
    for report in recent:
        at = datetime.fromisoformat(report["slot"])
        scenes = (report.get("quick") or {}).get("scenes") or []
        if at < slot and at.astimezone(TAIPEI).hour == MORNING_HOUR and not is_sunday_short(at) and scenes:
            cards = scenes[0]["visual"].get("cards") or []
            found.append({"at": at, "title": report.get("title", ""), "headline": scenes[0]["headline"],
                          "first": " ".join(str(cards[0].get(k, "")) for k in ("label", "value", "note")) if cards else "",
                          "hero": cards[1].get("label", "") if len(cards) > 1 else ""})
    return sorted(found, key=lambda item: item["at"], reverse=True)


def leads(texts: list[str], hero: str, catalog: dict) -> set[str]:
    """開場的主角：提到的台灣公司，加上當理由的那檔美股個股（指數常常會用到，不算）。"""
    names = {item["name"] for symbol, item in catalog.items() if symbol.endswith((".TW", ".TWO")) and any(item["name"] in t for t in texts)}
    return names | {item["name"] for symbol, item in catalog.items() if item["name"] == hero and not symbol.startswith("^")}


def repeat_note(slot: datetime, recent: list[dict], catalog: dict) -> str:
    past = morning_openings(slot, recent)
    if not past:
        return ""
    last = past[0]
    who = "、".join(sorted(leads([last["title"], last["headline"], last["first"]], last["hero"], catalog)))
    return ("- 不要和前一支 08:00 重複。上一支" + (f"的主角是{who}，" if who else "") + f"畫面標題是「{last['headline'].replace(chr(10), ' ')}」；"
            f"今天請換另一個族群或公司、換問法。只有同一檔美股又漲跌超過 {REPEAT_BIG_MOVE:g}% 時才能再講，而且要講新的發展。")


def repeat_problems(answer: dict, slot: datetime, recent: list[dict], catalog: dict, tries: int) -> list[str]:
    """08:00 不重複前一支：畫面標題和問句一定要換，主角盡量換。"""
    past = morning_openings(slot, recent) if taiwan_first(slot) else []
    if not past:
        return []

    def clean(text: str) -> str:
        return re.sub(r"[\s？?！!，,。]", "", text)

    intro, last, problems = answer["parts"]["intro"], past[0], []
    rows = [row for row in intro["headline"].split("\n") if row.strip()]
    used = {clean(item["headline"]) for item in past[:10]}
    if clean(intro["headline"]) in used or (rows and clean(rows[-1]) == clean(last["headline"].split("\n")[-1])):
        problems.append(f"parts.intro.headline「{intro['headline'].replace(chr(10), ' ')}」和之前 08:00 的標題或問句一樣，請依今天的事實換一個問法")
    cards = intro["visual"]["cards"]
    hero = catalog.get(cards[1]["symbol"]) if len(cards) > 1 else None
    if tries < REPEAT_TRIES and not (hero and abs(hero["change"]) >= REPEAT_BIG_MOVE):
        first = " ".join(cards[0][k] for k in ("label", "value", "note")) if cards else ""
        same = (leads([answer["title"], intro["headline"], first], hero["name"] if hero else "", catalog)
                & leads([last["title"], last["headline"], last["first"]], last["hero"], catalog))
        if same:
            problems.append(f"主角「{'、'.join(sorted(same))}」和上一支 08:00 一樣，請換另一個族群或公司；這一項要整支重寫（title、五段旁白、畫面、market、news、watch 都換）")
    return problems


US_FUTURES = ("ES=F", "NQ=F", "YM=F")
FUTURES_BIG_MOVE = 1.0  # 週一早上美股期貨漲跌達到這個百分比，才算有重大變化


def quiet_monday(slot: datetime, catalog: dict) -> bool:
    """週一早上期貨沒有大波動（平常都是這樣）：以上週五美股收盤為主，期貨最多帶一句。"""
    local = slot.astimezone(TAIPEI)
    return local.weekday() == 0 and local.hour == MORNING_HOUR and not any(
        abs(catalog[symbol]["change"]) >= FUTURES_BIG_MOVE for symbol in US_FUTURES if symbol in catalog)


def build_prompt(slot: datetime, now: datetime, candidates: list[dict], catalog: dict, extra: list[str], recent: list[dict]) -> str:
    local = now.astimezone(TAIPEI)
    lines = [f"現在是 {local:%Y/%m/%d %H:%M}（台灣時間，星期{'一二三四五六日'[local.weekday()]}），影片在 {slot.astimezone(TAIPEI):%H:%M} 公開。",
             f"這一支要回答的問題：{brief(slot)}", f"時段說明：{g.session_focus(slot)}"]
    if local.hour >= 12 and not g.us_trading_day(slot):
        lines.append("今晚美股休市（美國假日），不要請觀眾看今晚美股。")
    if local.weekday() == 0 and local.hour == MORNING_HOUR:
        lines.append("美股期貨今早波動不大，代表週末沒有明顯改變市場看法：title 和 intro 不要講期貨，其他段落最多用一句帶過，可以不提。"
                     if quiet_monday(slot, catalog) else
                     f"美股期貨今早漲跌超過 {FUTURES_BIG_MOVE:g}%，幅度比平常大：請說明幅度，並從新聞找週末的重大事件；資料沒有原因就不要猜。")
    tomorrow = slot + timedelta(days=1)
    if local.hour >= 18 and not taiwan_session(tomorrow):
        lines.append("明天台股不開盤，不要寫明天台股。")
    if is_sunday_short(slot):
        lines.append(SUNDAY_NOTE)
    elif taiwan_first(slot):
        lines += [TAIWAN_FIRST_NOTE, *filter(None, [repeat_note(slot, recent, catalog)])]
    if recent:
        lines += ["", "## 前幾支影片（主角不要重複）"]
        lines += [f"{datetime.fromisoformat(r['slot']).astimezone(TAIPEI):%m/%d %H:%M}｜{r.get('title', '')}｜{r.get('news', '')}" for r in recent]
    lines += ["", "## 行情（代號｜名稱｜價格｜漲跌幅｜前收｜時間｜比較組）", *catalog_lines(catalog), *extra, "", "## 候選新聞（編號在方括號內）"]
    for index, item in enumerate(candidates):
        lines.append(f"[{index}] {item.get('source', '未知來源')}｜{g.taipei_label(item['datetime'])}（台灣時間）\n"
                     f"標題：{item['headline']}\n摘要：{g.clip(item.get('summary')) or '（無摘要）'}")
    return "\n".join(lines)


def ask(prompt: str, previous: dict | None, problems: list[str]) -> dict:
    import anthropic

    if previous:
        prompt += ("\n\n## 上一版未通過檢查，請只修正這些問題，其他內容不變\n" + "\n".join(f"- {p}" for p in problems)
                   + "\n\n### 上一版\n" + json.dumps(previous, ensure_ascii=False))
    response = anthropic.Anthropic().beta.messages.create(
        model=g.MODEL, max_tokens=12000, system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        raise g.ReportError(f"Claude 未完成腳本（{response.stop_reason}）")
    return json.loads("".join(block.text for block in response.content if block.type == "text"))


# ---------- 檢查 ----------

def width(text: str) -> float:
    return sum(0.6 if ord(char) < 0x2E80 else 1 for char in text)


UP, DOWN = r"(?:漲|揚|走高|反彈|上升)", r"(?:跌|挫|走低|下滑|下跌)"


def direction_problems(field: str, text: str, catalog: dict) -> list[str]:
    """寫「漲 X%」時，行情裡至少要有一檔真的是漲 X%（只檢查數字完全來自行情、方向卻相反的情形）。"""
    signs: dict[str, set[bool]] = {}
    for item in catalog.values():
        signs.setdefault(f"{abs(item['change']):.2f}", set()).add(item["change"] >= 0)
    found = []
    for pattern, positive in ((UP, True), (DOWN, False)):
        for value in re.findall(pattern + r"(?:了|幅|約|逾)?\s?(\d+\.\d+)%", text):
            if value in signs and positive not in signs[value]:
                found.append(f"{field} 的「{value}%」方向和行情相反，請改成{'跌' if positive else '漲'}")
    return found


LEAK = re.compile(r"(?:資料|行情|新聞|報導)(?:裡|中|內)?(?:並)?(?:未|沒有?)(?:說明|提到|提供|提及|寫|列|交代)")


def validate(answer: dict, candidates: list[dict], catalog: dict, prompt_market: str, slot: datetime) -> list[str]:
    problems = []
    news_id = answer.get("news_id")
    chosen = candidates[news_id] if isinstance(news_id, int) and 0 <= news_id < len(candidates) else None
    if not chosen:
        problems.append(f"news_id {news_id!r} 不在候選新聞編號範圍內")
    local = slot.astimezone(TAIPEI)
    source = "\n".join([prompt_market, f"{local:%m/%d %H:%M %Y} {local.month}/{local.day}",
                        f"{chosen['headline']}\n{g.clip(chosen.get('summary'))}" if chosen else ""])
    allowed = g.numbers_in(source) | g.ALWAYS_ALLOWED | {str(n) for n in range(1, 13)}
    parts = answer["parts"]
    texts = {"title": answer["title"], **{key: answer[key] for key in ("market", "news", "watch")}}
    for part in PARTS:
        texts[f"parts.{part}.narration"] = parts[part]["narration"]
        texts[f"parts.{part}.headline"] = parts[part]["headline"]
        for index, card in enumerate(parts[part]["visual"]["cards"]):
            if parts[part]["visual"]["kind"] == "contrast" and not card["symbol"]:
                texts[f"parts.{part} 第 {index + 1} 張卡片"] = f"{card['label']} {card['value']} {card['note']}"
    end = answer["conclusion"]
    closed = crosscheck.closed_changes(catalog)
    texts["conclusion.narration"], texts["conclusion.headline"] = end["narration"], end["headline"]
    for field, text in texts.items():
        mix = compare.mixed(text, strict=field in ("title", "parts.intro.narration") or field.endswith("headline"))
        if mix:
            problems.append(f"{field} 的{mix}（台美股只能照先後說前一晚美股可能影響台股）")
        if "受影響" in text:
            problems.append(f"{field} 寫了「受影響」，聽起來像壞消息：美股漲就說「有機會跟漲」「可能帶動」，跌就說「可能承壓」「可能拖累」")
        if LEAK.search(text):
            problems.append(f"{field} 寫了「{LEAK.search(text).group(0)}」，這是給編輯看的話，請刪掉，直接講表現就好")
        if not text.strip():
            problems.append(f"{field} 是空的")
        for value in sorted(g.numbers_in(text) - allowed):
            problems.append(f"{field} 的數字「{value}」在資料裡找不到")
        for word in g.BANNED_WORDS:
            if word in text:
                problems.append(f"{field} 出現買賣建議用語「{word}」，請改成只描述市場")
        problems += direction_problems(field, text, catalog)
        problems += direction.problems(field, text, closed, groups=local.hour == MORNING_HOUR)

    if len(answer["title"]) > TITLE_MAX:
        problems.append(f"title 有 {len(answer['title'])} 字，請縮到 20 字以內")
    similar = g.title_too_similar(answer["title"])
    if similar:
        problems.append(f"title 和前面的「{similar}」太像，請換角度或換主角")
    sizes = {part: len(parts[part]["narration"]) for part in PARTS}
    sizes[END] = len(end["narration"])
    total = sum(sizes.values())
    if not CHARS[0] <= total <= CHARS[1]:
        problems.append(f"五段旁白共 {total} 字（{'、'.join(f'{k} {v}' for k, v in sizes.items())}），要在 95 到 130 字之間")
    if sizes[END] > CONCLUSION_MAX:
        problems.append(f"conclusion 旁白有 {sizes[END]} 字，請縮到 22 字以內")
    if sizes["intro"] > INTRO_MAX:
        problems.append(f"intro 旁白有 {sizes['intro']} 字，請縮到 25 字以內")
    if re.search(r"台灣時間|市場快報|大家好|早安|帶你看", parts["intro"]["narration"]):
        problems.append("intro 旁白不要報時間或打招呼，直接講結果")
    if re.search(r"訂閱|長影片|投資建議|^結論|^總結|一句話", parts["watch"]["narration"] + "\n" + end["narration"], re.M):
        problems.append("watch 和 conclusion 旁白不要寫訂閱、長影片、免責聲明或「結論」「總結」，這些由程式加")
    if taiwan_session(slot) and not any(word in parts["news"]["narration"] + parts["watch"]["narration"] for word in g.TAIWAN_WORDS):
        problems.append("news 或 watch 旁白要連到台股、台積電、台灣供應鏈或新台幣")

    if quiet_monday(slot, catalog):
        opening = [answer["title"], parts["intro"]["narration"], parts["intro"]["headline"]]
        shown = [*parts["intro"]["visual"]["symbols"], *(card["symbol"] for card in parts["intro"]["visual"]["cards"])]
        if any("期貨" in text for text in opening) or set(shown) & set(US_FUTURES):
            problems.append("今早期貨波動不大，title 和 intro（旁白、headline、畫面）不要以期貨為主，請改講上週五美股收盤或週末重大事件")
    if len({parts[part]["visual"]["kind"] for part in PARTS}) < 2:
        problems.append("四個畫面至少要用兩種不同的 visual")
    hook = parts["intro"]
    if hook["visual"]["kind"] != "contrast":
        problems.append("parts.intro 的 visual 要用 contrast（第 2 張卡放最突出的數字）")
    elif len(hook["visual"]["cards"]) == 2:
        hero = hook["visual"]["cards"][1]
        if not hero["symbol"] and not re.search(r"\d", hero["value"]):
            problems.append("parts.intro 第 2 張卡是主角，要填 symbol 或有數字的 value；沒有數字的那張請放第 1 張")
    if not hook["headline"].strip().endswith("？"):
        problems.append("parts.intro.headline 第 2 行要寫成問句，以「？」結尾")
    for part in [*PARTS, END]:
        scene = end if part == END else parts[part]
        limit = HOOK_WIDTH if part == "intro" else HEAD_WIDTH
        rows = [row.strip() for row in scene["headline"].split("\n") if row.strip()]
        if not 1 <= len(rows) <= 2:
            problems.append(f"parts.{part}.headline 要是一到兩行")
        for row in rows:
            if width(row) > limit:
                problems.append(f"parts.{part}.headline 的「{row}」太長，每行最多 {int(limit)} 個字")
        if part == END:
            continue
        visual = scene["visual"]
        symbols = visual["symbols"] if visual["kind"] != "contrast" else [c["symbol"] for c in visual["cards"] if c["symbol"]]
        for symbol in symbols:
            if symbol not in catalog:
                problems.append(f"parts.{part} 的代號「{symbol}」不在行情清單裡")
        items = [catalog[symbol] for symbol in symbols if symbol in catalog]
        groups = {compare.basis(item) for item in items}
        if len(groups) > 1 and not (visual["kind"] == "contrast" and len(items) == 2 and compare.us_then_taiwan(*items)):
            problems.append(f"parts.{part} 的畫面把不同比較組放在一起（{'、'.join(sorted(groups))}），請只用同一組的代號")
        for card in visual["cards"] if visual["kind"] == "contrast" else []:
            if not card["symbol"] and "%" in card["value"]:
                problems.append(f"parts.{part} 卡片 value「{card['value']}」是漲跌幅，請改填 symbol 讓程式帶入")
        if visual["kind"] == "line" and len(symbols) != 1:
            problems.append(f"parts.{part} 的 line 要剛好 1 個 symbols")
        if visual["kind"] == "bars" and not (2 <= len(symbols) <= 3 and len(set(symbols)) == len(symbols)):
            problems.append(f"parts.{part} 的 bars 要 2 到 3 個不同的 symbols")
        if visual["kind"] == "contrast":
            if len(visual["cards"]) != 2:
                problems.append(f"parts.{part} 的 contrast 要剛好 2 張 cards")
            for card in visual["cards"]:
                if not card["label"].strip() or width(card["label"]) > CARD_LABEL_WIDTH:
                    problems.append(f"parts.{part} 卡片 label「{card['label']}」要在 6 個字以內")
                if card["symbol"]:
                    continue
                if not card["value"].strip() or width(card["value"]) > CARD_VALUE_WIDTH:
                    problems.append(f"parts.{part} 卡片 value「{card['value']}」要在 4 個字以內")
                if width(card["note"]) > CARD_NOTE_WIDTH:
                    problems.append(f"parts.{part} 卡片 note「{card['note']}」要在 20 個字以內")
    return problems


# ---------- 組成快報 ----------

def resolve_visual(visual: dict, catalog: dict) -> dict:
    """把代號換成畫面要用的實際數字與走勢。"""
    if visual["kind"] == "contrast":
        cards = []
        for card in visual["cards"]:
            item = catalog.get(card["symbol"]) if card["symbol"] else None
            cards.append({"label": card["label"].strip(), "value": f"{item['change']:+.2f}%", "change": item["change"],
                          "note": item["when"] if card["label"].strip() == item["name"] else f"{item['name']} · {item['when']}"} if item else
                         {"label": card["label"].strip(), "value": card["value"].strip(), "note": card["note"].strip()})
        shown = [catalog[card["symbol"]] for card in visual["cards"] if card["symbol"]]
        sequence = len(shown) == 2 and compare.us_then_taiwan(*shown)
        return {"kind": "contrast", "cards": cards, **({"link": "接著開盤的台股"} if sequence else {})}
    items = [catalog[symbol] for symbol in visual["symbols"]]
    if visual["kind"] == "bars":
        return {"kind": "bars", "items": [{"name": i["name"], "when": i["when"], "change": i["change"]} for i in items]}
    item = items[0]
    closed = item["status"] == "closed"
    note = (f"近 {HISTORY_DAYS} 個交易日收盤，虛線是{item['when']}價" if closed else
            f"近 {HISTORY_DAYS} 日走勢，最後一點是{item['when']}，虛線是前一次收盤價")
    return {"kind": "line", "label": f"{item['name']} {item['when']}", "value": item["price"], "digits": item["digits"],
            "unit": item["unit"], "change": item["change"],
            "chart": {"values": history(item), "level": item["price"] if closed else item["prev"], "note": note}}


# 片尾只講一個訂閱理由（2026/12/21 起）：同時請人看長影片又訂閱，會讓結尾拖到 12 秒。
# 免責聲明整支影片都顯示在畫面下方，YouTube 說明也有，所以不再念。
INVITE = "訂閱頻道，每天早上看懂美股怎麼影響台股。"
CLOSING = {"kind": "end", "label": "訂閱就能", "title": "每天早上看懂美股", "when": "怎麼影響台股"}


def build_report(answer: dict, candidates: list[dict], catalog: dict, slot: datetime, now: datetime) -> dict:
    chosen = candidates[answer["news_id"]]
    parts, end = answer["parts"], answer["conclusion"]
    takeaway = end["narration"].strip().rstrip("。") + "。"
    wish = greetings.greeting(slot)  # 特殊節日才有

    def rows(text: str) -> str:
        return "\n".join(row.strip() for row in text.split("\n") if row.strip())

    return {
        "slot": slot.isoformat(),
        "published": g.iso_utc(chosen["datetime"]),
        "approx": False,
        "source": chosen.get("source") or "Finnhub",
        "url": chosen["url"],
        "title": answer["title"].strip(),
        **{key: answer[key].strip() for key in ("market", "news", "tone", "watch")},
        "conclusion": takeaway,
        "narration": {**{part: parts[part]["narration"].strip() for part in PARTS},
                      END: f"{takeaway}{greetings.spoken(slot)}{INVITE}"},
        "quick": {
            "dataTime": f"{now.astimezone(TAIPEI):%m/%d %H:%M}",
            "scenes": [{"key": part,
                        "headline": rows(parts[part]["headline"]),
                        "visual": resolve_visual(parts[part]["visual"], catalog)} for part in PARTS]
                      + [{"key": END, "headline": rows(end["headline"]), "visual": {**CLOSING, **({"greeting": wish} if wish else {})}}],
        },
    }


def next_week(now: datetime) -> list[str]:
    """下週行事曆；一件事都沒有就不做這支。"""
    import week_calendar

    market = json.loads((g.ROOT / "data" / "market.json").read_text(encoding="utf-8"))
    calendar = week_calendar.build(now, market["stocks"])
    if not calendar:
        alert.add(f"{MORNING_HOUR:02d}:00 Shorts", "下週沒有重要的經濟數據、財報或休市，所以今天的「下週重點」Shorts 不做。這不是故障，不用處理，可以直接關閉。")
        raise g.ReportError("下週沒有重要事件，這支「下週重點」不做。")
    return [line.replace("本週", "下週") for line in week_calendar.describe(calendar)]


def generate(slot: datetime, now: datetime, candidates: list[dict], world: dict, recent: list[dict], show_prompt: bool = False) -> dict | None:
    catalog = load_catalog(world, now)
    try:
        catalog = crosscheck.check_catalog(catalog, min(now, datetime.now(timezone.utc)))  # 試做未來的時段時，用現在的行情核對
    except crosscheck.CheckError as error:
        alert.add(f"{slot.astimezone(TAIPEI):%H:%M} Shorts",
                  f"{slot.astimezone(TAIPEI):%H:%M} 的 Shorts 先不發布。\n\n原因：{error}\n\n接下來一小時會自動重試，資料恢復正常就會補做。")
        raise
    if slot.astimezone(TAIPEI).hour == 14 and taiwan_session(slot) and "^TWII" not in catalog:
        raise g.ReportError("還沒有台股今天的收盤價，先不製作（下一次排程會補做）。")
    if len(catalog) < 8:
        raise g.ReportError(f"行情只讀到 {len(catalog)} 檔，資料不足，先不製作。")
    rate = world.get("^TNX") or {}
    extra = [f"美國 10 年期公債殖利率：{rate['price']:.2f}%，前收 {rate['prev']:.2f}%（不能放上圖表）"] if rate.get("price") and rate.get("prev") else []
    if is_sunday_short(slot):
        extra += ["", *next_week(now)]
    prompt = build_prompt(slot, now, candidates, catalog, extra, recent)
    if show_prompt:
        print(f"{SYSTEM}\n\n{prompt}")
        return None
    market_text = "\n".join([*catalog_lines(catalog), *extra])
    answer, problems = None, []
    for attempt in range(5):
        answer = ask(prompt, answer, problems)
        problems = validate(answer, candidates, catalog, market_text, slot) + repeat_problems(answer, slot, recent, catalog, attempt)
        if not problems:
            return build_report(answer, candidates, catalog, slot, now)
        print(f"第 {attempt + 1} 次腳本未通過檢查：", *problems, sep="\n  - ", file=sys.stderr)
    raise g.ReportError("腳本未通過檢查，這個時段不寫入。")
