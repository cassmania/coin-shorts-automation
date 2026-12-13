"""차트 분석: 시간봉마다 지표를 계산하고, 지지·저항과 종합 방향을 정한다.

순서는 사용자의 분석 원칙 그대로:
1) 지지·저항(VPVR 매물대, 스윙 고저점, 이평선, 피보나치) → 2) 추세(이평선·슈퍼트렌드)
→ 3) 진입 타이밍(RSI·CCI·스토캐스틱·MACD) → 4) 선물 심리(펀딩비·OI)
"""
from __future__ import annotations

import math

import numpy as np

from . import indicators as ind
from .korean import coin_name
from .market import base_of, TF_MS

TF_KO = {"1h": "1시간봉", "4h": "4시간봉", "12h": "12시간봉", "1d": "일봉", "1w": "주봉"}
WEIGHT = {"1h": 0.25, "4h": 0.4, "1d": 0.35}


def _last(a):
    a = np.asarray(a, dtype=float)
    v = a[~np.isnan(a)]
    return float(v[-1]) if len(v) else math.nan


def _cross_ago(fast, slow, lookback=12):
    """최근 lookback 봉 안의 마지막 교차: ('golden'|'dead', 몇 봉 전)"""
    n = len(fast)
    for k in range(1, min(lookback, n - 1) + 1):
        i = n - k
        a0, b0, a1, b1 = fast[i - 1], slow[i - 1], fast[i], slow[i]
        if np.isnan([a0, b0, a1, b1]).any():
            break
        if a0 <= b0 and a1 > b1:
            return ("golden", k - 1)
        if a0 >= b0 and a1 < b1:
            return ("dead", k - 1)
    return (None, None)


def _divergence(c, h, l, r, look=60):
    """RSI 다이버전스(간단판): 최근 두 스윙 저점/고점 비교."""
    n = len(c)
    s = max(0, n - look)
    ph, pl = ind.pivots(h[s:], l[s:], left=3, right=2)
    ph = [i + s for i in ph]
    pl = [i + s for i in pl]
    res = None
    if len(pl) >= 2 and pl[-1] >= n - 12:
        a, b = pl[-2], pl[-1]
        if l[b] < l[a] and not np.isnan(r[a]) and r[b] > r[a] + 2:
            res = "bull"
    if len(ph) >= 2 and ph[-1] >= n - 12:
        a, b = ph[-2], ph[-1]
        if h[b] > h[a] and not np.isnan(r[a]) and r[b] < r[a] - 2:
            res = "bear"
    return res


def analyze_tf(cd: dict, tf: str) -> dict:
    o, h, l, c, v, t = cd["o"], cd["h"], cd["l"], cd["c"], cd["v"], cd["t"]
    price = float(c[-1])
    ma = {n: ind.sma(c, n) for n in (20, 60, 120, 200)}
    mal = {n: _last(ma[n][-1:]) for n in ma}
    r = ind.rsi(c, 14)
    cc = ind.cci(h, l, c, 20)
    k, d = ind.stoch(h, l, c, 14, 3, 3)
    ml, ms, mh = ind.macd(c)
    bu, bm, bl = ind.bollinger(c, 20, 2)
    st, sdir = ind.supertrend(h, l, c, 10, 3)
    at = ind.atr(h, l, c, 14)
    ema = {n: _last(ind.ema(c, n)) for n in (20, 50, 200)}
    adx_arr, plus_di, minus_di = ind.adx(h, l, c, 14)
    anchor = 86_400_000 if TF_MS[tf] < 86_400_000 else 2_592_000_000
    vw = ind.vwap(h, l, c, v, t, anchor)
    vol20 = ind.sma(v, 20)

    # 정배열/역배열 (데이터가 모자란 이평선은 빼고 본다)
    have = [n for n in (20, 60, 120) if not math.isnan(mal[n])]
    vals = [mal[n] for n in have]
    if len(vals) >= 2 and all(vals[i] > vals[i + 1] for i in range(len(vals) - 1)):
        align = "정배열"
    elif len(vals) >= 2 and all(vals[i] < vals[i + 1] for i in range(len(vals) - 1)):
        align = "역배열"
    else:
        align = "혼조"

    flip_ago = None
    for kk in range(1, len(sdir)):
        if sdir[-kk] != sdir[-kk - 1]:
            flip_ago = kk - 1
            break

    bw = (bu - bl) / bm
    bw_valid = bw[~np.isnan(bw)][-120:]
    squeeze = bool(len(bw_valid) > 30 and bw_valid[-1] <= np.percentile(bw_valid, 15))

    kcross = None
    for kk in range(1, 4):
        i = len(k) - kk
        if np.isnan([k[i - 1], d[i - 1], k[i], d[i]]).any():
            break
        if k[i - 1] <= d[i - 1] and k[i] > d[i]:
            kcross = "up"
            break
        if k[i - 1] >= d[i - 1] and k[i] < d[i]:
            kcross = "down"
            break

    x = {
        "tf": tf, "tf_ko": TF_KO[tf], "close": price,
        "ma": mal, "align": align,
        "above200": (price > mal[200]) if not math.isnan(mal[200]) else None,
        "cross": _cross_ago(ma[20], ma[60], 12),
        "st_dir": int(sdir[-1]), "st_level": _last(st), "st_flip_ago": flip_ago,
        "rsi": _last(r), "cci": _last(cc), "stoch_k": _last(k), "stoch_d": _last(d), "stoch_cross": kcross,
        "macd": _last(ml), "macd_sig": _last(ms), "macd_hist": _last(mh),
        "hist_rising": bool(mh[-1] > mh[-2]) if not np.isnan(mh[-2:]).any() else None,
        "macd_cross": _cross_ago(ml, ms, 5)[0],
        "bb_up": _last(bu), "bb_mid": _last(bm), "bb_low": _last(bl),
        "pctb": (price - _last(bl)) / (_last(bu) - _last(bl)) if _last(bu) > _last(bl) else 0.5,
        "squeeze": squeeze,
        "vwap": _last(vw), "atr": _last(at),
        "ema": ema, "adx": _last(adx_arr),
        "plus_di": _last(plus_di), "minus_di": _last(minus_di),
        "vol_ratio": float(v[-2] / vol20[-2]) if len(v) > 21 and vol20[-2] else 1.0,  # 마지막 닫힌 봉 기준
        "div": _divergence(c, h, l, r),
    }
    x["rsi_state"] = "과매수" if x["rsi"] >= 70 else "과매도" if x["rsi"] <= 30 else "중립"
    x["cci_state"] = "과매수" if x["cci"] >= 100 else "과매도" if x["cci"] <= -100 else "중립"
    x["stoch_state"] = "과매수" if x["stoch_k"] >= 80 else "과매도" if x["stoch_k"] <= 20 else "중립"

    # 추세 합의(진입 규칙): 5개가 같은 방향이고 ADX 20 이상일 때만 신호.
    # EMA200 등 데이터가 모자란 조건은 None 으로 두고 신호를 내지 않는다.
    def _cmp(a, b):
        return None if math.isnan(a) or math.isnan(b) else bool(a > b)

    bull = [_cmp(price, ema[50]), _cmp(ema[20], ema[50]),
            x["st_dir"] == 1, _cmp(x["macd_hist"], 0.0), _cmp(price, ema[200])]
    bear = [_cmp(ema[50], price), _cmp(ema[50], ema[20]),
            x["st_dir"] == -1, _cmp(0.0, x["macd_hist"]), _cmp(ema[200], price)]
    adx_ok = None if math.isnan(x["adx"]) else bool(x["adx"] >= 20)
    if all(v is True for v in bull) and adx_ok:
        consensus = "long"
    elif all(v is True for v in bear) and adx_ok:
        consensus = "short"
    else:
        consensus = None
    x["consensus"] = {
        "signal": consensus,  # "long" | "short" | None
        "label": {"long": "추세 합의 상승", "short": "추세 합의 하락"}.get(consensus, "합의 없음"),
        "bull": sum(v is True for v in bull), "bear": sum(v is True for v in bear),
        "adx_ok": adx_ok,
        "checks": {"ema50": bull[0], "ema20_50": bull[1], "supertrend": bull[2],
                   "macd_hist": bull[3], "ema200": bull[4]},
    }

    s = 0
    s += 10 if price > mal[20] else -10
    if not math.isnan(mal[60]):
        s += 10 if mal[20] > mal[60] else -10
    if not math.isnan(mal[120]):
        s += 5 if mal[60] > mal[120] else -5
    if x["above200"] is not None:
        s += 15 if x["above200"] else -15
    s += 20 * x["st_dir"]
    s += 10 if x["macd_hist"] > 0 else -10
    if x["hist_rising"] is not None:
        s += 5 if x["hist_rising"] else -5
    s += 10 if x["rsi"] > 55 else -10 if x["rsi"] < 45 else 0
    s += 5 if x["stoch_k"] > x["stoch_d"] else -5
    s += 5 if x["cci"] > 100 else -5 if x["cci"] < -100 else 0
    if x["div"] == "bull":
        s += 10
    elif x["div"] == "bear":
        s -= 10
    x["score"] = int(max(-100, min(100, s)))
    x["label"] = label_of(x["score"])
    return x


def label_of(s: float) -> str:
    if s >= 40:
        return "강한 상승"
    if s >= 15:
        return "상승 우위"
    if s > -15:
        return "중립"
    if s > -40:
        return "하락 우위"
    return "강한 하락"


def _levels(cd4: dict, cdd: dict, a4: dict, ad: dict, price: float):
    h, l, c, v = cd4["h"], cd4["l"], cd4["c"], cd4["v"]
    N = min(120, len(c))
    vp = ind.volume_profile(h[-N:], l[-N:], v[-N:], bins=48)
    cand = []  # (가격, 근거, 무게)
    cand += [(vp["poc"], "최대 매물대(POC)", 3), (vp["vah"], "매물대 상단", 2), (vp["val"], "매물대 하단", 2)]
    hv = sorted(vp["hvn"], key=lambda p: -vp["vol"][np.argmin(np.abs(vp["mid"] - p))])[:4]
    cand += [(p, "거래량 밀집 구간", 2) for p in hv]
    ph, pl = ind.pivots(h[-N:], l[-N:], 5, 5)
    off = len(c) - N
    cand += [(float(h[i + off]), "4시간봉 스윙 고점", 2) for i in ph[-6:]]
    cand += [(float(l[i + off]), "4시간봉 스윙 저점", 2) for i in pl[-6:]]
    for n in (60, 120, 200):
        if not math.isnan(a4["ma"][n]):
            cand.append((a4["ma"][n], f"4시간봉 {n}이평", 1))
    for n in (20, 60, 200):
        if not math.isnan(ad["ma"][n]):
            cand.append((ad["ma"][n], f"일봉 {n}이평", 2 if n == 200 else 1))
    cand += [(a4["bb_up"], "볼린저 상단", 1), (a4["bb_low"], "볼린저 하단", 1)]
    if not math.isnan(a4["st_level"]):
        cand.append((a4["st_level"], "슈퍼트렌드 선", 1))
    dh, dl = cdd["h"], cdd["l"]
    dph, dpl = ind.pivots(dh[-90:], dl[-90:], 4, 4)
    doff = len(dh) - min(90, len(dh))
    cand += [(float(dh[i + doff]), "일봉 스윙 고점", 2) for i in dph[-4:]]
    cand += [(float(dl[i + doff]), "일봉 스윙 저점", 2) for i in dpl[-4:]]
    hi_i, lo_i = int(np.argmax(h[-N:])), int(np.argmin(l[-N:]))
    hi, lo = float(h[-N:][hi_i]), float(l[-N:][lo_i])
    up_move = lo_i < hi_i
    fib = ind.fib_levels(hi, lo, up_move)
    for rr in (0.382, 0.5, 0.618):
        cand.append((fib[rr], f"피보나치 {rr}", 1))

    tol = max(price * 0.004, a4["atr"] * 0.35)
    cand = sorted([x for x in cand if x[0] and not math.isnan(x[0])], key=lambda x: x[0])
    clusters = []
    for p, why, w in cand:
        if clusters and p - clusters[-1]["hi"] <= tol:
            cl = clusters[-1]
            cl["items"].append((p, why, w))
            cl["hi"] = p
        else:
            clusters.append({"items": [(p, why, w)], "hi": p})
    out = []
    for cl in clusters:
        ws = sum(w for _, _, w in cl["items"])
        pr = sum(p * w for p, _, w in cl["items"]) / ws
        whys = []
        for _, why, _ in sorted(cl["items"], key=lambda z: -z[2]):
            if why not in whys:
                whys.append(why)
        out.append({"price": float(pr), "strength": int(ws), "why": whys[:3]})
    gap = tol * 0.6
    res = [z for z in out if z["price"] > price + gap]
    sup = [z for z in out if z["price"] < price - gap]

    def pick(zs, ascending):
        zs = sorted(zs, key=lambda z: z["price"], reverse=not ascending)
        strong = [z for z in zs if z["strength"] >= 3]
        chosen = []
        for z in (strong or zs):
            if chosen and abs(z["price"] - chosen[-1]["price"]) < tol * 1.5:
                continue
            chosen.append(z)
            if len(chosen) == 2:
                break
        if len(chosen) < 2:
            for z in zs:
                if z not in chosen and all(abs(z["price"] - q["price"]) >= tol * 1.5 for q in chosen):
                    chosen.append(z)
                    if len(chosen) == 2:
                        break
            chosen.sort(key=lambda z: z["price"], reverse=not ascending)
        return chosen

    return {"resist": pick(res, True), "support": pick(sup, False), "vp": vp,
            "fib": {"hi": hi, "lo": lo, "up_move": up_move, "levels": fib}, "tol": tol}


def analyze(data: dict) -> dict:
    sym = data["symbol"]
    base = base_of(sym)
    tfs = data["tf"]
    A = {tf: analyze_tf(cd, tf) for tf, cd in tfs.items()}
    c1 = tfs["1h"]["c"]
    price = float(c1[-1])
    cdd = tfs["1d"]["c"]

    def chg(arr, n):
        return (price / float(arr[-1 - n]) - 1) * 100 if len(arr) > n else math.nan

    h1, l1 = tfs["1h"]["h"], tfs["1h"]["l"]
    res = {
        "symbol": sym, "base": base, "name": coin_name(base), "price": price,
        "fetched_at": data.get("fetched_at"), "source": data.get("source", ""), "sample": data.get("sample", False),
        "chg24": chg(c1, 24), "chg7d": chg(cdd, 7), "chg30d": chg(cdd, 30),
        "high24": float(np.max(h1[-24:])), "low24": float(np.min(l1[-24:])),
        "high30": float(np.max(tfs["1d"]["h"][-30:])), "low30": float(np.min(tfs["1d"]["l"][-30:])),
        "tf": A, "main_tf": "4h", "futures": data.get("futures"),
    }
    tot = sum(WEIGHT[tf] * A[tf]["score"] for tf in WEIGHT if tf in A)
    res["score"] = int(round(tot))
    res["label"] = label_of(tot)
    lv = _levels(tfs["4h"], tfs["1d"], A["4h"], A["1d"], price)
    res["levels"] = {"resist": lv["resist"], "support": lv["support"], "tol": lv["tol"]}
    vp = lv["vp"]
    res["vp"] = {"poc": vp["poc"], "vah": vp["vah"], "val": vp["val"],
                 "edges": vp["edges"].tolist(), "vol": vp["vol"].tolist()}
    res["fib"] = {"hi": lv["fib"]["hi"], "lo": lv["fib"]["lo"], "up_move": lv["fib"]["up_move"],
                  "levels": {str(k): v for k, v in lv["fib"]["levels"].items()}}
    # 변동성 (4시간봉 ATR %)
    res["atr_pct"] = A["4h"]["atr"] / price * 100
    return res
