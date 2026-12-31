"""平日長影片「美股收盤總整理」的新版（2026-12-31 起）：一支只講一件大事，約 4 分半。

開場直接講重點 → 行情 15 秒帶過 → 今天的主題（發生什麼事、為什麼、不同看法）→ 和台股的關係 → 三則快訊 → 今晚看什麼。
由 make_longform.py 呼叫；資料收集、數字核對、配音、合成與上傳都沿用那邊的程式。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import compare  # noqa: E402
import direction  # noqa: E402
import generate_report as g  # noqa: E402
import make_longform as lf  # noqa: E402
import taiwan_prices  # noqa: E402
import update_market  # noqa: E402

TOTAL_CHARS = (1000, 1340)   # 全片旁白字數，約 4～5 分鐘
LIMITS = {  # 各段旁白字數上限（下限）
    "hook": (45, 100), "indices": (50, 110), "what": (110, 240), "why": (130, 270), "views": (110, 240),
    "taiwan": (140, 290), "brief": (45, 100), "tonight": (70, 170),
}
SLACK_FROM, SLACK = 3, 0.1      # 第 3 次起，旁白字數超過上限一成以內就接受；只差幾個字不該整支退回舊版
TITLE_MAX = 26
QUESTION_MAX = 8             # 封面問句每行字數
HISTORY_DAYS = 62
# 同一組的段落一次念完，語氣才連貫；組與組之間剛好是換話題的地方。
GROUPS = [("hook", "indices"), ("what", "why", "views"), ("taiwan", "brief0", "brief1", "brief2"), ("tonight", "outro")]
NEWS_MOVERS, NEWS_HOURS, NEWS_EACH = 3, 40, 20   # 另外抓漲跌最大的幾檔、最近幾小時、每檔幾則個股新聞
NAMES_EN = {"MU": "Micron", "SKHY": "Hynix", "NVDA": "Nvidia", "AVGO": "Broadcom", "TSM": "TSMC", "TSLA": "Tesla", "AAPL": "Apple",
            "MSFT": "Microsoft", "AMZN": "Amazon", "META": "Meta", "GOOGL": "Google", "ANT": "Anthropic", "LLY": "Lilly", "V": "Visa", "AMD": "AMD", "SPCX": "SpaceX", "BRK.B": "Berkshire",
            "XOM": "Exxon", "WMT": "Walmart", "JPM": "JPMorgan", "ORCL": "Oracle", "NFLX": "Netflix"}


def obj(**properties) -> dict:
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


TEXT = {"type": "string"}
TEXTS = {"type": "array", "items": TEXT}
IMPACT = obj(name=TEXT, reason=TEXT, direction={"type": "string", "enum": ["up", "down", "unknown"]})
SCHEMA = obj(
    title=TEXT,
    hero=TEXT,
    question=TEXTS,
    hook=TEXT,
    indices=TEXT,
    what=obj(heading=TEXT, points=TEXTS, source=TEXT, narration=TEXT),
    why=obj(heading=TEXT, figures={"type": "array", "items": obj(value=TEXT, label=TEXT)}, points=TEXTS, source=TEXT, narration=TEXT),
    views=obj(heading=TEXT, worry=TEXTS, hope=TEXTS, source=TEXT, narration=TEXT),
    taiwan=obj(heading=TEXT, points=TEXTS, impacts={"type": "array", "items": IMPACT}, narration=TEXT),
    briefs={"type": "array", "items": obj(heading=TEXT, point=TEXT, source=TEXT, narration=TEXT)},
    tonight=obj(points=TEXTS, takeaway=TEXT, narration=TEXT),
)

FIELDS = """這支影片的重點是「一支只講一件大事」。先從資料裡選出昨晚美股最值得講的一件事當主題，條件依序是：
1. 漲跌幅夠大：優先選大型股當日漲跌幅最大的前三名，或整個族群、指數的大動作；漲跌不到 2% 的個股，除非消息非常重大，不要當主題。
2. 和台灣的產業直接有關（半導體、記憶體、AI 伺服器、蘋果供應鏈等），講得出會影響哪些台灣公司。
3. 資料裡找得到原因和具體數字，講得出不同看法，而且問題能在影片裡給出清楚的答案。
第一名的個股有原因可講時就選它；沒有才往下選。主題選定後，what、why、views 都只講這個主題，其他公司的新聞放 briefs。

講原因時，先讀完主角的個股新聞，把其中說到的具體原因（例如產品價格預估、競爭對手、客戶、財報、政策）都整理出來，最直接的放最前面；利率、成交清淡、均線這類大環境因素只能補充，不能取代具體原因。
沒看到某種消息，不代表沒有發生：不可以寫「沒有看到壞消息」「資料裡沒有」，更不可以拿來當結論。旁白是講給觀眾聽的，不要提到「資料裡」「資料顯示」。

觀眾多半只看前兩分半鐘，所以重點放前面，不要賣關子，不要說「我們馬上來看」「第一則來看」這類空話。每一句都要有新資訊。

各欄位：
- title：影片標題，26 字以內，寫成一個完整、看得懂的問句或「事件＋問句」，只講這個主題，不要用空格把好幾件事串在一起。要有公司或指數名稱，有明顯漲跌就寫出漲跌幅。例如「輝達為什麼大跌 5.21%？大客戶開始找別人了嗎」。問的問題影片裡一定要給出清楚的答案（不要問「影響多大」這種最後只能說看不出來的問題），不可以誇大。
- hero：這個主題的主角，只能從「可用的主角」清單照抄一個名稱。
- question：封面上的大字問句，1 到 2 行，每行 8 字以內，和 title 呼應但更短，例如 ["大客戶", "要跑了？"]。不要放數字（漲跌幅會自動顯示）。
- hook（開場，50～80 字）：第一句直接講主角發生什麼事和漲跌幅，接著講為什麼值得關心，最後一句是「這裡是美股觀測站，」加上今天要回答的問題。不要說早安、不要報日期。
- indices（行情，60～95 字）：用一兩句講完四大指數昨晚的漲跌幅（四個都要講），再用一句話說整體氣氛。不要講其他數字。
- what（發生什麼事，130～200 字）：把事情說清楚：誰、做了什麼、市場怎麼反應。heading 14 字以內；points 2 到 3 條，每條 18 字以內。
- why（為什麼、影響多大，150～230 字）：解釋原因，用一般人聽得懂的話講明白背後的道理，專有名詞第一次出現要用半句話解釋。figures 放 1 到 3 個最關鍵的數字：value 是數字（照抄資料；是漲跌幅就在最前面加 ▲ 或 ▼，例如「▼ 3%～8%」，畫面會依漲跌標紅綠色，不是漲跌的數字不要加），label 是 10 字以內的說明；不要放主角當天的漲跌幅（畫面已經有），也不要放和主題沒有直接關係的數字（例如公債殖利率）。points 1 到 2 條，每條 18 字以內。
- views（不同看法，130～200 字）：資料裡看法偏空和偏多的理由都要講，說清楚是誰的看法；資料只有單邊看法時，另一邊可以寫資料裡相關的事實（例如需求仍在成長），不要自己編。worry（擔心的理由）和 hope（樂觀的理由）各 1 到 2 條，每條 16 字以內。最後用一句話回答 title 的問題；答案還不確定就老實說還看不出來，以及要看什麼才知道。
- taiwan（跟台股的關係，170～250 字）：這個主題和昨晚的美股，今天可能影響台灣哪些公司或族群、為什麼。heading 14 字以內；points 2 條，每條 18 字以內。impacts 放 2 到 3 個可能受影響的台灣個股或大盤（大盤寫「加權指數」），旁白要有提到，8 字以內；direction 依新聞推估，up 可能漲、down 可能跌、unknown 看不準；reason 寫理由（不會顯示）。只能講資料裡有的公司，或大家都知道做同一種產品的台灣公司（例如記憶體的南亞科、華邦電），不要牽強。
- briefs：剛好 3 則，主題以外最重要的新聞，每則 55～80 字，直接講發生什麼事和為什麼重要。heading 12 字以內，point 20 字以內。
- tonight（今晚看什麼，90～140 字）：今晚到明天值得留意的 1 到 2 件事，最後一句總結今天的主題。points 2 條，每條 20 字以內。takeaway 是畫面上的一句話結論，直接回答 title 的問題，34 字以內。資料沒有明確時間就不要說時間。影片會自動加上免責聲明與訂閱口播，不必寫。

source 寫消息來源（例如 Yahoo、路透）。全片旁白合計約 1100 到 1280 字，同一件事只講一次。"""


# 台股休市（週六、台灣假日）或今晚美股不開盤時，補在欄位說明後面，優先於上面的規定
TAIWAN_CLOSED = """

今天台股休市，以下規定優先於上面的欄位說明：
- 不要說「今天台股」「台股今天」「今天可能影響台灣」。taiwan 改講台股下一個交易日開盤後，可能受影響的公司或族群，heading 也要符合這個意思（例如「台股開市後留意什麼」）。"""
US_CLOSED = """

今晚美股休市，以下規定優先於上面的欄位說明：
- 不要說「今晚」要看什麼。tonight 改講美股下一個交易日之前值得留意的 1 到 2 件事（只用資料中出現的，資料沒有明確日期就不要說日期）。"""


def us_tonight(now: datetime) -> bool:
    """今晚美股有沒有開盤。"""
    return g.calendar(g.US_CALENDAR).is_session(now.astimezone(lf.TAIPEI).date().isoformat())


def system_prompt(now: datetime) -> str:
    return ("你是台灣財經 YouTube 頻道「美股觀測站 24H」的主編，負責平日早上 7:30 的橫式影片「美股收盤總整理」。\n"
            "這是一支四分半鐘的影片，觀眾是台灣的上班族投資人，早上通勤時收看。說話像一個懂市場的朋友在解釋，清楚、不誇張。\n\n"
            + lf.RULES + compare.RULES + "\n\n" + FIELDS
            + ("" if lf.taiwan_open(now) else TAIWAN_CLOSED) + ("" if us_tonight(now) else US_CLOSED))


def recent_titles(now: datetime) -> list[str]:
    """最近三支長影片的標題，避免連著問同一個問題。"""
    today = now.astimezone(lf.TAIPEI).date().isoformat()
    return [f"{v['date']}｜{v['title']}" for v in lf.read_longform()["videos"] if v["date"] < today][:3]


def ask(source: str, heroes: list[str], feedback: str | None, now: datetime) -> dict:
    import anthropic

    content = f"{source}\n\n## 可用的主角\n{'、'.join(heroes)}"
    if titles := recent_titles(now):
        content += ("\n\n## 最近幾支影片的標題\n" + "\n".join(titles)
                    + "\n可以選同一家公司，但要有新的消息、問不同的問題；標題裡的數字是前幾天的，不要使用。")
    if feedback:
        content += f"\n\n## 上一版未通過檢查，請修正\n{feedback}"
    with anthropic.Anthropic().beta.messages.stream(
        model=g.MODEL, max_tokens=24000, system=system_prompt(now), messages=[{"role": "user", "content": content}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"Claude 未完成腳本（{response.stop_reason}）")
    return json.loads("".join(b.text for b in response.content if b.type == "text"))


def narration_parts(script: dict, now: datetime | None = None) -> list[tuple[str, str]]:
    parts = [("hook", script["hook"]), ("indices", script["indices"])]
    parts += [(key, script[key]["narration"]) for key in ("what", "why", "views", "taiwan")]
    parts += [(f"brief{i}", brief["narration"]) for i, brief in enumerate(script["briefs"])]
    greeting = lf.greetings.spoken(now) if now else ""
    parts += [("tonight", script["tonight"]["narration"]), ("outro", lf.NOTICE + greeting + lf.OUTRO)]
    return [(key, text.strip()) for key, text in parts]


def validate(script: dict, source: str, data: dict, now: datetime, slack: float = 0) -> list[str]:
    """slack：旁白字數上限可以多幾成。數字、方向、用詞的檢查不受影響。"""
    problems, changes = [], data["changes"]
    if script["hero"] not in changes:
        problems.append(f"hero「{script['hero']}」不在可用的主角清單裡")
    elif f"{abs(changes[script['hero']]):.2f}" not in script["hook"]:
        problems.append(f"hook 要講到主角的漲跌幅 {changes[script['hero']]:+.2f}%")
    if len(script["title"]) > TITLE_MAX:
        problems.append(f"title 有 {len(script['title'])} 字，不可超過 {TITLE_MAX} 字")
    if not re.search(r"[？?嗎]", script["title"]):
        problems.append("title 要有問句")
    if not 1 <= len(script["question"]) <= 2 or any(len(line) > QUESTION_MAX for line in script["question"]):
        problems.append(f"question 要 1 到 2 行，每行 {QUESTION_MAX} 字以內")
    if re.search(r"\d", "".join(script["question"])):
        problems.append("question 不要放數字")
    if "早安" in script["hook"] or re.search(r"\d+ ?月 ?\d+ ?日", script["hook"]):
        problems.append("hook 不要說早安、不要報日期，直接講重點")
    missing = [f"{i['name']} {abs(i['change']):.2f}%" for i in data["indices"] if f"{abs(i['change']):.2f}" not in script["indices"]]
    if missing:
        problems.append(f"indices 要講到四大指數的漲跌幅，還缺：{'、'.join(missing)}")
    if len(script["briefs"]) != 3:
        problems.append("briefs 要剛好 3 則")

    texts, total = {"title": script["title"], "question": "".join(script["question"])}, 0
    for key, text in narration_parts(script):
        if key == "outro":
            continue
        total += len(text)
        low, high = LIMITS[key.rstrip("012")]
        if not low <= len(text) <= high * (1 + slack):
            problems.append(f"{key} 的旁白有 {len(text)} 字，要在 {low}～{high} 字之間")
        texts[key] = text
    if not TOTAL_CHARS[0] <= total <= TOTAL_CHARS[1] * (1 + slack):
        problems.append(f"全片旁白共 {total} 字，要在 {TOTAL_CHARS[0]}～{TOTAL_CHARS[1]} 字之間")

    def lines(name: str, items: list[str], count: tuple[int, int], size: int) -> None:
        if not count[0] <= len(items) <= count[1]:
            problems.append(f"{name} 要有 {count[0]} 到 {count[1]} 條（目前 {len(items)} 條）")
        for i, item in enumerate(items):
            texts[f"{name}[{i}]"] = item
            if len(item) > size:
                problems.append(f"{name}[{i}] 有 {len(item)} 字，不可超過 {size} 字")

    lines("what.points", script["what"]["points"], (2, 3), 22)
    lines("why.points", script["why"]["points"], (1, 2), 22)
    lines("why.figures 的 value", [f["value"] for f in script["why"]["figures"]], (1, 3), 12)
    lines("why.figures 的 label", [f["label"] for f in script["why"]["figures"]], (1, 3), 13)
    lines("views.worry", script["views"]["worry"], (1, 2), 20)
    lines("views.hope", script["views"]["hope"], (1, 2), 20)
    lines("taiwan.points", script["taiwan"]["points"], (2, 2), 22)
    lines("tonight.points", script["tonight"]["points"], (2, 2), 24)
    lines("tonight.takeaway", [script["tonight"]["takeaway"]], (1, 1), 38)
    lines("heading", [script[k]["heading"] for k in ("what", "why", "views", "taiwan")], (4, 4), 16)
    lines("briefs.heading", [b["heading"] for b in script["briefs"]], (3, 3), 15)
    lines("briefs.point", [b["point"] for b in script["briefs"]], (3, 3), 24)
    impacts = script["taiwan"]["impacts"]
    if not 2 <= len(impacts) <= 3 or len({i["name"] for i in impacts}) != len(impacts):
        problems.append("taiwan.impacts 要有 2 到 3 個不同的名稱")
    for impact in impacts:
        if impact["name"] not in script["taiwan"]["narration"] and impact["name"] != "加權指數":
            problems.append(f"taiwan.impacts 的「{impact['name']}」在旁白沒有提到")
        if len(impact["name"]) > 8:
            problems.append(f"taiwan.impacts 的「{impact['name']}」太長")

    for field, text in texts.items():
        if found := re.search(r"資料(?:裡|未|沒|顯示|中(?!心))|沒有?看到", text):
            problems.append(f"{field} 寫了「{found.group()}」，請改成直接講事實，不要用「沒看到消息」當理由")
    for closed, pattern, word in ((not lf.taiwan_open(now), r"今天[^，。]{0,8}台(?:股|灣)|台股今天", "今天台股休市"), (not us_tonight(now), "今晚", "今晚美股休市")):
        for field, text in {**texts, "taiwan.heading": script["taiwan"]["heading"]}.items():
            if closed and (found := re.search(pattern, text)):
                problems.append(f"{field} 寫了「{found.group()}」，但{word}，請改掉")
    allowed = g.numbers_in(source) | g.ALWAYS_ALLOWED
    for field, text in texts.items():
        for level in lf.LEVEL.findall(text):
            problems.append(f"{field} 寫了指數點位「{level}」，請刪掉，只講漲跌幅（%）")
        for number in g.numbers_in(text):
            if number not in allowed:
                problems.append(f"{field} 中的數字「{number}」在資料裡找不到")
        problems += direction.problems(field, text, changes)
        problems += [f"{field} 出現不可使用的字眼「{word}」" for word in g.BANNED_WORDS if word in text]
        if (clash := compare.mixed(text)):
            problems.append(f"{field}：{clash}")
    return problems


def mover_news(movers: list[dict], now: datetime) -> list[str]:
    """跌漲最大的幾檔，各自的個股新聞（摘要較完整）。只看綜合新聞時，較早的個股消息會被擠掉，原因就會講錯。"""
    lines, day = [], now.astimezone(timezone.utc).date()
    for mover in movers[:NEWS_MOVERS]:
        try:
            news = g.finnhub_get("company-news", {"symbol": mover["code"], "from": (day - timedelta(days=2)).isoformat(), "to": day.isoformat()})
        except Exception as error:  # noqa: BLE001
            print(f"警告：{mover['name']} 的個股新聞讀取失敗（{type(error).__name__}）。", file=sys.stderr)
            continue
        items = g.pick_candidates(news, now, set(), NEWS_HOURS, 200)
        # 標題或摘要有提到這家公司的排前面
        words = [mover["name"].lower(), mover["code"].lower(), NAMES_EN.get(mover["code"], mover["name"]).lower()]
        about = lambda item: any(re.search(rf"\b{re.escape(w)}\b", item["headline"].lower()) for w in words)  # noqa: E731
        items = sorted(items, key=lambda item: not about(item))[:NEWS_EACH]
        print(f"{mover['name']}：個股新聞 {len(items)} 則", file=sys.stderr)
        lines += ["", f"## {mover['name']}（{mover['code']}，當日 {mover['change']:+.2f}%）的個股新聞"]
        lines += [f"- [{i.get('source')}] {g.taipei_label(i['datetime'])}｜{i['headline']}｜{(i.get('summary') or '').strip()[:600]}" for i in items]
    return lines


def gather(now: datetime) -> tuple[str, dict]:
    source, data = lf.collect(now, "daily")
    return "\n".join([source, *mover_news(data["movers"], now)]), data


def build_script(now: datetime) -> tuple[dict, dict]:
    source, data = gather(now)
    feedback = None
    for attempt in range(lf.SCRIPT_ATTEMPTS):
        script = ask(source, list(data["changes"]), feedback, now)
        problems = validate(script, source, data, now, SLACK if attempt + 1 >= SLACK_FROM else 0)
        if not problems:
            return script, data
        print(f"第 {attempt + 1} 次腳本未通過：", *problems, sep="\n  - ", file=sys.stderr)
        feedback = ("\n".join(f"- {p}" for p in problems)
                    + "\n\n請以下面的上一版為底稿，只修改上面列出的問題，其他文字原封不動。"
                      "資料裡找不到的數字請刪掉或改成不含數字的說法，不要換成另一個新數字。\n\n### 上一版\n"
                    + json.dumps(script, ensure_ascii=False))
    raise RuntimeError(f"腳本 {lf.SCRIPT_ATTEMPTS} 次都未通過檢查")


def hero_card(name: str, data: dict) -> dict:
    """主角的漲跌幅與近 3 個月收盤走勢；走勢最後一天要和已核對的收盤價相同，否則不畫圖。"""
    card = {"name": name, "change": data["changes"][name], "history": [], "from": "", "to": "", "bars": [], "code": ""}
    index = next((i for i in data["indices"] if i["name"] == name), None)
    if index:
        rows = list(zip(index["dates"], index["history"]))
        market = json.loads((ROOT / "data" / "market.json").read_text(encoding="utf-8"))
        card["bars"] = market["indexHistory"][lf.INDEX_NAMES.index(name)][-HISTORY_DAYS:]
    else:
        market = json.loads((ROOT / "data" / "market.json").read_text(encoding="utf-8"))
        code, price = next((row[0], row[2]) for row in market["stocks"] if row[1] == name)
        card.update(price=price, code=code)
        symbol = next((s[3] for s in update_market.SHARES if s[0] == code), code)
        try:
            bars, _ = update_market.daily_bars(symbol, "3mo")
            rows = [(bar[0], bar[4]) for bar in bars][-HISTORY_DAYS:]
            card["bars"] = bars[-HISTORY_DAYS:]
        except Exception as error:  # noqa: BLE001
            print(f"警告：{name} 走勢讀取失敗（{error}），不畫走勢圖。", file=sys.stderr)
            rows = []
        if rows and abs(rows[-1][1] / price - 1) > 0.005:
            print(f"警告：{name} 走勢最後一筆 {rows[-1]} 和收盤價 {price} 不同，不畫走勢圖。", file=sys.stderr)
            rows, card["bars"] = [], []
    if rows:
        card.update(history=[v for _, v in rows], **{"from": rows[0][0][5:].replace("-", "/"), "to": rows[-1][0][5:].replace("-", "/")})
    return card


def tonight_label(now: datetime) -> str:
    return "今晚看什麼" if us_tonight(now) else "接下來看什麼"


def render(script: dict, data: dict, now: datetime, out: Path, thumb: Path) -> tuple[float, list[dict]]:
    props = {key: script[key] for key in ("title", "question", "what", "why", "views", "taiwan", "briefs", "tonight")}
    props.update(hero=hero_card(script["hero"], data), series=data["series"], marketLabel=data["marketLabel"],
                 indices=data["indices"], movers=data["movers"])
    props["tonight"] = {**script["tonight"], "label": tonight_label(now)}
    impacts = script["taiwan"]["impacts"]
    prices = taiwan_prices.lookup([i["name"] for i in impacts], now)
    props["taiwan"] = {**script["taiwan"], "impacts": [{"name": i["name"], "direction": i["direction"], **prices.get(i["name"], {})} for i in impacts]}
    return lf.compose(narration_parts(script, now), props, now, out, thumb, "Focus", "FocusThumb", GROUPS)


def chapters(script: dict, scenes: list[dict], now: datetime) -> list[tuple[int, str]]:
    names = {"hook": "今天的重點", "indices": "四大指數與個股", "tonight": tonight_label(now), "brief0": "其他三則快訊",
             **{key: script[key]["heading"] for key in ("what", "why", "views", "taiwan")}}
    out, frame = [], 0
    for scene in scenes:
        if scene["key"] in names:
            out.append((frame // lf.FPS, names[scene["key"]]))
        frame += scene["frames"]
    return out


def as_article(script: dict) -> dict:
    """轉成 make_longform.py 稿子的欄位，網站文章頁、YouTube 說明與 data/longform.json 都用這一份。"""
    def section(part: dict, points: list[str]) -> dict:
        return {"heading": part["heading"], "source": part["source"], "points": points, "narration": part["narration"]}

    what, why, views, taiwan = (script[key] for key in ("what", "why", "views", "taiwan"))
    return {
        "title": script["title"],
        "intro": re.sub(r"這裡是美股觀測站[，。]?", "", script["hook"]),
        "indices": script["indices"],
        "stocks": "",
        "news": [section(what, what["points"]),
                 section(why, [f"{f['label']}：{f['value']}" for f in why["figures"]] + why["points"]),
                 section(views, [f"擔心：{t}" for t in views["worry"]] + [f"樂觀：{t}" for t in views["hope"]])],
        "taiwan": {"heading": taiwan["heading"], "source": "綜合整理", "points": taiwan["points"], "narration": taiwan["narration"],
                   "impacts": [{"name": i["name"], "direction": i["direction"]} for i in taiwan["impacts"]]},
        "more": [section(b, [b["point"]]) for b in script["briefs"]],
        "closing": script["tonight"]["narration"],
    }
