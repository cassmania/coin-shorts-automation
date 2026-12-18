"""시세 가져오기: 바이낸스 공개 API(키 필요 없음) → 안 되면 바이비트 공개 API.

Candles = dict(t=ms 배열, o, h, l, c, v) (numpy 배열)
"""
from __future__ import annotations

import json
import os
import time
from typing import Optional

import numpy as np
import requests

UA = {"User-Agent": "CoinShorts/1.0"}
TF_MS = {"1h": 3600_000, "4h": 14_400_000, "12h": 43_200_000, "1d": 86_400_000, "1w": 604_800_000}
BYBIT_TF = {"1h": "60", "4h": "240", "12h": "720", "1d": "D", "1w": "W"}

SPOT_HOSTS = ["https://data-api.binance.vision", "https://api.binance.com"]
FUT_HOST = "https://fapi.binance.com"
BYBIT_HOST = "https://api.bybit.com"


class MarketError(Exception):
    pass


def norm_symbol(sym: str) -> str:
    s = sym.strip().upper().replace("/", "").replace("-", "")
    if not s.endswith(("USDT", "USDC", "BUSD", "FDUSD")):
        s += "USDT"
    return s


def base_of(symbol: str) -> str:
    for q in ("USDT", "USDC", "FDUSD", "BUSD"):
        if symbol.endswith(q):
            return symbol[: -len(q)]
    return symbol


def _get(url, params=None, timeout=12):
    r = requests.get(url, params=params, headers=UA, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _to_candles(rows, source):
    a = np.array(rows, dtype=float)
    return {"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3],
            "c": a[:, 4], "v": a[:, 5], "source": source}


def klines(symbol: str, tf: str, limit: int = 320) -> dict:
    """닫힌 봉 + 지금 진행 중인 봉(마지막)."""
    errs = []
    for host in SPOT_HOSTS:
        try:
            rows = _get(f"{host}/api/v3/klines", {"symbol": symbol, "interval": tf, "limit": limit})
            if rows:
                return _to_candles([r[:6] for r in rows], "Binance 현물")
        except Exception as e:  # noqa: BLE001
            errs.append(f"{host}: {e}")
    try:
        rows = _get(f"{FUT_HOST}/fapi/v1/klines", {"symbol": symbol, "interval": tf, "limit": min(limit, 1500)})
        if rows:
            return _to_candles([r[:6] for r in rows], "Binance 선물")
    except Exception as e:  # noqa: BLE001
        errs.append(f"fapi: {e}")
    try:
        j = _get(f"{BYBIT_HOST}/v5/market/kline",
                 {"category": "linear", "symbol": symbol, "interval": BYBIT_TF[tf], "limit": min(limit, 1000)})
        rows = j.get("result", {}).get("list") or []
        if rows:
            rows = [[float(r[0]), r[1], r[2], r[3], r[4], r[5]] for r in reversed(rows)]
            return _to_candles(rows, "Bybit 선물")
    except Exception as e:  # noqa: BLE001
        errs.append(f"bybit: {e}")
    raise MarketError(f"{symbol} {tf} 시세를 못 받았어요.\n" + "\n".join(errs[-3:]))


def futures_info(symbol: str) -> Optional[dict]:
    """펀딩비·미결제약정(OI)·롱숏 비율. 선물이 없으면 None. 세 요청은 동시에 보낸다."""
    from concurrent.futures import ThreadPoolExecutor

    def safe(url, params):
        try:
            return _get(url, params)
        except Exception:  # noqa: BLE001
            return None

    with ThreadPoolExecutor(max_workers=3) as ex:
        fp = ex.submit(safe, f"{FUT_HOST}/fapi/v1/premiumIndex", {"symbol": symbol})
        fh = ex.submit(safe, f"{FUT_HOST}/futures/data/openInterestHist", {"symbol": symbol, "period": "1h", "limit": 25})
        fl = ex.submit(safe, f"{FUT_HOST}/futures/data/globalLongShortAccountRatio",
                       {"symbol": symbol, "period": "1h", "limit": 1})
        p, hist, ls = fp.result(), fh.result(), fl.result()
    out = {}
    try:
        out["funding"] = float(p["lastFundingRate"]) * 100  # %
        out["mark"] = float(p["markPrice"])
    except Exception:  # noqa: BLE001
        pass
    try:
        if len(hist) >= 2:
            now = float(hist[-1]["sumOpenInterestValue"])
            ago = float(hist[0]["sumOpenInterestValue"])
            out["oi_usd"] = now
            out["oi_chg24"] = (now / ago - 1) * 100 if ago else 0.0
    except Exception:  # noqa: BLE001
        pass
    try:
        if ls:
            out["long_pct"] = float(ls[-1]["longAccount"]) * 100
    except Exception:  # noqa: BLE001
        pass
    if not out:
        try:
            j = _get(f"{BYBIT_HOST}/v5/market/tickers", {"category": "linear", "symbol": symbol})
            t = j["result"]["list"][0]
            out["funding"] = float(t["fundingRate"]) * 100
            out["oi_usd"] = float(t["openInterestValue"])
        except Exception:  # noqa: BLE001
            return None
    return out or None


def fetch_all(symbol: str, tfs=("1h", "4h", "1d")) -> dict:
    """시간봉들과 선물 정보를 동시에 받는다(차례로 받을 때보다 약 4배 빠름)."""
    from concurrent.futures import ThreadPoolExecutor
    data = {"symbol": symbol, "fetched_at": int(time.time() * 1000), "tf": {}, "sample": False}
    with ThreadPoolExecutor(max_workers=len(tfs) + 1) as ex:
        fut = ex.submit(futures_info, symbol)
        jobs = {tf: ex.submit(klines, symbol, tf) for tf in tfs}
        for tf in tfs:
            data["tf"][tf] = jobs[tf].result()
        data["futures"] = fut.result()
    data["source"] = data["tf"][tfs[0]]["source"]
    return data


def load_offline(folder: str, symbol: str, tfs=("1h", "4h", "1d")) -> dict:
    """시험용: <folder>/<SYMBOL>_<tf>.txt (첫 줄 '#last=<ms> step=<ms>', 다음 줄부터 o,h,l,c,v).

    같은 폴더에 <SYMBOL>_meta.json 이 있으면 source·futures 값을 읽는다.
    """
    data = {"symbol": symbol, "tf": {}, "sample": True, "futures": None, "source": "오프라인 파일"}
    for tf in tfs:
        p = os.path.join(folder, f"{symbol}_{tf}.txt")
        with open(p, encoding="utf-8") as f:
            head = f.readline().strip().lstrip("#").split()
            meta = dict(kv.split("=") for kv in head)
            rows = [list(map(float, ln.split(","))) for ln in f if ln.strip()]
        last, step = int(meta["last"]), int(meta["step"])
        n = len(rows)
        t = [last - (n - 1 - i) * step for i in range(n)]
        data["tf"][tf] = _to_candles([[t[i]] + rows[i] for i in range(n)], "오프라인 파일")
    mp = os.path.join(folder, f"{symbol}_meta.json")
    if os.path.exists(mp):
        with open(mp, encoding="utf-8") as f:
            m = json.load(f)
        data.update({k: v for k, v in m.items() if k in ("source", "futures", "sample", "fetched_at")})
    data.setdefault("fetched_at", int(data["tf"][tfs[0]]["t"][-1]) + TF_MS[tfs[0]])
    return data
