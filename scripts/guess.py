#!/usr/bin/env python3
"""「猜漲跌」問題的對答案：草稿記下問的是哪個市場、哪幾檔、哪個期間；收盤後由程式查收盤價，寫好公布答案的文字。

  python scripts/guess.py     # 排程每小時執行：收盤後還沒有答案的題目，補上答案（存進 data/threads.json）

答案的數字都由程式計算，不經過 Claude。查不到或對不起來時先不公布，下一個小時再試。
"""
from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import generate_report as g  # noqa: E402
from quick_short import TAIWAN_STOCKS  # noqa: E402
from slots import NEW_YORK, TAIPEI, taiwan_session  # noqa: E402
from update_market import SHARES  # noqa: E402

DRAFT_FILE = ROOT / "data" / "threads.json"
TAIWAN = {"^TWII": "台股加權指數", **dict(TAIWAN_STOCKS)}
US = {"^GSPC": "標普 500", "^IXIC": "那斯達克", "^DJI": "道瓊", "^SOX": "費城半導體", **{yahoo: name for _, name, _, yahoo in SHARES}}
NAMES = {**TAIWAN, **US}
# 問題裡可以怎麼稱呼這些指數
ALIASES = {"^TWII": "台股|大盤|加權", "^GSPC": "標普|美股", "^IXIC": "那斯達克", "^DJI": "道瓊", "^SOX": "費半|費城半導體|半導體"}
KINDS = ["direction", "most_up", "most_down"]
SCHEMA = {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": KINDS}, "symbols": {"type": "array", "items": {"type": "string"}},
                   "period": {"type": "string", "enum": ["next", "week"]}},
    "required": ["kind", "symbols", "period"], "additionalProperties": False,
}
WEEK = "一二三四五六日"
SETTLE = timedelta(minutes=10)  # 收盤後等幾分鐘才對答案


def market_of(symbols: list[str]) -> str | None:
    if symbols and all(s in TAIWAN for s in symbols):
        return "tw"
    return "us" if symbols and all(s in US for s in symbols) else None


def is_session(market: str, day: date) -> bool:
    if market == "tw":
        return taiwan_session(datetime(day.year, day.month, day.day, 12, tzinfo=TAIPEI))
    return bool(g.calendar(g.US_CALENDAR).is_session(day.isoformat()))


def close_at(market: str, day: date) -> datetime:
    """收盤時間（美股提早收盤日也用一般收盤時間，只會晚一點對答案）。"""
    if market == "tw":
        return datetime(day.year, day.month, day.day, 13, 30, tzinfo=TAIPEI)
    return datetime(day.year, day.month, day.day, 16, 0, tzinfo=NEW_YORK)


def previous_session(market: str, day: date) -> date:
    day -= timedelta(days=1)
    while not is_session(market, day):
        day -= timedelta(days=1)
    return day


def target(market: str, period: str, asked: datetime) -> tuple[date, date] | None:
    """(比較基準的交易日, 揭曉的交易日)。next＝下一次收盤；week＝那一週最後一個交易日，週末問的算下一週。"""
    local = asked.astimezone(TAIPEI).date()
    if period == "next":
        day = local - timedelta(days=1)
        while not (is_session(market, day) and close_at(market, day) > asked):
            day += timedelta(days=1)
        return previous_session(market, day), day
    monday = local - timedelta(days=local.weekday()) + timedelta(days=7 if local.weekday() >= 5 else 0)
    days = [monday + timedelta(days=i) for i in range(5) if is_session(market, monday + timedelta(days=i))]
    if not days or close_at(market, days[-1]) <= asked:
        return None
    return previous_session(market, days[0]), days[-1]


def day_word(market: str, day: date, asked: datetime) -> str:
    """問題裡要怎麼稱呼揭曉的那一天。"""
    gap = (day - asked.astimezone(TAIPEI).date()).days
    if gap in (0, 1):
        return {"tw": ("今天", "明天"), "us": ("今晚", "明晚")}[market][gap]
    return f"週{WEEK[day.weekday()]}"


def prompt_note(asked: datetime, coming: bool = False) -> str:
    """寫進提示：可以問的代號，以及下一次收盤要怎麼稱呼。"""
    lines = ["## 問題的對答案設定（guess）"]
    for market, label, names in (("tw", "台股", TAIWAN), ("us", "美股", US)):
        _, day = target(market, "next", asked)
        lines.append(f"{label}下一次收盤是 {day.month}/{day.day}（週{WEEK[day.weekday()]}），period 用 next 時，question 一定要寫「{day_word(market, day, asked)}」。")
        lines.append(f"{label}可以用的代號：" + "、".join(f"{s}＝{n}" for s, n in names.items()))
    lines.append(f"period 用 week 時，question 要寫「{'下週' if coming or asked.astimezone(TAIPEI).weekday() == 5 else '本週'}」。")
    return "\n".join(lines)


def problems(question: str, guess: dict, asked: datetime) -> list[str]:
    symbols, found = guess["symbols"], []
    market = market_of(symbols)
    if not market or len(set(symbols)) != len(symbols):
        return [f"guess 的 symbols {symbols} 要用清單裡的代號、不重複，而且全部是台股或全部是美股"]
    other = re.search(r"美股|那斯達克|標普|道瓊|費半|費城|ADR" if market == "tw" else r"台股|加權", question)
    if other:
        found.append(f"question 寫了「{other.group(0)}」，和 guess 的市場不同；一題只問一個市場")
    if guess["kind"] == "direction":
        if len(symbols) > 3:
            found.append("猜族群時 symbols 用 2 到 3 檔代表股，優先 3 檔（看多數漲還是跌）")
        if len(symbols) == 1 and not re.search(ALIASES.get(symbols[0]) or re.escape(NAMES[symbols[0]]), question):
            found.append(f"question 沒有提到 guess 的「{NAMES[symbols[0]]}」")
        if re.search(r"哪一?檔|誰", question):
            found.append("question 問哪一檔時，guess 的 kind 要用 most_up 或 most_down")
    else:
        if not 3 <= len(symbols) <= 6:
            found.append("問哪一檔時，symbols 要有 3 到 6 檔")
        if not re.search(r"哪一?檔|誰", question) or ("跌" in question) != (guess["kind"] == "most_down"):
            found.append("問「哪一檔漲最多」用 most_up，「哪一檔跌最多」用 most_down，question 要和 kind 一致")
    goal = target(market, guess["period"], asked)
    if not goal:
        found.append("這一週已經收盤，period 請改用 next")
    elif guess["period"] == "week":
        if not re.search(r"[本這下]週(?![一二三四五])", question):
            found.append("period 是 week，question 要寫「本週」（週六寫「下週」）")
    elif day_word(market, goal[1], asked) not in question:
        found.append(f"period 是 next，question 要寫「{day_word(market, goal[1], asked)}」")
    return found


# ---------- 對答案 ----------

def change(symbol: str, base: date, day: date, now: datetime) -> float | None:
    """從基準日收盤到揭曉日收盤的漲跌幅；任何一天對不起來就回傳 None。"""
    local = now.astimezone(TAIPEI)
    if symbol in TAIWAN and day == local.date():  # Yahoo 當天的台股慢 20 分鐘，用證交所公布的收盤價
        quote = g.taiwan_closes([symbol], f"{day:%Y%m%d}").get(symbol)
        if not quote:
            return None
        if previous_session("tw", day) == base:
            return (quote["price"] / quote["prev"] - 1) * 100
        end = quote["price"]
    else:
        end = None
    _, rows = g.daily_closes(symbol)
    end = end or rows.get(day)
    return (end / rows[base] - 1) * 100 if end and rows.get(base) else None


def move(value: float) -> str:
    value = round(value, 2)
    return "平盤" if value == 0 else f"{'漲' if value > 0 else '跌'} {abs(value):.2f}%"


def result_text(guess: dict, moves: dict[str, float], base: date, day: date) -> str:
    """答案那一段。moves 依 symbols 順序。"""
    weekly = guess["period"] == "week"
    when = f"{day.month}/{day.day}（週{WEEK[day.weekday()]}）收盤"
    if weekly:
        when = f"這一週到 {day.month}/{day.day} 收盤"
    names = {s: NAMES[s] + (' ' if NAMES[s][-1].isascii() else '') for s in moves}  # 英文結尾的名稱後面空一格
    listing = "、".join(f"{names[s]}{move(v)}" for s, v in moves.items())
    values = [round(v, 2) for v in moves.values()]
    if guess["kind"] == "direction":
        if len(values) == 1:
            verdict = "平盤" if values[0] == 0 else "漲" if values[0] > 0 else "跌"
            return f"{when}，{listing}。\n答案是「{verdict}」！"
        ups, downs = sum(v > 0 for v in values), sum(v < 0 for v in values)
        verdict = ("漲跌各半，這題算平手 😅" if ups == downs else
                   f"{'全部' if max(ups, downs) == len(values) else '多數'}{'上漲' if ups > downs else '下跌'}，答案是「{'漲' if ups > downs else '跌'}」！")
        return f"{when}，{listing}。\n{verdict}"
    up = guess["kind"] == "most_up"
    order = sorted(moves, key=lambda s: moves[s], reverse=up)
    top = order[0]
    matched = round(moves[top], 2) > 0 if up else round(moves[top], 2) < 0
    title = ("漲最多" if up else "跌最多") if matched else ("都沒有漲，表現最好" if up else "都沒有跌，表現最弱")
    rest = "、".join(f"{names[s]}{move(moves[s])}" for s in order[1:])
    return f"{when}，我們比的 {len(order)} 檔裡，{title}的是「{NAMES[top]}」，{move(moves[top])}。\n其他：{rest}。"


def answer_for(post: dict, asked: datetime, now: datetime) -> dict | None:
    guess = post["guess"]
    market = market_of(guess["symbols"])
    goal = market and target(market, guess["period"], asked)
    if not goal or now < close_at(market, goal[1]) + SETTLE:
        return None
    moves = {}
    for symbol in guess["symbols"]:
        value = change(symbol, *goal, now)
        if value is None:
            print(f"猜漲跌：{symbol} 還查不到 {goal[1]} 的收盤價，下次再試。", file=sys.stderr)
            return None
        moves[symbol] = value
    result = result_text(guess, moves, *goal)
    close = "謝謝大家參加 🙌" if "平手" in result or "「平盤」" in result else "猜對的留言舉手 🙋"
    return {"text": f"公布答案 ✅\n\n題目：{post['question']}\n\n{result}\n\n{close} 下一題在新的貼文，再來猜猜看。",
            "date": goal[1].isoformat(), "at": now.astimezone(TAIPEI).replace(microsecond=0).isoformat()}


def main() -> int:
    now = datetime.now(timezone.utc)
    try:
        data = json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    added = 0
    for draft in data["drafts"]:
        for post in draft["posts"]:
            if not post.get("guess") or post.get("answer"):
                continue
            try:
                found = answer_for(post, datetime.fromisoformat(draft["generatedAt"]), now)
            except Exception as error:  # noqa: BLE001 - 一題失敗不影響其他題
                print(f"警告：「{post['question']}」對答案失敗（{error}）", file=sys.stderr)
                continue
            if found:
                post["answer"] = found
                added += 1
    if added:
        DRAFT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"猜漲跌：新公布 {added} 題答案。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
