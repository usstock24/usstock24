"""檢查文字裡的漲跌方向和行情一致：費半明明上漲，標題就不可以寫「晶片股重挫」。

只看「名稱後面緊接著漲跌字眼」的句子；提到其他時間（上週、盤前、盤中…）、假設或疑問的句子不檢查，避免誤判。
"""
from __future__ import annotations

import re

UP = r"上漲|大漲|收漲|收高|走高|走揚|飆漲|飆升|勁揚|反彈|領漲|狂飆|齊漲|全漲|攀升|連漲|連\w漲"
DOWN = r"下跌|大跌|收跌|收低|走低|走弱|重挫|暴跌|領跌|齊跌|全跌|下滑|拉回|連跌|連\w跌"
WORDS = re.compile(f"(?P<up>{UP})|(?P<down>{DOWN})")
# 句子裡有這些字，講的多半不是「最近一次收盤和前一天比」
OTHER_TIME = re.compile(r"盤後|盤前|盤中|期貨|上週|上周|本週|本周|一週|一周|這週|近\w|月|今年|去年|前一|前天|前晚|之前|先前|早前|過去|以來|一度|曾|"
                        r"開盤|今天|今日|今晚|明天|接下來|未來|後續")
UNSURE = re.compile(r"若|如果|要是|可能|能否|是否|有機會|會不會|嗎|？|\?|預期|預估|預測|認為|看好|看壞|擔心|恐|將|不|沒|未|止|終結|結束|難|卻|但|即使|儘管|雖")
CLAUSE = re.compile(r"[，。；！\n、：｜]|(?<!\d) | (?!\d)")
REACH = 5     # 名稱和漲跌字眼之間最多隔幾個字
FLAT = 0.05   # 幾乎平盤時不檢查

INDEX_NAMES = {"標普 500": ["標普 500", "標普500", "標普"], "那斯達克": ["那斯達克", "那指"], "道瓊": ["道瓊"],
               "費城半導體": ["費城半導體", "費半"]}
GROUPS = {"晶片股": "費城半導體", "半導體股": "費城半導體", "科技股": "那斯達克"}


def problems(field: str, text: str, changes: dict[str, float], groups: bool = True) -> list[str]:
    """changes：{名稱: 漲跌幅}，指數用 INDEX_NAMES 的名稱，個股用中文名。
    groups：「晶片股」「科技股」也對照費半、那斯達克；下午與晚上的內容常在講台股，要關掉。"""
    names = {}
    for name, change in changes.items():
        for alias in INDEX_NAMES.get(name, [name.replace(" ADR", "")] if name != "台積電 ADR" else ["台積電 ADR", "台積電ADR"]):
            names[alias] = (change, change)
    for alias, index in GROUPS.items():
        if groups and index in changes:
            names[alias] = (changes[index], changes[index])
    if all(name in changes for name in INDEX_NAMES):
        four = [changes[name] for name in INDEX_NAMES]
        names["四大指數"] = (min(four), max(four))
        names["三大指數"] = (min(four[:3]), max(four[:3]))
    found = []
    for clause in CLAUSE.split(text or ""):
        if not clause or OTHER_TIME.search(clause) or UNSURE.search(clause):
            continue
        words = list(WORDS.finditer(clause))
        if len({word.lastgroup for word in words}) != 1:
            continue  # 沒有漲跌字眼，或同時有漲有跌（例如「重挫後反彈」）
        for alias, (low, high) in names.items():
            at = clause.find(alias)
            if at < 0 or (alias in GROUPS and "台" in clause):
                continue
            word = next((w for w in words if 0 <= w.start() - at - len(alias) <= REACH), None)
            between = clause[at + len(alias):word.start()] if word else ""
            if not word or any(other in between for other in names):
                continue
            up = word.lastgroup == "up"
            if (up and low < -FLAT) or (not up and high > FLAT):
                actual = f"{low:+.2f}%" if low == high else f"{low:+.2f}%～{high:+.2f}%"
                found.append(f"{field} 寫「{clause.strip()}」，但行情是{alias} {actual}，漲跌方向不符，請改正")
                break
    return found
