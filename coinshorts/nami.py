"""나미 음성: Supertonic 3(Supertone, OpenRAIL-M) + 기본 목소리 섞기(나미 설정).

coinchart voice 페이지(코인차트/voice: engine.js·pipeline.js·dsp.js)와 같은 계산을 파이썬으로 옮겼다.
모델(약 145MB)은 처음 쓸 때 coinchart 사이트에서 data/nami_model 로 한 번 받는다(이 PC 안에서만 합성).
"""
from __future__ import annotations

import json
import math
import os
import re
import threading
import unicodedata
import wave

import numpy as np

from .config import DATA_DIR

MODEL_URL = "https://cassmania.github.io/coinchart/voice/model/"
MODEL_DIR = os.path.join(DATA_DIR, "nami_model")
# voices.json '나미' (분석으로 만든 목소리 섞기)
NAMI = {"weights": [0.0653432395524455, 0.9054552366239274, 0, 0.02920152382362717, 0, 0, 0, 0, 0, 0],
        "pitch": 2.5, "speed": 0.95, "tone": 1.0, "pause": 1.0}
TTL, DP = 50 * 256, 8 * 16
_EMOJI = re.compile("[" + chr(0x1F300) + "-" + chr(0x1FAFF) + chr(0x2600) + "-" + chr(0x27BF)
                    + chr(0x1F1E6) + "-" + chr(0x1F1FF) + "]+")
_lock = threading.Lock()
_engine = None


def ensure_model(log=print) -> str:
    """모델 파일이 없으면 coinchart 사이트에서 받아 합친다. 폴더 경로를 돌려준다."""
    import requests
    os.makedirs(MODEL_DIR, exist_ok=True)
    mpath = os.path.join(MODEL_DIR, "manifest.json")
    if not os.path.exists(mpath):
        r = requests.get(MODEL_URL + "manifest.json", timeout=30)
        r.raise_for_status()
        with open(mpath, "w", encoding="utf-8") as f:
            f.write(r.text)
    with open(mpath, encoding="utf-8") as f:
        man = json.load(f)
    for name, info in man.items():
        out = os.path.join(MODEL_DIR, name)
        if os.path.exists(out) and os.path.getsize(out) == info["size"]:
            continue
        log(f"나미 음성 모델 받는 중: {name} ({info['size'] / 1e6:.0f}MB, 처음 한 번만)")
        tmp = out + ".part"
        with open(tmp, "wb") as f:
            for p in info["parts"]:
                r = requests.get(MODEL_URL + p, timeout=120)
                r.raise_for_status()
                f.write(r.content)
        if os.path.getsize(tmp) != info["size"]:
            os.remove(tmp)
            raise RuntimeError(f"나미 모델 파일 크기가 맞지 않습니다: {name}")
        os.replace(tmp, out)  # 다 받은 뒤에만 바꿔 끼움
    return MODEL_DIR


_REP = {"–": "-", "‑": "-", "—": "-", "_": " ", "“": '"', "”": '"', "‘": "'", "’": "'", "´": "'",
        "`": "'", "[": " ", "]": " ", "|": " ", "/": " ", "#": " ", "→": " ", "←": " "}


def prep_text(text: str) -> str:
    t = unicodedata.normalize("NFKD", text)
    t = _EMOJI.sub("", t)
    for k, v in _REP.items():
        t = t.replace(k, v)
    t = re.sub(r"[♥☆♡©\\]", "", t)
    t = re.sub(r" ([,.!?;:'])", r"\1", t)
    t = re.sub(r'"{2,}', '"', t)
    t = re.sub(r"'{2,}", "'", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not re.search(r"[.!?;:,'\")\]}…。」』】〉》›»]$", t):
        t += "."
    return f"<ko>{t}</ko>"


class Engine:
    def __init__(self, folder: str):
        import onnxruntime as ort
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) // 2))

        def mk(n):
            return ort.InferenceSession(os.path.join(folder, n), opt, providers=["CPUExecutionProvider"])
        self.dp, self.enc, self.vec, self.voc = (mk(n) for n in ("duration_predictor.onnx", "text_encoder.onnx",
                                                                  "vector_estimator.onnx", "vocoder.onnx"))
        with open(os.path.join(folder, "tts.json"), encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.sr = self.cfg["ae"]["sample_rate"]
        self.indexer = np.fromfile(os.path.join(folder, "unicode_indexer.bin"), dtype=np.int32)
        b = np.fromfile(os.path.join(folder, "voice.bin"), dtype=np.uint8)
        n = int(b[:8].view(np.int64)[0])
        allf = b[48:].view(np.float32)
        self.voices = [(allf[i * TTL:(i + 1) * TTL], allf[n * TTL + i * DP:n * TTL + (i + 1) * DP]) for i in range(n)]

    def style(self, weights):
        s = sum(weights)
        ttl, dp = np.zeros(TTL, np.float32), np.zeros(DP, np.float32)
        for w, (vt, vd) in zip(weights, self.voices):
            if w:
                ttl += vt * (w / s)
                dp += vd * (w / s)
        return ttl.reshape(1, 50, 256), dp.reshape(1, 8, 16)

    def synth(self, text, style, speed=1.05, steps=8, seed=0):
        cps = [ord(c) for c in prep_text(text)]
        ids = np.array([[self.indexer[c] if c < len(self.indexer) else -1 for c in cps]], np.int64)
        L = ids.shape[1]
        mask = np.ones((1, 1, L), np.float32)
        ttl, dp = style
        dur = float(self.dp.run(None, {"text_ids": ids, "style_dp": dp, "text_mask": mask})[0].reshape(-1)[0]) / speed
        emb = self.enc.run(None, {"text_ids": ids, "style_ttl": ttl, "text_mask": mask})[0]
        chunk = self.cfg["ae"]["base_chunk_size"] * self.cfg["ttl"]["chunk_compress_factor"]
        wav_len = int(dur * self.sr)
        T = max(1, math.ceil(wav_len / chunk))
        D = self.cfg["ttl"]["latent_dim"] * self.cfg["ttl"]["chunk_compress_factor"]
        xt = np.random.default_rng(seed).standard_normal((1, D, T)).astype(np.float32)
        lm = np.ones((1, 1, T), np.float32)
        tot = np.array([steps], np.float32)
        for s in range(steps):
            xt = self.vec.run(None, {"noisy_latent": xt, "text_emb": emb, "style_ttl": ttl, "latent_mask": lm,
                                     "text_mask": mask, "current_step": np.array([s], np.float32),
                                     "total_step": tot})[0]
        w = self.voc.run(None, {"latent": xt})[0].reshape(-1)
        return w[:min(len(w), wav_len + int(self.sr * 0.05))].astype(np.float32)


def engine(log=print) -> Engine:
    global _engine
    with _lock:
        if _engine is None:
            _engine = Engine(ensure_model(log))
        return _engine


# ---------- 소리 다듬기 (dsp.js·pipeline.js) ----------
def _lfilter(b, a, x):
    from scipy.signal import lfilter
    return lfilter(b, a, x).astype(np.float32)


def _lowpass(x, fc):
    w = math.tan(math.pi * min(0.49, fc * 0.9))
    q = math.sqrt(0.5)
    n = 1 / (1 + w / q + w * w)
    b0 = w * w * n
    return _lfilter([b0, 2 * b0, b0], [1.0, 2 * (w * w - 1) * n, (1 - w / q + w * w) * n], x)


def resample(x, factor):
    """factor>1 이면 높고 빠르게(길이 1/factor). 4점 Hermite 보간."""
    if abs(factor - 1) < 1e-4:
        return x.copy()
    src = _lowpass(x, 0.5 / factor) if factor > 1.02 else x
    n = int((len(x) - 1) // factor)
    p = np.arange(n) * factor
    k = np.floor(p).astype(np.int64)
    t = (p - k).astype(np.float32)
    pad = np.concatenate([[src[0]], src, [src[-1], src[-1]]]).astype(np.float32)
    xm1, x0, x1, x2 = pad[k], pad[k + 1], pad[k + 2], pad[k + 3]
    c1 = 0.5 * (x1 - xm1)
    c2 = xm1 - 2.5 * x0 + 2 * x1 - 0.5 * x2
    c3 = 0.5 * (x2 - xm1) + 1.5 * (x0 - x1)
    return (((c3 * t + c2) * t + c1) * t + x0).astype(np.float32)


def _shelf(x, sr, f0, gain_db, high):
    if abs(gain_db) < 0.05:
        return x
    A = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * f0 / sr
    cw, sw = math.cos(w0), math.sin(w0)
    sa = 2 * math.sqrt(A) * (sw / 2 * math.sqrt(2))
    if high:
        b = [A * (A + 1 + (A - 1) * cw + sa), -2 * A * (A - 1 + (A + 1) * cw), A * (A + 1 + (A - 1) * cw - sa)]
        a = [A + 1 - (A - 1) * cw + sa, 2 * (A - 1 - (A + 1) * cw), A + 1 - (A - 1) * cw - sa]
    else:
        b = [A * (A + 1 - (A - 1) * cw + sa), 2 * A * (A - 1 - (A + 1) * cw), A * (A + 1 - (A - 1) * cw - sa)]
        a = [A + 1 + (A - 1) * cw + sa, -2 * (A - 1 + (A + 1) * cw), A + 1 + (A - 1) * cw - sa]
    return _lfilter(b, a, x)


def apply_tone(x, sr, tone):
    return _shelf(_shelf(x, sr, 3200, tone, True), sr, 250, -tone * 0.5, False)


def _rbj(x, sr, typ, f0, q=math.sqrt(0.5), gain_db=0.0):
    A = 10 ** (gain_db / 40)
    w = 2 * math.pi * f0 / sr
    c, s = math.cos(w), math.sin(w)
    al = s / (2 * q)
    if typ == "lp":
        b, a = [(1 - c) / 2, 1 - c, (1 - c) / 2], [1 + al, -2 * c, 1 - al]
    elif typ == "hp":
        b, a = [(1 + c) / 2, -(1 + c), (1 + c) / 2], [1 + al, -2 * c, 1 - al]
    elif typ == "pk":
        b, a = [1 + al * A, -2 * c, 1 - al * A], [1 + al / A, -2 * c, 1 - al / A]
    else:
        sa = 2 * math.sqrt(A) * al
        b = [A * (A + 1 + (A - 1) * c + sa), -2 * A * (A - 1 + (A + 1) * c), A * (A + 1 + (A - 1) * c - sa)]
        a = [A + 1 - (A - 1) * c + sa, 2 * (A - 1 - (A + 1) * c), A + 1 - (A - 1) * c - sa]
    return _lfilter(b, a, x)


def _room(x, sr, wet):
    """작은 방 울림: 빗 필터 4개(되먹임 안 저역통과) + 올패스 2개 — pipeline.js room() 과 같은 전달함수."""
    pre = round(sr * 0.008)
    n_out = len(x) + round(sr * 0.25)
    inp = np.zeros(n_out, np.float32)
    inp[pre:pre + len(x)] = x[:max(0, n_out - pre)]
    acc = np.zeros(n_out, np.float32)
    for t in (0.0297, 0.0371, 0.0411, 0.0437):
        d, fb, damp = round(t * sr * 0.6), 0.62, 0.35
        b = np.zeros(d + 2)
        b[d], b[d + 1] = 1.0, -damp  # z^-d (1 - damp z^-1)
        a = np.zeros(d + 1)
        a[0], a[1] = 1.0, -damp
        a[d] += -fb * (1 - damp)
        acc += _lfilter(b, a, inp)
    s = acc * 0.25
    for t in (0.005, 0.0017):
        d = round(t * sr)
        b = np.zeros(d + 1)
        b[0], b[d] = -1.0, 1.5
        a = np.zeros(d + 1)
        a[0], a[d] = 1.0, -0.5
        s = _lfilter(b, a, s)
    y = _rbj(s, sr, "hp", 220) * wet
    y[:len(x)] += x
    tail = len(y) - len(x)
    if tail > 0:
        y[len(x):] *= 1 - np.arange(tail) / tail
    return y


def _speech_rms(x, sr):
    n = max(256, round(sr * 0.02))
    m = len(x) // n
    if not m:
        return 0.0
    fr = np.sqrt(np.mean(x[:m * n].reshape(m, n) ** 2, axis=1))
    keep = fr[fr > fr.max() * 0.12]
    return float(np.sqrt(np.mean(keep ** 2))) if len(keep) else 0.0


def naturalize(x, sr):
    y = _rbj(x, sr, "hp", 70)
    y = _rbj(y, sr, "pk", 6800, 2.2, -2.5)
    y = _rbj(y, sr, "hs", 9500, math.sqrt(0.5), -3)
    y = _rbj(y, sr, "lp", 14000)
    y = _rbj(y, sr, "pk", 180, 0.9, 1.2)
    return _room(y, sr, 0.09)


def loudness(x, sr, target=0.14):
    lv = _speech_rms(x, sr)
    g = min(4, target / lv) if lv > 1e-5 else 1
    T, C = 0.7, 0.89 - 0.7
    v = x * g
    a = np.abs(v)
    return np.where(a <= T, v, np.sign(v) * (T + C * np.tanh((a - T) / C))).astype(np.float32)


def split_sentences(text):
    sents = re.findall(r"[^.!?。！？…]+(?:[.!?。！？…]+[\"'”’)\]]*|$)", text) or [text]
    out = [{"text": s.strip(), "pause": 0.32} for s in sents if s.strip()]
    if out:
        out[-1]["pause"] = 0
    return [o for o in out if re.search(r"[0-9A-Za-z가-힣]", o["text"])]


def render(text, speed=1.0, pitch=0.0, tone=None, pause=None, seed=None, log=print):
    """문장(들) → (소리, 표본율). speed 는 나미 빠르기에 곱하는 배수, pitch 는 더하는 반음."""
    eng = engine(log)
    sr = eng.sr
    style = eng.style(NAMI["weights"])
    speed = NAMI["speed"] * speed
    p = 2 ** ((NAMI["pitch"] + pitch) / 12)
    tone = NAMI["tone"] if tone is None else tone
    pause = NAMI["pause"] if pause is None else pause
    parts = split_sentences(text)
    if not parts:
        raise RuntimeError("읽을 글이 없어요.")
    seed = int(np.random.randint(0, 1_000_000_000)) if seed is None else int(seed)
    rng = np.random.default_rng(seed ^ 0x2F6B1D)
    out, target = [], 0.0
    for i, part in enumerate(parts):
        jit = 1 + (rng.random() - 0.5) * 0.06  # 문장마다 빠르기 ±3%
        args = dict(speed=1.05 * speed * jit / p, steps=8, seed=seed + i)
        w = eng.synth(part["text"], style, **args)
        if not np.isfinite(w).all() or np.abs(w).max() < 0.005:
            w = eng.synth(part["text"], style, **{**args, "seed": args["seed"] + 7919})
        if not np.isfinite(w).all() or np.abs(w).max() < 0.005:
            raise RuntimeError(f"나미 음성 문장 {i + 1}의 소리가 비어 있습니다.")
        lv = _speech_rms(w, sr)
        target = target or lv
        g = max(0.5, min(2, target / lv)) if lv > 1e-5 else 1
        out.append(w * g if abs(g - 1) > 0.02 else w)
        if part["pause"]:
            out.append(np.zeros(round(sr * part["pause"] * pause * p * (0.9 + rng.random() * 0.25) / speed), np.float32))
    y = resample(np.concatenate(out).astype(np.float32), p)
    y = apply_tone(y, sr, tone)
    y = loudness(naturalize(y, sr), sr)
    f = min(len(y) >> 1, int(sr * 0.01))
    if f:
        ramp = (np.arange(f) / f).astype(np.float32)
        y[:f] *= ramp
        y[-f:] *= ramp[::-1]
    return y, sr


def write_wav(path, y, sr):
    pcm = (np.clip(y, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
