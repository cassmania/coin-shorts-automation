"""뉴욕주부 나미시 음성 (2026-12-19 사용자 승인·기본 음성 지정).

승인된 새 목소리 v3 방법 그대로:
- 참조 namisi_ref.wav(톤 맞는 구간만 추출·잡음 제거) + 정확한 전사, ICL 모드
- Qwen3-TTS-12Hz-0.6B-Base 클론, temperature 0.35, top_k 25, top_p 0.85,
  repetition_penalty 1.08, max_new_tokens 상한(폭주 방지)
- 문장마다 후보 최대 4개, 중앙F0/분산(IQR)/급변/음색중심/말속도 점수화해 최적 선택
- 문장 앞뒤·중간 '앗' 버스트 제거 + 페이드, highpass70+afftdn nr=8+lowpass11k
- 목표 256Hz 쪽으로 최대 ±0.8반음(80%) 조정, 문장별 음량 정규화
- 동일 문장은 캐시 재사용(코인 간 톤 동일 유지)
- 첫 코인명 분리 합성 없음(문장 전체 합성), 발음은 korean.to_speech engine='namisi'
  (나미와 같은 규칙: 하락 원형·이십사 시간·돌파와, 쉼)
기존 나미(nami.py)는 옵션으로 그대로 둔다.
"""
from __future__ import annotations

import base64
import hashlib
import os
import shutil
import subprocess

NAME = "뉴욕주부 나미시"
TARGET = 256.0
REF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "namisi_ref.wav")
REF_TEXT = ("비트코인은 삼억 팔천 삼백 달러 부근에서 거래되고 있습니다. "
            "다음, 에프오엠씨 회의는 십이월 십칠일 오후 두 시에 열릴 예정입니다. "
            "변동성이 커질 수 있으니 삼에서 다섯 구간으로 나눠 대응하세요.")
CACHE_DIR = os.environ.get(
    "NAMISI_CACHE",
    os.path.expanduser("~/workspace/goals/coin-shorts-voice-automation/hidden_files/namisi_cache"))

_model = None
_prompt = None
_ref_cent = 0.0
_cache: dict[str, str] = {}
ROWS: list[dict] = []


def _clean_edges(w, sr):
    import numpy as np
    win, hop = int(sr * .02), int(sr * .01)
    n = max(1, (len(w) - win) // hop)
    rms = np.array([np.sqrt(np.mean(w[i * hop:i * hop + win].astype(np.float64) ** 2))
                    for i in range(n)])
    thr = max(.02, .18 * np.percentile(rms, 90))
    active = rms > thr
    runs, i = [], 0
    while i < n:
        if active[i]:
            j = i
            while j + 1 < n and active[j + 1]:
                j += 1
            runs.append([i, j]); i = j + 1
        else:
            i += 1
    segs = []
    for a, b in runs:
        if segs and a - segs[-1][1] <= 15:
            segs[-1][1] = b
        else:
            segs.append([a, b])
    segs = [[a * hop / sr, (b * hop + win) / sr] for a, b in segs]
    if not segs:
        return w
    while len(segs) > 1 and segs[0][1] - segs[0][0] < .35 and segs[1][0] - segs[0][1] > .15:
        segs.pop(0)
    while len(segs) > 1 and segs[-1][1] - segs[-1][0] < .35 and segs[-1][0] - segs[-2][1] > .15:
        segs.pop()
    w = w.copy()
    for k in range(1, len(segs) - 1):
        if (segs[k][1] - segs[k][0] < .15 and segs[k][0] - segs[k - 1][1] > .18
                and segs[k + 1][0] - segs[k][1] > .18):
            w[int(segs[k][0] * sr):int(segs[k][1] * sr)] = 0
    w = w[max(0, int((segs[0][0] - .03) * sr)):min(len(w), int((segs[-1][1] + .05) * sr))].copy()
    m = int(sr * .012)
    if len(w) > 2 * m:
        w[:m] *= np.linspace(0, 1, m, dtype=np.float32)
        w[-m:] *= np.linspace(1, 0, m, dtype=np.float32)
    return w


def _features(w, sr):
    import numpy as np
    frame, hop = int(sr * .04), int(sr * .01)
    lo, hi = int(sr / 400), int(sr / 120)
    f0s, cents = [], []
    for st in range(0, max(1, len(w) - frame), hop):
        seg = w[st:st + frame].astype(np.float64)
        if np.sqrt(np.mean(seg * seg)) < .02:
            continue
        seg = seg - seg.mean()
        ac = np.correlate(seg, seg, 'full')[len(seg) - 1:]
        if ac[0] <= 0:
            continue
        ac = ac / ac[0]
        lag = lo + int(np.argmax(ac[lo:hi]))
        if ac[lag] > .6:
            f0s.append(sr / lag)
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
        freq = np.fft.rfftfreq(len(seg), 1 / sr)
        if spec.sum() > 0:
            cents.append(float((freq * spec).sum() / spec.sum()))
    if len(f0s) < 5:
        return dict(f0=0, iqr=9, jump=1, cent=float(np.median(cents)) if cents else 0)
    f = np.array(f0s)
    semi = np.clip(12 * np.log2(f / np.median(f)), -7, 7)
    semi = np.array([np.median(semi[max(0, i - 2):i + 3]) for i in range(len(semi))])
    jump = float(np.mean(np.abs(np.diff(semi)) > 3)) if len(semi) > 1 else 0
    return dict(f0=float(np.median(f)),
                iqr=float(np.percentile(semi, 75) - np.percentile(semi, 25)),
                jump=jump, cent=float(np.median(cents)) if cents else 0)


def _ensure_ref():
    if os.path.exists(REF):
        return
    with open(REF + ".b64", "rb") as f:
        data = base64.b64decode(f.read())
    with open(REF, "wb") as f:
        f.write(data)


def _load(log=print):
    global _model, _prompt, _ref_cent
    if _model is not None:
        return
    _ensure_ref()
    os.environ.setdefault('HF_HOME', os.path.expanduser('~/workspace/tools/hf-cache'))
    import numpy as np
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel
    refw, refsr = sf.read(REF)
    _ref_cent = _features(np.asarray(refw, dtype=np.float32), refsr)['cent']
    log(f'{NAME} 모델 로딩…', flush=True) if False else log(f'{NAME} 모델 로딩…')
    _model = Qwen3TTSModel.from_pretrained(
        'Qwen/Qwen3-TTS-12Hz-0.6B-Base', device_map='cpu', dtype=torch.bfloat16)
    _prompt = _model.create_voice_clone_prompt(
        ref_audio=REF, ref_text=REF_TEXT, x_vector_only_mode=False)


def sentence(text, voice="", rate="+0%", out_wav=None, pitch=0.0, log=print):
    """tts 엔진 규격: (text, voice, rate, out_wav, pitch) -> words([])."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache_path = os.path.join(
        CACHE_DIR, f"namisi_{hashlib.md5(text.encode()).hexdigest()[:12]}.wav")
    if text in _cache and os.path.exists(_cache[text]):
        shutil.copy(_cache[text], out_wav)
        ROWS.append(dict(spoken=text, cached=True))
        return []
    if os.path.exists(cache_path):
        _cache[text] = cache_path
        shutil.copy(cache_path, out_wav)
        ROWS.append(dict(spoken=text, cached=True))
        return []
    import numpy as np
    import soundfile as sf
    _load(log)
    import torch
    seed = 20261220 + (int(hashlib.md5(text.encode()).hexdigest()[:6], 16) % 100000)
    best = None
    for attempt in range(4):
        torch.manual_seed(seed + attempt * 104729)
        wavs, sr = _model.generate_voice_clone(
            text=text, language='Korean', voice_clone_prompt=_prompt,
            temperature=.35, top_k=25, top_p=.85, repetition_penalty=1.08,
            max_new_tokens=max(140, len(text.replace(' ', '')) * 6))
        w = _clean_edges(np.asarray(wavs[0], dtype=np.float32), sr)
        ft = _features(w, sr)
        cps = len(text.replace(' ', '')) / max(.1, len(w) / sr)
        score = (2.5 * abs(np.log2(ft['f0'] / TARGET)) if ft['f0'] else 9) \
            + .12 * ft['iqr'] + 1.0 * ft['jump'] + .25 * abs(cps - 7.9) \
            + (.5 * abs(np.log(ft['cent'] / _ref_cent)) if ft['cent'] and _ref_cent else .5)
        log(f"  {NAME} 후보{attempt + 1} F0={ft['f0']:.0f} IQR={ft['iqr']:.2f} "
            f"jump={ft['jump']:.3f} CPS={cps:.1f} score={score:.3f} {text[:28]}")
        if best is None or score < best[0]:
            best = (score, w, sr, ft, cps, attempt + 1)
        if score < .72 and 248 <= ft['f0'] <= 266 and 7.2 <= cps <= 8.6:
            break
    score, w, sr, ft, cps, att = best
    rms = np.sqrt(np.mean(w * w) + 1e-9)
    w = w * min(2.0, 0.1 / rms)
    raw = out_wav[:-4] + '_namisiraw.wav'
    sf.write(raw, w, sr)
    shift = float(np.clip(12 * np.log2(TARGET / ft['f0']) * .8, -.8, .8)) if ft['f0'] else 0.0
    if pitch:
        shift += pitch
    af = 'highpass=f=70,afftdn=nr=8,lowpass=f=11000'
    if abs(shift) > .05:
        af += f',rubberband=pitch={2 ** (shift / 12):.5f}'
    from .ffmpeg import ffmpeg_exe
    subprocess.run([ffmpeg_exe(), '-y', '-loglevel', 'error', '-i', raw, '-ac', '1',
                    '-ar', '24000', '-af', af, out_wav], check=True)
    os.remove(raw)
    pw, psr = sf.read(out_wav)
    pf = _features(np.asarray(pw, dtype=np.float32), psr)
    log(f"  {NAME} 선택 후보{att} shift={shift:+.2f} 최종F0={pf['f0']:.0f}")
    ROWS.append(dict(spoken=text, candidate=att, before=ft, after=pf,
                     cps=cps, shift=shift, score=score, cached=False))
    shutil.copy(out_wav, cache_path)
    _cache[text] = cache_path
    return []
