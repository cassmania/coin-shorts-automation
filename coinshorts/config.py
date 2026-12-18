import json
import os

import sys

# exe로 묶었을 때: 설정·영상은 exe 옆, 글꼴은 묶음 안(_MEIPASS)
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
    RES_DIR = getattr(sys, "_MEIPASS", APP_DIR)
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    RES_DIR = APP_DIR
DATA_DIR = os.environ.get("COINSHORTS_DATA") or os.path.join(APP_DIR, "data")
OUT_DIR = os.path.join(APP_DIR, "영상")
SETTINGS = os.path.join(DATA_DIR, "settings.json")

DEFAULTS = {
    "make_shortcuts": True,   # 실행할 때 바탕화면·시작 메뉴 바로가기를 지금 exe 로 맞춤
    "symbols": "BTC, ETH, XRP",
    "tts_engine": "nami",            # nami(기본, 이 PC 안에서) / edge(인터넷) / sapi(윈도우 음성)
    "voice": "ko-KR-SunHiNeural",    # edge 목소리
    "rate": "+0%",                   # 빠르기
    "pitch_st": 0.0,                 # 높낮이(반음)
    "volume_pct": 100,               # 소리 크기(%)
    "pause_sec": 0.28,               # 문장 사이 쉼(초)
    # 설명 맨 위 '바이낸스 수수료 20% 할인 가입' 링크 (공개 레퍼럴 주소, 비밀 아님)
    "binance_referral_url": "https://www.binance.com/register?ref=193515331",
    "bgm": "", "bgm_vol": 0.12,
    "out_dir": "",
    "upload_mode": "confirm",        # confirm(올리기 전 확인) / auto(자동으로 올리기)
    "yt_on": False, "yt_privacy": "private",
    "ig_on": False, "ig_user_id": "", "ig_token": "", "ig_api_version": "v23.0",
    "th_on": False, "th_user_id": "", "th_token": "",
    "x_on": False, "x_api_key": "", "x_api_secret": "", "x_access_token": "", "x_access_secret": "",
    "schedule_on": False, "schedule_times": "09:00, 21:00",
    "keep_work": False,
}


def load_settings() -> dict:
    s = dict(DEFAULTS)
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:  # noqa: BLE001
        pass
    return s


def save_settings(s: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
