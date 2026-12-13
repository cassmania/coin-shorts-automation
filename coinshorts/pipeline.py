"""코인 심볼 하나 → 분석 → 대본 → 음성 → 영상 → (확인 후) 업로드."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil

from . import analysis, market, render, script, tts
from .config import DATA_DIR, OUT_DIR, load_settings

KST = dt.timezone(dt.timedelta(hours=9))
HIST = os.path.join(DATA_DIR, "history.json")


def _load_hist():
    try:
        with open(HIST, encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return []


def _save_hist(h):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(HIST, "w", encoding="utf-8") as f:
        json.dump(h[-60:], f, ensure_ascii=False, indent=1)


def make_short(symbol: str, settings: dict | None = None, log=print, progress=None, offline_dir: str | None = None,
               engine: str | None = None) -> dict:
    s = settings or load_settings()
    sym = market.norm_symbol(symbol)
    log(f"{sym} 시세를 받는 중…")
    data = market.load_offline(offline_dir, sym) if offline_dir else market.fetch_all(sym)
    log(f"받은 곳: {data.get('source')}")
    a = analysis.analyze(data)
    log(f"분석: 종합 {a['label']} ({a['score']:+d}), 현재가 {a['price']}")
    hist = _load_hist()
    sc = script.write(a, s, [h for h in hist if h.get("symbol") == sym], log)
    log(f"대본({sc['engine']}):\n" + "\n".join(p["text"] for p in sc["parts"]))

    stamp = dt.datetime.now(KST).strftime("%Y%m%d_%H%M%S")
    folder = os.path.join(s.get("out_dir") or OUT_DIR, f"{a['base']}_{stamp}")
    work = os.path.join(folder, "_work")
    os.makedirs(work, exist_ok=True)
    parts = [dict(p) for p in sc["parts"]]
    tts.synth(parts, work, engine or s.get("tts_engine", "edge"), s.get("voice", "ko-KR-SunHiNeural"),
              s.get("rate", "+8%"), log)
    wav = os.path.join(work, "voice.wav")
    total = tts.join_audio(parts, wav)
    log(f"음성 길이 {total:.1f}초")
    mp4 = os.path.join(folder, f"{a['base']}_shorts_{stamp}.mp4")
    log("영상을 만드는 중… (1~3분)")
    render.render_video(a, data, parts, wav, total, mp4, bgm=s.get("bgm") or None,
                        bgm_vol=float(s.get("bgm_vol", 0.12)), log=log, progress=progress)
    thumb = os.path.join(folder, "thumbnail.jpg")
    render.still(a, data, parts, "hero", 3).convert("RGB").save(thumb, quality=92)
    meta = {"symbol": sym, "title": sc["title"], "description": sc["description"], "x_text": sc["x_text"],
            "hashtags": sc["hashtags"], "engine": sc["engine"], "duration": round(total, 2),
            "source": a.get("source"), "price": a["price"], "label": a["label"],
            "script": [{"scene": p["scene"], "text": p["text"], "start": round(p["start"], 2),
                        "end": round(p["end"], 2)} for p in parts],
            "video": mp4, "thumbnail": thumb, "created": stamp, "uploaded": {}}
    with open(os.path.join(folder, "info.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    with open(os.path.join(folder, "대본.txt"), "w", encoding="utf-8") as f:
        f.write(meta["title"] + "\n\n" + "\n".join(p["text"] for p in parts) + "\n\n" + meta["description"])
    if not s.get("keep_work"):
        shutil.rmtree(work, ignore_errors=True)
    hist.append({"symbol": sym, "used": sc.get("used", []), "hook": parts[0]["text"], "time": stamp})
    _save_hist(hist)
    log(f"완료: {mp4}")
    return meta
