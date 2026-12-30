#!/usr/bin/env python3
"""每日橫式長影片（16:9）：週二到週六「美股收盤總整理」（FOCUS_FROM 起用 focus_longform.py 的新版，約 4 分半）、週日「美股一週回顧」。

流程：
1. 收集資料：美股四大指數近 2 個月走勢（data/market.json）、個股當日漲跌、全球行情、
   前一天的快報重點，以及最近 12 小時的候選新聞。
2. 請 Claude 寫成分段腳本（開場、指數、個股、3～5 則新聞、台股觀察、結尾），每段附畫面重點。
3. 檢查數字都來自資料、長度合理；不合格就請 Claude 修改（最多 5 次）。
4. ElevenLabs 整段念完，依每段時間切畫面，交給 Remotion 的 Longform 版型產生影片。

5. 每日排程（--daily）：台灣時間 06:53 那次排程執行（06:52～07:15 之間都可補做）；收盤總整理要前一晚美股有開盤，
   一週回顧（週日，用 data/archive.json 整週的重點時段快報）每週固定做；今天還沒做過才做，
   做好上傳 YouTube（預約 07:30 公開、附章節與縮圖），紀錄寫進 data/longform.json 給網站顯示，
   旁白稿寫進 data/articles/ 給網站產生文章頁（build_articles.py）。

用法：
  python scripts/make_longform.py --daily                # 排程用
  python scripts/make_longform.py --now 2026-12-11T06:40:00+08:00 --out preview/longform.mp4  # 試做
  python scripts/make_longform.py --script-only   # 只產生腳本（不念、不做影片）
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import alert  # noqa: E402
import build_articles  # noqa: E402
import compare  # noqa: E402
import crosscheck  # noqa: E402
import direction  # noqa: E402
import generate_report as g  # noqa: E402
import greetings  # noqa: E402
import make_video as mv  # noqa: E402
import week_calendar  # noqa: E402
from slots import TAIPEI, is_sunday_short, red_up  # noqa: E402

LONGFORM_FILE = ROOT / "data" / "longform.json"
KEEP_LONGFORM = 30           # 網站保留最近幾支
# 06:53 那次排程製作：美股公司多在盤後（台灣清晨 5 點多）公布財報，6 點寫稿常常還沒有新聞。
# 06:45、06:53 兩次排程都可以做（06:52 起）；排程延遲時 07:15 前都還可以補做，07:30 公開。
# 07:45 之後是補做：行情對不上而沒做時，資料恢復正常就晚一點公開（避開 07:30～07:44，才不會耽誤 08:00 的 Shorts）
DAILY_WINDOWS = [((6, 52), (7, 30)), ((7, 45), (9, 0))]
PUBLISH_TIME = (7, 30)       # 預約公開時間（台灣時間）
FPS = 30
FOCUS_FROM = "2026-12-31"     # 這天起，平日的收盤總整理改用新版（focus_longform.py，一支只講一件大事）；改成 None 就回到舊版
WEEKDAYS = "一二三四五六日"
INDEX_NAMES = ["標普 500", "那斯達克", "道瓊", "費城半導體"]  # 與 data/market.json 的 indexHistory 順序相同
SCRIPT_ATTEMPTS = 5
SCRIPT_CHARS = (1300, 2500)  # 全片旁白字數（1.1 倍速約 5～8 分鐘）
NEWS_SECTIONS = (3, 5)
POINT_MAX = 34
NEWS_POINT_MAX = 27  # 重點新聞右側有「可能影響」，左邊較窄
NOTICE = "以上內容僅供參考，不構成投資建議。"
OUTRO = "免費提供即時資訊，幫忙按個讚加訂閱，支持一下！"

SECTION_SCHEMA = {
    "type": "object",
    "properties": {
        "heading": {"type": "string"},
        "source": {"type": "string"},
        "points": {"type": "array", "items": {"type": "string"}},
        "narration": {"type": "string"},
    },
    "required": ["heading", "source", "points", "narration"],
    "additionalProperties": False,
}
# 重點新聞可能影響的個股或大盤。direction：up 可能漲、down 可能跌、unknown 看不準（畫面標「受影響」）。
IMPACT_MAX = 3        # 畫面右側放得下
IMPACT_NAME_MAX = 8.5   # 以中文字寬計，英數字算 0.6
NEWS_SCHEMA = {
    **SECTION_SCHEMA,
    "properties": {
        **SECTION_SCHEMA["properties"],
        "impacts": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "reason": {"type": "string"},
                           "direction": {"type": "string", "enum": ["up", "down", "unknown"]}},
            "required": ["name", "reason", "direction"],
            "additionalProperties": False,
        }},
    },
    "required": [*SECTION_SCHEMA["required"], "impacts"],
}
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "intro": {"type": "string"},
        "indices": {"type": "string"},
        "stocks": {"type": "string"},
        "news": {"type": "array", "items": NEWS_SCHEMA},
        "taiwan": SECTION_SCHEMA,
        "closing": {"type": "string"},
    },
    "required": ["title", "intro", "indices", "stocks", "news", "taiwan", "closing"],
    "additionalProperties": False,
}

# 一週回顧多一段「本週重點行事曆」的旁白；畫面上的日期與數字由 week_calendar.py 直接填。
CALENDAR_SCHEMA = {**OUTPUT_SCHEMA, "properties": {**OUTPUT_SCHEMA["properties"], "calendar": {"type": "string"}},
                   "required": [*OUTPUT_SCHEMA["required"], "calendar"]}
CALENDAR_CHARS = (80, 300)
CALENDAR_FIELD = """

另外多一個欄位：
- calendar（本週重點行事曆，約 130～220 字）：畫面會列出資料中「本週重點行事曆」的全部項目，這段旁白帶觀眾看一遍。用「接著看本週的重點行事曆」開頭，依日期先後講，★ 的項目多講一句市場為什麼關心，其他簡單帶過，同一天的項目合在一起講。
  - 只能講清單裡的項目，日期、時間、預估值與前值照抄；時間用口語（例如「週三晚上九點半」「週四凌晨三點」），不要念出 21:30。
  - 沒有預估值的就不要說預估值。財報是美國日期，說「預計公布」，不要說盤前或盤後。休市和提早收盤一定要提醒。
  - 只說公布什麼、市場在看什麼，不預測結果與漲跌。
- 行事曆排在 taiwan 段之前。taiwan 段縮短為約 150～220 字，行事曆講過的日期、時間與數字不要重述，只講市場在觀察什麼、上週美股對本週台股的影響。
- 其他段落也不要先把行事曆的內容講完。全片旁白合計約 1600 到 2200 字。"""

KINDS = {  # 長影片類型 → 系列名稱
    "daily": "美股收盤總整理",     # 週二到週六：前一晚美股收盤
    "weekly": "美股一週回顧",      # 週日：上週重點、週末消息與本週美股及台股看點
}
AUDIENCE = {
    "daily": "早上通勤時收看",
    "weekly": "週日早上收看，想一次掌握剛結束這一週的美股重點，以及接下來一週美股與台股的看點",
}
RULES = """寫作規則：
- 繁體中文、台灣慣用語，口語、清楚、有節奏，像電視財經主播。
- 美股收盤後才公布的消息，不能說成昨晚漲跌的原因；看不出公布時間時，分開講就好，不要連成因果。
- 只能使用提供的資料。不得加入資料中沒有的數字、公司、事件或推測的原因。數字照抄資料，不要自行換算或四捨五入。
- 漲跌只寫「漲、跌、收漲、收跌」，不要用「收紅」「收黑」「全紅」這類顏色說法（台灣和美國的漲跌顏色相反）。
- 只描述市場，不給買賣建議：不得出現買入、賣出、加碼、減碼、布局、進場、出場、停損、目標價等字眼，不保證報酬。
- 指數只講漲跌幅（%），不要念點位或漲跌幾點，例如不說「收在 7349.16 點」「大漲 1057 點」「跌破五萬點」；畫面上已經有點位。講走勢時用「回到一個月前的水準」「連漲四天」這類說法。
- 不要重複：每一段都要講新的資訊，同一個數字全片只講一次。
- 旁白不用括號、網址或英文代號的解釋；公司用中文名稱（例如輝達、台積電 ADR）。

"""
IMPACT_RULES = """

news 每段另有 impacts（畫面上標示「可能影響」的個股或大盤，不會念出來），1 到 3 個，最重要的放前面：
- name：大盤只能寫「標普 500」「那斯達克」「道瓊」「費城半導體」；個股寫中文名稱，要和這段旁白用的名稱相同，而且這段旁白、重點或小標有提到。不要寫產業、商品、殖利率或還沒上市的公司。
- reason：一句話說明這則新聞為什麼可能影響它（只供檢查，不會顯示）。
- direction：只看這則新聞本身，對它接下來偏多還是偏空。
  - 主要影響清楚就要寫 up 或 down，不需要百分之百確定（畫面寫的是「可能漲」「可能跌」）。例如：升息機率升高、殖利率上升 → 那斯達克 down；通膨降溫 → 標普 500 up；出口管制收緊 → 受限的晶片公司 down；財測優於預期、拿到大訂單、需求增加 → 該公司 up；被調查、被控告、財測不如預期 → 該公司 down；油價上漲 → 石油公司 up。
  - 只有利多和利空差不多重、新聞沒有說到好壞，或財報好但股價已因此大跌這類互相矛盾的情況，才寫 unknown。
  - 不要只因為昨晚漲或跌就寫同一個方向，要有新聞上的理由；reason 要說出這個理由，並和 direction 一致。
- 整體利率、通膨、政策、地緣政治的消息優先標大盤；只和個別公司有關的消息優先標個股。
- 同一個名稱在不同段落不能一個 up、一個 down；方向不同時都寫 unknown。
- 這是依新聞推估，旁白不要因此加上漲跌預測。"""


FIELDS = {
    "daily": """各欄位：
- title：影片標題，22 字以內，點出昨晚美股最重要的事，例如「聯準會升息 科技股重挫 美光逆勢大漲」。用半形空格隔開各個內容（每個內容 12 字以內），同一個內容裡面不要有空格。
- intro（開場，約 60～90 字）：「早安，這裡是美股觀測站。今天是 X 月 X 日星期 X，」接著用兩三句預告今天的重點。
- indices（指數，約 110～180 字）：美股四大指數昨晚收盤漲跌幅（只講 %，不念點位），以及近幾週的走勢（資料中有近 2 個月的收盤價，可以說「近一個月累計漲跌」這類由資料直接算出的結論時，只能說方向，不要自己算出新的百分比）。
- stocks（個股，約 150～220 字）：從大型股當日漲跌中挑出漲跌最大、最值得一提的 4 到 6 檔，說明漲跌幅；若新聞或快報有提到原因才講原因。
- news（新聞，3 到 5 段，每段約 180～280 字）：依重要性排列昨晚到現在的大事。每段：
  - heading：12 字以內的小標
  - source：消息來源（例如 CNBC、Yahoo、美聯社）
  - points：畫面上的 2 到 3 條重點，每條 22 字以內
  - narration：交代發生什麼事、背景、對市場的影響，說出消息來源
- taiwan（今天美股及台股觀察，約 180～260 字）：先講美股，再講台股，兩邊都要講到。美股：今晚開盤前後值得留意的事件與消息（例如經濟數據、財報、聯準會官員談話），以及市場在看什麼；台股：今天可能受到哪些昨晚消息影響（例如台積電 ADR、費城半導體、美光、輝達的漲跌）。heading 用「今天美股及台股看什麼」，source 用「綜合整理」，points 2 到 3 條，美股與台股至少各一條，開頭寫明「美股：」或「台股：」。只用資料中出現的事件與時間，資料沒有明確時間就不要說時間。不得預測漲跌或給操作建議，只說「值得留意」。
- closing（結尾，約 40～60 字）：一兩句總結今天的市場氣氛。影片會自動在最後加上免責聲明與訂閱口播，不必寫。

全片旁白（intro、indices、stocks、各段 news.narration、taiwan.narration、closing）合計約 1500 到 2100 字。""",
    "weekly": """各欄位：
- title：影片標題，22 字以內，點出上週美股最重要的主線，可帶到本週最大看點，例如「聯準會升息 美股週線收跌 本週看美光財報」。用半形空格隔開各個內容（每個內容 12 字以內），同一個內容裡面不要有空格。
- intro（開場，約 60～90 字）：「早安，這裡是美股觀測站。今天是 X 月 X 日星期日，」接著說這是美股一週回顧，用兩三句預告上週主線與本週看點。用詞統一：剛結束的這一週（週一到週五）叫「上週」，明天開始的一週叫「本週」。
- indices（指數，約 110～180 字）：美股四大指數上週漲跌幅（資料已算好，照抄；只講 %，不念點位），一開始就講完四大指數的整週漲跌幅；上週的起伏挑最重要的一兩天講（對照「上週每天的重點」），不要逐日把每個指數都念一遍，以及和約一個月前相比的方向（只說方向，不要自己算新的百分比）。
- stocks（個股，約 150～220 字）：從大型股「上週漲跌」挑出漲跌最大、最值得一提的 4 到 6 檔，說明漲跌幅；每日重點或新聞有提到原因才講原因。
- news（3 到 5 段，每段約 180～260 字）：先講上週最重要的 2 到 3 件大事，再講 1 到 2 則週末（上週五收盤後到現在）的新消息。同一件事只講一次：週末消息若是上週大事的後續，就併進同一段。每段：
  - heading：12 字以內的小標
  - source：消息來源（多家報導可寫「綜合整理」）
  - points：畫面上的 2 到 3 條重點，每條 22 字以內
  - narration：交代哪一天發生什麼事、市場當時怎麼反應、對後續的影響
- taiwan（本週美股及台股看點，約 200～280 字）：先講美股，再講台股，兩邊都要講到。美股：本週值得留意的財報、經濟數據、聯準會官員談話、政策與產業消息，以及市場在看什麼；台股：上週美股的變化對本週台股的影響（例如台積電 ADR、費城半導體、記憶體與 AI 供應鏈）。heading 用「本週美股及台股看什麼」，source 用「綜合整理」，points 2 到 3 條，美股與台股至少各一條，開頭寫明「美股：」或「台股：」。只用資料中出現的事件與日期，資料沒有明確日期就不要說日期；前面 news 講過的內容不要重述。不得預測漲跌或給操作建議。
- closing（結尾，約 40～60 字）：一兩句總結上週氣氛與本週關注重點。影片會自動在最後加上免責聲明與訂閱口播，不必寫。

title 以美股主線為主；今天是週日，台股與美股都沒有開盤，不要說「今天開盤」。

全片旁白（intro、indices、stocks、各段 news.narration、taiwan.narration、closing）合計約 1500 到 2100 字。""",
}


TAIWAN_CLOSED_NOTE = """

今天台股休市（週六或台灣假日），以下規定優先於上面的欄位說明：
- title、intro、closing 都不要提台股、台股開盤或「今天台股看什麼」這類觀盤重點。
- taiwan 段改成「週末觀察」：heading 用「週末觀察重點」，source 用「綜合整理」，說明這次美股收盤之後、下一個交易日之前值得留意的消息與事件（只用資料中出現的，資料沒有明確日期就不要說日期）；可以提到台積電 ADR 等與台灣相關的變化，但不要說「今天台股」。"""


def taiwan_open(now: datetime) -> bool:
    return g.taiwan_session(now)


def system_prompt(kind: str, tw_open: bool = True, calendar: bool = False) -> str:
    note = TAIWAN_CLOSED_NOTE if kind == "daily" and not tw_open else ""
    return (f"你是台灣財經 YouTube 頻道「美股觀測站 24H」的主編，負責早上 7:30 的橫式長影片「{KINDS[kind]}」。\n"
            f"這是一支 5 到 8 分鐘的影片，觀眾是台灣的上班族投資人，{AUDIENCE[kind]}。\n\n" + RULES + compare.RULES + "\n\n" + FIELDS[kind] + IMPACT_RULES + note
            + (CALENDAR_FIELD if calendar else ""))


def kind_for(now: datetime) -> str:
    """台灣時間週日做一週回顧，其他天做前一晚的收盤總整理（週一因前一天美股休市，不會製作）。"""
    return "weekly" if now.astimezone(TAIPEI).weekday() == 6 else "daily"



def week_bars(history: list) -> tuple[list, float | None]:
    """最後一根 K 棒所在那一週（週一起）的 K 棒，以及上一週最後的收盤價。"""
    last_day = date.fromisoformat(history[-1][0])
    monday = (last_day - timedelta(days=last_day.weekday())).isoformat()
    week = [bar for bar in history if bar[0] >= monday]
    before = [bar for bar in history if bar[0] < monday]
    return week, (before[-1][4] if before else None)


def check_market(now: datetime) -> None:
    """長影片只用「最近一個已收盤交易日、而且和前一個交易日相比」的行情；對不起來就不做，寧可晚出也不要報錯。"""
    import pandas as pd
    market = json.loads((ROOT / "data" / "market.json").read_text(encoding="utf-8"))
    nyse = g.calendar(g.US_CALENDAR)
    at = pd.Timestamp(now).tz_convert("UTC")
    sessions = nyse.sessions_in_range((at - pd.Timedelta(days=20)).date().isoformat(), at.date().isoformat())
    want = [str(day.date()) for day in sessions if nyse.session_close(day) <= at][-6:]
    for name, history in zip(INDEX_NAMES, market["indexHistory"]):
        have = [bar[0] for bar in history[-6:]]
        if have != want:
            raise crosscheck.CheckError(f"{name}的行情日期不對（有 {have}，應該是 {want}），這次不做長影片。")


def weekly_rows(market: dict) -> list[list]:
    """一週回顧的個股：把「近 7 日」換成整週漲跌幅，和四大指數同一個起算日；沒有資料的個股不用。"""
    weeks = market.get("stockWeeks") or {}
    rows = [[*row[:3], weeks[row[0]], *row[4:]] for row in market["stocks"] if weeks.get(row[0]) is not None]
    if len(rows) < len(market["stocks"]) / 2:
        raise crosscheck.CheckError("大部分個股沒有整週漲跌幅，這次不做一週回顧。")
    return rows


def collect(now: datetime, kind: str = "daily", verify: bool = True) -> tuple[str, dict]:
    """組出給 Claude 的資料，並回傳畫面需要的結構化資料。verify：先和第二個來源核對，對不上就丟出錯誤。"""
    market = json.loads((ROOT / "data" / "market.json").read_text(encoding="utf-8"))
    if verify:
        market = crosscheck.check_market(market, min(now, datetime.now(TAIPEI)))  # 試做未來的時段時，用現在的行情核對
    reports = json.loads((ROOT / "data" / "reports.json").read_text(encoding="utf-8"))["reports"]
    slot = g.target_slot(now)

    local = now.astimezone(TAIPEI)
    lines = [f"現在時間：{local:%Y-%m-%d %H:%M}（台灣時間）",
             f"今天是 {local.month} 月 {local.day} 日 星期{WEEKDAYS[local.weekday()]}", "",
             f"## 美股四大指數（{market['label']}）"]
    series = []
    weekly = kind != "daily"
    week_word = "上週"
    for name, history in zip(INDEX_NAMES, market["indexHistory"]):
        closes = [bar[4] for bar in history]
        last, prev = closes[-1], closes[-2]
        change = (last / prev - 1) * 100
        month = closes[-22] if len(closes) >= 22 else closes[0]
        lines.append(f"{name}：收 {last:.2f}，當日 {change:+.2f}%；"
                     f"約一個月前（{history[-22][0] if len(history) >= 22 else history[0][0]}）收 {month:.2f}；"
                     f"近 10 日收盤 {', '.join(f'{c:.2f}' for c in closes[-10:])}")
        if weekly:
            week, base = week_bars(history)
            if base:
                change = (last / base - 1) * 100
                days, prior = [], base
                for bar in week:
                    days.append(f"{bar[0][5:]} 收 {bar[4]:.2f}（{(bar[4] / prior - 1) * 100:+.2f}%）")
                    prior = bar[4]
                lines.append(f"　{name}{week_word}（{week[0][0][5:]}～{week[-1][0][5:]}）：前一週收 {base:.2f}，"
                             f"{week_word}累計 {change:+.2f}%；每日 " + "、".join(days))
        series.append({"name": name, "close": round(last, 2), "change": round(change, 2),
                       "history": [round(c, 2) for c in closes[-44:]], "dates": [bar[0] for bar in history[-44:]]})

    if weekly:
        market = {**market, "stocks": weekly_rows(market)}
    span = week_word if weekly else "近 7 日"
    lines += ["", f"## 美國大型股（當日漲跌幅、{span}漲跌幅、市值十億美元）"]
    for code, name, price, week, cap, day in market["stocks"]:
        lines.append(f"{name}（{code}）：{price:.2f} 美元，當日 {day:+.2f}%，{span} {week:+.2f}%，市值 {cap:.0f}")

    try:
        world = g.load_world(None)
        lines += ["", "## 全球行情（Yahoo，約延遲 15 分鐘）", *g.describe_world(world, now)]
    except Exception as error:  # noqa: BLE001
        print(f"警告：全球行情讀取失敗（{error}）", file=sys.stderr)

    def report_line(report: dict) -> str:
        at = datetime.fromisoformat(report["slot"]).astimezone(TAIPEI)
        return (f"{at:%m/%d %H:%M}｜{report.get('series', '')}｜{report['title']}｜盤勢：{report['market']}｜"
                f"新聞（{report.get('source', '')}）：{report['news']}｜觀察：{report['watch']}")

    if kind == "weekly":
        archive = json.loads(g.ARCHIVE_FILE.read_text(encoding="utf-8"))["reports"] if g.ARCHIVE_FILE.exists() else []
        since = (slot - timedelta(days=7)).isoformat()
        lines += ["", "## 上週每天的重點（每天三個重點時段的快報，台灣時間）"]
        lines += [report_line(r) for r in sorted(archive, key=lambda r: r["slot"]) if since <= r["slot"] < slot.isoformat()
                  and not is_sunday_short(datetime.fromisoformat(r["slot"]))]  # 上週日那支是預告，不是發生過的事
        days = [v for v in read_longform()["videos"]
                if v.get("series", KINDS["daily"]) == KINDS["daily"] and v["date"] >= since[:10]]
        if days:
            lines += ["", "## 上週每天早上的收盤總整理影片"]
            lines += [f"{v['date']}｜{v['title']}｜{v['summary']}｜段落：{'、'.join(c[1] for c in v.get('chapters', []))}"
                      for v in sorted(days, key=lambda v: v["date"])]
    else:
        start = slot - timedelta(hours=18)
        recent = sorted([r for r in reports if start.isoformat() <= r["slot"] <= slot.isoformat()], key=lambda r: r["slot"])
        lines += ["", "## 前一天的快報重點"]
        lines += [report_line(r) for r in recent]

    news_hours = {"daily": 12, "weekly": 48}[kind]
    try:
        news, _ = g.load_inputs(None, slot)
        candidates = g.pick_candidates(news, now, set(), news_hours, 40)  # 已不寫每小時快報，多看一些新聞補足
        lines += ["", f"## 最近 {news_hours} 小時的新聞"]
        for item in candidates:
            lines.append(f"- [{item.get('source')}] {g.taipei_label(item['datetime'])}｜{item['headline']}｜{g.clip(item.get('summary'))}")
    except Exception as error:  # noqa: BLE001
        print(f"警告：新聞讀取失敗（{error}）", file=sys.stderr)

    col = 3 if weekly else 5  # 一週回顧用整週漲跌（weekly_rows 換過）
    movers = sorted(market["stocks"], key=lambda row: abs(row[col]), reverse=True)[:8]
    data = {
        "kind": kind,
        "series": KINDS[kind],
        "marketLabel": f"{week_word}漲跌 · {market['label'].split(' · ')[0]}" if weekly else market["label"],
        "moversLabel": f"{week_word}漲跌幅最大" if weekly else "當日漲跌幅最大",
        "indices": series,
        # 檢查文字的漲跌方向用（一週回顧用整週漲跌）
        "changes": {**{s["name"]: s["change"] for s in series}, **{r[1]: r[col] for r in market["stocks"]}},
        "movers": [{"code": r[0], "name": r[1], "price": r[2], "change": r[col]} for r in movers],
    }
    if weekly:
        try:
            data["calendar"] = week_calendar.build(now, market["stocks"])
        except Exception as error:  # noqa: BLE001  行事曆做不出來就略過這一段，不影響影片
            print(f"警告：本週行事曆製作失敗（{type(error).__name__}），略過這一段。", file=sys.stderr)
        if data.get("calendar"):
            lines += ["", *week_calendar.describe(data["calendar"])]
    return "\n".join(lines), data


def ask(prompt: str, feedback: str | None, kind: str = "daily", tw_open: bool = True, calendar: bool = False) -> dict:
    import anthropic

    content = prompt if not feedback else f"{prompt}\n\n## 上一版未通過檢查，請修正\n{feedback}"
    # 輸出較長，用串流避免逾時，最後取完整回應。
    with anthropic.Anthropic().beta.messages.stream(
        model=g.MODEL,
        max_tokens=24000,
        system=system_prompt(kind, tw_open, calendar),
        messages=[{"role": "user", "content": content}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": CALENDAR_SCHEMA if calendar else OUTPUT_SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"Claude 未完成腳本（{response.stop_reason}）")
    return json.loads("".join(b.text for b in response.content if b.type == "text"))


def narration_parts(script: dict, now: datetime | None = None) -> list[tuple[str, str]]:
    parts = [("intro", script["intro"]), ("indices", script["indices"]), ("stocks", script["stocks"])]
    parts += [(f"news{i}", section["narration"]) for i, section in enumerate(script["news"])]
    if script.get("calendar"):
        parts.append(("calendar", script["calendar"].strip()))
    parts += [("taiwan", script["taiwan"]["narration"]), ("closing", script["closing"].strip()), ("outro", NOTICE + (greetings.spoken(now) if now else "") + OUTRO)]
    return parts


# 指數點位：三位數以上或帶小數的「…點」、「五萬點」；時間（9 點、21:30）和百分點不算
LEVEL = re.compile(r"\d[\d,]{2,}(?:\.\d+)?\s*點|\d+\.\d+\s*點|[一二兩三四五六七八九十]+[百千萬][一二三四五六七八九十百千萬]*點")


def impact_problems(news: list[dict]) -> list[str]:
    problems, seen = [], {}
    for i, section in enumerate(news):
        impacts = section["impacts"]
        if not 1 <= len(impacts) <= IMPACT_MAX:
            problems.append(f"news[{i}].impacts 要有 1 到 {IMPACT_MAX} 個（目前 {len(impacts)} 個）")
        text = " ".join([section["heading"], *section["points"], section["narration"]])
        names = [impact["name"] for impact in impacts]
        if len(set(names)) != len(names):
            problems.append(f"news[{i}].impacts 有重複的名稱")
        for impact in impacts:
            name = impact["name"]
            if sum(0.6 if ch.isascii() else 1 for ch in name) > IMPACT_NAME_MAX:
                problems.append(f"news[{i}].impacts 的名稱「{name}」太長，請用較短的常用名稱")
            if name not in INDEX_NAMES and name.replace(" ADR", "") not in text:
                problems.append(f"news[{i}].impacts 的「{name}」在這段旁白與重點都沒有提到，請刪掉或改成有提到的名稱")
            if impact["direction"] != "unknown":
                if seen.setdefault(name, impact["direction"]) != impact["direction"]:
                    problems.append(f"impacts 的「{name}」在不同段落一個 up、一個 down，請都改成 unknown")
    return problems


INDEX_PERCENTS = 8  # indices 段最多幾個百分比，太多聽不進去


def validate(script: dict, source: str, indices: list[dict] | None = None, changes: dict | None = None,
             weekly: bool = False) -> list[str]:
    problems = []
    missing = [f"{i['name']} {abs(i['change']):.2f}%" for i in indices or [] if f"{abs(i['change']):.2f}" not in script["indices"]]
    if missing:
        problems.append(f"indices 要講到四大指數這次的漲跌幅，還缺：{'、'.join(missing)}")
    percents = len(re.findall(r"\d\s*%", script["indices"]))
    if percents > INDEX_PERCENTS:
        problems.append(f"indices 有 {percents} 個百分比，太多了，最多 {INDEX_PERCENTS} 個；四大指數本身的漲跌幅要留著，其他只挑最重要的")
    allowed = g.numbers_in(source) | g.ALWAYS_ALLOWED
    if not NEWS_SECTIONS[0] <= len(script.get("news", [])) <= NEWS_SECTIONS[1]:
        problems.append(f"news 要有 {NEWS_SECTIONS[0]} 到 {NEWS_SECTIONS[1]} 段（目前 {len(script.get('news', []))} 段）")
    total = sum(len(text) for key, text in narration_parts(script) if key != "outro")
    if not SCRIPT_CHARS[0] <= total <= SCRIPT_CHARS[1]:
        problems.append(f"全片旁白共 {total} 字，要在 {SCRIPT_CHARS[0]}～{SCRIPT_CHARS[1]} 字之間")
    texts = {"title": script["title"], "intro": script["intro"], "indices": script["indices"],
             "stocks": script["stocks"], "closing": script["closing"]}
    if "calendar" in script:
        texts["calendar"] = script["calendar"]
        if not CALENDAR_CHARS[0] <= len(script["calendar"]) <= CALENDAR_CHARS[1]:
            problems.append(f"calendar 有 {len(script['calendar'])} 字，要在 {CALENDAR_CHARS[0]}～{CALENDAR_CHARS[1]} 字之間")
    for i, section in enumerate([*script["news"], script["taiwan"]]):
        name = f"news[{i}]" if i < len(script["news"]) else "taiwan"
        texts[f"{name}.narration"] = section["narration"]
        if not 2 <= len(section["points"]) <= 3:
            problems.append(f"{name}.points 要有 2 到 3 條")
        for j, point in enumerate(section["points"]):
            texts[f"{name}.points[{j}]"] = point
            limit = NEWS_POINT_MAX if i < len(script["news"]) else POINT_MAX
            if len(point) > limit:
                problems.append(f"{name}.points[{j}] 有 {len(point)} 字，不可超過 {limit - 4} 字左右")
    problems += impact_problems(script["news"])
    for field, text in texts.items():
        for level in LEVEL.findall(text):
            problems.append(f"{field} 寫了指數點位「{level}」，請刪掉，只講漲跌幅（%）")
        for number in g.numbers_in(text):
            if number not in allowed:
                problems.append(f"{field} 中的數字「{number}」在資料裡找不到")
        if not weekly or field in ("title", "intro"):  # 一週回顧內文會逐日講，漲跌和整週不同是正常的
            problems += direction.problems(field, text, changes or {})
        for word in g.BANNED_WORDS:
            if word in text:
                problems.append(f"{field} 出現不可使用的字眼「{word}」")
    return problems


def build_script(now: datetime, kind: str = "daily") -> tuple[dict, dict]:
    source, data = collect(now, kind)
    feedback = None
    for attempt in range(SCRIPT_ATTEMPTS):
        script = ask(source, feedback, kind, taiwan_open(now), bool(data.get("calendar")))
        problems = validate(script, source, data["indices"], data["changes"], kind != "daily")
        if not problems:
            return script, data
        print(f"第 {attempt + 1} 次腳本未通過：", *problems, sep="\n  - ", file=sys.stderr)
        # 附上上一版，只改有問題的地方；整篇重寫常會修好一處又冒出新的錯。
        feedback = ("\n".join(f"- {p}" for p in problems)
                    + "\n\n請以下面的上一版為底稿，只修改上面列出的問題，其他文字原封不動。"
                      "資料裡找不到的數字請刪掉或改成不含數字的說法（不要換算單位、不要用整數關卡），不要換成另一個新數字；"
                      "字數超過就刪次要的句子。\n\n### 上一版\n" + json.dumps(script, ensure_ascii=False))
    raise RuntimeError(f"腳本 {SCRIPT_ATTEMPTS} 次都未通過檢查")


GAP = 0.35          # 段落之間的停頓（秒）
MAX_RATE = 9.0      # 每秒超過這麼多字，代表語音漏念了一部分


def duration(path: Path) -> float:
    probe = subprocess.run([mv.tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                            str(path)], check=True, capture_output=True, text=True)
    return float(probe.stdout.strip())


MIN_RATE = 2.5      # 每秒少於這麼多字，代表時間對不上


def speak_group(texts: list[str], tmp: Path, name: str) -> tuple[Path, list, list] | None:
    """一組段落一次念完。每段都要檢查語速，太快代表漏念（整篇一起念時偶爾會漏掉最後幾句）。連續失敗就回傳 None。"""
    for attempt in range(3):
        piece = tmp / f"{name}-{attempt}.mp3"
        spans, chars = mv.eleven_timed(texts, piece)
        rates = [len(mv.spoken_text(text)) / max(end - start, 0.1) for text, (start, end) in zip(texts, spans)]
        if all(rate <= MAX_RATE for rate in rates) and (len(texts) == 1 or all(chars) and min(rates) >= MIN_RATE):
            return piece, spans, chars
        print(f"警告：{name} 語音疑似漏念（每秒 {'、'.join(f'{r:.1f}' for r in rates)} 字），重念。", file=sys.stderr)
    return (piece, spans, chars) if len(texts) == 1 else None


def speak_parts(texts: list[str], tmp: Path, out: Path, sizes: list[int] | None = None) -> tuple[list[tuple[float, float]], list[list[float] | None]]:
    """分組念再接起來。sizes：每組幾段（沒給就一段一組）。
    回傳每段在整條語音中的 (開始秒, 結束秒)，以及每個字開始念的秒數（字幕對時用）。"""
    files, spans, times, offset = [], [], [], 0.0
    queue, at = [], 0
    for size in sizes or [1] * len(texts):
        queue.append(texts[at:at + size])
        at += size
    assert at == len(texts), "分組和段落數不符"
    while queue:
        group = queue.pop(0)
        result = speak_group(group, tmp, f"part{len(files)}")
        if result is None:
            print("警告：這一組改成一段一段念。", file=sys.stderr)
            queue = [[text] for text in group] + queue
            continue
        piece, timed, chars = result
        padded = tmp / f"part{len(files)}.wav"
        subprocess.run([mv.tool("ffmpeg"), "-v", "error", "-y", "-i", str(piece), "-ar", "44100", "-ac", "1",
                        "-af", f"apad=pad_dur={GAP}", str(padded)], check=True)
        files.append(padded)
        spans += [(offset + start, offset + end) for start, end in timed]
        times += [char and [offset + t for t in char] for char in chars]
        offset += duration(padded)  # 用接起來的檔案實際長度累加，段落越多也不會越差越遠
    listing = tmp / "parts.txt"
    listing.write_text("".join(f"file '{f}'\n" for f in files), encoding="utf-8")
    subprocess.run([mv.tool("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c:a", "pcm_s16le", str(out)], check=True)
    return spans, times


def shown_impacts(impacts: list[dict], data: dict) -> list[dict]:
    """畫面上的「可能影響」：名稱、可能方向，加上已核對的實際漲跌幅（每日＝昨晚收盤，一週回顧＝上週）；沒有行情的名稱就不顯示漲跌幅。"""
    changes = data.get("changes") or {}
    return [{"name": i["name"], "direction": i["direction"],
             **({"change": changes[i["name"]]} if i["name"] in changes else {})} for i in impacts]


def compose(parts: list[tuple[str, str]], props: dict, now: datetime, out: Path, thumb: Path | None = None,
            composition: str = "Longform", still: str = "LongThumb",
            groups: list[tuple] | None = None) -> tuple[float, list[dict]]:
    """念稿、依語音切畫面、交給 Remotion 做成影片與縮圖。props：畫面資料（日期、分鏡、顏色、祝福在這裡補上）。"""
    mv.choose_voice(now)
    with tempfile.TemporaryDirectory(prefix="longform-") as tmp_name:
        tmp = Path(tmp_name)
        joined = tmp / "joined.wav"
        spans, times = speak_parts([text for _, text in parts], tmp, joined, [len(group) for group in groups] if groups else None)
        cuts = [0.0] + [spans[i][0] for i in range(1, len(parts))] + [spans[-1][1] + 1.5]
        scenes = []
        for i, (key, text) in enumerate(parts):
            frames = round(cuts[i + 1] * FPS) - round(cuts[i] * FPS)
            speech = round((spans[i][1] - cuts[i]) * FPS)
            scenes.append({"key": key, "frames": frames, "captions": mv.caption_timing(
                text, speech, frames, times[i] and [t - cuts[i] for t in times[i]])})
        seconds = sum(s["frames"] for s in scenes) / FPS
        audio = tmp / "narration.wav"
        mv.finish_audio(joined, audio, seconds)
        local = now.astimezone(TAIPEI)
        props = {**props, "dateLabel": f"{local.year} 年 {local.month} 月 {local.day} 日 星期{WEEKDAYS[local.weekday()]}",
                 "scenes": scenes, "redUp": red_up(local)}
        if greetings.greeting(now):
            props["greeting"] = greetings.greeting(now)
        props_file = tmp / "props.json"
        props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.with_name(out.stem + "-scenes.json").write_text(json.dumps(scenes, ensure_ascii=False), encoding="utf-8")
        if thumb:
            subprocess.run([mv.tool("npx"), "remotion", "still", "src/index.ts", still, str(thumb),
                            f"--props={props_file}", "--log=error"], cwd=ROOT / "video", check=True)
        silent = tmp / "silent.mp4"
        subprocess.run([mv.tool("npx"), "remotion", "render", "src/index.ts", composition, str(silent),
                        f"--props={props_file}", "--codec=h264", "--log=error", "--concurrency=100%"],
                       cwd=ROOT / "video", check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([mv.tool("ffmpeg"), "-v", "error", "-y", "-i", str(silent), "-i", str(audio),
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)],
                       check=True)
    return seconds, scenes


def render(script: dict, data: dict, now: datetime, out: Path, thumb: Path | None = None) -> tuple[float, list[dict]]:
    props = {
        "title": script["title"],
        "series": data["series"],
        "marketLabel": data["marketLabel"],
        "moversLabel": data["moversLabel"],
        "indices": data["indices"],
        "movers": data["movers"],
        "news": [{**{k: s[k] for k in ("heading", "source", "points")},
                  "impacts": shown_impacts(s["impacts"], data)} for s in script["news"]],
        "changeLabel": "昨" if data["kind"] == "daily" else "上週",
        "taiwan": {k: script["taiwan"][k] for k in ("heading", "source", "points")},
        "closing": script["closing"],
    }
    if data.get("calendar"):
        props["calendar"] = data["calendar"]
    return compose(narration_parts(script, now), props, now, out, thumb)


def chapters(script: dict, scenes: list[dict], kind: str = "daily") -> list[tuple[int, str]]:
    """YouTube 章節：每段開始的秒數與名稱。"""
    names = {"intro": "開場",
             "indices": {"daily": "美股四大指數", "weekly": "上週四大指數"}[kind],
             "stocks": {"daily": "大型股漲跌", "weekly": "上週個股漲跌"}[kind],
             "taiwan": script["taiwan"].get("heading") or "今天美股及台股看什麼", "closing": "總結",
             "calendar": "本週重點行事曆"}
    out, frame = [], 0
    for scene in scenes:
        key = scene["key"]
        if key != "outro":  # 結尾口播併在「總結」章節
            name = names.get(key) or script["news"][int(key[4:])]["heading"]
            out.append((frame // FPS, name))
        frame += scene["frames"]
    return out


def read_longform() -> dict:
    if LONGFORM_FILE.exists():
        return json.loads(LONGFORM_FILE.read_text(encoding="utf-8"))
    return {"videos": []}


def daily_due(now: datetime) -> str | None:
    """排程用：回傳不做的原因；該做就回傳 None。"""
    local = now.astimezone(TAIPEI)
    if not any(start <= (local.hour, local.minute) < end for start, end in DAILY_WINDOWS):
        return "不是製作時間（台灣時間 06:52～07:30，補做 07:45～09:00）"
    return not_expected(now)


def not_expected(now: datetime) -> str | None:
    """今天不必（再）做長影片的原因；還欠一支就回傳 None。"""
    local = now.astimezone(TAIPEI)
    ny_date = now.astimezone(g.NEW_YORK).date().isoformat()
    if kind_for(now) == "daily" and not g.calendar(g.US_CALENDAR).is_session(ny_date):
        return f"前一晚（紐約 {ny_date}）美股休市"
    if any(v["date"] == local.date().isoformat() for v in read_longform()["videos"]):
        return "今天已經做過"
    return None


def use_focus(now: datetime, kind: str, style: str = "auto") -> bool:
    if kind != "daily" or style == "old":
        return False
    return style == "new" or bool(FOCUS_FROM) and now.astimezone(TAIPEI).date().isoformat() >= FOCUS_FROM


def produce(now: datetime, kind: str, out: Path, thumb: Path, style: str = "auto", given: dict | None = None,
            script_only: bool = False) -> tuple[dict, dict, float, list[tuple[int, str]]]:
    """寫稿、念稿、做影片。回傳（文章與上傳用的稿子、資料、秒數、章節）。given：直接用這份稿子，新舊版看它的欄位。
    新版做不出來（稿子一直不合格、畫面出錯）就改用舊版，當天才不會沒有影片；行情對不上則兩版都不做。"""
    if "hook" in given if given else use_focus(now, kind, style):
        import focus_longform as focus
        try:
            script, data = (given, focus.gather(now)[1]) if given else focus.build_script(now)
            save_script(out, script, focus.narration_parts(script, now))
            if script_only:
                return focus.as_article(script), data, 0, []
            seconds, scenes = focus.render(script, data, now, out, thumb)
            return focus.as_article(script), data, seconds, focus.chapters(script, scenes, now)
        except g.ReportError:
            raise
        except Exception as error:  # noqa: BLE001
            if given or style == "new":
                raise
            print(f"警告：新版長影片做不出來（{type(error).__name__}：{error}），今天改用舊版。", file=sys.stderr)
            alert.add("長影片改用舊版", f"今天的長影片照常發布，但新版做不出來，改用舊版。\n\n原因：{type(error).__name__}：{error}")
    script, data = (given, collect(now, kind)[1]) if given else build_script(now, kind)
    save_script(out, script, narration_parts(script))
    if script_only:
        return script, data, 0, []
    seconds, scenes = render(script, data, now, out, thumb)
    return script, data, seconds, chapters(script, scenes, kind)


def save_script(out: Path, script: dict, parts: list[tuple[str, str]]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    sizes = {key: len(text) for key, text in parts}
    print("各段字數：", sizes, "合計：", sum(sizes.values()))


def publish_daily(script: dict, data: dict, now: datetime, out: Path, thumb: Path, seconds: float, marks: list[tuple[int, str]],
                  notify: bool = True, kind: str = "daily") -> None:
    import upload_youtube as up
    from datetime import timezone

    local = now.astimezone(TAIPEI)
    publish = local.replace(hour=PUBLISH_TIME[0], minute=PUBLISH_TIME[1], second=0, microsecond=0)
    record = {"date": local.date().isoformat(), "series": KINDS[kind], "title": script["title"], "summary": script["intro"],
              "seconds": round(seconds), "chapters": [[t, name] for t, name in marks],
              "publishAt": publish.isoformat()}
    creds = up.credentials(interactive=False)
    if creds is None:
        print("YouTube：尚未授權，長影片不上傳。")
    else:
        video_id = up.upload_longform(out, thumb, script, marks, local, publish, creds, notify, KINDS[kind])
        record["youtube"] = {"id": video_id, "url": f"https://youtu.be/{video_id}"}
        shown = f"預約 {publish:%H:%M} 公開" if publish > datetime.now(TAIPEI) else "已直接公開"
        print(f"YouTube：長影片已上傳（{shown}）https://youtu.be/{video_id}")
    log = read_longform()
    log["videos"] = sorted([record, *[v for v in log["videos"] if v["date"] != record["date"]]],
                            key=lambda v: v["date"], reverse=True)[:KEEP_LONGFORM]
    LONGFORM_FILE.write_text(json.dumps(log, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    build_articles.save_article(script, data, record, now)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--now", help="模擬的現在時間（台灣時間 ISO 格式）")
    parser.add_argument("--out", type=Path, default=ROOT / "preview" / "longform.mp4")
    parser.add_argument("--script-only", action="store_true")
    parser.add_argument("--daily", action="store_true", help="排程用：該做才做，做好上傳 YouTube 並更新網站資料")
    parser.add_argument("--force", action="store_true", help="與 --daily 一起用：不看時間與是否做過")
    parser.add_argument("--script", type=Path, help="直接用這份檢查過的稿子（試做產生的 longform.json），不重新寫稿")
    parser.add_argument("--no-notify", action="store_true", help="上傳時不通知訂閱者（重新製作時用）")
    parser.add_argument("--style", choices=["auto", "new", "old"], default="auto", help="平日版型：auto 依日期、new 新版、old 舊版")
    parser.add_argument("--kind", choices=list(KINDS), help="指定類型（預設依星期：週日一週回顧、其他收盤總整理）")
    args = parser.parse_args()
    args.out = args.out.resolve()  # Remotion 在 video/ 底下執行，路徑要用絕對路徑
    g.load_env_file()
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(TAIPEI)
    kind = args.kind or kind_for(now)
    if args.daily:
        reason = None if args.force else daily_due(now)
        if reason:
            print(f"長影片：{reason}，略過。")
            return
        with tempfile.TemporaryDirectory(prefix="longform-out-") as tmp_name:
            check_market(now)  # 日期連續；collect() 會再和第二個來源核對
            out, thumb = Path(tmp_name) / "longform.mp4", Path(tmp_name) / "thumb.png"
            given = json.loads(args.script.read_text(encoding="utf-8")) if args.script else None
            script, data, seconds, marks = produce(now, kind, out, thumb, args.style, given)
            print(f"長影片完成（{KINDS[kind]}，{seconds / 60:.1f} 分鐘）：{script['title']}")
            publish_daily(script, data, now, out, thumb, seconds, marks, notify=not args.no_notify, kind=kind)
        return
    print(f"類型：{KINDS[kind]}")
    given = json.loads(args.script.read_text(encoding="utf-8")) if args.script else None
    _, _, seconds, marks = produce(now, kind, args.out, args.out.with_suffix(".png"), args.style, given, args.script_only)
    if args.script_only:
        return
    print("章節：", " / ".join(f"{t // 60}:{t % 60:02d} {name}" for t, name in marks))
    print(f"長影片完成：{args.out}（{seconds / 60:.1f} 分鐘）")


if __name__ == "__main__":
    try:
        main()
    except g.ReportError as error:
        # 行情對不上而擋下來：記下原因，排程最後一步會通知
        if "--daily" in sys.argv and isinstance(error, crosscheck.CheckError):
            alert.add("長影片", f"今天的長影片先不發布。\n\n原因：{error}\n\n09:00 前會自動重試，資料恢復正常就會補做。")
        print(f"錯誤：{error}", file=sys.stderr)
        sys.exit(1)
