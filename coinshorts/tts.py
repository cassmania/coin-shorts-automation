"""문장별 음성 만들기.

- edge: 마이크로소프트 무료 신경망 음성(인터넷 필요, 키 필요 없음). 단어 시각을 받아 자막을 정확히 맞춘다.
- sapi: 윈도우에 깔린 한국어 음성(인터넷 없이). 단어 시각이 없어 글자 수 비율로 맞춘다.
문장마다 따로 만들어 길이를 재므로 어느 엔진이든 자막과 음성이 어긋나지 않는다.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import wave

from .korean import to_speech
from .ffmpeg import ffmpeg_exe

VOICES = {
    "여성 (선희)": "ko-KR-SunHiNeural",
    "남성 (인준)": "ko-KR-InJoonNeural",
    "남성 (현수, 다국어)": "ko-KR-HyunsuMultilingualNeural",
}
SR = 24000
_extra_engines = {}  # 개발·시험용 엔진을 끼울 자리


def register_engine(name, fn):
    _extra_engines[name] = fn


def _to_wav(src: str, dst: str):
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", src, "-ac", "1", "-ar", str(SR),
                    "-af", "silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                    "silenceremove=start_periods=1:start_threshold=-50dB,areverse",
                    dst], check=True, **_hide())


def _hide():
    if os.name == "nt":
        return {"creationflags": 0x08000000}
    return {}


def wav_dur(path: str) -> float:
    with wave.open(path) as w:
        return w.getnframes() / w.getframerate()


# ---------- edge-tts ----------
async def _edge_one(text, voice, rate, mp3):
    import edge_tts
    try:
        c = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    except TypeError:  # 옛 버전
        c = edge_tts.Communicate(text, voice, rate=rate)
    words = []
    with open(mp3, "wb") as f:
        async for ch in c.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                st = ch["offset"] / 1e7
                words.append((ch["text"], st, st + ch["duration"] / 1e7))
    return words


def edge_sentence(text, voice, rate, out_wav):
    mp3 = out_wav[:-4] + ".mp3"
    last = None
    for _ in range(3):
        try:
            words = asyncio.run(_edge_one(text, voice, rate, mp3))
            break
        except Exception as e:  # noqa: BLE001
            last = e
    else:
        raise RuntimeError(f"edge 음성 만들기 실패(인터넷 연결 확인): {last}")
    # 앞 무음을 지우므로 단어 시각도 같은 만큼 당긴다
    lead = _leading_silence(mp3)
    _to_wav(mp3, out_wav)
    os.remove(mp3)
    words = [(w, max(0, s - lead), max(0, e - lead)) for w, s, e in words]
    return words


def _leading_silence(path) -> float:
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path, "-af",
                        "silencedetect=n=-50dB:d=0.02", "-f", "null", "-"],
                       capture_output=True, text=True, **_hide())
    st = None
    for line in r.stderr.splitlines():
        if "silence_start: 0" in line or "silence_start: -" in line:
            st = 0
        if st == 0 and "silence_end:" in line:
            try:
                return float(line.split("silence_end:")[1].split("|")[0])
            except ValueError:
                return 0.0
    return 0.0


# ---------- 윈도우 SAPI ----------
def sapi_sentence(text, voice, rate, out_wav):
    import pyttsx3
    eng = pyttsx3.init()
    for v in eng.getProperty("voices"):
        if "ko" in (str(getattr(v, "languages", "")) + v.id + v.name).lower() or "korean" in v.name.lower():
            eng.setProperty("voice", v.id)
            break
    try:
        pct = int(rate.strip("%+")) * (1 if not rate.startswith("-") else -1)
    except ValueError:
        pct = 0
    eng.setProperty("rate", int(200 * (1 + pct / 100)))
    tmp = out_wav[:-4] + "_raw.wav"
    eng.save_to_file(text, tmp)
    eng.runAndWait()
    _to_wav(tmp, out_wav)
    os.remove(tmp)
    return []


# 시험용: 소리 없는 음성(글자 수로 길이를 잡음). 환경변수 COINSHORTS_TEST_TTS=silent 일 때만 씀
def silent_sentence(text, voice, rate, out_wav):
    sec = max(1.0, len(text.replace(" ", "")) * 0.16)
    subprocess.run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "anullsrc=r=24000:cl=mono", "-t", f"{sec:.2f}", "-c:a", "pcm_s16le", out_wav],
                   check=True, capture_output=True, **_hide())
    return []


def synth(parts: list[dict], workdir: str, engine="edge", voice="ko-KR-SunHiNeural", rate="+8%", log=print):
    """parts 에 wav, dur, words 를 채워 돌려준다."""
    os.makedirs(workdir, exist_ok=True)
    if os.environ.get("COINSHORTS_TEST_TTS") == "silent":
        engine = "silent"
    engines = {"edge": edge_sentence, "sapi": sapi_sentence, "silent": silent_sentence, **_extra_engines}
    fn = engines[engine]

    def one(i, p, fn):
        sp = to_speech(p["text"])
        wav = os.path.join(workdir, f"s{i:02d}.wav")
        log(f"음성 {i + 1}/{len(parts)}: {sp}")
        p["speech"] = sp
        p["words"] = fn(sp, voice, rate, wav)
        p["wav"] = wav
        p["dur"] = wav_dur(wav)

    # 첫 문장은 혼자 만들어 엔진이 되는지 본다
    try:
        one(0, parts[0], fn)
    except Exception as e:  # noqa: BLE001
        # 인터넷 음성이 안 되면 윈도우 기본 음성으로 바꿔 계속한다(첫 문장에서만)
        if engine != "edge":
            raise
        log(f"인터넷 음성을 쓸 수 없어 윈도우 기본 음성으로 바꿉니다: {e}")
        engine, fn = "sapi", sapi_sentence
        one(0, parts[0], fn)
    rest = list(enumerate(parts))[1:]
    if engine == "sapi":  # 윈도우 음성(COM)은 한 줄로만
        for i, p in rest:
            one(i, p, fn)
    else:  # 인터넷 음성은 문장들을 동시에 요청(4개씩)
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4) as ex:
            for f in [ex.submit(one, i, p, fn) for i, p in rest]:
                f.result()
    return parts


def join_audio(parts, out_wav, gap=0.28, lead=0.35, tail=0.9):
    """문장 wav 를 사이 쉼을 두고 이어 붙이고, 각 문장의 시작 시각을 기록한다."""
    import numpy as np
    chunks = [np.zeros(int(lead * SR), np.int16)]
    t = lead
    for p in parts:
        with wave.open(p["wav"]) as w:
            a = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        p["start"] = t
        chunks.append(a)
        t += len(a) / SR
        p["end"] = t
        g = gap + (0.12 if p["text"].endswith("?") else 0)
        chunks.append(np.zeros(int(g * SR), np.int16))
        t += g
    chunks.append(np.zeros(int(tail * SR), np.int16))
    allw = np.concatenate(chunks)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(allw.tobytes())
    return len(allw) / SR
