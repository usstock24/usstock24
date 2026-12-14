"""哪些行情可以放在一起比較：時間點與基準相同才行。

- 期貨的漲跌（盤中、相對前一次結算）不能和指數、個股的收盤漲跌相比。
- 美股和台股收盤時間不同，漲跌幅不能互比；只能依時間先後說「昨晚美股的漲跌，可能影響今天的台股」。

quick_short.py（每日三報）、make_longform.py（長影片）、make_threads_draft.py（Threads 草稿）共用。
"""
from __future__ import annotations

import re

RULES = """## 比較的規則（很重要）
- 只有時間點和基準相同的漲跌幅才能互相比較，例如同一晚收盤的美股指數與個股、同一天收盤的台股與台股個股、同一時間的各檔美股期貨。
- 期貨的漲跌不能和任何收盤漲跌比較，也不能和指數、個股放在一起當成反差。錯誤例子：「台股重挫，美股期貨卻小漲」「費半昨晚重挫，期貨今晚卻走高」。
- 美股和台股收盤時間不同，漲跌幅不能互比。錯誤例子：「台股跌得比費半還深」「台股跌 5%，費半當晚卻反彈 4%」「台積電 ADR 和台積電方向相反」。
- 美股和台股只能照時間先後說影響：前一晚美股的漲跌，「可能影響」當天台股。正確例子：「昨晚費半重挫，今天台股開盤可能受影響。」「昨晚美股科技股大跌，今天台股也收跌。」
  不要說成一定的因果；也不要反過來用台股的漲跌對照之後才開盤的美股。"""

_US = (r"美股(?!\s*(?:期貨|盤前|開盤|夜盤|觀測))|費半|費城半導體|那斯達克(?!\s*(?:100\s*)?期貨)|標普(?!\s*(?:500\s*)?期貨)|道瓊(?!\s*(?:工業\s*)?期貨)"
       r"|ADR|輝達|博通|美光|特斯拉|蘋果|微軟|超微|亞馬遜")
GROUPS = {
    "台股": re.compile(r"台股(?!觀測)|加權指數|台積電(?!\s*ADR)|聯發科|鴻海|台達電|廣達|日月光|聯電|南亞科|富邦金|台塑化"),
    "美股": re.compile(_US),
    "歐股": re.compile(r"歐股|歐洲斯托克|德國 ?DAX|英國富時"),
    "期貨": re.compile(r"(?<!黃金)(?<!原油)期貨"),
}
MOVES = re.compile(r"漲|跌|挫|反彈|走高|走低")
WORDS = re.compile(r"比(?!特幣|重|例|率|賽|方)|卻|反而|反倒|倒是|抗跌|跑[贏輸]|沒有?跟上|唱反調|方向相反|兩樣情|脫鉤|不同調|落差|差距")


def mixed(text: str, strict: bool = False) -> str | None:
    """找出把不同時間點的市場拿來對比的句子，回傳說明；沒有就回傳 None。
    strict＝標題類短文字：期貨和其他市場並列就算，不必有「卻」「比」這類字。"""
    for sentence in re.split(r"[。！]", text):
        sentence = re.sub(r"(?:輝達|博通|美光|特斯拉|蘋果|微軟|超微|亞馬遜)(?:的|和|、|公布)*財報", "財報", sentence)  # 財報日程不是行情
        found = [name for name, pattern in GROUPS.items() if pattern.search(sentence)]
        if len(found) > 1 and (WORDS.search(sentence) or (strict and "期貨" in found)):
            return f"「{' '.join(sentence.split())}」把{'、'.join(found)}放在一起對比，但時間點或基準不同，不能比較"
        tw, us = GROUPS["台股"].search(sentence), GROUPS["美股"].search(sentence)
        if tw and us and tw.start() < us.start() and len(MOVES.findall(sentence)) > 1:
            return (f"「{' '.join(sentence.split())}」先講台股漲跌、再拿美股漲跌對照，順序反了；"
                    "只能先講前一晚美股，再說可能影響當天台股")
    return None


def basis(item: dict) -> str:
    """行情的比較組；同一組才能畫在同一張圖。"""
    symbol, status = item["symbol"], item["status"]
    if symbol.endswith("=F"):
        market = "期貨"
    elif symbol in ("TWD=X", "DX-Y.NYB"):
        market = "匯率"
    elif symbol == "BTC-USD":
        market = "加密貨幣"
    elif symbol.endswith(".TW") or symbol in ("^TWII", "^N225", "^KS11", "^HSI", "000001.SS"):
        market = "亞股"
    elif symbol in ("^STOXX50E", "^GDAXI", "^FTSE"):
        market = "歐股"
    else:
        market = "美股"
    return f"{market}{item['when'] if status == 'closed' else '盤前' if status == 'pre' else '交易中'}"


def is_taiwan(item: dict) -> bool:
    return item["symbol"].endswith(".TW") or item["symbol"] == "^TWII"


def us_then_taiwan(first: dict, second: dict) -> bool:
    """前一張是已收盤的美股、後一張是之後才開盤的台股：可以用先後順序呈現（不是比較幅度）。"""
    return basis(first).startswith("美股") and first["status"] == "closed" and is_taiwan(second) and first["time"] < second["time"]
