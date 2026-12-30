#!/usr/bin/env python3
"""把一則整點快報做成 1080×1920 的直式短影音（mp4）。

流程：
1. 從 data/reports.json 取出快報（預設最新一則；--slot 指定整點）。
2. 用 macOS 內建語音（預設「美佳」）把四段旁白念成語音，量出每段長度。
3. 依語音長度算出每個畫面的秒數與字幕時間，交給 Remotion（video/）產生無聲影片。
4. 用 ffmpeg 把語音合進影片，輸出到 videos/YYYY-MM-DD-HHMM.mp4。

需要：macOS、node（video/ 內已 npm install）、ffmpeg。
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from slots import MORNING_HOUR, is_us_open_slot, key_series, red_up, short_series  # noqa: E402 - 每日重點時段
REPORTS_FILE = ROOT / "data" / "reports.json"
VIDEO_DIR = ROOT / "video"
OUT_DIR = ROOT / "videos"
FPS = 30
PAUSE_AFTER = 0.5          # 每段旁白後停頓秒數
SPEECH_RATE = 200          # say 的語速（每分鐘字數，macOS 預設約 175）
CAPTION_MAX = 22           # 每行字幕最多字數
QUICK_CAPTION_WIDTH = 15.5  # 每日三報字幕一行放得下的全形字寬（英數字算 0.6）
PARTS = ["intro", "market", "news", "watch"]
DISCLAIMER = "以上內容僅供參考，不構成投資建議。"
OUTRO = "免費提供即時資訊，幫忙按個愛心加訂閱，支持一下！"  # 一般整點（只放網站）的結尾
WEEKDAYS = "一二三四五六日"


# 排程執行時 PATH 可能沒有 Homebrew，先補上（npx 也需要找得到 node）。
os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin"])


def tool(name: str) -> str:
    path = shutil.which(name) or shutil.which(name, path="/opt/homebrew/bin:/usr/local/bin")
    if not path:
        sys.exit(f"錯誤：找不到 {name}，請先安裝。")
    return path


def pick_report(slot: str | None) -> dict:
    reports = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))["reports"]
    if slot:
        for report in reports:
            if report["slot"].startswith(slot):
                return report
        sys.exit(f"錯誤：找不到整點 {slot} 的快報。")
    return max(reports, key=lambda r: r["slot"])


def spoken_title(title: str) -> str:
    """標題念出來：中文之間的空格改成逗號，讓語音停頓自然。"""
    return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "，", title.strip()).rstrip("。") + "。"


def narration_for(report: dict, slot: datetime) -> dict:
    """有旁白稿就用旁白稿；舊快報沒有旁白時，改用快報文字組成。
    開場固定：重點時段念時段名稱（例如「台灣時間 7 點，美股收盤與台股開盤前重點。」），
    其他整點念「台灣時間 X 點，市場快報。」，接著念標題；結尾見 outro_for。"""
    # 先念標題抓住注意力，再報時間與時段名稱。
    intro = f"{spoken_title(report['title'])}台灣時間 {slot.hour} 點，{key_series(slot) or report.get('theme') or '市場快報'}。"
    if report.get("quick"):  # 每日三報：腳本已是完整旁白，開場直接講結果，不加報時；結論與片尾由 quick_short.py 產生
        return {scene["key"]: report["narration"][scene["key"]] for scene in report["quick"]["scenes"]}
    if isinstance(report.get("narration"), dict):
        parts = {"intro": intro, **{part: report["narration"][part] for part in PARTS if part != "intro"}}
    else:
        parts = {
            "intro": intro,
            "market": report["market"],
            "news": report["news"],
            "watch": f"觀察重點，{report['watch']}{DISCLAIMER}",
        }
    parts["watch"] = parts["watch"].rstrip() + outro_for(slot)
    return parts


def outro_for(slot: datetime) -> str:
    """結尾口播：重點時段（上傳 YouTube）告訴觀眾下一支什麼時候、講什麼，給一個訂閱的理由。"""
    if not key_series(slot):
        return OUTRO
    try:
        return key_outro(slot)
    except Exception as error:  # noqa: BLE001 - 判斷不了就用一般結尾
        print(f"警告：結尾口播改用一般版（{error}）。", file=sys.stderr)
        return OUTRO


def key_outro(slot: datetime) -> str:
    from datetime import timedelta

    import generate_report as g

    local = slot.astimezone(g.TAIPEI)
    if local.hour == MORNING_HOUR:
        if local.weekday() == 5:
            return "完整分析在今早的長影片，明天早上還有一週回顧，訂閱頻道就不會錯過。"
        if local.weekday() != 0 and g.us_trading_day(slot):  # 前一晚美股有開盤，07:30 已有長影片
            return "完整分析在今早的長影片，訂閱頻道就不會錯過。"
    for ahead in range(1, 97):  # 找下一支會上傳的重點時段（跳過週末與休市）
        following = local + timedelta(hours=ahead)
        series = key_series(following)
        if series and g.slot_plan(following) and not (is_us_open_slot(following) and not g.us_trading_day(following)):
            break
    else:
        return OUTRO
    if following.hour == MORNING_HOUR and following.weekday() == 5:
        teaser = "告訴你今晚美股怎麼收盤"
    elif following.hour == MORNING_HOUR and following.weekday() == 0:
        teaser = "整理週末大事和台股開盤前重點" if g.taiwan_session(following) else "整理週末大事"
    elif following.hour == MORNING_HOUR and following.weekday() == 6:
        teaser = "告訴你下週最重要的一件事"
    elif following.hour == MORNING_HOUR:
        teaser = "告訴你今晚美股怎麼影響台股" if g.taiwan_session(following) else "告訴你今晚美股怎麼收盤"
    elif following.hour == 14:
        teaser = "告訴你台股收盤重點" if g.taiwan_session(following) else "告訴你美股期貨動向"
    elif series == "今日焦點":
        teaser = "講今天最值得看的一件事"
    else:
        teaser = "告訴你美股開盤前重點"
    days = (following.date() - local.date()).days
    part = "早上" if following.hour < 12 else "下午" if following.hour < 18 else "晚上"
    if days == 0:
        when = "今天下午" if part == "下午" else "今晚"
    elif days == 1:
        when = "明天" + part
    else:
        when = f"週{WEEKDAYS[following.weekday()]}{part}"
    return f"訂閱頻道，{when} {following.hour % 12 or 12} 點{teaser}。"


def load_env_file() -> None:
    """讀取專案根目錄的 .env（KEY=VALUE），不覆蓋已設定的環境變數。"""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# ---------- ElevenLabs（.env 設定 ELEVENLABS_API_KEY 與 ELEVENLABS_VOICE_ID 才會使用） ----------
ELEVEN_API = "https://api.elevenlabs.io/v1"
ELEVEN_DEFAULT_MODEL = "eleven_v4"
ELEVEN_DEFAULT_HOURS = "all"  # 每小時都用；想省額度可在 .env 設 ELEVENLABS_HOURS=7,14,16,22
ELEVEN_DEFAULT_TEMPO = "1.0"  # 念完後加快的倍率（ffmpeg atempo，不變音調），.env 可用 ELEVENLABS_TEMPO 調整


# 2026-12-31 起，長影片和 Shorts 的旁白從 Lucy 換成 Hsin-Yi；之前日期的影片重做時仍用 Lucy。
# 要換回來把 VOICE_FROM 改成 None。ELEVENLABS_VOICE_ID 設成別的聲音（試聽）時不會被換掉。
LUCY, HSIN_YI = "r4thHOi5MAZw256OxDPJ", "sZB4Q3GDBENMlfIYbV8M"
VOICE_FROM = "2026-12-31"


def choose_voice(at: datetime) -> None:
    """依影片日期（台灣時間）決定旁白聲音。"""
    day = at.astimezone(ZoneInfo("Asia/Taipei")).date().isoformat()
    if VOICE_FROM and day >= VOICE_FROM and os.environ.get("ELEVENLABS_VOICE_ID", "").strip() == LUCY:
        os.environ["ELEVENLABS_VOICE_ID"] = HSIN_YI
    voice = os.environ.get("ELEVENLABS_VOICE_ID", "")
    print(f"旁白聲音：{ {LUCY: 'Lucy', HSIN_YI: 'Hsin-Yi'}.get(voice, '其他')}（{day}）", file=sys.stderr)


def eleven_request(path: str, body: dict | None = None) -> bytes:
    import urllib.request

    request = urllib.request.Request(
        f"{ELEVEN_API}{path}",
        data=json.dumps(body).encode("utf-8") if body is not None else None,
        headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json",
                 "Accept": "audio/mpeg" if body is not None else "application/json"},
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()


def use_eleven(hour: int, mode: str) -> bool:
    if mode == "say":
        return False
    ready = bool(os.environ.get("ELEVENLABS_API_KEY") and os.environ.get("ELEVENLABS_VOICE_ID"))
    if mode == "eleven":
        if not ready:
            sys.exit("錯誤：.env 需要 ELEVENLABS_API_KEY 與 ELEVENLABS_VOICE_ID。")
        return True
    hours = os.environ.get("ELEVENLABS_HOURS", ELEVEN_DEFAULT_HOURS).strip()
    return ready and (hours == "all" or str(hour) in {h.strip() for h in hours.split(",")})


def speak_eleven(text: str, out: Path, previous: str = "", following: str = "") -> None:
    """用 ElevenLabs 念成 mp3。previous/following 讓各段語氣連貫。"""
    body = {
        "text": text,
        "model_id": os.environ.get("ELEVENLABS_MODEL", ELEVEN_DEFAULT_MODEL),
        "voice_settings": {
            "stability": float(os.environ.get("ELEVENLABS_STABILITY", "0.5")),
            "similarity_boost": 0.75,
            "style": 0.0,
            "use_speaker_boost": True,
            "speed": float(os.environ.get("ELEVENLABS_SPEED", "1.0")),
        },
    }
    if previous:
        body["previous_text"] = previous
    if following:
        body["next_text"] = following
    voice = os.environ["ELEVENLABS_VOICE_ID"]
    out.write_bytes(eleven_request(f"/text-to-speech/{voice}?output_format=mp3_44100_128", body))


ZH_DIGITS = "零一二三四五六七八九"


def zh_integer(n: int) -> str:
    """整數轉中文讀法，例如 39046 → 三萬九千零四十六。"""
    if n == 0:
        return "零"
    def group(v: int) -> str:
        out, zero = "", False
        for unit, base in (("千", 1000), ("百", 100), ("十", 10), ("", 1)):
            d = v // base % 10
            if d:
                out += ("零" if zero and out else "") + ZH_DIGITS[d] + unit
                zero = False
            else:
                zero = True
        return out
    groups = []
    while n:
        n, chunk = divmod(n, 10000)
        groups.append(chunk)
    units = ["", "萬", "億", "兆"]
    text, gap = "", False
    for index in range(len(groups) - 1, -1, -1):
        chunk = groups[index]
        if chunk == 0:
            gap = bool(text)
            continue
        if text and (gap or chunk < 1000):
            text += "零"
        text += group(chunk) + units[index]
        gap = False
    text = re.sub("(?<![\u4e00-\u9fff])二(?=[百千萬])|^二(?=[百千萬])", "兩", text)  # 台灣習慣：兩百、兩千
    return text[1:] if text.startswith("一十") else text


def zh_number(text: str) -> str:
    whole, _, frac = text.replace(",", "").partition(".")
    out = zh_integer(int(whole))
    return out + ("點" + "".join(ZH_DIGITS[int(d)] for d in frac) if frac else "")


def spoken_text(text: str) -> str:
    """讓語音念得順：去掉括號裡的英文代號、百分比與數字改成中文讀法。只用在語音，畫面字幕不變。"""
    text = text.replace("USStock24", "US Stock 24")  # 頻道名稱拆開念
    text = re.sub(r"(?<![A-Za-z])DRAM(?![A-Za-z])", "D RAM", text)  # 念「D RAM」，不要連成一個字
    # 上調、下調、調升、調降的「調」念ㄊㄧㄠˊ，語音常念成ㄉㄧㄠˋ，換成同音的「條」；強調、單調、調查不受影響。
    text = re.sub(r"(?<=[上下])調(?![查度派動])", "條", text)
    text = re.sub(r"(?<![強單低高步])調(?=[升降漲高低])", "條", text)
    text = re.sub(r"（[A-Za-z0-9 .,&+\-]+）|\([A-Za-z0-9 .,&+\-]+\)", "", text)
    text = re.sub(r"[+\-−]?(\d[\d,]*(?:\.\d+)?)\s*%", lambda m: "百分之" + zh_number(m.group(1)), text)
    text = re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: zh_number(m.group(0)), text)
    text = re.sub(r"(?<=[\u4e00-\u9fff])\s+|\s+(?=[\u4e00-\u9fff])", "", text)  # 中英之間的空格不念
    return text


def eleven_full(parts: list[str], out: Path) -> list[tuple[float, float]]:
    """整段旁白一次念完（語氣連貫），回傳每段的 (開始秒, 結束秒)。"""
    return eleven_timed(parts, out)[0]


def eleven_timed(parts: list[str], out: Path) -> tuple[list[tuple[float, float]], list[list[float] | None]]:
    """同 eleven_full，另外回傳每段「語音文字」每個字開始念的秒數（給字幕對時；對不上時為 None）。"""
    import base64

    texts = [spoken_text(part) for part in parts]
    body = {"text": "".join(texts), "model_id": os.environ.get("ELEVENLABS_MODEL", ELEVEN_DEFAULT_MODEL)}
    settings = {key: float(os.environ[env]) for key, env in
                (("stability", "ELEVENLABS_STABILITY"), ("speed", "ELEVENLABS_SPEED")) if os.environ.get(env)}
    if settings:  # 沒設定就用聲音在 ElevenLabs 網站上存的設定
        body["voice_settings"] = settings
    voice = os.environ["ELEVENLABS_VOICE_ID"]
    data = json.loads(eleven_request(f"/text-to-speech/{voice}/with-timestamps?output_format=mp3_44100_128", body))
    alignment = data.get("alignment") or {}
    starts = alignment.get("character_start_times_seconds") or []
    ends = alignment.get("character_end_times_seconds") or []
    tempo = float(os.environ.get("ELEVENLABS_TEMPO", ELEVEN_DEFAULT_TEMPO))
    if abs(tempo - 1) < 0.001:
        out.write_bytes(base64.b64decode(data["audio_base64"]))
    else:
        # 語速加快：保留聲音在網站上的設定，只把念好的語音加速（不變調），時間軸同步縮短。
        raw = out.with_name(out.stem + "-raw.mp3")
        raw.write_bytes(base64.b64decode(data["audio_base64"]))
        subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(raw), "-filter:a", f"atempo={tempo}",
                        "-c:a", "libmp3lame", "-q:a", "2", str(out)], check=True)
        starts = [t / tempo for t in starts]
        ends = [t / tempo for t in ends]
    spans, times, offset = [], [], 0
    for text in texts:
        first, last = offset, offset + len(text) - 1
        if last < len(starts):
            spans.append((starts[first], ends[last]))
            times.append(starts[first:last + 1])
        offset += len(text)
    if len(spans) != len(texts):  # 對不上就依字數比例估算
        total = ends[-1] if ends else 0
        size = sum(len(t) for t in texts)
        spans, at = [], 0.0
        for text in texts:
            spans.append((at, at + total * len(text) / size))
            at = spans[-1][1]
        times = [None] * len(texts)
    return spans, times


def list_voices() -> None:
    voices = json.loads(eleven_request("/voices"))["voices"]
    for voice in voices:
        labels = "、".join(f"{k}:{v}" for k, v in (voice.get("labels") or {}).items())
        print(f"{voice['voice_id']}  {voice['name']}  {labels}")


def speak(text: str, voice: str, out: Path, eleven: bool = False, previous: str = "", following: str = "") -> float:
    """念成 wav，回傳秒數。ElevenLabs 失敗（例如額度用完）時自動改用 macOS 語音。"""
    source = out.with_suffix(".aiff")
    if eleven:
        try:
            source = out.with_suffix(".mp3")
            speak_eleven(text, source, previous, following)
        except Exception as error:  # noqa: BLE001
            print(f"警告：ElevenLabs 失敗（{error}），改用 macOS 語音。", file=sys.stderr)
            source = out.with_suffix(".aiff")
            eleven = False
    if not eleven:
        subprocess.run(["say", "-v", voice, "-r", str(SPEECH_RATE), "-o", str(source), text], check=True)
    subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(source), "-ar", "48000", "-ac", "1", str(out)], check=True)
    probe = subprocess.run(
        [tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        check=True, capture_output=True, text=True,
    )
    return float(probe.stdout.strip())


def split_captions(text: str) -> list[str]:
    """先依句號、問號等切句，太長的再依逗號切，最後仍太長就硬切。"""
    lines: list[str] = []
    for sentence in re.findall(r"[^。！？；]+[。！？；]?", text):
        sentence = sentence.strip()
        if not sentence:
            continue
        chunk = ""
        for piece in re.findall(r"[^，、]+[，、]?", sentence):
            if chunk and len(chunk) + len(piece) > CAPTION_MAX:
                lines.append(chunk)
                chunk = ""
            chunk += piece
        if chunk:
            lines.append(chunk)
    final: list[str] = []
    for line in lines:
        while len(line) > CAPTION_MAX + 6:
            cut = safe_cut(line, CAPTION_MAX)
            final.append(line[:cut].rstrip())
            line = line[cut:].lstrip()
        final.append(line)
    return [line.rstrip("，、") for line in final]


def quick_captions(text: str) -> list[str]:
    """每日三報的字幕：一行放得下就一行，在標點處換下一句；避免只剩兩三個字閃過去。
    真的太長的句子由畫面依詞語折成兩行（QuickShort.tsx），不會把「甲骨文」這種詞拆開。"""
    def width(value: str) -> float:
        return sum(0.6 if ord(char) < 0x2E80 else 1 for char in value.rstrip("，、"))

    lines: list[str] = []
    for sentence in re.findall(r"[^。！？；：]+[。！？；：]?", text):
        chunk = ""
        for clause in re.findall(r"[^，]+，?", sentence.strip()):
            pieces = [clause] if width(clause) <= QUICK_CAPTION_WIDTH else re.findall(r"[^、]+、?", clause)
            for piece in pieces:
                tiny = min(width(chunk), width(piece)) < 5 and width(chunk + piece) <= QUICK_CAPTION_WIDTH * 1.6
                if chunk and width(chunk + piece) > QUICK_CAPTION_WIDTH and not tiny:
                    lines.append(chunk)
                    chunk = ""
                chunk += piece
        if chunk:
            lines.append(chunk)
    return [line.strip().rstrip("，、：") for line in lines]


def safe_cut(line: str, limit: int) -> int:
    """找不會切斷英文字或數字（例如 Investing.com、4.35%）的位置，從 limit 往前找。"""
    word = re.compile(r"[A-Za-z0-9.%+\-]")
    for cut in range(limit, limit // 2, -1):
        if not (word.match(line[cut - 1]) and word.match(line[cut])):
            return cut
    return limit


def caption_timing(text: str, speech_frames: int, total_frames: int, times: list[float] | None = None,
                   lines: list[str] | None = None) -> list[dict]:
    """每行字幕的時間。times＝語音每個字開始念的秒數（從這個畫面開始算），有就照實際語音切換；
    沒有（macOS 語音）才依字數比例估算。"""
    lines = lines or split_captions(text)
    spoken = len(spoken_text(text))
    if times and lines and len(times) == spoken:
        starts, at = [], 0
        for line in lines:
            found = text.find(line, at)
            at = found if found >= 0 else at
            # 這行之前的文字念出來有幾個字（數字會變長，例如 3.48% → 百分之三點四八）
            index = min(len(spoken_text(text[:at])), spoken - 1)
            starts.append(max(0, round(times[index] * FPS)))
            at += len(line)
        starts[0] = 0
        return [{"text": line, "from": start, "to": end}
                for line, start, end in zip(lines, starts, [*starts[1:], total_frames])]
    weights = [max(len(line), 1) for line in lines]
    total = sum(weights)
    captions, start = [], 0.0
    for line, weight in zip(lines, weights):
        end = start + speech_frames * weight / total
        captions.append({"text": line, "from": round(start), "to": round(end)})
        start = end
    if captions:
        captions[-1]["to"] = total_frames
    return captions


LOUDNESS = -15.0  # 旁白音量（LUFS）；YouTube、FB、Threads 上的影片大約 -14，太小聲會被滑走
LOUDNESS_RANGE = (-18.0, -13.0)


def loudness(path: Path) -> float | None:
    """整段聲音的平均響度（LUFS）；量不到或沒有聲音回傳 None。"""
    text = subprocess.run([tool("ffmpeg"), "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                          check=True, capture_output=True, text=True).stderr
    found = re.findall(r"I:\s+(-?\d+(?:\.\d+)?) LUFS", text)
    return float(found[-1]) if found and float(found[-1]) > -69 else None


def finish_audio(source: Path, out: Path, seconds: float) -> None:
    """旁白調到固定音量（ElevenLabs 不同聲音的音量差很多，Lucy 只有約 -31），尖峰壓在 -3 dB 以下（影片轉檔後會再高一點），再補靜音到影片長度。"""
    now = loudness(source)
    gain = f"volume={LOUDNESS - now:.2f}dB," if now is not None else ""
    # 先用 192 kHz 壓尖峰，避免轉檔後爆音；level=false 才不會自動再放大
    subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(source), "-ar", "48000", "-ac", "1", "-af",
                    f"aresample=192000,{gain}alimiter=limit=0.7:level=false:latency=true,aresample=48000,apad=whole_dur={seconds}",
                    "-t", str(seconds), str(out)], check=True)
    result = loudness(out)
    print(f"旁白音量：{now} → {result} LUFS", file=sys.stderr)
    if result is None or not LOUDNESS_RANGE[0] <= result <= LOUDNESS_RANGE[1]:
        print(f"警告：旁白音量 {result} LUFS 不在 {LOUDNESS_RANGE} 之間，請檢查。", file=sys.stderr)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--slot", help="整點，例如 2026-12-04T19（預設最新一則）")
    parser.add_argument("--voice", default="Meijia", help="macOS 語音名稱（預設 Meijia 美佳）")
    parser.add_argument("--out", type=Path, help="輸出檔案（預設 videos/YYYY-MM-DD-HHMM.mp4）")
    parser.add_argument("--force", action="store_true", help="影片已存在也重做")
    parser.add_argument("--tts", choices=["auto", "eleven", "say"], default="auto",
                        help="語音：auto＝.env 有 ElevenLabs 設定且在 ELEVENLABS_HOURS 時段就用 ElevenLabs，否則 macOS")
    parser.add_argument("--list-voices", action="store_true", help="列出 ElevenLabs 帳號裡可用的聲音")
    args = parser.parse_args()
    load_env_file()
    if args.list_voices:
        list_voices()
        return

    report = pick_report(args.slot)
    slot = datetime.fromisoformat(report["slot"])
    out = args.out or OUT_DIR / f"{slot:%Y-%m-%d-%H%M}.mp4"
    if args.out is None and out.exists() and not args.force and report.get("video"):
        print(f"NOTHING_TO_DO：{out.relative_to(ROOT)} 已存在。")
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    narration = narration_for(report, slot)
    parts = list(narration)
    lines_for = quick_captions if report.get("quick") else split_captions
    eleven = use_eleven(slot.hour, args.tts)
    if eleven:
        choose_voice(slot)
    print(f"語音：{'ElevenLabs' if eleven else 'macOS ' + args.voice}", file=sys.stderr)

    with tempfile.TemporaryDirectory(prefix="market-video-") as tmp_name:
        tmp = Path(tmp_name)
        scenes, padded = [], []
        audio = tmp / "narration.wav"
        if eleven:
            try:
                mp3 = tmp / "narration.mp3"
                spans, times = eleven_timed([narration[part] for part in parts], mp3)
                # 每個畫面從該段開始念的時間點切換；最後一段念完再停頓一下。
                cuts = [0.0] + [spans[i][0] for i in range(1, len(parts))] + [spans[-1][1] + PAUSE_AFTER]
                for i, part in enumerate(parts):
                    frames = round(cuts[i + 1] * FPS) - round(cuts[i] * FPS)
                    speech = round((spans[i][1] - cuts[i]) * FPS)
                    scenes.append({"key": part, "frames": frames,
                                   "captions": caption_timing(narration[part], speech, frames,
                                                              times[i] and [t - cuts[i] for t in times[i]],
                                                              lines_for(narration[part]))})
                total_seconds = sum(scene["frames"] for scene in scenes) / FPS
                finish_audio(mp3, audio, total_seconds)
            except Exception as error:  # noqa: BLE001
                print(f"警告：ElevenLabs 失敗（{error}），改用 macOS 語音。", file=sys.stderr)
                eleven, scenes = False, []
        for part in parts if not eleven else []:
            wav = tmp / f"{part}.wav"
            seconds = speak(narration[part], args.voice, wav)
            frames = math.ceil((seconds + PAUSE_AFTER) * FPS)
            # 每段語音補靜音到剛好等於畫面長度，影音才會對齊。
            padded_wav = tmp / f"{part}-padded.wav"
            subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(wav), "-af",
                            f"apad=whole_dur={frames / FPS}", "-t", str(frames / FPS), str(padded_wav)], check=True)
            padded.append(padded_wav)
            scenes.append({"key": part, "frames": frames,
                           "captions": caption_timing(narration[part], round(seconds * FPS), frames, None, lines_for(narration[part]))})

        published = datetime.fromisoformat(report["published"].replace("Z", "+00:00")).astimezone(slot.tzinfo)
        props = {
            "slotLabel": f"{slot:%m/%d %H:%M}",
            "series": key_series(slot) or report.get("theme") or "市場快報",
            "dateLabel": f"{slot.year} 年 {slot.month} 月 {slot.day} 日 星期{WEEKDAYS[slot.weekday()]}",
            "title": report["title"],
            "market": report["market"],
            "news": report["news"],
            "source": f"{report['source']} · {'約 ' if report.get('approx') else ''}{published:%m/%d %H:%M}",
            "tone": report.get("tone", "中性"),
            "watch": report["watch"],
            # 畫面條列不顯示消息來源；舊快報若寫了「CNBC：」這類開頭就去掉。
            "screenPoints": [re.sub(r"^[A-Za-z0-9 .&\-]{2,20}[：:]\s*|^(?:美聯社|路透社?|彭博|鉅亨網|經濟日報|工商時報)[：:]\s*", "", p)
                             for p in report.get("screenPoints") or []],
            "watchPoints": report.get("watchPoints") or [],
            "scenes": scenes,
        }
        composition = "Report"
        if report.get("quick"):
            composition = "QuickShort"
            for scene, shown in zip(scenes, report["quick"]["scenes"]):
                scene.update(headline=shown["headline"], visual=shown["visual"])
            props = {"slotLabel": props["slotLabel"], "series": short_series(slot) or "市場快報",
                     "dataTime": report["quick"]["dataTime"], "scenes": scenes, "redUp": red_up(slot)}
        props_file = tmp / "props.json"
        props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")

        if not eleven:
            concat = tmp / "concat.txt"
            concat.write_text("".join(f"file '{p}'\n" for p in padded), encoding="utf-8")
            subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-f", "concat", "-safe", "0",
                            "-i", str(concat), str(audio)], check=True)

        silent = tmp / "silent.mp4"
        subprocess.run([tool("npx"), "remotion", "render", "src/index.ts", composition, str(silent),
                        f"--props={props_file}", "--codec=h264", "--log=error"], cwd=VIDEO_DIR, check=True)
        subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(silent), "-i", str(audio),
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest",
                        "-movflags", "+faststart", str(out)], check=True)

    total = sum(scene["frames"] for scene in scenes) / FPS
    if args.out is None:
        link_video(report["slot"], out, total)
    shown = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out
    print(f"完成：{shown}（{total:.1f} 秒）")


def link_video(slot: str, video: Path, seconds: float) -> None:
    """在 data/reports.json 的快報加上 video 與 videoSeconds，並刪除已不在快報清單裡的舊影片。"""
    data = json.loads(REPORTS_FILE.read_text(encoding="utf-8"))
    for report in data["reports"]:
        if report["slot"] == slot:
            report["video"] = video.relative_to(ROOT).as_posix()
            report["videoSeconds"] = round(seconds, 1)
    temp = REPORTS_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(REPORTS_FILE)
    keep = {report.get("video") for report in data["reports"]}
    for old in OUT_DIR.glob("*.mp4"):
        if old.relative_to(ROOT).as_posix() not in keep:
            old.unlink()


if __name__ == "__main__":
    main()
