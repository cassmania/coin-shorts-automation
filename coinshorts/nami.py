"""나미 음성 엔진: coinchart voice(Supertonic 3) 설정을 쇼츠 프로그램에 이식.

voices.json의 나미 설정(기본 목소리 가중 혼합, 높낮이 +2.5반음,
속도 0.95배, 음색 +1, 쉼 1)을 그대로 쓴다. 모델 파일은
coinshorts/nami_model/ 에 두고, 없으면 github.io에서 내려받는다.
문장 텍스트는 tts.synth가 korean.to_speech로 이미 바꾼 발음 텍스트를 받는다.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import unicodedata
import urllib.request
import wave

import numpy as np

MODEL_DIR = os.path.join(os.path.dirname(__file__), "nami_model")
MODEL_BASE = "https://cassmania.github.io/coinchart/voice/model/"
VOICES_URL = "https://cassmania.github.io/coinchart/voice/voices.json"

# voices.json에서 확인한 나미 설정 (네트워크 실패 시 폴백)
NAMI = {
    "name": "나미",
    "weights": [0.0653432395524455, 0.9054552366239274, 0, 0.02920152382362717,
                0, 0, 0, 0, 0, 0],
    "pitch": 2.5,
    "speed": 0.95,
    "tone": 1,
    "pause": 1,
}

TTL, DP = 50 * 256, 8 * 16
_engine = None
_seed = [20261217]


def _ensure_model():
    os.makedirs(MODEL_DIR, exist_ok=True)
    with urllib.request.urlopen(MODEL_BASE + "manifest.json", timeout=30) as r:
        man = json.load(r)
    for name, m in man.items():
        path = os.path.join(MODEL_DIR, name)
        if os.path.exists(path) and os.path.getsize(path) == m["size"]:
            continue
        with open(path, "wb") as out:
            for part in m["parts"]:
                with urllib.request.urlopen(MODEL_BASE + part, timeout=120) as r:
                    out.write(r.read())
        if os.path.getsize(path) != m["size"]:
            raise RuntimeError(f"나미 모델 {name} 크기 불일치")


def _nami_config():
    try:
        with urllib.request.urlopen(VOICES_URL, timeout=15) as r:
            for v in json.load(r):
                if v.get("name") == "나미":
                    return {**NAMI, **{k: v[k] for k in
                            ("weights", "pitch", "speed", "tone", "pause") if k in v}}
    except Exception:
        pass
    return dict(NAMI)


class _Engine:
    def __init__(self):
        # venv(.venv)에 설치한 onnxruntime을 시스템 python에서도 찾게 한다
        try:
            import onnxruntime as ort
        except ImportError:
            import glob
            import sys
            for p in glob.glob(os.path.join(os.path.dirname(os.path.dirname(__file__)),
                                            ".venv", "lib", "python*", "site-packages")):
                sys.path.insert(0, p)
            import onnxruntime as ort
        _ensure_model()
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.sessions = [
            ort.InferenceSession(os.path.join(MODEL_DIR, n),
                                 sess_options=opts, providers=["CPUExecutionProvider"])
            for n in ("duration_predictor.onnx", "text_encoder.onnx",
                      "vector_estimator.onnx", "vocoder.onnx")]
        with open(os.path.join(MODEL_DIR, "tts.json"), encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.sr = self.cfg["ae"]["sample_rate"]
        self.indexer = np.fromfile(os.path.join(MODEL_DIR, "unicode_indexer.bin"),
                                   dtype=np.int32)
        with open(os.path.join(MODEL_DIR, "voice.bin"), "rb") as f:
            bin_data = f.read()
        n = struct.unpack_from("<q", bin_data, 0)[0]
        allv = np.frombuffer(bin_data[48:], dtype=np.float32)
        self.voices = [{"ttl": allv[i * TTL:(i + 1) * TTL],
                        "dp": allv[n * TTL + i * DP:n * TTL + (i + 1) * DP]}
                       for i in range(n)]
        cfg = _nami_config()
        self.cfg_nami = cfg
        w = np.asarray(cfg["weights"], dtype=np.float64)
        w = w / w.sum()
        self.ttl = sum(v["ttl"].astype(np.float64) * wi
                       for v, wi in zip(self.voices, w) if wi).astype(np.float32)
        self.dp_style = sum(v["dp"].astype(np.float64) * wi
                            for v, wi in zip(self.voices, w) if wi).astype(np.float32)

    def synth(self, text, speed, steps=8, seed=0):
        dp_s, enc_s, vec_s, voc_s = self.sessions
        t = _prep_text(text)
        ids = np.array([self.indexer[ord(c)] if ord(c) < len(self.indexer) else -1
                        for c in t], dtype=np.int64)[None, :]
        mask = np.ones((1, 1, len(t)), dtype=np.float32)
        ttl = self.ttl.reshape(1, 50, 256)
        dp_style = self.dp_style.reshape(1, 8, 16)
        dur = float(dp_s.run(None, {"text_ids": ids, "style_dp": dp_style,
                                    "text_mask": mask})[0].flat[0]) / speed
        emb = enc_s.run(None, {"text_ids": ids, "style_ttl": ttl,
                               "text_mask": mask})[0]
        chunk = self.cfg["ae"]["base_chunk_size"] * self.cfg["ttl"]["chunk_compress_factor"]
        wav_len = int(dur * self.sr)
        T = max(1, math.ceil(wav_len / chunk))
        D = self.cfg["ttl"]["latent_dim"] * self.cfg["ttl"]["chunk_compress_factor"]
        rng = np.random.default_rng(seed)
        xt = rng.standard_normal((1, D, T), dtype=np.float32)
        lm = np.ones((1, 1, T), dtype=np.float32)
        for s in range(steps):
            xt = vec_s.run(None, {
                "noisy_latent": xt, "text_emb": emb, "style_ttl": ttl,
                "latent_mask": lm, "text_mask": mask,
                "current_step": np.array([s], dtype=np.float32),
                "total_step": np.array([steps], dtype=np.float32)})[0]
        wav = voc_s.run(None, {"latent": xt})[0].ravel()
        return wav[:min(len(wav), wav_len + int(self.sr * 0.05))].astype(np.float32)


def _prep_text(text):
    text = unicodedata.normalize("NFKD", text)
    for a, b in {"–": "-", "—": "-", "_": " ", "“": '"', "”": '"', "‘": "'",
                 "’": "'", "`": "'", "[": " ", "]": " ", "|": " ", "/": " ",
                 "#": " "}.items():
        text = text.replace(a, b)
    text = re.sub(r" ([,.!?;:'])", r"\1", text)
    text = re.sub(r"\s+", " ", text).strip()
    if not re.search(r"[.!?;:,'\")\]}…]$", text):
        text += "."
    return f"<ko>{text}</ko>"


def _resample(x, factor):
    if abs(factor - 1) < 1e-4:
        return x
    n = int((len(x) - 1) / factor)
    pos = np.arange(n) * factor
    return np.interp(pos, np.arange(len(x)), x).astype(np.float32)


def _lower_sentence_tail(x, sr, tail_sec=0.8, end_factor=0.86):
    """문장 끝 억양을 부드럽게 낮춘다.

    나미는 높낮이 +2.5반음 설정 때문에 '하락입니다' 같은 선언형
    문장 끝이 하이톤으로 들린다. 마지막 0.8초를 시간 가변
    리샘플링해 끝으로 갈수록 약 2.6반음 낮아지게 한다.
    """
    tail_len = min(len(x), int(sr * tail_sec))
    if tail_len < int(sr * 0.2):
        return x
    head, tail = x[:-tail_len], x[-tail_len:]
    # 출력 샘플마다 읽는 속도를 1.0 → end_factor 로 서서히 늦춘다
    out_len = int(tail_len / ((1.0 + end_factor) / 2))
    factors = np.linspace(1.0, end_factor, out_len)
    pos = np.cumsum(factors) - factors[0]
    pos = pos[pos < len(tail) - 1]
    lowered = np.interp(pos, np.arange(len(tail)), tail).astype(np.float32)
    return np.concatenate([head, lowered])


def _shelf(x, sr, f0, gain_db, high):
    if abs(gain_db) < 0.05:
        return x
    from scipy.signal import lfilter
    A = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * f0 / sr
    cw, sw = math.cos(w0), math.sin(w0)
    alpha = sw / 2 * math.sqrt(2)
    sa = 2 * math.sqrt(A) * alpha
    if high:
        b = [A * (A + 1 + (A - 1) * cw + sa), -2 * A * (A - 1 + (A + 1) * cw),
             A * (A + 1 + (A - 1) * cw - sa)]
        a = [A + 1 - (A - 1) * cw + sa, 2 * (A - 1 - (A + 1) * cw),
             A + 1 - (A - 1) * cw - sa]
    else:
        b = [A * (A + 1 - (A - 1) * cw + sa), 2 * A * (A - 1 - (A + 1) * cw),
             A * (A + 1 - (A - 1) * cw - sa)]
        a = [A + 1 + (A - 1) * cw + sa, -2 * (A - 1 + (A + 1) * cw),
             A + 1 + (A - 1) * cw - sa]
    return lfilter(np.array(b) / a[0], np.array(a) / a[0], x).astype(np.float32)


def nami_sentence(text, voice, rate, out_wav):
    """tts 엔진 인터페이스: (발음 텍스트, voice, rate, out_wav) -> 단어 시각 []"""
    global _engine
    if _engine is None:
        _engine = _Engine()
    eng, cfg = _engine, _engine.cfg_nami
    p = 2 ** (cfg["pitch"] / 12)
    _seed[0] += 1
    speed = 1.05 * cfg["speed"] / p
    wav = eng.synth(text, speed=speed, steps=8, seed=_seed[0])
    if not np.isfinite(wav).all() or np.max(np.abs(wav)) < 0.005:
        wav = eng.synth(text, speed=speed, steps=8, seed=_seed[0] + 7919)
    wav = _resample(wav, p)                       # 높낮이 +2.5반음
    if re.search(r"다[.!]?$", text.strip()):      # 선언형 문장 끝 하이톤 완화
        wav = _lower_sentence_tail(wav, eng.sr)
    wav = _shelf(wav, eng.sr, 3200, cfg["tone"], True)   # 음색 +1
    wav = _shelf(wav, eng.sr, 250, -cfg["tone"] * 0.5, False)
    peak = np.max(np.abs(wav)) or 1.0
    wav = wav * (0.89 / peak)
    tmp = out_wav[:-4] + "_nami.wav"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(eng.sr)
        w.writeframes((np.clip(wav, -1, 1) * 32767).astype(np.int16).tobytes())
    from .tts import _to_wav
    _to_wav(tmp, out_wav)
    os.remove(tmp)
    return []
