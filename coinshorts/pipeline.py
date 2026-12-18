"""코인 심볼 하나 → 분석 → 대본 → 음성 → 영상 → (확인 후) 업로드."""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil

from . import analysis, coinchart, market, render, script, tts
from .config import DATA_DIR, OUT_DIR, load_settings

KST = dt.timezone(dt.timedelta(hours=9))
HIST = os.path.join(DATA_DIR, "history.json")
MAX_SEC = 40.0  # 쇼츠 길이 상한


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


def _analyze(sym, offline_dir, log):
    """시세(화면용)와 coinchart 분석값(대본·판단 기준)을 동시에 받아 합친다."""
    from concurrent.futures import ThreadPoolExecutor
    base = market.base_of(sym)
    if offline_dir:
        data = market.load_offline(offline_dir, sym)
        v = coinchart.fetch(sym, base)
    else:
        with ThreadPoolExecutor(max_workers=2) as ex:
            fd, fv = ex.submit(market.fetch_all, sym), ex.submit(coinchart.fetch, sym, base)
            data, v = fd.result(), fv.result()
    a = coinchart.apply(analysis.analyze(data), v)
    log(f"받은 곳: 화면 {data.get('source')} · 판단 {v['source']}")
    return data, v, a


def make_short(symbol: str, settings: dict | None = None, log=print, progress=None, offline_dir: str | None = None,
               engine: str | None = None) -> dict:
    s = settings or load_settings()
    sym = market.norm_symbol(symbol)
    log(f"{sym} 시세와 coinchart 분석값을 받는 중…")
    data, v, a = _analyze(sym, offline_dir, log)
    try:  # 만들기 전 현재가 확인: 1% 이상 어긋나면 새로 받아 다시 만든다(한 번)
        pc = coinchart.check_price(sym, a["base"], a["price"])
    except coinchart.CoinchartError as e:
        log(f"{e} → 새로 받아 다시 만듭니다.")
        data, v, a = _analyze(sym, offline_dir, log)
        pc = coinchart.check_price(sym, a["base"], a["price"])
    log(f"현재가 확인: {pc['source']} {pc['live_price']:g} (차이 {pc['diff_pct']:+.2f}%)")
    log(f"분석: 종합 {a['label']} · 전체 흐름 {v['summary']['label']}, 현재가 {a['price']:g}")
    hist = _load_hist()
    recent = [h.get("hook", "") for h in hist if h.get("symbol") == sym][-6:]
    sc = script.write(a, v, recent, s.get("binance_referral_url", ""))
    log(f"대본({sc['engine']}):\n" + "\n".join(p["text"] for p in sc["parts"]))

    stamp = dt.datetime.now(KST).strftime("%Y%m%d_%H%M%S")
    folder = os.path.join(s.get("out_dir") or OUT_DIR, f"{a['base']}_{stamp}")
    work = os.path.join(folder, "_work")
    os.makedirs(work, exist_ok=True)
    parts = [dict(p) for p in sc["parts"]]
    tts.synth(parts, work, engine or s.get("tts_engine", "nami"), s.get("voice", "ko-KR-SunHiNeural"),
              s.get("rate", "+0%"), log, pitch=float(s.get("pitch_st", 0)), coin_name=a["name"])
    wav = os.path.join(work, "voice.wav")
    total = tts.join_audio(parts, wav, gap=float(s.get("pause_sec", 0.28)), volume=float(s.get("volume_pct", 100)) / 100)
    if total > MAX_SEC:  # 쇼츠 40초 규칙: 넘으면 말소리만 조금 빠르게(높낮이 그대로) 다시 잇는다
        spoken = sum(p["dur"] for p in parts if not p.get("silent"))
        fixed = total - spoken
        factor = spoken / (MAX_SEC - 0.05 - fixed)
        log(f"{total:.1f}초라 40초에 맞추려고 말소리를 {factor:.3f}배 빠르게 합니다.")
        tts.speedup(parts, factor)
        total = tts.join_audio(parts, wav, gap=float(s.get("pause_sec", 0.28)),
                               volume=float(s.get("volume_pct", 100)) / 100)
    log(f"음성 길이 {total:.1f}초")
    mp4 = os.path.join(folder, f"{a['base']}_shorts_{stamp}.mp4")
    log("영상을 만드는 중… (1~3분)")
    render.render_video(a, data, parts, wav, total, mp4, bgm=s.get("bgm") or None,
                        bgm_vol=float(s.get("bgm_vol", 0.12)), log=log, progress=progress)
    thumb = os.path.join(folder, "thumbnail.jpg")
    render.still(a, data, parts, "hero", 3, with_thumb=True).convert("RGB").save(thumb, quality=92)
    meta = {"symbol": sym, "title": sc["title"], "description": sc["description"], "x_text": sc["x_text"],
            "hashtags": sc["hashtags"], "engine": sc["engine"], "duration": round(total, 2),
            "source": a.get("source"), "price": a["price"], "label": a["label"], "price_check": pc,
            "script": [{"scene": p["scene"], "text": p["text"], "start": round(p["start"], 2),
                        "end": round(p["end"], 2), "silent": bool(p.get("silent"))} for p in parts],
            "video": mp4, "thumbnail": thumb, "created": stamp, "uploaded": {}}
    with open(os.path.join(folder, "info.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    with open(os.path.join(folder, "대본.txt"), "w", encoding="utf-8") as f:
        f.write(meta["title"] + "\n\n" + "\n".join(p["text"] for p in parts) + "\n\n" + meta["description"])
    if not s.get("keep_work"):
        shutil.rmtree(work, ignore_errors=True)
    hist.append({"symbol": sym, "used": [], "hook": parts[0]["text"], "time": stamp})
    _save_hist(hist)
    log(f"완료: {mp4}")
    return meta
