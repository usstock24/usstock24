#!/usr/bin/env python3
"""每日橫式長影片（16:9，約 5～8 分鐘）：週二到週六「美股收盤總整理」、週日「美股一週回顧」、週一「美股本週展望」。

流程：
1. 收集資料：美股四大指數近 2 個月走勢（data/market.json）、個股當日漲跌、全球行情、
   前一晚到現在每小時的快報，以及最近 12 小時的候選新聞。
2. 請 Claude 寫成分段腳本（開場、指數、個股、3～5 則新聞、台股觀察、結尾），每段附畫面重點。
3. 檢查數字都來自資料、長度合理；不合格就請 Claude 重寫（最多 3 次）。
4. ElevenLabs 整段念完，依每段時間切畫面，交給 Remotion 的 Longform 版型產生影片。

5. 每日排程（--daily）：台灣時間 6 點那次整點排程順便執行；收盤總整理要前一晚美股有開盤，
   一週回顧（週日，用 data/archive.json 整週的重點時段快報）與本週展望（週一）每週固定做；今天還沒做過才做，
   做好上傳 YouTube（預約 07:30 公開、附章節與縮圖），紀錄寫進 data/longform.json 給網站顯示。

用法：
  python scripts/make_longform.py --daily                # 排程用
  python scripts/make_longform.py --now 2026-12-11T06:40:00+08:00 --out preview/longform.mp4  # 試做
  python scripts/make_longform.py --script-only   # 只產生腳本（不念、不做影片）
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import generate_report as g  # noqa: E402
import make_video as mv  # noqa: E402
from slots import TAIPEI  # noqa: E402

LONGFORM_FILE = ROOT / "data" / "longform.json"
KEEP_LONGFORM = 30           # 網站保留最近幾支
DAILY_HOUR = 6               # 台灣時間 6 點那次排程製作
PUBLISH_TIME = (7, 30)       # 預約公開時間（台灣時間）
FPS = 30
WEEKDAYS = "一二三四五六日"
INDEX_NAMES = ["標普 500", "那斯達克", "道瓊", "費城半導體"]  # 與 data/market.json 的 indexHistory 順序相同
SCRIPT_CHARS = (1300, 2300)  # 全片旁白字數（1.1 倍速約 5～8 分鐘）
NEWS_SECTIONS = (3, 5)
POINT_MAX = 34
OUTRO = "以上內容僅供參考，不構成投資建議。免費提供即時資訊，幫忙按個讚加訂閱，支持一下！"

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
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "intro": {"type": "string"},
        "indices": {"type": "string"},
        "stocks": {"type": "string"},
        "news": {"type": "array", "items": SECTION_SCHEMA},
        "taiwan": SECTION_SCHEMA,
        "closing": {"type": "string"},
    },
    "required": ["title", "intro", "indices", "stocks", "news", "taiwan", "closing"],
    "additionalProperties": False,
}

KINDS = {  # 長影片類型 → 系列名稱
    "daily": "美股收盤總整理",     # 週二到週六：前一晚美股收盤
    "weekly": "美股一週回顧",      # 週日：整週重點
    "weekahead": "美股本週展望",   # 週一：週末消息與本週焦點
}
AUDIENCE = {
    "daily": "早上通勤時收看",
    "weekly": "週日早上收看，想一次掌握整週美股重點",
    "weekahead": "週一早上通勤時收看，想知道週末發生什麼、這一週要注意什麼",
}
RULES = """寫作規則：
- 繁體中文、台灣慣用語，口語、清楚、有節奏，像電視財經主播。
- 只能使用提供的資料。不得加入資料中沒有的數字、公司、事件或推測的原因。數字照抄資料，不要自行換算或四捨五入。
- 只描述市場，不給買賣建議：不得出現買入、賣出、加碼、減碼、布局、進場、出場、停損、目標價等字眼，不保證報酬。
- 不要重複：每一段都要講新的資訊，同一個數字全片只講一次。
- 旁白不用括號、網址或英文代號的解釋；公司用中文名稱（例如輝達、台積電 ADR）。

"""
FIELDS = {
    "daily": """各欄位：
- title：影片標題，22 字以內，點出昨晚美股最重要的事，例如「聯準會升息 科技股重挫 美光逆勢大漲」。
- intro（開場，約 60～90 字）：「早安，這裡是美股觀測站。今天是 X 月 X 日星期 X，」接著用兩三句預告今天的重點。
- indices（指數，約 150～220 字）：美股四大指數昨晚收盤漲跌幅，以及近幾週的走勢（資料中有近 2 個月的收盤價，可以說「近一個月累計漲跌」這類由資料直接算出的結論時，只能說方向，不要自己算出新的百分比）。
- stocks（個股，約 150～220 字）：從大型股當日漲跌中挑出漲跌最大、最值得一提的 4 到 6 檔，說明漲跌幅；若新聞或快報有提到原因才講原因。
- news（新聞，3 到 5 段，每段約 180～280 字）：依重要性排列昨晚到現在的大事。每段：
  - heading：12 字以內的小標
  - source：消息來源（例如 CNBC、Yahoo、美聯社）
  - points：畫面上的 2 到 3 條重點，每條 30 字以內
  - narration：交代發生什麼事、背景、對市場的影響，說出消息來源
- taiwan（台股觀察，約 150～220 字）：今天台股可能受到哪些昨晚消息影響（例如台積電 ADR、費城半導體、美光、輝達的漲跌），以及今天值得注意的事件與時間點。heading 用「今天台股看什麼」，source 用「綜合整理」，points 2 到 3 條。不得預測漲跌或給操作建議，只說「值得留意」。
- closing（結尾，約 40～60 字）：一兩句總結今天的市場氣氛。影片會自動在最後加上免責聲明與訂閱口播，不必寫。

全片旁白（intro、indices、stocks、各段 news.narration、taiwan.narration、closing）合計約 1500 到 2100 字。""",
    "weekly": """各欄位：
- title：影片標題，22 字以內，點出本週美股最重要的主線，例如「聯準會升息 費半週跌 8% 晶片股承壓」。
- intro（開場，約 60～90 字）：「早安，這裡是美股觀測站。今天是 X 月 X 日星期日，」接著說這是本週的一週回顧，用兩三句預告本週主線。
- indices（指數，約 150～220 字）：美股四大指數本週漲跌幅（資料已算好，照抄），本週每天的起伏（哪天大跌、哪天反彈，對照「本週每天的重點」），以及和約一個月前相比的方向（只說方向，不要自己算新的百分比）。
- stocks（個股，約 150～220 字）：從大型股「近 7 日漲跌」挑出漲跌最大、最值得一提的 4 到 6 檔，說明本週漲跌幅；每日重點或新聞有提到原因才講原因。
- news（本週大事，3 到 5 段，每段約 180～280 字）：本週最重要的 3 到 5 件事，依重要性排列，主要依據「本週每天的重點」，再用新聞補充。每段：
  - heading：12 字以內的小標
  - source：消息來源（多家報導可寫「綜合整理」）
  - points：畫面上的 2 到 3 條重點，每條 30 字以內
  - narration：交代哪一天發生什麼事、市場當時怎麼反應、對後續的影響
- taiwan（下週觀察，約 150～220 字）：本週美股的變化對台股的意義（例如台積電 ADR、費城半導體），以及下週值得留意的事件。heading 用「下週台股看什麼」，source 用「綜合整理」，points 2 到 3 條。只用資料中出現的事件與日期，資料沒有明確日期就不要說日期；不得預測漲跌或給操作建議。
- closing（結尾，約 40～60 字）：一兩句總結本週市場氣氛。影片會自動在最後加上免責聲明與訂閱口播，不必寫。

全片旁白（intro、indices、stocks、各段 news.narration、taiwan.narration、closing）合計約 1500 到 2100 字。""",
    "weekahead": """各欄位：
- title：影片標題，22 字以內，點出週末最重要的消息或本週最大焦點，例如「週末關稅新消息 本週聚焦輝達財報」。
- intro（開場，約 60～90 字）：「早安，這裡是美股觀測站。今天是 X 月 X 日星期一，」接著用兩三句預告週末重點與本週焦點。
- indices（上週收盤，約 120～200 字）：美股四大指數上週五收盤與上週整週漲跌幅（資料已算好，照抄），作為本週的起點。簡短帶過，不要重複一週回顧的細節。
- stocks（個股，約 120～200 字）：週末新聞有提到的大型股，說明有什麼新消息；再補上上週漲跌最大的幾檔（「近 7 日漲跌」）。沒有新消息的個股只講上週漲跌幅。
- news（週末重點，3 到 5 段，每段約 180～280 字）：上週五收盤後到現在的重要新聞，依重要性排列。每段：
  - heading：12 字以內的小標
  - source：消息來源（例如 CNBC、Yahoo、美聯社）
  - points：畫面上的 2 到 3 條重點，每條 30 字以內
  - narration：交代發生什麼事、背景，以及本週可能對市場的影響，說出消息來源
- taiwan（本週觀察，約 150～220 字）：今天台股開盤與本週值得留意的事件與時間點。heading 用「本週台股看什麼」，source 用「綜合整理」，points 2 到 3 條。只用資料中出現的事件與日期，資料沒有明確日期就不要說日期；不得預測漲跌或給操作建議。
- closing（結尾，約 40～60 字）：一兩句點出本週市場的關注重點。影片會自動在最後加上免責聲明與訂閱口播，不必寫。

全片旁白（intro、indices、stocks、各段 news.narration、taiwan.narration、closing）合計約 1500 到 2100 字。""",
}


TAIWAN_CLOSED_NOTE = """

今天台股休市（週六或台灣假日），以下規定優先於上面的欄位說明：
- title、intro、closing 都不要提台股、台股開盤或「今天台股看什麼」這類觀盤重點。
- taiwan 段改成「週末觀察」：heading 用「週末觀察重點」，source 用「綜合整理」，說明這次美股收盤之後、下一個交易日之前值得留意的消息與事件（只用資料中出現的，資料沒有明確日期就不要說日期）；可以提到台積電 ADR 等與台灣相關的變化，但不要說「今天台股」。"""


def taiwan_open(now: datetime) -> bool:
    try:
        return bool(g.calendar("XTAI").is_session(now.astimezone(TAIPEI).date().isoformat()))
    except Exception:  # noqa: BLE001 - 日曆不能用時，只用星期判斷
        return now.astimezone(TAIPEI).weekday() < 5


def system_prompt(kind: str, tw_open: bool = True) -> str:
    note = TAIWAN_CLOSED_NOTE if kind == "daily" and not tw_open else ""
    return (f"你是台灣財經 YouTube 頻道「美股觀測站 24H」的主編，負責早上 7:30 的橫式長影片「{KINDS[kind]}」。\n"
            f"這是一支 5 到 8 分鐘的影片，觀眾是台灣的上班族投資人，{AUDIENCE[kind]}。\n\n" + RULES + FIELDS[kind] + note)


def kind_for(now: datetime) -> str:
    """台灣時間週日做一週回顧、週一做本週展望，其他天做前一晚的收盤總整理。"""
    weekday = now.astimezone(TAIPEI).weekday()
    return {6: "weekly", 0: "weekahead"}.get(weekday, "daily")



def week_bars(history: list) -> tuple[list, float | None]:
    """最後一根 K 棒所在那一週（週一起）的 K 棒，以及上一週最後的收盤價。"""
    last_day = date.fromisoformat(history[-1][0])
    monday = (last_day - timedelta(days=last_day.weekday())).isoformat()
    week = [bar for bar in history if bar[0] >= monday]
    before = [bar for bar in history if bar[0] < monday]
    return week, (before[-1][4] if before else None)


def collect(now: datetime, kind: str = "daily") -> tuple[str, dict]:
    """組出給 Claude 的資料，並回傳畫面需要的結構化資料。"""
    market = json.loads((ROOT / "data" / "market.json").read_text(encoding="utf-8"))
    reports = json.loads((ROOT / "data" / "reports.json").read_text(encoding="utf-8"))["reports"]
    slot = g.target_slot(now)

    local = now.astimezone(TAIPEI)
    lines = [f"現在時間：{local:%Y-%m-%d %H:%M}（台灣時間）",
             f"今天是 {local.month} 月 {local.day} 日 星期{WEEKDAYS[local.weekday()]}", "",
             f"## 美股四大指數（{market['label']}）"]
    series = []
    weekly = kind != "daily"
    week_word = "本週" if kind == "weekly" else "上週"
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

    lines += ["", "## 美國大型股（當日漲跌幅、近 7 日漲跌幅、市值十億美元）"]
    for code, name, price, week, cap, day in market["stocks"]:
        lines.append(f"{name}（{code}）：{price:.2f} 美元，當日 {day:+.2f}%，近 7 日 {week:+.2f}%，市值 {cap:.0f}")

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
        lines += ["", "## 本週每天的重點（每天三個重點時段的快報，台灣時間）"]
        lines += [report_line(r) for r in sorted(archive, key=lambda r: r["slot"]) if since <= r["slot"] < slot.isoformat()]
        days = [v for v in read_longform()["videos"]
                if v.get("series", KINDS["daily"]) == KINDS["daily"] and v["date"] >= since[:10]]
        if days:
            lines += ["", "## 本週每天早上的收盤總整理影片"]
            lines += [f"{v['date']}｜{v['title']}｜{v['summary']}｜段落：{'、'.join(c[1] for c in v.get('chapters', []))}"
                      for v in sorted(days, key=lambda v: v["date"])]
    else:
        hours = 12 if kind == "daily" else 60
        start = slot - timedelta(hours=hours)
        recent = sorted([r for r in reports if start.isoformat() <= r["slot"] < slot.isoformat()], key=lambda r: r["slot"])
        lines += ["", "## 前一晚到現在每小時的快報" if kind == "daily" else "## 上週五晚上到現在的快報"]
        lines += [report_line(r) for r in recent]

    news_hours = {"daily": 12, "weekly": 48, "weekahead": 60}[kind]
    try:
        news, _ = g.load_inputs(None, slot)
        candidates = g.pick_candidates(news, now, set(), news_hours)
        lines += ["", f"## 最近 {news_hours} 小時的新聞"]
        for item in candidates:
            lines.append(f"- [{item.get('source')}] {g.taipei_label(item['datetime'])}｜{item['headline']}｜{g.clip(item.get('summary'))}")
    except Exception as error:  # noqa: BLE001
        print(f"警告：新聞讀取失敗（{error}）", file=sys.stderr)

    col = 3 if weekly else 5  # 一週回顧／本週展望用近 7 日漲跌
    movers = sorted(market["stocks"], key=lambda row: abs(row[col]), reverse=True)[:8]
    data = {
        "kind": kind,
        "series": KINDS[kind],
        "marketLabel": f"{week_word}漲跌 · {market['label'].split(' · ')[0]}" if weekly else market["label"],
        "moversLabel": f"{week_word}漲跌幅最大" if weekly else "當日漲跌幅最大",
        "indices": series,
        "movers": [{"code": r[0], "name": r[1], "price": r[2], "change": r[col]} for r in movers],
    }
    return "\n".join(lines), data


def ask(prompt: str, feedback: str | None, kind: str = "daily", tw_open: bool = True) -> dict:
    import anthropic

    content = prompt if not feedback else f"{prompt}\n\n## 上一版未通過檢查，請修正\n{feedback}"
    # 輸出較長，用串流避免逾時，最後取完整回應。
    with anthropic.Anthropic().beta.messages.stream(
        model=g.MODEL,
        max_tokens=24000,
        system=system_prompt(kind, tw_open),
        messages=[{"role": "user", "content": content}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"Claude 未完成腳本（{response.stop_reason}）")
    return json.loads("".join(b.text for b in response.content if b.type == "text"))


def narration_parts(script: dict) -> list[tuple[str, str]]:
    parts = [("intro", script["intro"]), ("indices", script["indices"]), ("stocks", script["stocks"])]
    parts += [(f"news{i}", section["narration"]) for i, section in enumerate(script["news"])]
    parts += [("taiwan", script["taiwan"]["narration"]), ("closing", script["closing"].strip()), ("outro", OUTRO)]
    return parts


def validate(script: dict, source: str) -> list[str]:
    problems = []
    allowed = g.numbers_in(source) | g.ALWAYS_ALLOWED
    if not NEWS_SECTIONS[0] <= len(script.get("news", [])) <= NEWS_SECTIONS[1]:
        problems.append(f"news 要有 {NEWS_SECTIONS[0]} 到 {NEWS_SECTIONS[1]} 段（目前 {len(script.get('news', []))} 段）")
    total = sum(len(text) for key, text in narration_parts(script) if key != "outro")
    if not SCRIPT_CHARS[0] <= total <= SCRIPT_CHARS[1]:
        problems.append(f"全片旁白共 {total} 字，要在 {SCRIPT_CHARS[0]}～{SCRIPT_CHARS[1]} 字之間")
    texts = {"title": script["title"], "intro": script["intro"], "indices": script["indices"],
             "stocks": script["stocks"], "closing": script["closing"]}
    for i, section in enumerate([*script["news"], script["taiwan"]]):
        name = f"news[{i}]" if i < len(script["news"]) else "taiwan"
        texts[f"{name}.narration"] = section["narration"]
        if not 2 <= len(section["points"]) <= 3:
            problems.append(f"{name}.points 要有 2 到 3 條")
        for j, point in enumerate(section["points"]):
            texts[f"{name}.points[{j}]"] = point
            if len(point) > POINT_MAX:
                problems.append(f"{name}.points[{j}] 有 {len(point)} 字，不可超過 {POINT_MAX - 4} 字左右")
    for field, text in texts.items():
        for number in g.numbers_in(text):
            if number not in allowed:
                problems.append(f"{field} 中的數字「{number}」在資料裡找不到")
        for word in g.BANNED_WORDS:
            if word in text:
                problems.append(f"{field} 出現不可使用的字眼「{word}」")
    return problems


def build_script(now: datetime, kind: str = "daily") -> tuple[dict, dict]:
    source, data = collect(now, kind)
    feedback = None
    for attempt in range(3):
        script = ask(source, feedback, kind, taiwan_open(now))
        problems = validate(script, source)
        if not problems:
            return script, data
        print(f"第 {attempt + 1} 次腳本未通過：", *problems, sep="\n  - ", file=sys.stderr)
        feedback = "\n".join(f"- {p}" for p in problems)
    raise RuntimeError("腳本三次都未通過檢查")


GAP = 0.35          # 段落之間的停頓（秒）
MAX_RATE = 9.0      # 每秒超過這麼多字，代表語音漏念了一部分


def duration(path: Path) -> float:
    probe = subprocess.run([mv.tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                            str(path)], check=True, capture_output=True, text=True)
    return float(probe.stdout.strip())


def speak_parts(texts: list[str], tmp: Path, out: Path) -> list[tuple[float, float]]:
    """每段分開念再接起來：整篇一次念時，ElevenLabs 偶爾會漏掉最後幾句（例如結尾的訂閱口播）。
    每段念完檢查語速，太快代表漏念，重念一次。回傳每段在整條語音中的 (開始秒, 結束秒)。"""
    files, spans, offset = [], [], 0.0
    for i, text in enumerate(texts):
        for attempt in range(3):
            piece = tmp / f"part{i}-{attempt}.mp3"
            start, end = mv.eleven_full([text], piece)[0]
            length = duration(piece)
            rate = len(mv.spoken_text(text)) / max(end - start, 0.1)
            if rate <= MAX_RATE:
                break
            print(f"警告：第 {i + 1} 段語音疑似漏念（每秒 {rate:.1f} 字），重念。", file=sys.stderr)
        padded = tmp / f"part{i}.wav"
        subprocess.run([mv.tool("ffmpeg"), "-v", "error", "-y", "-i", str(piece), "-ar", "44100", "-ac", "1",
                        "-af", f"apad=pad_dur={GAP}", str(padded)], check=True)
        files.append(padded)
        spans.append((offset + start, offset + end))
        offset += length + GAP
    listing = tmp / "parts.txt"
    listing.write_text("".join(f"file '{f}'\n" for f in files), encoding="utf-8")
    subprocess.run([mv.tool("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c:a", "libmp3lame", "-q:a", "2", str(out)], check=True)
    return spans


def render(script: dict, data: dict, now: datetime, out: Path, thumb: Path | None = None) -> tuple[float, list[dict]]:
    parts = narration_parts(script)
    with tempfile.TemporaryDirectory(prefix="longform-") as tmp_name:
        tmp = Path(tmp_name)
        mp3 = tmp / "narration.mp3"
        spans = speak_parts([text for _, text in parts], tmp, mp3)
        cuts = [0.0] + [spans[i][0] for i in range(1, len(parts))] + [spans[-1][1] + 1.5]
        scenes = []
        for i, (key, text) in enumerate(parts):
            frames = round(cuts[i + 1] * FPS) - round(cuts[i] * FPS)
            speech = round((spans[i][1] - cuts[i]) * FPS)
            scenes.append({"key": key, "frames": frames, "captions": mv.caption_timing(text, speech, frames)})
        seconds = sum(s["frames"] for s in scenes) / FPS
        audio = tmp / "narration.wav"
        subprocess.run([mv.tool("ffmpeg"), "-v", "error", "-y", "-i", str(mp3), "-ar", "48000", "-ac", "1",
                        "-af", f"apad=whole_dur={seconds}", "-t", str(seconds), str(audio)], check=True)
        local = now.astimezone(TAIPEI)
        props = {
            "dateLabel": f"{local.year} 年 {local.month} 月 {local.day} 日 星期{WEEKDAYS[local.weekday()]}",
            "title": script["title"],
            "series": data["series"],
            "marketLabel": data["marketLabel"],
            "moversLabel": data["moversLabel"],
            "indices": data["indices"],
            "movers": data["movers"],
            "news": [{k: s[k] for k in ("heading", "source", "points")} for s in script["news"]],
            "taiwan": {k: script["taiwan"][k] for k in ("heading", "source", "points")},
            "closing": script["closing"],
            "scenes": scenes,
        }
        props_file = tmp / "props.json"
        props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
        if thumb:
            subprocess.run([mv.tool("npx"), "remotion", "still", "src/index.ts", "LongThumb", str(thumb),
                            f"--props={props_file}", "--log=error"], cwd=ROOT / "video", check=True)
        silent = tmp / "silent.mp4"
        subprocess.run([mv.tool("npx"), "remotion", "render", "src/index.ts", "Longform", str(silent),
                        f"--props={props_file}", "--codec=h264", "--log=error", "--concurrency=100%"],
                       cwd=ROOT / "video", check=True)
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([mv.tool("ffmpeg"), "-v", "error", "-y", "-i", str(silent), "-i", str(audio),
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)],
                       check=True)
    return seconds, scenes


def chapters(script: dict, scenes: list[dict], kind: str = "daily") -> list[tuple[int, str]]:
    """YouTube 章節：每段開始的秒數與名稱。"""
    names = {"intro": "開場",
             "indices": {"daily": "美股四大指數", "weekly": "本週四大指數", "weekahead": "上週美股收盤"}[kind],
             "stocks": {"daily": "大型股漲跌", "weekly": "本週個股漲跌", "weekahead": "個股消息"}[kind],
             "taiwan": script["taiwan"].get("heading") or "今天台股看什麼", "closing": "總結"}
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
    if local.hour != DAILY_HOUR:
        return f"不是台灣時間 {DAILY_HOUR} 點"
    ny_date = now.astimezone(g.NEW_YORK).date().isoformat()
    if kind_for(now) == "daily" and not g.calendar(g.US_CALENDAR).is_session(ny_date):
        return f"前一晚（紐約 {ny_date}）美股休市"
    if any(v["date"] == local.date().isoformat() for v in read_longform()["videos"]):
        return "今天已經做過"
    return None


def publish_daily(script: dict, now: datetime, out: Path, thumb: Path, seconds: float, scenes: list[dict],
                  notify: bool = True, kind: str = "daily") -> None:
    import upload_youtube as up
    from datetime import timezone

    local = now.astimezone(TAIPEI)
    publish = local.replace(hour=PUBLISH_TIME[0], minute=PUBLISH_TIME[1], second=0, microsecond=0)
    marks = chapters(script, scenes, kind)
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
    data = read_longform()
    data["videos"] = sorted([record, *[v for v in data["videos"] if v["date"] != record["date"]]],
                            key=lambda v: v["date"], reverse=True)[:KEEP_LONGFORM]
    LONGFORM_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--now", help="模擬的現在時間（台灣時間 ISO 格式）")
    parser.add_argument("--out", type=Path, default=ROOT / "preview" / "longform.mp4")
    parser.add_argument("--script-only", action="store_true")
    parser.add_argument("--daily", action="store_true", help="排程用：該做才做，做好上傳 YouTube 並更新網站資料")
    parser.add_argument("--force", action="store_true", help="與 --daily 一起用：不看時間與是否做過")
    parser.add_argument("--no-notify", action="store_true", help="上傳時不通知訂閱者（重新製作時用）")
    parser.add_argument("--kind", choices=list(KINDS), help="指定類型（預設依星期：週日一週回顧、週一本週展望、其他收盤總整理）")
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
            out, thumb = Path(tmp_name) / "longform.mp4", Path(tmp_name) / "thumb.png"
            script, data = build_script(now, kind)
            seconds, scenes = render(script, data, now, out, thumb)
            print(f"長影片完成（{KINDS[kind]}，{seconds / 60:.1f} 分鐘）：{script['title']}")
            publish_daily(script, now, out, thumb, seconds, scenes, notify=not args.no_notify, kind=kind)
        return
    script, data = build_script(now, kind)
    print(f"類型：{KINDS[kind]}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.with_suffix(".json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    sizes = {key: len(text) for key, text in narration_parts(script)}
    print("各段字數：", sizes, "合計：", sum(sizes.values()))
    if args.script_only:
        return
    seconds, scenes = render(script, data, now, args.out, args.out.with_suffix(".png"))
    print("章節：", " / ".join(f"{t // 60}:{t % 60:02d} {name}" for t, name in chapters(script, scenes, kind)))
    print(f"長影片完成：{args.out}（{seconds / 60:.1f} 分鐘）")


if __name__ == "__main__":
    main()
