"""coinchart(https://cassmania.github.io/coinchart/) 분석값.

사이트 원본 수식(analysis-engine.js compositeSignal/summarizeTimeframes, index.html calcSrLevels)을
웹판(coin-shorts-web server/src/actions.ts) 그대로 옮겼다. 원격 코드를 실행하지 않는다.
입력도 사이트와 같다: USDT 무기한, 확정봉만, 기본 1h 종합·지지저항.
거래소 폴백 Bybit→Binance→OKX→MEXC, 모든 시간봉은 같은 거래소만 쓴다.
"""
from __future__ import annotations

import datetime as dt
import math
import time
from concurrent.futures import ThreadPoolExecutor

import requests

TFS = ["1h", "4h", "12h", "1d", "1w", "1M"]
TF_SEC = {"1h": 3600, "4h": 14400, "12h": 43200, "1d": 86400, "1w": 604800}
TF_BY = {"1h": "60", "4h": "240", "12h": "720", "1d": "D", "1w": "W", "1M": "M"}
TF_OKX = {"1h": "1H", "4h": "4H", "12h": "12H", "1d": "1D", "1w": "1W", "1M": "1M"}
TF_MX = {"1h": "Min60", "4h": "Hour4", "12h": "Hour12", "1d": "Day1", "1w": "Week1", "1M": "Month1"}
UA = {"User-Agent": "Mozilla/5.0"}


class CoinchartError(Exception):
    pass


def _get(url):
    r = requests.get(url, headers=UA, timeout=10)
    r.raise_for_status()
    return r.json()


def _c(t, o, h, l, c, v):
    return {"time": int(t), "open": float(o), "high": float(h), "low": float(l), "close": float(c), "volume": float(v)}


def candles(ex: str, symbol: str, base: str, tf: str) -> list[dict]:
    if ex == "Bybit":
        d = _get(f"https://api.bybit.com/v5/market/kline?category=linear&symbol={symbol}&interval={TF_BY[tf]}&limit=500")
        if d.get("retCode") != 0:
            raise CoinchartError(d.get("retMsg") or "Bybit 오류")
        return [_c(int(k[0]) // 1000, *k[1:6]) for k in reversed((d.get("result") or {}).get("list") or [])]
    if ex == "Binance":
        d = _get(f"https://fapi.binance.com/fapi/v1/klines?symbol={symbol}&interval={tf}&limit=500")
        if not isinstance(d, list):
            raise CoinchartError("Binance 응답 오류")
        return [_c(int(k[0]) // 1000, *k[1:6]) for k in d]
    if ex == "OKX":
        d = _get(f"https://www.okx.com/api/v5/market/candles?instId={base}-USDT-SWAP&bar={TF_OKX[tf]}&limit=300")
        if d.get("code") != "0":
            raise CoinchartError(d.get("msg") or "OKX 오류")
        return [_c(int(k[0]) // 1000, *k[1:6]) for k in reversed(d.get("data") or [])]
    d = (_get(f"https://api.mexc.com/api/v1/contract/kline/{base}_USDT?interval={TF_MX[tf]}&limit=500") or {}).get("data") or {}
    vols = d.get("vol") or d.get("volume") or []
    return [_c(t, d["open"][i], d["high"][i], d["low"][i], d["close"][i], vols[i] if i < len(vols) else 0)
            for i, t in enumerate(d.get("time") or [])]


def ticker(ex: str, symbol: str, base: str):
    """(현재가, 24h 등락%, 24h 고가, 24h 저가) 또는 None"""
    try:
        if ex == "Bybit":
            t = _get(f"https://api.bybit.com/v5/market/tickers?category=linear&symbol={symbol}")["result"]["list"][0]
            return float(t["lastPrice"]), float(t["price24hPcnt"]) * 100, float(t["highPrice24h"]), float(t["lowPrice24h"])
        if ex == "Binance":
            t = _get(f"https://fapi.binance.com/fapi/v1/ticker/24hr?symbol={symbol}")
            return float(t["lastPrice"]), float(t["priceChangePercent"]), float(t["highPrice"]), float(t["lowPrice"])
        if ex == "OKX":
            t = _get(f"https://www.okx.com/api/v5/market/ticker?instId={base}-USDT-SWAP")["data"][0]
            last = float(t["last"])
            return last, (last / float(t["open24h"]) - 1) * 100, float(t["high24h"]), float(t["low24h"])
        t = _get(f"https://api.mexc.com/api/v1/contract/ticker?symbol={base}_USDT")["data"]
        return float(t["lastPrice"]), float(t["riseFallRate"]) * 100, float(t["high24Price"]), float(t["lower24Price"])
    except Exception:  # noqa: BLE001
        return None


def closed(rows: list[dict], tf: str, now: float | None = None) -> list[dict]:
    now = now or time.time()
    out = []
    for c in rows:
        if tf == "1M":
            d = dt.datetime.fromtimestamp(c["time"], dt.timezone.utc)
            y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
            end = dt.datetime(y, m, 1, tzinfo=dt.timezone.utc).timestamp()
        else:
            end = c["time"] + TF_SEC[tf]
        if end <= now:
            out.append(c)
    return out


# ---------- 지표 (None = 값 없음) ----------
def sma(vals, p):
    out = [None] * len(vals)
    s = cnt = 0
    for i, v in enumerate(vals):
        if v is not None:
            s += v
            cnt += 1
        if i >= p:
            old = vals[i - p]
            if old is not None:
                s -= old
                cnt -= 1
        if i >= p - 1 and cnt == p:
            out[i] = s / p
    return out


def ema(vals, p, rma=False):
    out = [None] * len(vals)
    alpha = 1 / p if rma else 2 / (p + 1)
    seed, prev = [], None
    for i, v in enumerate(vals):
        if v is None:
            continue
        if prev is None:
            seed.append(v)
            if len(seed) == p:
                prev = sum(seed) / p
                out[i] = prev
            continue
        prev = v * alpha + prev * (1 - alpha)
        out[i] = prev
    return out


def last(vals):
    for v in reversed(vals):
        if v is not None and math.isfinite(v):
            return v
    return None


def atr_series(rows, p=14):
    tr = []
    for i, c in enumerate(rows):
        if i == 0:
            tr.append(c["high"] - c["low"])
        else:
            pc = rows[i - 1]["close"]
            tr.append(max(c["high"] - c["low"], abs(c["high"] - pc), abs(c["low"] - pc)))
    return ema(tr, p, True)


def rsi(closes, p=14):
    gains = [None] + [max(v - closes[i], 0) for i, v in enumerate(closes[1:])]
    losses = [None] + [max(closes[i] - v, 0) for i, v in enumerate(closes[1:])]
    ag, al = ema(gains, p, True), ema(losses, p, True)
    out = []
    for g, l in zip(ag, al):
        if g is None or l is None:
            out.append(None)
        elif l == 0:
            out.append(50 if g == 0 else 100)
        elif g == 0:
            out.append(0)
        else:
            out.append(100 - 100 / (1 + g / l))
    return out


def supertrend_dir(rows, p=10, mult=3):
    atrs = atr_series(rows, p)
    upper = lower = value = direction = None
    for i, c in enumerate(rows):
        a = atrs[i]
        if a is None:
            continue
        mid = (c["high"] + c["low"]) / 2
        bu, bl = mid + mult * a, mid - mult * a
        if value is None or upper is None or lower is None:
            upper, lower = bu, bl
            direction = 1 if c["close"] >= mid else -1
            value = lower if direction == 1 else upper
            continue
        pc = rows[i - 1]["close"]
        prev_upper, prev_value = upper, value
        upper = bu if (bu < upper or pc > upper) else upper
        lower = bl if (bl > lower or pc < lower) else lower
        if prev_value == prev_upper:
            value = upper if c["close"] <= upper else lower
        else:
            value = lower if c["close"] >= lower else upper
        direction = 1 if value == lower else -1
    return direction


def _clamp(v, lo, hi):
    return min(hi, max(lo, v))


def composite(rows):
    src = rows[-499:]

    def not_ready(label):
        return {"ready": False, "label": label, "direction": "WAIT", "score": None, "rsi": None,
                "macdHistogram": None, "atr": None}
    if len(src) < 60:
        return not_ready("데이터 부족")
    closes = [c["close"] for c in src]
    lc = src[-1]
    atr_now = last(atr_series(src, 14))
    ema20 = last(ema(closes, 20))
    sma20, sma60, sma200 = last(sma(closes, 20)), last(sma(closes, 60)), last(sma(closes, 200))
    rsi_now = last(rsi(closes, 14))
    fast, slow = ema(closes, 12), ema(closes, 26)
    line = [f - s if f is not None and s is not None else None for f, s in zip(fast, slow)]
    sig = ema(line, 9)
    hist = last([l - s if l is not None and s is not None else None for l, s in zip(line, sig)])
    st_dir = supertrend_dir(src)
    tail = closes[-20:]
    tm = sum(tail) / 20
    dev = math.sqrt(sum((y - tm) ** 2 for y in tail) / 20)
    if None in (atr_now, ema20, sma20, sma60, rsi_now, hist) or not atr_now > 0:
        return not_ready("지표 계산 대기")
    parts = {
        "maGap": _clamp((ema20 - sma60) / (atr_now * 2), -1, 1),
        "supertrend": 1 if st_dir == 1 else -1 if st_dir == -1 else 0,
        "ma200": _clamp((lc["close"] - sma200) / (atr_now * 4), -1, 1) if sma200 is not None else 0,
        "rsi": _clamp((rsi_now - 50) / 20, -1, 1),
        "macd": _clamp(hist / (atr_now * 0.12), -1, 1),
        "band": _clamp((lc["close"] - sma20) / (2 * dev), -1, 1) if dev > 0 else 0,
    }
    prev_vol = [c["volume"] for c in src[-21:-1] if c["volume"] >= 0]
    avg_vol = sum(prev_vol) / len(prev_vol) if prev_vol else None
    rng = lc["high"] - lc["low"]
    candle_dir = _clamp((lc["close"] - lc["open"]) / rng, -1, 1) if rng > 0 else 0
    vol_ratio = lc["volume"] / avg_vol if avg_vol else 0
    parts["volume"] = candle_dir * _clamp(vol_ratio / 1.5, 0, 1)
    w = {"maGap": -0.22, "supertrend": 0.05, "ma200": 0.05, "rsi": 0.08, "macd": 0.07, "band": -0.10, "volume": -0.06}
    score = sum(w[k] * parts[k] for k in w) / 0.63
    label, direction = "관망", "WAIT"
    if score >= 0.20:
        label, direction = "상승 우위", "LONG_BIAS"
    elif score <= -0.20:
        label, direction = "하락 우위", "SHORT_BIAS"
    return {"ready": True, "label": label, "direction": direction, "score": score, "rsi": rsi_now,
            "macdHistogram": hist, "atr": atr_now}


def summarize(signals: list[dict]) -> dict:
    valid = [s for s in signals if s["ready"]]
    up = sum(s["direction"] == "LONG_BIAS" for s in valid)
    down = sum(s["direction"] == "SHORT_BIAS" for s in valid)
    wait = sum(s["direction"] == "WAIT" for s in valid)
    if up and down:
        label, state = "시간봉 방향 충돌", "CONFLICT"
    elif up >= 3:
        label, state = "다중 시간봉 상승 우위", "LONG_BIAS"
    elif down >= 3:
        label, state = "다중 시간봉 하락 우위", "SHORT_BIAS"
    elif up:
        label, state = "일부 시간봉 상승 우위", "LONG_BIAS"
    elif down:
        label, state = "일부 시간봉 하락 우위", "SHORT_BIAS"
    else:
        label, state = "관망 또는 데이터 부족", "WAIT"
    return {"label": label, "state": state, "up": up, "down": down, "wait": wait,
            "missing": len(signals) - len(valid), "valid": len(valid), "total": len(signals),
            "averageScore": sum(s["score"] or 0 for s in valid) / len(valid) if valid else None}


def volume_profile(rows, bins=60):
    hi = max(c["high"] for c in rows)
    lo = min(c["low"] for c in rows)
    if not hi > lo:
        return []
    size = (hi - lo) / bins
    prof = [{"low": lo + i * size, "high": lo + (i + 1) * size, "price": lo + (i + 0.5) * size, "vol": 0.0}
            for i in range(bins)]
    for c in rows:
        low = max(lo, min(c["low"], c["high"]))
        high = min(hi, max(c["low"], c["high"]))
        if not high > low:
            prof[int(math.floor(_clamp((c["close"] - lo) / size, 0, bins - 1)))]["vol"] += c["volume"]
            continue
        si = int(math.floor(_clamp((low - lo) / size, 0, bins - 1)))
        ei = int(math.floor(_clamp((high - lo - 1e-12) / size, 0, bins - 1)))
        ov = [(i, max(0, min(high, prof[i]["high"]) - max(low, prof[i]["low"]))) for i in range(si, ei + 1)]
        tot = sum(o for _, o in ov)
        if tot > 0:
            for i, o in ov:
                prof[i]["vol"] += c["volume"] * o / tot
    return prof


def zones(prof):
    if not prof:
        return None
    total = sum(b["vol"] for b in prof)
    if not total > 0:
        return None
    poc_i = 0
    for i, b in enumerate(prof):
        if b["vol"] > prof[poc_i]["vol"]:
            poc_i = i
    li = hi_i = poc_i
    acc = prof[poc_i]["vol"]
    while acc < total * 0.7 and (li > 0 or hi_i < len(prof) - 1):
        lv = prof[li - 1]["vol"] if li > 0 else -1
        uv = prof[hi_i + 1]["vol"] if hi_i < len(prof) - 1 else -1
        if uv >= lv:
            hi_i += 1
            acc += prof[hi_i]["vol"]
        else:
            li -= 1
            acc += prof[li]["vol"]
    avg = total / len(prof)
    hvn = sorted(b["price"] for i, b in enumerate(prof)
                 if b["vol"] >= avg * 1.5
                 and b["vol"] >= (prof[i - 1]["vol"] if i > 0 else -math.inf)
                 and b["vol"] >= (prof[i + 1]["vol"] if i + 1 < len(prof) else -math.inf))
    if len(hvn) > 3:
        def vol_at(p):
            best = prof[0]
            for b in prof:
                if abs(b["price"] - p) < abs(best["price"] - p):
                    best = b
            return best["vol"]
        hvn = sorted(sorted(hvn, key=lambda p: -vol_at(p))[:3])
    return {"poc": prof[poc_i]["price"], "val": prof[li]["low"], "vah": prof[hi_i]["high"], "hvn": hvn}


def prev_pivots(rows, today: str | None = None):
    """1h 기준: 이전 UTC 일봉 피벗"""
    groups = {}
    for c in rows:
        day = dt.datetime.fromtimestamp(c["time"], dt.timezone.utc).strftime("%Y-%m-%d")
        g = groups.get(day)
        if g is None:
            groups[day] = {"high": c["high"], "low": c["low"], "close": c["close"]}
        else:
            g["high"] = max(g["high"], c["high"])
            g["low"] = min(g["low"], c["low"])
            g["close"] = c["close"]
    today = today or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    done = [groups[d] for d in sorted(groups) if d != today]
    if not done:
        return None
    g = done[-1]
    p = (g["high"] + g["low"] + g["close"]) / 3
    return {"r1": 2 * p - g["low"], "s1": 2 * p - g["high"], "r2": p + g["high"] - g["low"],
            "s2": p - g["high"] + g["low"], "r3": g["high"] + 2 * (p - g["low"]),
            "s3": g["low"] - 2 * (g["high"] - p), "label": "이전 UTC 일봉"}


def swings(rows, n):
    highs, lows = [], []
    for i in range(n, len(rows) - n):
        c = rows[i]
        is_h = is_l = True
        for j in range(i - n, i + n + 1):
            if j == i:
                continue
            if c["high"] < rows[j]["high"]:
                is_h = False
            if c["low"] > rows[j]["low"]:
                is_l = False
        if is_h:
            highs.append(c["high"])
        if is_l:
            lows.append(c["low"])
    return highs[-8:], lows[-8:]


def sr_levels(rows, today: str | None = None) -> dict:
    last_p = rows[-1]["close"]
    rec = rows[-150:]
    hs, ls = [c["high"] for c in rec], [c["low"] for c in rec]
    piv = prev_pivots(rows, today)
    prof = volume_profile(rows[-180:], 60)
    poc = max(prof, key=lambda b: b["vol"]) if prof else {"price": last_p}
    # JS 는 첫 최대값을 고른다(같은 값이면 앞쪽) → max() 도 첫 최대값
    zn = zones(prof)
    period_high = max(c["high"] for c in rows)
    period_low = min(c["low"] for c in rows)
    sw3h, sw3l = swings(rows, 3)
    sw5h, sw5l = swings(rows, 5)
    closes = [c["close"] for c in rows]
    mas = {p: last(sma(closes, p)) for p in (20, 60, 120, 200)}
    tail = closes[-20:]
    avg = sum(tail) / 20
    std = math.sqrt(sum((y - avg) ** 2 for y in tail) / 20)
    atr_now = last(atr_series(rows, 14)) or 0
    tol = min(0.008, max(0.0025, atr_now / last_p * 0.35))
    levels = []

    def add(price, lbl, typ, score=1):
        if not price or price <= 0:
            return
        if typ == "res" and price <= last_p:
            return
        if typ == "sup" and price > last_p:
            return
        for lv in levels:
            if lv["type"] == typ and abs(lv["price"] - price) / price < tol:
                prev = lv["score"]
                lv["price"] = (lv["price"] * prev + price * score) / (prev + score)
                lv["score"] += score
                lv["hits"] += 1
                if lbl not in lv["reasons"]:
                    lv["reasons"].append(lbl)
                if score > lv["primary"]:
                    lv["lbl"], lv["primary"] = lbl, score
                return
        levels.append({"price": price, "lbl": lbl, "type": typ, "score": score, "hits": 1, "reasons": [lbl],
                       "primary": score})

    add(max(hs[-100:]), "최근 100봉 고점", "res", 5)
    add(max(hs[-30:]), "최근 30봉 고점", "res", 4)
    if piv:
        add(piv["r1"], f"{piv['label']} R1", "res", 4)
        add(piv["r2"], f"{piv['label']} R2", "res", 3)
        add(piv["r3"], f"{piv['label']} R3", "res", 2)
    add(avg + 2 * std, "BB 상단", "res", 2)
    for h in sw3h[-5:]:
        add(h, "스윙H", "res", 2)
    for h in sw5h[-3:]:
        add(h, "주요 고점", "res", 3)
    for p, sc in ((20, 3), (60, 3), (120, 4), (200, 5)):
        if mas[p] is not None and mas[p] > last_p:
            add(mas[p], f"MA{p}", "res", sc)
    if zn:
        if zn["vah"] > last_p:
            add(zn["vah"], "VA상단", "res", 5)
        if zn["val"] > last_p:
            add(zn["val"], "VA하단", "res", 5)
        if zn["poc"] > last_p:
            add(zn["poc"], "POC", "res", 6)
        for p in zn["hvn"]:
            if p > last_p:
                add(p, "HVN 매물대", "res", 4)
    if period_high > last_p:
        add(period_high, "조회구간 최고", "res", 6)

    add(min(ls[-100:]), "최근 100봉 저점", "sup", 5)
    add(min(ls[-30:]), "최근 30봉 저점", "sup", 4)
    if piv:
        add(piv["s1"], f"{piv['label']} S1", "sup", 4)
        add(piv["s2"], f"{piv['label']} S2", "sup", 3)
        add(piv["s3"], f"{piv['label']} S3", "sup", 2)
    add(avg - 2 * std, "BB 하단", "sup", 2)
    for l in sw3l[-5:]:
        add(l, "스윙L", "sup", 2)
    for l in sw5l[-3:]:
        add(l, "주요 저점", "sup", 3)
    for p, sc in ((20, 3), (60, 3), (120, 4), (200, 5)):
        if mas[p] is not None and mas[p] <= last_p:
            add(mas[p], f"MA{p}", "sup", sc)
    if zn:
        if zn["val"] <= last_p:
            add(zn["val"], "VA하단", "sup", 5)
        if zn["vah"] <= last_p:
            add(zn["vah"], "VA상단", "sup", 5)
        if zn["poc"] <= last_p:
            add(zn["poc"], "POC", "sup", 6)
        for p in zn["hvn"]:
            if p <= last_p:
                add(p, "HVN 매물대", "sup", 4)
    if period_low <= last_p:
        add(period_low, "마지노선(조회구간 최저)", "sup", 6)

    def conv(lvs):
        return [{"price": l["price"], "label": l["lbl"], "reasons": l["reasons"], "hits": l["hits"]} for l in lvs]
    pp = poc["price"]
    above = sorted((l for l in levels if l["type"] == "res" and l["price"] > last_p and abs(l["price"] - pp) / pp >= tol),
                   key=lambda l: l["price"])[:3]
    below = sorted((l for l in levels if l["type"] == "sup" and l["price"] <= last_p and abs(l["price"] - pp) / pp >= tol),
                   key=lambda l: -l["price"])[:3]
    return {"last": last_p, "resist": conv(above), "support": conv(below), "poc": pp}


def fetch(symbol: str, base: str) -> dict:
    """coinchart 분석값. 못 받으면 CoinchartError(다른 채점으로 대신 만들지 않는다)."""
    errs = []
    for ex in ("Bybit", "Binance", "OKX", "MEXC"):
        try:
            with ThreadPoolExecutor(max_workers=len(TFS)) as pool:
                got = dict(zip(TFS, pool.map(lambda tf: candles(ex, symbol, base, tf), TFS)))
            now = time.time()
            got = {tf: closed([c for c in rows if math.isfinite(c["close"])], tf, now) for tf, rows in got.items()}
            for tf in ("1h", "4h", "12h", "1d"):  # 주봉·월봉은 상장 이력이 짧은 코인이 있어 핵심만 강제
                if len(got[tf]) < 60:
                    raise CoinchartError(f"{ex} {tf} 확정봉 부족 {len(got[tf])}")
            break
        except Exception as e:  # noqa: BLE001
            errs.append(f"{ex}: {e}")
    else:
        raise CoinchartError("coinchart 분석값을 못 받았어요. 대본은 coinchart 토대로만 만들므로 잠시 후 다시 시도해 주세요.\n"
                             + "\n".join(errs))
    tf_out = {}
    for tf in TFS:
        s = composite(got[tf])
        s["bars"] = len(got[tf])
        s["lastClose"] = got[tf][-1]["close"] if got[tf] else None
        tf_out[tf] = s
    tick = ticker(ex, symbol, base)
    main = tf_out["1h"]
    return {"symbol": symbol, "fetchedAt": time.time(), "exchange": ex,
            "source": f"coinchart 분석 ({ex} USDT 무기한 확정봉, 사이트 원본 수식)",
            "livePrice": tick[0] if tick else main["lastClose"],
            "chg24Pct": tick[1] if tick else None, "high24": tick[2] if tick else None, "low24": tick[3] if tick else None,
            "main": main, "summary": summarize([tf_out[tf] for tf in TFS]), "tf": tf_out,
            "sr": sr_levels(got["1h"])}


def live_price(symbol: str, base: str):
    """(실시간가, 출처) — OKX 무기한, 안 되면 Binance 현물. 확인이 안 되면 (None, '')."""
    try:
        d = _get(f"https://www.okx.com/api/v5/market/ticker?instId={base}-USDT-SWAP")
        p = float(d["data"][0]["last"])
        if p > 0:
            return p, "OKX 실시간가"
    except Exception:  # noqa: BLE001
        pass
    try:
        p = float(_get(f"https://data-api.binance.vision/api/v3/ticker/price?symbol={symbol}")["price"])
        if p > 0:
            return p, "Binance 실시간가"
    except Exception:  # noqa: BLE001
        pass
    return None, ""


def check_price(symbol: str, base: str, video_price: float, limit_pct=1.0) -> dict:
    """영상 가격과 지금 가격 비교. 1% 이상 어긋나거나 확인이 안 되면 CoinchartError."""
    live, src = live_price(symbol, base)
    if live is None:
        raise CoinchartError("현재가를 확인하지 못했어요. 현재가 확인 없이는 만들거나 올리지 않습니다. 잠시 후 다시 시도해 주세요.")
    diff = (video_price / live - 1) * 100
    res = {"live_price": live, "diff_pct": round(diff, 3), "source": src, "checked_at": int(time.time())}
    if abs(diff) >= limit_pct:
        raise CoinchartError(f"영상 가격과 현재가가 {abs(diff):.2f}% 어긋납니다(영상 {video_price:g}, 현재 {live:g}). "
                             "새로 만들어 주세요.")
    return res


def levels_for(v: dict) -> dict:
    """실시간가 기준으로 지나간 자리는 빼고 1·2차로. 화면 형식(price, why, strength)."""
    def conv(zs):
        return [{"price": z["price"], "why": z["reasons"] or [z["label"]], "strength": z["hits"]} for z in zs]
    lp = v["livePrice"]
    return {"resist": conv([z for z in v["sr"]["resist"] if z["price"] > lp]),
            "support": conv([z for z in v["sr"]["support"] if z["price"] < lp])}


def apply(a: dict, v: dict) -> dict:
    """화면 배지·칩·가격이 대본과 어긋나지 않게 표시용 값을 coinchart 값으로 바꾼다(웹판 applyCoinchart)."""
    lv = levels_for(v)
    tf = dict(a["tf"])
    for k in ("1h", "4h", "12h", "1d"):
        x, c = tf.get(k), v["tf"].get(k)
        if x and c:
            r = c["rsi"] if c["rsi"] is not None else x["rsi"]
            tf[k] = {**x, "label": c["label"], "score": round((c["score"] or 0) * 100), "rsi": r,
                     "rsi_state": "과매수" if r >= 70 else "과매도" if r <= 30 else "중립"}
    return {**a, "price": v["livePrice"],
            "chg24": v["chg24Pct"] if v["chg24Pct"] is not None else a["chg24"],
            "high24": v["high24"] if v["high24"] is not None else a["high24"],
            "low24": v["low24"] if v["low24"] is not None else a["low24"],
            "label": v["main"]["label"], "score": round((v["main"]["score"] or 0) * 100),
            "levels": {**a["levels"], **lv}, "source": v["source"], "tf": tf, "coinchart": v}
