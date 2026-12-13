"""기술적 지표 계산 (numpy). 트레이딩뷰(coinchart)와 같은 정의를 쓴다.

모든 함수는 길이가 같은 numpy 배열을 돌려주고, 값이 아직 없는 앞부분은 NaN 이다.
"""
from __future__ import annotations

import numpy as np

NAN = np.nan


def _arr(x) -> np.ndarray:
    return np.asarray(x, dtype=float)


def sma(x, n: int) -> np.ndarray:
    x = _arr(x)
    out = np.full(len(x), NAN)
    if len(x) < n:
        return out
    c = np.cumsum(np.insert(x, 0, 0.0))
    out[n - 1:] = (c[n:] - c[:-n]) / n
    return out


def ema(x, n: int) -> np.ndarray:
    """트레이딩뷰 ta.ema 와 같게 첫 값은 SMA 로 시작한다."""
    x = _arr(x)
    out = np.full(len(x), NAN)
    valid = np.where(~np.isnan(x))[0]
    if len(valid) < n:
        return out
    s = valid[0]
    if len(x) - s < n:
        return out
    a = 2.0 / (n + 1)
    out[s + n - 1] = np.mean(x[s:s + n])
    for i in range(s + n, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def rma(x, n: int) -> np.ndarray:
    """와일더 이동평균 (RSI·ATR 에 쓰임)."""
    x = _arr(x)
    out = np.full(len(x), NAN)
    valid = np.where(~np.isnan(x))[0]
    if len(valid) == 0:
        return out
    s = valid[0]
    if len(x) - s < n:
        return out
    out[s + n - 1] = np.mean(x[s:s + n])
    for i in range(s + n, len(x)):
        out[i] = (out[i - 1] * (n - 1) + x[i]) / n
    return out


def rsi(close, n: int = 14) -> np.ndarray:
    c = _arr(close)
    d = np.diff(c, prepend=NAN)
    up = np.where(d > 0, d, 0.0)
    dn = np.where(d < 0, -d, 0.0)
    up[0] = NAN
    dn[0] = NAN
    au, ad = rma(up, n), rma(dn, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        rs = au / ad
        out = 100 - 100 / (1 + rs)
    out = np.where((ad == 0) & ~np.isnan(au), 100.0, out)
    return out


def cci(high, low, close, n: int = 20) -> np.ndarray:
    tp = (_arr(high) + _arr(low) + _arr(close)) / 3
    m = sma(tp, n)
    out = np.full(len(tp), NAN)
    for i in range(n - 1, len(tp)):
        w = tp[i - n + 1:i + 1]
        md = np.mean(np.abs(w - m[i]))
        out[i] = (tp[i] - m[i]) / (0.015 * md) if md else 0.0
    return out


def macd(close, fast=12, slow=26, sig=9):
    c = _arr(close)
    line = ema(c, fast) - ema(c, slow)
    signal = ema(line, sig)
    return line, signal, line - signal


def stoch(high, low, close, k=14, ks=3, d=3):
    h, l, c = _arr(high), _arr(low), _arr(close)
    raw = np.full(len(c), NAN)
    for i in range(k - 1, len(c)):
        hh, ll = np.max(h[i - k + 1:i + 1]), np.min(l[i - k + 1:i + 1])
        raw[i] = (c[i] - ll) / (hh - ll) * 100 if hh > ll else 50.0
    kk = sma_nan(raw, ks)
    dd = sma_nan(kk, d)
    return kk, dd


def sma_nan(x, n):
    """앞부분 NaN 을 건너뛰고 SMA."""
    x = _arr(x)
    out = np.full(len(x), NAN)
    valid = np.where(~np.isnan(x))[0]
    if len(valid) == 0:
        return out
    s = valid[0]
    out[s:] = sma(x[s:], n)
    return out


def bollinger(close, n=20, k=2.0):
    c = _arr(close)
    mid = sma(c, n)
    sd = np.full(len(c), NAN)
    for i in range(n - 1, len(c)):
        sd[i] = np.std(c[i - n + 1:i + 1])  # 트레이딩뷰 ta.stdev = 모표준편차
    return mid + k * sd, mid, mid - k * sd


def atr(high, low, close, n=14):
    h, l, c = _arr(high), _arr(low), _arr(close)
    pc = np.roll(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    return rma(tr, n)


def adx(high, low, close, n=14):
    """ADX·+DI·-DI (와일더 방식, 트레이딩뷰 ta.dmi 와 같은 정의).

    돌려주는 값: (adx, plus_di, minus_di) 배열 3개.
    """
    h, l, c = _arr(high), _arr(low), _arr(close)
    up = np.diff(h, prepend=NAN)
    dn = -np.diff(l, prepend=NAN)
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    plus_dm[0] = NAN
    minus_dm[0] = NAN
    pc = np.roll(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = NAN
    str_ = rma(tr, n)
    with np.errstate(divide="ignore", invalid="ignore"):
        plus_di = 100 * rma(plus_dm, n) / str_
        minus_di = 100 * rma(minus_dm, n) / str_
        dx = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)
    dx = np.where((plus_di + minus_di) == 0, 0.0, dx)
    return rma(dx, n), plus_di, minus_di


def supertrend(high, low, close, n=10, mult=3.0):
    """트레이딩뷰 ta.supertrend 와 같은 방식. dir: 1=상승, -1=하락."""
    h, l, c = _arr(high), _arr(low), _arr(close)
    a = atr(h, l, c, n)
    hl2 = (h + l) / 2
    up = hl2 - mult * a
    dn = hl2 + mult * a
    fu, fd = up.copy(), dn.copy()
    st = np.full(len(c), NAN)
    dr = np.zeros(len(c), dtype=int)
    for i in range(len(c)):
        if np.isnan(a[i]):
            continue
        if i > 0 and not np.isnan(fu[i - 1]):
            fu[i] = up[i] if (up[i] > fu[i - 1] or c[i - 1] < fu[i - 1]) else fu[i - 1]
            fd[i] = dn[i] if (dn[i] < fd[i - 1] or c[i - 1] > fd[i - 1]) else fd[i - 1]
        prev_dir = dr[i - 1] if i > 0 else 0
        if prev_dir == 0:
            dr[i] = 1 if c[i] > fd[i] else -1
        elif prev_dir == -1:
            dr[i] = 1 if c[i] > fd[i] else -1
        else:
            dr[i] = -1 if c[i] < fu[i] else 1
        st[i] = fu[i] if dr[i] == 1 else fd[i]
    return st, dr


def vwap(high, low, close, volume, times_ms, anchor_ms: int):
    """anchor_ms 단위(하루 86400000 등)로 다시 시작하는 VWAP."""
    tp = (_arr(high) + _arr(low) + _arr(close)) / 3
    v = _arr(volume)
    t = np.asarray(times_ms, dtype=np.int64)
    out = np.full(len(tp), NAN)
    cur, pv, vv = None, 0.0, 0.0
    for i in range(len(tp)):
        a = t[i] // anchor_ms
        if a != cur:
            cur, pv, vv = a, 0.0, 0.0
        pv += tp[i] * v[i]
        vv += v[i]
        out[i] = pv / vv if vv else tp[i]
    return out


def volume_profile(high, low, volume, bins=48):
    """가격대별 거래량(VPVR). 봉 거래량을 고가~저가 사이에 고르게 나눈다.

    돌려주는 값: 가격 경계(bins+1), 구간별 거래량, POC, VAH, VAL
    """
    h, l, v = _arr(high), _arr(low), _arr(volume)
    lo, hi = float(np.min(l)), float(np.max(h))
    if hi <= lo:
        hi = lo * 1.001 + 1e-12
    edges = np.linspace(lo, hi, bins + 1)
    vol = np.zeros(bins)
    width = edges[1] - edges[0]
    for hh, ll, vv in zip(h, l, v):
        if hh <= ll:
            idx = min(bins - 1, int((ll - lo) / width))
            vol[idx] += vv
            continue
        i0 = max(0, int((ll - lo) / width))
        i1 = min(bins - 1, int((hh - lo) / width))
        for j in range(i0, i1 + 1):
            a, b = max(ll, edges[j]), min(hh, edges[j + 1])
            if b > a:
                vol[j] += vv * (b - a) / (hh - ll)
    poc_i = int(np.argmax(vol))
    total = vol.sum()
    inc = {poc_i}
    acc = vol[poc_i]
    lo_i, hi_i = poc_i, poc_i
    while acc < total * 0.7 and (lo_i > 0 or hi_i < bins - 1):
        dn = vol[lo_i - 1] if lo_i > 0 else -1
        up = vol[hi_i + 1] if hi_i < bins - 1 else -1
        if up >= dn:
            hi_i += 1
            acc += vol[hi_i]
        else:
            lo_i -= 1
            acc += vol[lo_i]
    mid = (edges[:-1] + edges[1:]) / 2
    return {
        "edges": edges,
        "vol": vol,
        "mid": mid,
        "poc": float(mid[poc_i]),
        "vah": float(edges[hi_i + 1]),
        "val": float(edges[lo_i]),
        "hvn": [float(mid[i]) for i in range(1, bins - 1)
                if vol[i] >= vol[i - 1] and vol[i] >= vol[i + 1] and vol[i] > np.mean(vol) * 1.15],
    }


def pivots(high, low, left=5, right=5):
    """스윙 고점·저점 인덱스."""
    h, l = _arr(high), _arr(low)
    ph, pl = [], []
    for i in range(left, len(h) - right):
        if h[i] == np.max(h[i - left:i + right + 1]):
            ph.append(i)
        if l[i] == np.min(l[i - left:i + right + 1]):
            pl.append(i)
    return ph, pl


def fib_levels(hi: float, lo: float, up_move: bool):
    """up_move=True 면 저점→고점 상승의 되돌림(고점에서 아래로)."""
    rs = [0.236, 0.382, 0.5, 0.618, 0.786]
    if up_move:
        return {r: hi - (hi - lo) * r for r in rs}
    return {r: lo + (hi - lo) * r for r in rs}
