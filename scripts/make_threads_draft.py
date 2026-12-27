#!/usr/bin/env python3
"""每則 Shorts 都寫好兩版 Threads 貼文草稿（早上與下午另有一則 Facebook 貼文），存到 data/threads.json，給 threads-draft.html 顯示。

  python scripts/make_threads_draft.py            # 排程用：重點時段的快報做好後、這個時段還沒寫過才做
  python scripts/make_threads_draft.py --force    # 立刻重寫最近一個重點時段的草稿

- 週一到週六：早上 08:00 一則；平日另有下午 14:00（台股收盤）與美股開盤前各一則，跟著當時的 Shorts。
- 週日：「下週重點」（和 08:00 的 Shorts 同一個主題），早上一則；那支沒做出來才改寫一週回顧。
- 只寫草稿，不會自動發文；由人加上看法後自己貼到 Threads。
- 草稿中的數字都要能在資料裡找到，否則請 Claude 修改。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import compare  # noqa: E402
import direction  # noqa: E402
import greetings  # noqa: E402
import guess as gs  # noqa: E402
import generate_report as g  # noqa: E402
import make_longform as lf  # noqa: E402
from slots import MORNING_HOUR, TAIPEI, is_sunday_short, key_series, short_series, taiwan_session  # noqa: E402

DRAFT_FILE = ROOT / "data" / "threads.json"
KEEP_DAYS = 7
ATTEMPTS = 4
BODY_CHARS = (40, 200)
QUESTION_MAX = 45
NUMBERS_MAX = 4
TOPICS = ["美股", "台股", "半導體", "AI", "總經"]
# 二手快報的數字不拿來寫貼文，只用行情、新聞與當天早上那則。
SKIP_SECTIONS = ("## 前一天的快報重點", "## 上週每天的重點")

SCHEMA = {
    "type": "object",
    "properties": {"posts": {"type": "array", "items": {
        "type": "object",
        "properties": {"body": {"type": "string"}, "question": {"type": "string"},
                       "topic": {"type": "string", "enum": TOPICS}, "guess": gs.SCHEMA},
        "required": ["body", "question", "topic", "guess"], "additionalProperties": False}}},
    "required": ["posts"], "additionalProperties": False,
}

FACEBOOK_PARTS = ("morning", "afternoon")
FACEBOOK_CHARS = (90, 300)
FACEBOOK_NUMBERS = 6
FACEBOOK_NOTE = """## 另外寫一則 Facebook 貼文（facebook 欄位）
和這個時段的影片一起發在粉絲專頁，讀者多半是 50 歲以上、有在看台股的人。
- 130 到 220 字。第一行是一句話重點（20 字以內），會決定讀者要不要點開。
- 空一行後列 3 點，每點一行、以「・」開頭，一點只講一件事、最多 2 個數字；至少一點講和台股的關係。
- 用完整、好懂的句子，不用網路用語、英文縮寫或專有名詞；一定要用時用幾個字解釋。語氣親切有禮，不用表情符號。
- 最後不要寫問題（程式會接上第 1 則的 question）。其他規則和 Threads 相同，可以用「・」。"""

FACEBOOK_AFTERNOON = """
- 這是今天的第二則，早上已經發過昨晚美股的重點。第一行直接講今天台股收盤（或亞股）最重要的一件事，三點也以今天下午的內容為主，不要重講昨晚美股收盤。
- 資料比較少時寫短一點沒關係（90 字以上），不要為了湊字數加入資料沒有的內容。"""

SYSTEM = """你替台灣財經帳號「美股觀測站 24H」寫 Threads 貼文草稿。讀者是台灣的上班族投資人，用手機滑 Threads。
帳號主人會在草稿後面加上自己的一句看法，再自己發布。

寫 2 則，講同一個主題、但寫法明顯不同：
- 第 1 則「重點版」：先講最重要的事實，再用一兩句說明和台股或台灣投資人的關係。
- 第 2 則「好奇版」：從一個反差、疑問或容易誤解的地方切入，再給出事實。

每則的欄位：
- body：60 到 150 字，2 到 4 個短段落，段落之間用一個空行。像真人聊天，句子短，不要新聞稿口吻。
- question：最後一句，請讀者猜漲跌，30 字以內，一眼就能用幾個字回答。要有明確的時間（依今天星期幾與台股、美股下一次開盤：「今天」「明天」「週一」「今晚」「本週」）。
  兩則要用不同的問法，從下面挑，並換成當天主題裡的市場、族群或公司：
  - 猜大盤：「你覺得週一台股會漲還是會跌？」「今晚那斯達克會收漲還是收跌？」
  - 猜族群：「記憶體族群明天會止跌還是續跌？」「本週半導體會續漲還是拉回？」
  - 猜個股：「你覺得今天哪一檔半導體股會漲最多？」「台積電明天會漲還是會跌？」「這週哪一檔最可能跌？」
  漲和跌兩種答案都要問得中立，不暗示哪個答案對，也不要問讀者買了什麼、要不要買賣。
  不要問「最先看哪一檔」「會先看什麼」「你怎麼看」「有沒有遇過」這類問題。一句只問一個市場，不要把台股和美股放在一起比。
- topic：最適合的主題。
- 第 1 則只問大盤或單一個股的漲跌（答案一定明確）；族群和「哪一檔」留給第 2 則。
- guess：收盤後程式會依這個設定自動公布答案，要和 question 問的完全一致。代號與日期說法見資料最後的「問題的對答案設定」。
  - kind：direction＝猜漲或跌；most_up＝猜哪一檔漲最多；most_down＝猜哪一檔跌最多。
  - symbols：猜大盤或個股填 1 個代號；猜族群填 2 到 3 檔代表股（優先 3 檔，多數漲就算漲）；猜哪一檔時填 3 到 6 檔候選，question 要把候選的名稱寫出來或寫明族群。
    清單裡找不到兩檔以上代表股的族群就不要問。
  - period：next＝下一次收盤；week＝整週。

規則：
- 只能用資料裡的數字、公司、事件與原因；資料沒寫原因就不要猜。漲跌幅照抄，保留小數。每則最多 3 個數字。
- 說清楚是哪一天的數字（例如「上週五」「昨晚」），依資料中的日期與今天星期幾判斷。
- 中文與英文、數字之間加一個半形空格。
- 不要寫網址、主題標籤（#）、條列符號，也不要叫人追蹤或看影片；表情符號每則最多一個。
- 不要替帳號主人編造個人經驗、持股或預測（不寫「我買了」「我認為會漲」）。
- 漲跌只寫「漲、跌、收漲、收跌」，不要用「收紅」「收黑」「一片紅」這類顏色說法（台灣和美國的漲跌顏色相反）。
- 只描述市場，不給買賣建議，不斷言會漲或會跌；不得出現買進、賣出、加碼、減碼、布局、進場、出場、停損、目標價等字眼。

""" + compare.RULES


def read_drafts() -> list[dict]:
    try:
        return json.loads(DRAFT_FILE.read_text(encoding="utf-8"))["drafts"]
    except (OSError, ValueError, KeyError):
        return []


WINDOW_BEFORE = timedelta(minutes=40)  # 快報在整點前 15 分做好，草稿接著寫
WINDOW_AFTER = timedelta(hours=3)  # 失敗時備援排程還能補寫


def draft_slot(draft: dict) -> str:
    """舊草稿沒有 slot 欄位，都是早上那則（週日是一週回顧）。"""
    return draft.get("slot") or ("weekly" if draft.get("kind") == "weekly" else f"{draft['date']}T{MORNING_HOUR:02d}:00:00+08:00")


def pick_report(now: datetime, drafts: list[dict], force: bool) -> dict | None:
    """今天重點時段、已做好的快報裡，時間到了又還沒寫草稿的那則（早上那則一定寫；其他時段要有上傳 Shorts）。"""
    day = now.astimezone(TAIPEI).date().isoformat()
    done = {draft_slot(d) for d in drafts}
    reports = json.loads(g.REPORTS_FILE.read_text(encoding="utf-8"))["reports"]
    for report in sorted(reports, key=lambda r: r["slot"], reverse=True):
        slot = datetime.fromisoformat(report["slot"])
        if not report["slot"].startswith(day) or not key_series(slot) or slot - now > WINDOW_BEFORE:
            continue
        if slot.astimezone(TAIPEI).hour != MORNING_HOUR and not report.get("youtube"):
            continue
        if force:
            return report
        if now - slot <= WINDOW_AFTER and report["slot"] not in done:
            return report
    return None


SLOT_NOTES = {
    "morning": "這則早上 8 點發，主題是昨晚美股收盤與今天台股開盤前。",
    "afternoon": "這則下午 2 點、台股收盤後發，主題是今天的台股收盤（或亞股）與美股期貨。",
    "evening": "這則晚上美股開盤前發，主題是今晚美股盤前。美股還沒開盤，不要寫成已經收漲或收跌；"
               "台股要到明天才開盤，用「明天台股」，方向未定時只能說「可能影響」。",
    "sunday": "這則週日早上 8 點發，主題是「下週最重要的一件事」，和同時公開的 Shorts 相同。每一則都以這件事為主：什麼時候（寫出日期、星期與台灣時間）、"
              "那是什麼、為什麼可能影響台股。上週行情最多用一句當背景，不要寫成一週回顧。「下週」是明天開始的這一週，全文用「下週」，不要寫「本週」。"
              "結果還沒出來，不預測；方向不明時說「可能影響」。台灣凌晨公布的事，台股是當天早上開盤第一次反應。"
              "問題可以猜下週整週（period 用 week），也可以猜下一次收盤。",
}


def slot_kind(slot: datetime) -> str:
    hour = slot.astimezone(TAIPEI).hour
    return "morning" if hour == MORNING_HOUR else "afternoon" if hour == 14 else "evening"


def source_for(now: datetime, kind: str, report: dict | None) -> tuple[str, dict]:
    """回傳（給 Claude 的資料, 檢查漲跌方向用的行情）；早上和週日會講昨晚收盤，所以先和第二個來源核對。"""
    morning = kind == "weekly" or slot_kind(datetime.fromisoformat(report["slot"])) == "morning"
    sunday = report is not None and is_sunday_short(datetime.fromisoformat(report["slot"]))
    text, data = lf.collect(now, "weekly" if sunday else kind, verify=morning)
    if sunday:
        text = text.replace("本週", "下週")
    changes = data["changes"] if morning else {}
    sections = re.split(r"(?m)^(?=## )", text)
    lines = ["".join(s for s in sections if not s.startswith(SKIP_SECTIONS)).strip()]
    if kind == "weekly":
        today = next((v for v in lf.read_longform()["videos"] if v["date"] == now.astimezone(TAIPEI).date().isoformat()), None)
        lines.append("## 這一則的主題\n一週回顧：上週最重要的一件事，以及本週要看什麼。「上週」是剛結束的這一週，「本週」是明天開始的這一週。")
        if today:
            lines.append(f"今天的長影片：{today['title']}。{today['summary']}")
    else:
        slot = datetime.fromisoformat(report["slot"])
        part = slot_kind(slot)
        part = "sunday" if sunday else part
        topic = (f"標題：{report['title']}\n盤勢：{report['market']}\n"
                 f"新聞（{report['source']}）：{report['news']}\n觀察：{report['watch']}\n結論：{report.get('conclusion', '')}")
        if part not in ("morning", "sunday"):  # 下午與晚上只用那則快報的內容，不混入昨晚收盤的數字
            return (f"## 這一則的主題（{slot.astimezone(TAIPEI):%H:%M}「{key_series(slot)}」）\n{SLOT_NOTES[part]}\n{topic}\n\n"
                    f"今天是 {slot.astimezone(TAIPEI):%m 月 %d 日}，星期{'一二三四五六日'[slot.astimezone(TAIPEI).weekday()]}。"), changes
        lines.append(f"## 這一則的主題（{'週日' if sunday else '今天'}早上「{key_series(slot)}」）\n{SLOT_NOTES[part]}\n{topic}")
        if not sunday and not taiwan_session(now):
            lines.append("今天台股不開盤，不要寫今天台股開盤或今天台股怎麼走。")
    return "\n\n".join(lines), changes


GUESS = re.compile(r"漲|跌|走高|走低|反彈|拉回")
WATCHING = re.compile(r"先看|最想看|會看哪|看哪一?檔|關注哪|盯哪")


def validate(answer: dict, source: str, asked: datetime, facebook: bool, changes: dict | None = None) -> list[str]:
    problems = []
    posts = answer.get("posts") or []
    if len({p["question"].strip() for p in posts}) < len(posts):
        problems.append("兩則的 question 不可以相同")
    if posts and len(posts[0]["guess"]["symbols"]) != 1:
        problems.append("第 1 則只能問大盤或單一個股（guess 的 symbols 剛好 1 個）；族群和「哪一檔」請放第 2 則")
    if len(posts) != 2:
        problems.append(f"posts 要剛好 2 則（目前 {len(posts)} 則）")
    allowed = g.numbers_in(source) | g.ALWAYS_ALLOWED
    for i, post in enumerate(posts, 1):
        text = f"{post['body']}\n{post['question']}"
        size = len(post["body"])
        if not BODY_CHARS[0] <= size <= BODY_CHARS[1]:
            problems.append(f"第 {i} 則 body 有 {size} 字，要在 60 到 150 字左右")
        if len(post["question"]) > QUESTION_MAX:
            problems.append(f"第 {i} 則 question 太長，請縮到 30 字以內")
        if not GUESS.search(post["question"]) or WATCHING.search(post["question"]):
            problems.append(f"第 {i} 則 question「{post['question']}」要改成請讀者猜大盤、族群或個股會漲還是會跌，不要問看哪一檔")
        problems += [f"第 {i} 則：{p}" for p in gs.problems(post["question"], post["guess"], asked)]
        for number in g.numbers_in(text) - allowed:
            problems.append(f"第 {i} 則的數字「{number}」在資料裡找不到")
        if len(re.findall(r"\d[\d,]*\.\d+", text)) > NUMBERS_MAX:
            problems.append(f"第 {i} 則數字太多，最多留 3 個")
        problems += direction.problems(f"第 {i} 則", text, changes or {})
        mix = compare.mixed(text)
        if mix:
            problems.append(f"第 {i} 則的{mix}")
        for word in g.BANNED_WORDS:
            if word in text:
                problems.append(f"第 {i} 則出現不可使用的字眼「{word}」")
        if re.search(r"https?://|www\.|#", text):
            problems.append(f"第 {i} 則不可有網址或主題標籤")
    if facebook:
        text = answer["facebook"]
        if not FACEBOOK_CHARS[0] <= len(text) <= FACEBOOK_CHARS[1]:
            problems.append(f"facebook 有 {len(text)} 字，要在 130 到 220 字左右")
        if len(re.findall(r"(?m)^・", text)) != 3:
            problems.append("facebook 要剛好 3 點，每點一行、以「・」開頭")
        for number in g.numbers_in(text) - allowed:
            problems.append(f"facebook 的數字「{number}」在資料裡找不到")
        if len(re.findall(r"\d[\d,]*\.\d+", text)) > FACEBOOK_NUMBERS:
            problems.append("facebook 數字太多，最多 6 個")
        problems += direction.problems("facebook", text, changes or {})
        if compare.mixed(text):
            problems.append(f"facebook 的{compare.mixed(text)}")
        problems += [f"facebook 出現不可使用的字眼「{word}」" for word in g.BANNED_WORDS if word in text]
        if re.search(r"https?://|www\.|#", text):
            problems.append("facebook 不可有網址或主題標籤")
    return problems


def ask(prompt: str, facebook: str) -> dict:
    import anthropic

    system, schema = SYSTEM, SCHEMA
    if facebook:
        system = f"{SYSTEM}\n\n{FACEBOOK_NOTE}" + (FACEBOOK_AFTERNOON if facebook == "afternoon" else "")
        schema = {**SCHEMA, "properties": {**SCHEMA["properties"], "facebook": {"type": "string"}}, "required": ["posts", "facebook"]}
    response = anthropic.Anthropic().beta.messages.create(
        model=g.MODEL, max_tokens=8000, system=system,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"Claude 未完成草稿（{response.stop_reason}）")
    return json.loads("".join(b.text for b in response.content if b.type == "text"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="不管時間與是否寫過，立刻重寫今天的草稿")
    parser.add_argument("--now", help="測試用：模擬的執行時間，例如 2026-12-19T07:50:00+08:00")
    args = parser.parse_args()
    g.load_env_file()
    now = datetime.fromisoformat(args.now).astimezone(timezone.utc) if args.now else datetime.now(timezone.utc)
    local = now.astimezone(TAIPEI)
    day = local.date().isoformat()
    drafts = read_drafts()
    kind = "weekly" if local.weekday() == 6 else "daily"
    report = None
    # 有「下週重點」Shorts 的週日：草稿改寫那一支；到 9 點還沒做出來，才照舊寫一週回顧
    sunday = is_sunday_short(local.replace(hour=MORNING_HOUR))
    if sunday and (local.hour < 9 or pick_report(now, drafts, True)):
        kind = "daily"
    if kind == "weekly":
        if not args.force and not 6 <= local.hour <= 11:
            print("Threads 草稿：不是早上，略過。")
            return 0
        if not args.force and any(d["date"] == day and d.get("kind") == "weekly" for d in drafts):
            print("Threads 草稿：今天已經寫過，略過。")
            return 0
    else:
        report = pick_report(now, drafts, args.force)
        if not report:
            print("Threads 草稿：現在沒有要寫的時段，略過。")
            return 0

    source, changes = source_for(now, kind, report)
    # 粉專早上、下午各一則（週日是一週回顧），晚上不寫
    part = "morning" if kind == "weekly" else slot_kind(datetime.fromisoformat(report["slot"]))
    facebook = part if part in FACEBOOK_PARTS else ""
    asked = [p["question"] for d in drafts if d["date"] != day or draft_slot(d) != (report["slot"] if report else "weekly")
             for p in d["posts"]][:8]
    if asked:
        source += "\n\n## 最近問過的問題（question 不要重複同樣的句子）\n" + "\n".join(f"- {q}" for q in asked)
    allowed_source = source  # 設定說明裡的日期與代號不算資料，不能拿來當數字來源
    source += "\n\n" + gs.prompt_note(now, coming=sunday and kind == "daily")
    prompt = source
    for attempt in range(ATTEMPTS):
        answer = ask(prompt, facebook)
        problems = validate(answer, allowed_source, now, bool(facebook), changes)
        if not problems:
            break
        print(f"第 {attempt + 1} 次草稿未通過：", *problems, sep="\n  - ", file=sys.stderr)
        prompt = (f"{source}\n\n## 上一版未通過檢查，請只修正這些問題，其他文字不變\n" + "\n".join(f"- {p}" for p in problems)
                  + "\n\n### 上一版\n" + json.dumps(answer, ensure_ascii=False))
    else:
        print("錯誤：Threads 草稿未通過檢查，今天先不更新。", file=sys.stderr)
        return 1

    cutoff = (local.date() - timedelta(days=KEEP_DAYS)).isoformat()
    slot = report["slot"] if report else "weekly"
    entry = {"date": day, "slot": slot, "kind": kind,
             "series": short_series(datetime.fromisoformat(slot)) if report else "一週回顧",
             "title": report["title"] if report else "美股一週回顧",
             "generatedAt": local.replace(microsecond=0).isoformat(),
             "posts": [{**{k: p[k].strip() for k in ("body", "question", "topic")}, "guess": p["guess"]} for p in answer["posts"]],
             **({"facebook": answer["facebook"].strip()} if facebook else {}),
             **({"greeting": greetings.social(now)} if greetings.social(now) else {})}  # 節日祝福，發文時放在問題前面
    keep = [d for d in drafts if d["date"] > cutoff and not (d["date"] == day and draft_slot(d) == slot)]
    drafts = sorted([entry, *keep], key=lambda d: (d["date"], draft_slot(d).replace("weekly", "T07")), reverse=True)
    DRAFT_FILE.write_text(json.dumps({"drafts": drafts}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Threads 草稿：已寫好 {day} {entry['series']}（{entry['title']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
