"""세로 영상(1080×1920) 그리기: 장면 그림 + 자막 + 음성 → mp4.

화면 안전 구역(쇼츠·릴스·X 공통으로 버튼과 설명이 덮는 곳을 피함)
- 위 0~140 비움, 머리말 150~330, 본문 370~1230, 자막 1280~1530, 아래 1550~1920 비움, 오른쪽 끝 90px 비움.
"""
from __future__ import annotations

import datetime as dt
import math
import os
import re
import subprocess

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import indicators as ind
from .ffmpeg import ffmpeg_exe
from .korean import fmt_pct, fmt_price, to_speech

W, H, FPS = 1080, 1920, 30
KST = dt.timezone(dt.timedelta(hours=9))
from .config import RES_DIR as ROOT

C = {
    "bg": (11, 11, 15), "card": (28, 28, 34), "card2": (38, 38, 46), "line": (58, 58, 68),
    "text": (245, 245, 247), "sub": (161, 161, 170), "dim": (99, 99, 110),
    "up": (48, 209, 88), "down": (255, 69, 58), "blue": (10, 132, 255), "yellow": (255, 214, 10),
    "purple": (191, 90, 242), "orange": (255, 159, 10), "teal": (100, 210, 255),
}
X0, X1 = 64, 990           # 본문 좌우 (오른쪽 90px 비움)
TOP, BOT = 372, 1250       # 본문 위아래
SUB_Y = 1405               # 자막 가운데


# ---------- 글꼴 ----------
_FONT_CACHE = {}
WEIGHTS = {"r": "Regular", "s": "SemiBold", "b": "Bold", "x": "ExtraBold"}


def F(size: int, w="b") -> ImageFont.FreeTypeFont:
    key = (size, w)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    cands = [os.path.join(ROOT, "fonts", f"Pretendard-{WEIGHTS[w]}.otf")]
    if os.name == "nt":
        win = os.environ.get("WINDIR", r"C:\Windows")
        cands += [os.path.join(win, "Fonts", "malgunbd.ttf" if w in "bx" else "malgun.ttf")]
    cands += ["/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc" if w in "bxs" else
              "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
    for p in cands:
        if os.path.exists(p):
            f = ImageFont.truetype(p, size)
            _FONT_CACHE[key] = f
            return f
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def tw(d: ImageDraw.ImageDraw, s: str, f) -> int:
    return int(d.textlength(s, font=f))


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def col(v: float):
    return C["up"] if v > 0 else C["down"] if v < 0 else C["sub"]


def label_col(lab: str):
    return C["up"] if "상승" in lab else C["down"] if "하락" in lab else C["sub"]


def rr(d, box, r, fill=None, outline=None, width=1):
    d.rounded_rectangle(box, r, fill=fill, outline=outline, width=width)


def pill(d, x, y, text, f, fg, bg, pad=(22, 10), anchor="l"):
    w = tw(d, text, f)
    h = f.size + pad[1] * 2
    if anchor == "r":
        x = x - w - pad[0] * 2
    rr(d, (x, y, x + w + pad[0] * 2, y + h), h // 2, fill=bg)
    d.text((x + pad[0], y + h / 2), text, font=f, fill=fg, anchor="lm")
    return x + w + pad[0] * 2


def mix(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


# ---------- 차트 ----------
def draw_candles(cd: dict, n: int, size, ma=(20, 60, 120, 200), st=True, levels=None, vp=None,
                 scale=2, price_tags=True, tag_w=150):
    """캔들 차트 RGBA 이미지(크게 그린 뒤 줄여 부드럽게)."""
    w, h = size[0] * scale, size[1] * scale
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    o, hi, lo, c = (cd[k][-n:] for k in ("o", "h", "l", "c"))
    full_c = cd["c"]
    lines = {}
    for p in ma:
        if len(full_c) >= p:
            lines[p] = ind.sma(full_c, p)[-n:]
    stl = sdir = None
    if st:
        s, dr = ind.supertrend(cd["h"], cd["l"], cd["c"], 10, 3.0)
        stl, sdir = s[-n:], dr[-n:]
    vals = [hi.max(), lo.min()]
    for v in lines.values():
        vv = v[~np.isnan(v)]
        if len(vv):
            vals += [vv.max(), vv.min()]
    if levels:
        vals += [z for z in levels if z]
    ymax, ymin = max(vals), min(vals)
    pad = (ymax - ymin) * 0.06
    ymax += pad
    ymin -= pad
    right = w - (tag_w * scale if price_tags else 0)
    vp_w = 0
    if vp is not None:
        vp_w = int(170 * scale)

    def Y(p):
        return h - (p - ymin) / (ymax - ymin) * h

    # 매물대(VPVR) 막대
    if vp is not None:
        edges, vol = np.array(vp["edges"]), np.array(vp["vol"])
        mx = vol.max() or 1
        for i in range(len(vol)):
            y0, y1 = Y(edges[i + 1]), Y(edges[i])
            if y1 < 0 or y0 > h:
                continue
            bw = vol[i] / mx * vp_w
            is_poc = edges[i] <= vp["poc"] <= edges[i + 1]
            colr = (*C["yellow"], 150) if is_poc else (120, 120, 140, 60)
            d.rectangle((right - bw, y0 + 1 * scale, right, y1 - 1 * scale), fill=colr)
    # 가로선(지지·저항)
    gw = right / n
    bw = max(2, gw * 0.62)
    # 이평선
    mcol = {20: C["yellow"], 60: C["blue"], 120: C["purple"], 200: C["sub"]}
    for i in range(n):
        x = gw * i + gw / 2
        up = c[i] >= o[i]
        clr = C["up"] if up else C["down"]
        d.line((x, Y(hi[i]), x, Y(lo[i])), fill=clr, width=max(2, scale))
        y0, y1 = sorted((Y(o[i]), Y(c[i])))
        d.rectangle((x - bw / 2, y0, x + bw / 2, max(y1, y0 + scale)), fill=clr)
    for p, v in lines.items():
        pts = [(gw * i + gw / 2, Y(v[i])) for i in range(n) if not np.isnan(v[i])]
        if len(pts) > 1:
            d.line(pts, fill=mcol.get(p, C["sub"]), width=3 * scale, joint="curve")
    if stl is not None:
        for i in range(1, n):
            if np.isnan(stl[i]) or np.isnan(stl[i - 1]) or sdir[i] != sdir[i - 1]:
                continue
            clr = (*(C["up"] if sdir[i] == 1 else C["down"]), 200)
            d.line((gw * (i - 1) + gw / 2, Y(stl[i - 1]), gw * i + gw / 2, Y(stl[i])), fill=clr, width=4 * scale)
    im = im.resize(size, Image.LANCZOS)
    return im, (lambda p: Y(p) / scale), right / scale


def sparkline(vals, size, color, fill_alpha=50, scale=2):
    w, h = size[0] * scale, size[1] * scale
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    v = np.asarray(vals, float)
    mn, mx = v.min(), v.max()
    pts = [(i / (len(v) - 1) * w, h - (x - mn) / (mx - mn + 1e-12) * h * 0.9 - h * 0.05) for i, x in enumerate(v)]
    d.polygon(pts + [(w, h), (0, h)], fill=(*color, fill_alpha))
    d.line(pts, fill=(*color, 255), width=4 * scale, joint="curve")
    return im.resize(size, Image.LANCZOS)


# ---------- 장면 ----------
class Ctx:
    def __init__(self, a, data):
        self.a, self.data = a, data
        self.cd4 = data["tf"]["4h"]
        self.cdd = data["tf"]["1d"]


def layer():
    return Image.new("RGBA", (X1 - X0, BOT - TOP), (0, 0, 0, 0))


def card(d, box, r=36, fill=None):
    rr(d, box, r, fill=fill or C["card"])


def scene_hero(cx: Ctx, t: float):
    a = cx.a
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    # 배경에 90일 일봉 흐름
    sp = sparkline(cx.cdd["c"][-90:], (w, 430), col(a["chg30d"] if not math.isnan(a["chg30d"]) else 0), 38)
    L.alpha_composite(sp, (0, 300))
    d.text((6, 40), "현재가", font=F(44, "s"), fill=C["sub"])
    txt = "$" + fmt_price(a["price"], exact=True)
    f = F(132, "x")
    while tw(d, txt, f) > w - 10 and f.size > 70:
        f = F(f.size - 6, "x")
    d.text((0, 100), txt, font=f, fill=C["text"])
    ch = a["chg24"]
    pill(d, 6, 262, f"24시간 {fmt_pct(ch)}", F(40, "b"), (255, 255, 255), col(ch))
    # 아래 숫자 카드 3개
    items = [("7일", fmt_pct(a["chg7d"]), col(a["chg7d"])), ("30일", fmt_pct(a["chg30d"], nd=1), col(a["chg30d"])),
             ("24시간 범위", f"{fmt_price(a['low24'])}~{fmt_price(a['high24'])}", C["text"])]
    y0 = 600
    gx = 18
    cw = [(w - 2 * gx) * r for r in (0.26, 0.26, 0.48)]
    x = 0
    for i, (lab, val, clr) in enumerate(items):
        ap = ease((t - 0.25 - i * 0.12) / 0.5)
        if ap <= 0:
            x += cw[i] + gx
            continue
        yy = y0 + (1 - ap) * 30
        card(d, (x, yy, x + cw[i], yy + 210), 30)
        d.text((x + 30, yy + 38), lab, font=F(36, "s"), fill=C["sub"])
        fv = F(54, "x")
        while tw(d, val, fv) > cw[i] - 50:
            fv = F(fv.size - 3, "x")
        d.text((x + 30, yy + 105), val, font=fv, fill=clr)
        x += cw[i] + gx
    return L, t > 1.1


def scene_trend(cx: Ctx, t: float):
    a = cx.a
    t4, td = a["tf"]["4h"], a["tf"]["1d"]
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    d.text((6, 10), "4시간봉 추세", font=F(50, "x"), fill=C["text"])
    nb = 90
    mas = [p for p in (20, 60, 120, 200) if len(cx.cd4["c"]) >= p + nb * 0.6]
    # 범례
    x = 6
    for p, clr in ((20, C["yellow"]), (60, C["blue"]), (120, C["purple"]), (200, C["sub"])):
        if p not in mas:
            continue
        d.rounded_rectangle((x, 100, x + 36, 108), 4, fill=clr)
        d.text((x + 46, 104), f"{p}선", font=F(30, "s"), fill=C["sub"], anchor="lm")
        x += 150
    d.text((x, 104), "— 슈퍼트렌드", font=F(30, "s"), fill=C["sub"], anchor="lm")
    card(d, (0, 140, w, 680), 32, fill=(20, 20, 26))
    if not hasattr(cx, "_trend_chart"):
        cx._trend_chart, _, _ = draw_candles(cx.cd4, nb, (w - 40, 500), ma=mas, price_tags=False)
    ch = cx._trend_chart
    k = ease(t / 1.3)
    cw = max(1, int(ch.width * k))
    L.alpha_composite(ch.crop((0, 0, cw, ch.height)), (20, 160))
    # 태그
    tags = []
    tags.append((f"일봉 {td['align']}", label_col("상승" if td["align"] == "정배열" else "하락" if td["align"] == "역배열" else "")))
    tags.append(("200일선 " + ("위" if td["above200"] else "아래"), C["up"] if td["above200"] else C["down"]))
    if t4["cross"][0] and t4["cross"][1] <= 6:
        tags.append(("4H " + ("골든크로스" if t4["cross"][0] == "golden" else "데드크로스"),
                     C["up"] if t4["cross"][0] == "golden" else C["down"]))
    tags.append(("슈퍼트렌드 " + ("상승" if t4["st_dir"] == 1 else "하락"), C["up"] if t4["st_dir"] == 1 else C["down"]))
    x, y = 0, 712
    for i, (s, clr) in enumerate(tags):
        ap = ease((t - 0.4 - i * 0.15) / 0.4)
        if ap <= 0:
            continue
        f = F(36, "b")
        wpx = tw(d, s, f) + 52
        if x + wpx > w:
            x, y = 0, y + 76
        rr(d, (x, y, x + wpx, y + 64), 32, fill=mix(C["bg"], clr, 0.22 * ap))
        d.text((x + 26, y + 32), s, font=f, fill=mix(C["bg"], clr, ap), anchor="lm")
        x += wpx + 14
    return L, t > 2.2


def gauge(d, cx_, cy, r, v, lo, hi, zones, label, state, t):
    # 반원 눈금
    k = ease(t / 0.9)
    def ang(x):
        return math.pi * (1 - (min(max(x, lo), hi) - lo) / (hi - lo))
    for z0, z1, clr in zones:
        a0, a1 = math.degrees(-ang(z0)), math.degrees(-ang(z1))
        d.arc((cx_ - r, cy - r, cx_ + r, cy + r), a0, a1, fill=clr, width=22)
    vv = lo + (v - lo) * k
    an = ang(vv)
    x2, y2 = cx_ + math.cos(an) * (r - 34), cy - math.sin(an) * (r - 34)
    d.line((cx_, cy, x2, y2), fill=C["text"], width=8)
    d.ellipse((cx_ - 14, cy - 14, cx_ + 14, cy + 14), fill=C["text"])
    d.text((cx_, cy + 56), f"{round(vv)}", font=F(64, "x"), fill=C["text"], anchor="mm")
    d.text((cx_, cy - r - 40), label, font=F(38, "b"), fill=C["sub"], anchor="mm")
    d.text((cx_, cy + 118), state, font=F(34, "s"),
           fill=C["down"] if "과매수" in state else C["up"] if "과매도" in state else C["sub"], anchor="mm")


def scene_osc(cx: Ctx, t: float):
    a = cx.a
    x4 = a["tf"]["4h"]
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    d.text((6, 10), "4시간봉 보조지표", font=F(50, "x"), fill=C["text"])
    hw = (w - 20) // 2
    boxes = [(0, 100, hw, 480), (hw + 20, 100, w, 480), (0, 498, hw, 878), (hw + 20, 498, w, 878)]
    for b in boxes:
        card(d, b, 32)
    z3 = [(0, 30, (40, 110, 60)), (30, 70, (70, 70, 82)), (70, 100, (130, 45, 40))]
    gauge(d, (boxes[0][0] + boxes[0][2]) // 2, 316, 136, x4["rsi"], 0, 100, z3, "RSI 14", x4["rsi_state"], t)
    zc = [(-250, -100, (40, 110, 60)), (-100, 100, (70, 70, 82)), (100, 250, (130, 45, 40))]
    gauge(d, (boxes[1][0] + boxes[1][2]) // 2, 316, 136, max(-250, min(250, x4["cci"])), -250, 250, zc, "CCI 20",
          x4["cci_state"], t)
    zs = [(0, 20, (40, 110, 60)), (20, 80, (70, 70, 82)), (80, 100, (130, 45, 40))]
    gauge(d, (boxes[2][0] + boxes[2][2]) // 2, 714, 136, x4["stoch_k"], 0, 100, zs, "스토캐스틱 K", x4["stoch_state"], t)
    # MACD 히스토그램 막대
    bx = boxes[3]
    d.text(((bx[0] + bx[2]) // 2, 538), "MACD 히스토그램", font=F(38, "b"), fill=C["sub"], anchor="mm")
    _, _, hist = ind.macd(cx.cd4["c"], 12, 26, 9)
    hv = hist[-36:]
    mx = np.nanmax(np.abs(hv)) or 1
    mid = 700
    bw_ = (bx[2] - bx[0] - 60) / len(hv)
    k = ease(t / 1.0)
    for i, v in enumerate(hv):
        if np.isnan(v):
            continue
        x = bx[0] + 30 + i * bw_
        hh = v / mx * 120 * k
        clr = C["up"] if v >= 0 else C["down"]
        if i > 0 and not np.isnan(hv[i - 1]) and abs(v) < abs(hv[i - 1]):
            clr = mix(clr, C["bg"], 0.45)
        d.rectangle((x, min(mid, mid - hh), x + bw_ * 0.7, max(mid, mid - hh)), fill=clr)
    st = ("양수" if x4["macd_hist"] > 0 else "음수") + (" · 커지는 중" if x4["hist_rising"] else " · 줄어드는 중")
    d.text(((bx[0] + bx[2]) // 2, 840), st, font=F(34, "s"), fill=C["sub"], anchor="mm")
    return L, t > 1.2


def scene_tf(cx: Ctx, t: float):
    a = cx.a
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    d.text((6, 10), "시간대별 방향", font=F(50, "x"), fill=C["text"])
    y = 130
    for i, tf in enumerate(("1h", "4h", "1d")):
        x = a["tf"][tf]
        ap = ease((t - i * 0.15) / 0.6)
        card(d, (0, y, w, y + 184), 32)
        d.text((40, y + 58), x["tf_ko"], font=F(44, "b"), fill=C["text"], anchor="lm")
        d.text((w - 40, y + 58), x["label"], font=F(44, "x"), fill=label_col(x["label"]), anchor="rm")
        bx0, bx1, by = 40, w - 40, y + 130
        rr(d, (bx0, by - 9, bx1, by + 9), 9, fill=C["card2"])
        midx = (bx0 + bx1) / 2
        ex = midx + (bx1 - bx0) / 2 * x["score"] / 100 * ap
        rr(d, (min(midx, ex), by - 9, max(midx, ex) + 1, by + 9), 9, fill=label_col(x["label"]))
        d.line((midx, by - 20, midx, by + 20), fill=C["sub"], width=3)
        y += 202
    ap = ease((t - 0.6) / 0.5)
    if ap > 0:
        card(d, (0, y + 6, w, y + 150), 32, fill=mix(C["bg"], label_col(a["label"]), 0.18 * ap))
        d.text((40, y + 78), "종합", font=F(46, "b"), fill=C["text"], anchor="lm")
        d.text((w - 40, y + 78), f"{a['label']}  {a['score']:+d}", font=F(52, "x"), fill=label_col(a["label"]), anchor="rm")
    return L, t > 1.2


def scene_levels(cx: Ctx, t: float):
    a = cx.a
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    d.text((6, 10), "핵심 지지·저항", font=F(50, "x"), fill=C["text"])
    d.text((w, 40), "노란 막대 = 최대 매물대", font=F(28, "s"), fill=C["sub"], anchor="rm")
    R, S = a["levels"]["resist"][:2], a["levels"]["support"][:2]  # 1·2차만
    lv = [z["price"] for z in R + S] + [a["price"]]
    box_h = 750
    card(d, (0, 110, w, 110 + box_h), 32, fill=(20, 20, 26))
    if not hasattr(cx, "_lv_chart"):
        cx._lv_chart = draw_candles(cx.cd4, 120, (w - 30, box_h - 40), ma=(), st=False, levels=lv, vp=a["vp"],
                                    tag_w=230)
    ch, Y, right = cx._lv_chart
    L.alpha_composite(ch, (15, 130))
    items = [(z["price"], C["down"], f"저항{i + 1}") for i, z in enumerate(R)] + \
            [(a["price"], C["text"], "현재")] + \
            [(z["price"], C["up"], f"지지{i + 1}") for i, z in enumerate(S)]
    items.sort(key=lambda z: -z[0])
    ys = [130 + Y(p) for p, _, _ in items]
    # 이름표가 겹치지 않게 위아래로 벌린다
    lab_h, gap = 48, 54
    ly = [y - lab_h / 2 for y in ys]
    for _ in range(30):
        moved = False
        for i in range(1, len(ly)):
            if ly[i] - ly[i - 1] < gap:
                mid = (ly[i] + ly[i - 1]) / 2
                ly[i - 1], ly[i] = mid - gap / 2, mid + gap / 2
                moved = True
        lo_, hi_ = 122, 110 + box_h - lab_h - 8
        if ly and ly[0] < lo_:
            sh = lo_ - ly[0]
            ly = [v + sh for v in ly]
        if ly and ly[-1] > hi_:
            sh = ly[-1] - hi_
            ly = [v - sh for v in ly]
        if not moved:
            break
    order = sorted(range(len(items)), key=lambda i: items[i][2] != "현재")
    x_end = 15 + right
    f = F(32, "x")
    for n_, i in enumerate(order):
        p, clr, text = items[i]
        k = 1.0 if text == "현재" else ease((t - 0.2 - n_ * 0.2) / 0.5)
        if k <= 0:
            continue
        y = ys[i]
        xe = 15 + (x_end - 15) * k
        for xx in range(15, int(xe), 26):
            d.line((xx, y, min(xx + 14, xe), y), fill=clr, width=4)
        if k > 0.95:
            tx = f"{text} {fmt_price(p)}"
            ww = tw(d, tx, f) + 30
            x = w - ww - 4
            yy = ly[i]
            d.line((x_end, y, x, yy + lab_h / 2), fill=clr, width=3)
            rr(d, (x, yy, x + ww, yy + lab_h), 14, fill=clr)
            d.text((x + 15, yy + lab_h / 2), tx, font=f, fill=(10, 10, 12), anchor="lm")
    return L, t > 1.6


def scene_scenario(cx: Ctx, t: float):
    a = cx.a
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    d.text((6, 10), "시나리오", font=F(50, "x"), fill=C["text"])
    R, S = a["levels"]["resist"], a["levels"]["support"]
    cards = []
    if R:
        tgt = R[1]["price"] if len(R) > 1 else None
        cards.append(("▲ 상승 시나리오", f"{fmt_price(R[0]['price'])} 돌파", f"→ {fmt_price(tgt)}" if tgt else "→ 추가 상승", C["up"]))
    if S:
        tgt = S[1]["price"] if len(S) > 1 else None
        cards.append(("▼ 하락 시나리오", f"{fmt_price(S[0]['price'])} 이탈", f"→ {fmt_price(tgt)}" if tgt else "→ 추가 하락", C["down"]))
    y = 120
    for i, (h1, h2, h3, clr) in enumerate(cards):
        ap = ease((t - i * 0.25) / 0.5)
        if ap <= 0:
            continue
        x = (1 - ap) * 60
        rr(d, (x, y, x + w, y + 280), 36, fill=mix(C["card"], clr, 0.10))
        rr(d, (x, y, x + 14, y + 280), 7, fill=clr)
        d.text((x + 50, y + 56), h1, font=F(38, "b"), fill=clr, anchor="lm")
        d.text((x + 50, y + 140), h2, font=F(70, "x"), fill=C["text"], anchor="lm")
        d.text((x + 50, y + 222), h3, font=F(56, "x"), fill=clr, anchor="lm")
        y += 305
    ap = ease((t - 0.6) / 0.5)
    if ap > 0:
        txt = f"종합 판단  {a['label']}"
        pill(d, 0, y + 16, txt, F(44, "x"), mix(C["bg"], label_col(a["label"]), ap),
             mix(C["bg"], C["card2"], ap), pad=(34, 20))
    return L, t > 1.2


def scene_futures(cx: Ctx, t: float):
    a = cx.a
    f = a.get("futures") or {}
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    d.text((6, 10), "선물 시장 심리", font=F(50, "x"), fill=C["text"])
    items = []
    if "funding" in f:
        items.append(("펀딩비", f"{f['funding']:.3f}%", C["down"] if f["funding"] >= 0.03 else C["up"] if f["funding"] < 0 else C["text"]))
    if "oi_chg24" in f:
        items.append(("미결제약정 24시간", fmt_pct(f["oi_chg24"]), col(f["oi_chg24"])))
    if "long_pct" in f:
        items.append(("롱 계정 비율", f"{f['long_pct']:.0f}%", C["text"]))
    y = 130
    for i, (lab, val, clr) in enumerate(items):
        ap = ease((t - i * 0.2) / 0.5)
        if ap <= 0:
            continue
        card(d, (0, y, w, y + 220), 32)
        d.text((44, y + 110), lab, font=F(44, "b"), fill=C["sub"], anchor="lm")
        d.text((w - 44, y + 110), val, font=F(80, "x"), fill=clr, anchor="rm")
        y += 250
    if "funding" in f and ease((t - len(items) * 0.2) / 0.5) > 0:
        d.text((8, y + 10), "펀딩비 읽는 법", font=F(38, "b"), fill=C["sub"])
        for j, line in enumerate(["+0.03% 이상: 롱이 과열된 상태",
                                  "0% 근처: 어느 쪽도 쏠리지 않음",
                                  "0% 아래: 숏이 많아 반등이 나오기 쉬움"]):
            d.text((8, y + 70 + j * 56), "· " + line, font=F(36, "r"), fill=C["text"])
    return L, t > 1.0


def scene_outro(cx: Ctx, t: float):
    a = cx.a
    L = layer()
    d = ImageDraw.Draw(L)
    w = L.width
    ap = ease(t / 0.6)
    card(d, (0, 150, w, 560), 40, fill=mix(C["bg"], C["card"], ap))
    d.text((w // 2, 270), "투자 권유 아님", font=F(84, "x"), fill=mix(C["bg"], C["yellow"], ap), anchor="mm")
    d.text((w // 2, 380), "이 영상은 참고용 기술적 분석입니다.", font=F(38, "s"), fill=mix(C["bg"], C["text"], ap), anchor="mm")
    d.text((w // 2, 440), "투자 판단과 책임은 본인에게 있습니다.", font=F(38, "s"), fill=mix(C["bg"], C["text"], ap), anchor="mm")
    ap2 = ease((t - 0.5) / 0.5)
    if ap2 > 0:
        f = F(46, "x")
        tx = "팔로우하고 매일 차트 받아보기"
        ww = tw(d, tx, f) + 90
        x = (w - ww) // 2
        rr(d, (x, 640, x + ww, 750), 55, fill=mix(C["bg"], C["blue"], ap2))
        d.text((w // 2, 695), tx, font=f, fill=(255, 255, 255), anchor="mm")
    src = a.get("source", "")
    if src:
        d.text((w // 2, 840), f"데이터: {src}", font=F(28, "r"), fill=C["dim"], anchor="mm")
    return L, t > 1.1


SCENE_FN = {"hero": scene_hero, "trend": scene_trend, "osc": scene_osc, "tf": scene_tf,
            "levels": scene_levels, "scenario": scene_scenario, "futures": scene_futures, "outro": scene_outro}
GROUP = {"hook": "hero", "price": "hero", "trend": "trend", "osc": "osc", "tf": "tf", "levels": "levels",
         "scenario": "scenario", "futures": "futures", "outro": "outro"}


# ---------- 머리말·바탕 ----------
def base_frame(a) -> Image.Image:
    im = Image.new("RGB", (W, H), C["bg"])
    # 은은한 빛 번짐
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gc = label_col(a["label"])
    gd.ellipse((-300, -380, 900, 520), fill=(*gc, 46))
    gd.ellipse((500, 1100, 1500, 2100), fill=(*C["blue"], 26))
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    im.paste(glow, (0, 0), glow)
    d = ImageDraw.Draw(im)
    fa = a.get("fetched_at")
    tm = dt.datetime.fromtimestamp(fa / 1000, KST) if fa else dt.datetime.now(KST)
    d.text((X0, 196), a["name"], font=F(76, "x"), fill=C["text"], anchor="lm")
    nx = X0 + tw(d, a["name"], F(76, "x")) + 22
    pill(d, nx, 170, a["base"], F(34, "b"), C["sub"], C["card2"], pad=(18, 8))
    d.text((X0, 284), f"{tm.month}월 {tm.day}일 {tm:%H:%M} 기준 · 차트 분석", font=F(34, "s"), fill=C["sub"], anchor="lm")
    pill(d, X1, 162, a["label"], F(38, "x"), (255, 255, 255), label_col(a["label"]), pad=(26, 12), anchor="r")
    d.text((X1, 284), "투자 권유 아님", font=F(30, "s"), fill=C["dim"], anchor="rm")
    if a.get("sample"):
        d.text((X1, 330), "※ 견본 데이터", font=F(28, "s"), fill=C["orange"], anchor="rm")
    return im


# ---------- 첫 화면 썸네일: 주황 코인명만 (웹판 thumbnail_overlay 와 같은 수치) ----------
THUMB_HOLD, THUMB_FADE = 2.0, 0.35  # 웹판과 같게: 2초 그대로 보이고 0.35초 동안 사라짐
THUMB_EN = {"BTC": "BITCOIN", "ETH": "ETHEREUM", "SOL": "SOLANA", "XRP": "RIPPLE", "SUI": "SUI"}


def _serif(size: int) -> ImageFont.FreeTypeFont:
    """굵은 명조체: Noto Serif KR(굵기 900) → 바탕 → 기본 글꼴."""
    win = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for name in ("NotoSerifKR-VF.ttf", "NotoSerifKR-Black.otf", "NotoSerifKR-Bold.otf", "batang.ttc"):
        p = os.path.join(win, name)
        if not os.path.exists(p):
            continue
        f = ImageFont.truetype(p, size)
        try:
            f.set_variation_by_axes([900])
        except Exception:  # noqa: BLE001 — 가변 글꼴이 아니면 그대로
            pass
        return f
    return F(size, "x")


def thumbnail_overlay(a) -> Image.Image:
    """배경·가격·배지 없이 주황 코인명(한글+영문), 흰 테두리, 재생 단추 바로 아래 정중앙(y=1110)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ko, en = a["name"], f"{a['base']} {THUMB_EN.get(a['base'], '')}".strip()
    if en == a["base"]:
        en = a["base"]
    k, e = 104, 55
    while True:
        fk, fe = _serif(k), _serif(e)
        if max(d.textlength(ko, font=fk), d.textlength(en, font=fe)) <= 900 or k <= 60:
            break
        k, e = k - 8, e - 4
    d.text((W // 2, 1110), ko, font=fk, fill=(240, 120, 10), anchor="mm", stroke_width=6, stroke_fill=(255, 255, 255))
    kb = d.textbbox((W // 2, 1110), ko, font=fk, anchor="mm", stroke_width=6)
    d.text((W // 2, kb[3] + 20), en, font=fe, fill=(243, 153, 71), anchor="mt", stroke_width=4,
           stroke_fill=(255, 255, 255))
    return im


def thumb_alpha(t: float) -> float:
    if t < THUMB_HOLD:
        return 1.0
    return max(0.0, 1 - (t - THUMB_HOLD) / THUMB_FADE)


# ---------- 자막 ----------
NUM_TOKEN = re.compile(r"\d(,\d{3})+|\d%|\d달러|^[+-]\d")


def _split_lines(words, max_line):
    """단어들을 줄 길이가 고르게 2줄 이하로 나눈다."""
    text = " ".join(words)
    if len(text) <= max_line:
        return [text]
    best, bi = None, 1
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        cost = max(len(a), len(b)) + (0 if a.endswith(",") else 2)
        if len(words[i]) <= 1 or words[i] in ("땐", "때", "중", "수", "중입니다.", "있습니다."):
            cost += 6
        if best is None or cost < best:
            best, bi = cost, i
    return [" ".join(words[:bi]), " ".join(words[bi:])]


def wrap_chunks(text: str, max_line=15, max_lines=2) -> list[list[str]]:
    """문장을 '한 화면 자막(최대 2줄)' 묶음으로 나눈다. 쉼표·마침표에서 먼저 끊는다."""
    cap = max_line * max_lines - 2
    phrases, cur = [], []
    for wd in text.split():
        cur.append(wd)
        if wd.endswith((",", ".", "?", "!")):
            phrases.append(cur)
            cur = []
    if cur:
        phrases.append(cur)
    # 짧은 구절은 다음 구절과 합친다
    merged = []
    for ph in phrases:
        if merged and len(" ".join(merged[-1] + ph)) <= cap and len(" ".join(merged[-1])) < 12:
            merged[-1] = merged[-1] + ph
        else:
            merged.append(ph)
    chunks = []
    for ph in merged:
        L = len(" ".join(ph))
        n = max(1, math.ceil(L / cap))
        # 단어를 n 묶음으로 고르게
        target = L / n
        group, acc = [], 0
        groups = []
        for wd in ph:
            if group and acc + len(wd) > target * 1.15 and len(groups) < n - 1:
                groups.append(group)
                group, acc = [], 0
            group.append(wd)
            acc += len(wd) + 1
        groups.append(group)
        for g in groups:
            lines = _split_lines(g, max_line)
            if len(lines) > max_lines or any(len(x) > max_line + 3 for x in lines):
                # 아주 긴 단어 묶음은 그냥 줄마다 채움
                lines, cur_l = [], ""
                for wd in g:
                    if cur_l and len(cur_l) + 1 + len(wd) > max_line:
                        lines.append(cur_l)
                        cur_l = wd
                    else:
                        cur_l = (cur_l + " " + wd).strip()
                lines.append(cur_l)
                for k in range(0, len(lines), max_lines):
                    chunks.append(lines[k:k + max_lines])
            else:
                chunks.append(lines)
    return chunks


def chunk_timing(p: dict, chunks) -> list[tuple[float, float]]:
    """각 자막 묶음의 시작·끝(문장 안 시각). 단어 시각이 있으면 그걸로, 없으면 글자 수 비율로."""
    sp_lens = [len(re.sub(r"\s", "", to_speech(" ".join(c)))) for c in chunks]
    tot = sum(sp_lens) or 1
    dur = p["dur"]
    words = p.get("words") or []
    cum = np.cumsum([0] + sp_lens)
    if words:
        wl = [len(re.sub(r"\s", "", w[0])) for w in words]
        wc = np.cumsum([0] + wl)
        wtot = wc[-1] or 1

        def at(pos):
            q = pos / tot * wtot
            i = int(np.searchsorted(wc, q, side="right") - 1)
            i = min(max(i, 0), len(words) - 1)
            s, e = words[i][1], words[i][2]
            frac = (q - wc[i]) / max(1, wl[i])
            return s + (e - s) * min(1, frac)
        starts = [0.0] + [at(c) for c in cum[1:-1]]
    else:
        starts = [dur * c / tot for c in cum[:-1]]
    out = []
    for i, s in enumerate(starts):
        e = starts[i + 1] if i + 1 < len(starts) else dur
        out.append((s, e))
    return out


_SUB_CACHE = {}


def subtitle_img(lines: list[str]) -> Image.Image:
    key = tuple(lines)
    if key in _SUB_CACHE:
        return _SUB_CACHE[key]
    f = F(64, "x")
    lh = 88
    im = Image.new("RGBA", (W, lh * len(lines) + 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    maxw = X1 - X0 + 20
    for li, ln in enumerate(lines):
        ff = f
        while tw(d, ln, ff) > maxw and ff.size > 40:
            ff = F(ff.size - 2, "x")
        x = (X0 + X1) / 2 - tw(d, ln, ff) / 2
        y = 20 + li * lh
        for wd in ln.split(" "):
            clr = C["yellow"] if NUM_TOKEN.search(wd) else (255, 255, 255)
            d.text((x, y), wd, font=ff, fill=clr, stroke_width=7, stroke_fill=(0, 0, 0))
            x += tw(d, wd + " ", ff)
    _SUB_CACHE[key] = im
    return im


# ---------- 합치기 ----------
def build_timeline(parts):
    """문장 → (장면 그룹, 시작, 끝), 자막 → (줄들, 시작, 끝)"""
    groups, subs = [], []
    for p in parts:
        g = GROUP.get(p["scene"], "hero")
        if groups and groups[-1][0] == g:
            groups[-1][2] = p["end"]
        else:
            groups.append([g, p["start"], p["end"]])
        chs = wrap_chunks(p["text"])
        for c, (s, e) in zip(chs, chunk_timing(p, chs)):
            subs.append((c, p["start"] + s, p["start"] + e))
    # 장면은 다음 장면 시작 전까지 이어서 보여 준다
    for i in range(len(groups) - 1):
        groups[i][2] = groups[i + 1][1]
    return groups, subs


def render_video(a, data, parts, audio_wav, total, out_mp4, bgm=None, bgm_vol=0.12, log=print, progress=None,
                 preset="veryfast"):
    cx = Ctx(a, data)
    base = base_frame(a)
    groups, subs = build_timeline(parts)
    groups[-1][2] = total
    nframes = int(math.ceil(total * FPS))
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-i", audio_wav]
    if bgm and os.path.exists(bgm):
        cmd += ["-stream_loop", "-1", "-i", bgm, "-filter_complex",
                f"[2:a]volume={bgm_vol},afade=t=out:st={max(0, total - 1.5)}:d=1.5[b];[1:a][b]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-ar", "48000", "-movflags", "+faststart", "-shortest", out_mp4]
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, **kw)
    _SUB_CACHE.clear()  # 이전 영상 자막이 쌓이지 않게
    thumb = thumbnail_overlay(a)
    cache = {}
    # 장면이 멈춘 뒤에는 같은 그림이 이어진다 → (장면, 자막) 이 바뀔 때만 합성하고
    # 그 사이에는 진행 막대 픽셀만 바이트 배열에 직접 칠한다 (프레임당 합성·복사·변환 없음)
    steady_key, buf = None, None
    bar_rgb = bytes(C["blue"][:3])
    bar_rows = range(1250, 1257)  # ImageDraw.rectangle 은 끝 줄을 포함
    gi = 0
    si = 0
    TR = 0.32
    try:
        for fi in range(nframes):
            t = fi / FPS
            while gi + 1 < len(groups) and t >= groups[gi + 1][1]:
                gi += 1
            g, gs, ge = groups[gi]
            lt = t - gs
            while si < len(subs) and t > subs[si][2] and si + 1 < len(subs) and t >= subs[si + 1][1]:
                si += 1
            _, ss, se = subs[si] if subs else (None, 0, -1)
            sub_on = ss - 0.05 <= t <= se + 0.25
            bar_x = int(X0 + (X1 - X0) * (t / total))
            ta = thumb_alpha(t)
            if (gi,) in cache and lt >= TR and ta <= 0:
                key = (gi, si, sub_on)
                if key != steady_key:
                    frame = base.copy()
                    L = cache[(gi,)]
                    frame.paste(L, (X0, TOP), L)
                    if sub_on:
                        im = subtitle_img(subs[si][0])
                        frame.paste(im, (0, int(SUB_Y - im.height / 2)), im)
                    buf, steady_key = bytearray(frame.tobytes()), key
                for y in bar_rows:
                    o = (y * W + X0) * 3
                    buf[o:o + (bar_x - X0 + 1) * 3] = bar_rgb * (bar_x - X0 + 1)
                proc.stdin.write(buf)
                if progress and fi % 15 == 0:
                    progress(fi / nframes)
                continue
            steady_key = None
            frame = base.copy()
            # 장면 그림
            key = (gi,)
            if key in cache:
                L = cache[key]
            else:
                L, done = SCENE_FN[g](cx, lt)
                if done:
                    cache[key] = L
            k = ease(lt / TR)
            if k < 1:
                # 들어오는 장면: 살짝 아래에서 올라오며 나타남
                faded = L.copy()
                al = faded.getchannel("A").point(lambda v, kk=k: int(v * kk))
                faded.putalpha(al)
                frame.paste(faded, (X0, TOP + int((1 - k) * 40)), faded)
                if gi > 0:
                    # 나가는 장면을 잠깐 겹쳐서 부드럽게
                    pk = (gi - 1,)
                    P_ = cache.get(pk)
                    if P_ is not None and k < 0.6:
                        out = P_.copy()
                        al = out.getchannel("A").point(lambda v, kk=k: int(v * (1 - kk / 0.6)))
                        out.putalpha(al)
                        frame.paste(out, (X0, TOP - int(k * 30)), out)
            else:
                frame.paste(L, (X0, TOP), L)
            # 자막
            if sub_on:
                im = subtitle_img(subs[si][0])
                frame.paste(im, (0, int(SUB_Y - im.height / 2)), im)
            # 진행 막대
            d = ImageDraw.Draw(frame)
            d.rectangle((X0, 1250, bar_x, 1256), fill=C["blue"])
            if ta > 0:  # 첫 화면 썸네일(주황 코인명)
                if ta >= 1:
                    frame.paste(thumb, (0, 0), thumb)
                else:
                    th = thumb.copy()
                    th.putalpha(th.getchannel("A").point(lambda v, k=ta: int(v * k)))
                    frame.paste(th, (0, 0), th)
            proc.stdin.write(frame.tobytes())
            if progress and fi % 15 == 0:
                progress(fi / nframes)
        proc.stdin.close()
        rc = proc.wait()
    except BrokenPipeError:
        rc = proc.wait()
    if rc != 0:
        raise RuntimeError("영상 인코딩 실패(ffmpeg)")
    if progress:
        progress(1.0)
    return out_mp4


def still(a, data, parts, scene_group: str, t=5.0, with_thumb=False) -> Image.Image:
    """한 장면 미리보기 그림(시험·썸네일용)."""
    cx = Ctx(a, data)
    fr = base_frame(a)
    L, _ = SCENE_FN[scene_group](cx, t)
    fr.paste(L, (X0, TOP), L)
    if with_thumb:
        th = thumbnail_overlay(a)
        fr.paste(th, (0, 0), th)
    return fr
