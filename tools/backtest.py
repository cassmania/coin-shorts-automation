"""분석 정확도·신뢰도 검증 (과거 데이터로 걸어가며 시험).

python tools/backtest.py                 # 기본: BTC,ETH,XRP,SOL,BNB,DOGE · 최근 365일
python tools/backtest.py --coins BTC --days 180

시각 T 마다 T 까지 닫힌 봉만으로 analysis.analyze() 를 돌리고, T 뒤 24h·72h 가격과 비교한다.
- 방향 적중률은 '같은 기간 무조건 상승 비율(기본률)'과 비교한다. 이 차이가 z ≥ 2 가 아니면 우연과 구별되지 않는다.
- 지지·저항은 '어느 쪽을 먼저 닿나'를 랜덤워크 기대값(거리 비율)과 비교한다.
라이브와 다른 점: 선물 정보(펀딩비·OI)는 과거 값이 없어 빼고, 진행 중인 봉 대신 닫힌 봉만 쓴다.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from coinshorts import analysis  # noqa: E402
from coinshorts.market import TF_MS, _to_candles  # noqa: E402

HOST = "https://data-api.binance.vision/api/v3/klines"
WIN = 320  # 라이브와 같은 봉 개수
H = 3_600_000


def history(sym, tf, start_ms, end_ms):
    rows, t = [], start_ms
    while t < end_ms:
        r = requests.get(HOST, params={"symbol": sym, "interval": tf, "startTime": t, "endTime": end_ms,
                                       "limit": 1000}, timeout=20)
        r.raise_for_status()
        b = r.json()
        if not b:
            break
        rows += [x[:6] for x in b]
        t = int(b[-1][0]) + TF_MS[tf]
    return _to_candles(rows, "Binance 현물")


def cut(cd, t_ms, tf):
    """시각 t_ms 까지 닫힌 봉 중 마지막 WIN 개."""
    end = int(np.searchsorted(cd["t"], t_ms - TF_MS[tf], side="right"))
    s = max(0, end - WIN)
    return {k: (v[s:end] if isinstance(v, np.ndarray) else v) for k, v in cd.items()}


def run_coin(args):
    base, days, step_h = args
    sym = base + "USDT"
    now = (int(time.time() * 1000) // H) * H
    start = now - days * 86_400_000
    tfs = {"1h": history(sym, "1h", start - WIN * H, now),
           "4h": history(sym, "4h", start - WIN * 4 * H, now),
           "1d": history(sym, "1d", start - WIN * 86_400_000, now)}
    h1 = tfs["1h"]
    rows = []
    for T in range(start, now - 72 * H, step_h * H):
        data = {"symbol": sym, "tf": {tf: cut(cd, T, tf) for tf, cd in tfs.items()}, "source": "bt", "futures": None}
        if min(len(d["c"]) for d in data["tf"].values()) < 210:
            continue
        a = analysis.analyze(data)
        i = int(np.searchsorted(h1["t"], T, side="left"))  # T 에 열리는 1시간봉
        if i + 72 >= len(h1["t"]):
            break
        p0 = a["price"]
        fut_h, fut_l, fut_c = h1["h"][i:i + 72], h1["l"][i:i + 72], h1["c"][i:i + 72]
        rs = [z["price"] for z in a["levels"]["resist"]]
        sp = [z["price"] for z in a["levels"]["support"]]
        first = None  # 72h 안에 가까운 저항/지지 중 먼저 닿은 쪽
        if rs and sp:
            for hh, ll in zip(fut_h, fut_l):
                up, dn = hh >= rs[0], ll <= sp[0]
                if up or dn:
                    first = "both" if (up and dn) else ("up" if up else "down")
                    break
        cons4 = a["tf"]["4h"]["consensus"]["signal"]
        rows.append({"coin": base, "t": T, "score": a["score"], "label": a["label"],
                     "cons4h": cons4, "cons1d": a["tf"]["1d"]["consensus"]["signal"],
                     "r24": float(fut_c[23] / p0 - 1), "r72": float(fut_c[71] / p0 - 1),
                     "d_up": (rs[0] / p0 - 1) if rs else None, "d_dn": (1 - sp[0] / p0) if sp else None,
                     "first": first})
    return rows


def z_vs_base(hits, n, p, eff=1.0):
    """적중 비율과 기본률의 차이. eff: 기간이 겹치는 만큼 유효 표본을 n/eff 로 줄인다."""
    if n == 0 or p in (0, 1):
        return float("nan")
    return (hits / n - p) / math.sqrt(p * (1 - p) / (n / eff))


def report(rows, days, step_h):
    out = []
    P = out.append
    coins = sorted({r["coin"] for r in rows})
    P(f"표본: {', '.join(coins)} · 최근 {days}일 · {step_h}시간 간격 · 시점 {len(rows)}개\n")
    P("※ 코인들은 같이 움직이므로 실제 독립 표본은 이보다 적다. |z| 가 2를 조금 넘는 정도는 확실한 차이로 보지 않는다.\n")
    for hz in ("r24", "r72"):
        hz_h = int(hz[1:])
        eff = max(1.0, hz_h / step_h)  # 겹치는 기간 보정(유효 표본 = n / eff)
        r = np.array([x[hz] for x in rows])
        base_up = float(np.mean(r > 0))
        P(f"### {hz_h}시간 뒤 방향 (무조건 상승 비율 = 기본률 {base_up:.1%})\n")
        P("| 판단 | 시점 수 | 맞은 비율 | 기본률 | 차이 | z(겹침 보정) | 평균 수익 |")
        P("|---|---|---|---|---|---|---|")
        groups = [("강한 상승", "up"), ("상승 우위", "up"), ("중립", None), ("하락 우위", "down"), ("강한 하락", "down")]
        for lab, d in groups:
            sel = [x for x in rows if x["label"] == lab]
            if not sel:
                P(f"| {lab} | 0 | - | - | - | - | - |")
                continue
            rr = np.array([x[hz] for x in sel])
            if d is None:
                P(f"| {lab} | {len(sel)} | - | - | - | - | {rr.mean():+.2%} |")
                continue
            hit = int(np.sum(rr > 0)) if d == "up" else int(np.sum(rr < 0))
            p = base_up if d == "up" else 1 - base_up
            z = z_vs_base(hit, len(sel), p, eff)
            P(f"| {lab} | {len(sel)} | {hit / len(sel):.1%} | {p:.1%} | {hit / len(sel) - p:+.1%} | {z:+.2f} | {rr.mean():+.2%} |")
        for key, name in (("cons4h", "추세 합의(4시간봉)"), ("cons1d", "추세 합의(일봉)")):
            for d in ("long", "short"):
                sel = [x for x in rows if x[key] == d]
                if not sel:
                    P(f"| {name} {d} | 0 | - | - | - | - | - |")
                    continue
                rr = np.array([x[hz] for x in sel])
                hit = int(np.sum(rr > 0)) if d == "long" else int(np.sum(rr < 0))
                p = base_up if d == "long" else 1 - base_up
                z = z_vs_base(hit, len(sel), p, eff)
                P(f"| {name} {d} | {len(sel)} | {hit / len(sel):.1%} | {p:.1%} | {hit / len(sel) - p:+.1%} | {z:+.2f} | {rr.mean():+.2%} |")
        sc = np.array([x["score"] for x in rows], float)
        ic = float(np.corrcoef(sc, r)[0, 1])
        rk = float(np.corrcoef(np.argsort(np.argsort(sc)), np.argsort(np.argsort(r)))[0, 1])
        n_eff = len(rows) / eff
        P(f"\n점수-수익 상관: 피어슨 {ic:+.3f}, 순위 {rk:+.3f} (유효 표본 {n_eff:.0f}개에서 우연 범위 ±{2 / math.sqrt(n_eff):.3f})\n")
    # 지지·저항
    lv = [x for x in rows if x["first"] in ("up", "down") and x["d_up"] and x["d_dn"]]
    if lv:
        act = float(np.mean([x["first"] == "up" for x in lv]))
        exp = float(np.mean([x["d_dn"] / (x["d_up"] + x["d_dn"]) for x in lv]))
        n = len(lv)
        z = (act - exp) / math.sqrt(exp * (1 - exp) / (n / max(1.0, 72 / step_h)))
        P("### 지지·저항: 72시간 안에 어느 쪽을 먼저 닿나\n")
        P(f"- 둘 중 하나라도 닿은 시점 {n}개 (전체 {len(rows)}개 중 {n / len(rows):.0%})")
        P(f"- 저항을 먼저 닿은 비율 {act:.1%} · 거리만으로 본 기대값(랜덤워크) {exp:.1%} · z {z:+.2f}")
        bothn = sum(1 for x in rows if x["first"] == "both")
        P(f"- 한 봉 안에서 둘 다 닿아 판정 불가 {bothn}개\n")
        P("지지·저항이 정보가 있다면 지지선 근처에서 튕겨 '저항 먼저' 비율이 기대값보다 높아야 한다(상승장 영향과 함께 볼 것).\n")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--coins", default="BTC,ETH,XRP,SOL,BNB,DOGE")
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--step", type=int, default=24, help="평가 간격(시간)")
    ap.add_argument("--out", default="")
    ap.add_argument("--rows", default="", help="결과 행을 JSON 으로 저장할 경로")
    a = ap.parse_args()
    coins = [c.strip().upper() for c in a.coins.split(",") if c.strip()]
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=min(6, len(coins))) as ex:
        rows = [r for part in ex.map(run_coin, [(c, a.days, a.step) for c in coins]) for r in part]
    txt = report(rows, a.days, a.step) + f"\n(계산 {time.time() - t0:.0f}초)\n"
    print(txt)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(txt)
    if a.rows:
        with open(a.rows, "w", encoding="utf-8") as f:
            json.dump(rows, f)


if __name__ == "__main__":
    main()
