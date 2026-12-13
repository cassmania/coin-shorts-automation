"""대본 자동 작성.

1) 규칙 기반(기본, 인터넷·키 필요 없음): 분석 결과의 '눈에 띄는 신호'를 골라 매번 다른 문장 틀로 쓴다.
2) AI(선택): Claude 또는 Gemini 키를 넣으면 같은 분석 값으로 더 자연스럽게 쓴다.
   AI 가 분석에 없는 숫자를 지어내면 버리고 규칙 기반 대본을 쓴다.

대본 = [{"scene": 장면, "text": 자막 문장}] + 제목·설명·해시태그
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import random
import re

import requests

from .korean import fmt_pct, fmt_price, hangul_len, round_price, to_speech

SCENES = ["hook", "price", "trend", "osc", "tf", "levels", "scenario", "futures", "outro"]
DISCLAIMER = "투자 권유가 아닙니다"
KST = dt.timezone(dt.timedelta(hours=9))


# ---------- 조사 ----------
def _final_consonant(word: str):
    for ch in reversed(word.strip()):
        if "가" <= ch <= "힣":
            return (ord(ch) - 0xAC00) % 28
        if ch.isdigit():
            return {"0": 1, "1": 8, "2": 0, "3": 1, "4": 0, "5": 0, "6": 1, "7": 8, "8": 8, "9": 0}[ch]
        if ch.isalpha():
            return 1 if ch.upper() in "LMNR" else 0
        if ch == "%":
            return 0  # 퍼센트
    return 0


def j(word: str, pair: str) -> str:
    """j('비트코인','은/는') → '비트코인은'"""
    a, b = pair.split("/")
    fc = _final_consonant(word)
    if pair == "으로/로":
        return word + ("로" if fc in (0, 8) else "으로")
    return word + (a if fc else b)


def P(x: float) -> str:
    return fmt_price(x) + "달러"


def pct(v: float, nd=1) -> str:
    return fmt_pct(abs(v), sign=False, nd=nd)


# ---------- 규칙 기반 ----------
class Writer:
    def __init__(self, a: dict, seed: int | None = None, avoid: list[str] | None = None):
        self.a = a
        if seed is None:
            now = dt.datetime.now(KST)
            seed = int(hashlib.md5(f"{a['symbol']}{now:%Y%m%d%H}{now.minute // 10}".encode()).hexdigest()[:8], 16)
        self.r = random.Random(seed)
        self.avoid = set(avoid or [])
        self.used = []

    def pick(self, key: str, options: list[str]) -> str:
        opts = [(i, o) for i, o in enumerate(options) if f"{key}:{i}" not in self.avoid] or list(enumerate(options))
        i, o = self.r.choice(opts)
        self.used.append(f"{key}:{i}")
        return o

    # 장면별 문장 ------------------------------------------------------------
    def hook(self):
        a, n = self.a, self.a["name"]
        t4 = a["tf"]["4h"]
        c = []  # (우선순위, 키, 문장들)
        if not math.isnan(a["chg30d"]) and a["chg30d"] <= -15:
            c.append((3, "hook_dump30", [
                f"한 달 새 {pct(a['chg30d'], 0)} 빠진 {n}, 이제 바닥일까요?",
                f"{n} 한 달 동안 {pct(a['chg30d'], 0)} 하락, 지금 반등은 믿어도 될까요?",
                f"{j(n, '이/가')} 한 달 만에 {pct(a['chg30d'], 0)} 무너졌습니다. 다음 자리는 어디일까요?",
            ]))
        if not math.isnan(a["chg30d"]) and a["chg30d"] >= 15:
            c.append((3, "hook_pump30", [
                f"한 달 새 {pct(a['chg30d'], 0)} 오른 {n}, 아직 더 갈 수 있을까요?",
                f"{n} 한 달 동안 {pct(a['chg30d'], 0)} 상승, 지금 따라가도 될까요?",
            ]))
        if abs(a["chg24"]) >= 4:
            w = "급등" if a["chg24"] > 0 else "급락"
            c.append((4, "hook_day", [
                f"{n} 하루 만에 {pct(a['chg24'])} {w}! 다음 자리는 어디일까요?",
                f"{n}, 24시간 동안 {pct(a['chg24'])} {w}했습니다. 지금 차트가 말하는 건?",
            ]))
        if t4["cross"][0] == "golden" and t4["cross"][1] <= 3:
            c.append((3, "hook_gc", [
                f"{n} 4시간봉에 골든크로스가 떴습니다. 반등 신호일까요?",
                f"{n} 4시간봉 이평선이 골든크로스를 만들었습니다. 믿어도 될까요?",
            ]))
        if t4["cross"][0] == "dead" and t4["cross"][1] <= 3:
            c.append((3, "hook_dc", [f"{n} 4시간봉에 데드크로스가 나왔습니다. 더 밀릴까요?"]))
        if t4["div"]:
            w = "상승" if t4["div"] == "bull" else "하락"
            c.append((3, "hook_div", [f"{n} 4시간봉에 RSI {w} 다이버전스가 보입니다."]))
        if t4["squeeze"]:
            c.append((2, "hook_sq", [
                f"{n}, 변동성이 바짝 줄었습니다. 곧 큰 움직임이 나올 수 있어요.",
                f"폭풍 전 고요? {n} 볼린저 밴드가 좁아졌습니다.",
            ]))
        c.append((1, "hook_basic", [
            f"오늘의 {n} 차트, 30초 만에 정리해 드립니다.",
            f"{n} 지금 들어가도 될까요? 차트로 확인해 보죠.",
            f"{n}, 오늘 꼭 봐야 할 자리만 짚어 드립니다.",
        ]))
        top = max(p for p, _, _ in c)
        pool = [x for x in c if x[0] >= top - 1 and x[1] != "hook_basic"] or [x for x in c if x[0] == top]
        p, key, opts = self.r.choice(pool)
        return self.pick(key, opts)

    def price(self):
        a, n = self.a, self.a["name"]
        ch = a["chg24"]
        if abs(ch) < 1:
            return self.pick("price_flat", [
                f"지금 가격은 {P(a['price'])}, 하루 동안은 큰 움직임 없이 숨을 골랐습니다.",
                f"현재 {P(a['price'])}로, 지난 24시간은 거의 제자리였습니다.",
                f"현재가는 {P(a['price'])}, 하루 등락은 {fmt_pct(ch)}에 그쳤습니다.",
            ])
        w = "올랐습니다" if ch > 0 else "내렸습니다"
        extra = ""
        if not math.isnan(a["chg7d"]) and abs(a["chg7d"]) >= 3 and (a["chg7d"] > 0) == (ch > 0):
            extra = f" 일주일로 보면 {abs(a['chg7d']):.1f}% {'상승' if a['chg7d'] > 0 else '하락'}입니다."
        return self.pick("price_move", [
            f"지금 가격은 {P(a['price'])}, 24시간 동안 {pct(ch)} {w}.{extra}",
            f"현재 {P(a['price'])}로 하루 사이 {pct(ch)} {w}.{extra}",
        ])

    def trend(self):
        a = self.a
        d, t4 = a["tf"]["1d"], a["tf"]["4h"]
        s = []
        if d["above200"] is False and d["align"] == "역배열":
            s.append(self.pick("tr_d_bear", [
                "일봉은 이평선 역배열에 200일선 아래라, 큰 흐름은 아직 하락 추세입니다.",
                "큰 그림인 일봉은 역배열에 200일선 아래, 아직 하락 추세 안에 있습니다.",
            ]))
        elif d["above200"] and d["align"] == "정배열":
            s.append(self.pick("tr_d_bull", [
                "일봉은 이평선 정배열에 200일선 위, 큰 흐름은 상승 추세입니다.",
                "큰 그림은 좋습니다. 일봉 정배열에 200일선 위를 지키고 있어요.",
            ]))
        else:
            pos = "위" if d["above200"] else "아래"
            s.append(f"일봉은 200일선 {pos}에서 이평선이 엉켜 있어, 방향을 고르는 중입니다.")
        if t4["cross"][0] == "golden" and t4["cross"][1] <= 6:
            s.append(self.pick("tr_gc", [
                "다만 4시간봉에선 20선이 60선을 뚫는 골든크로스가 막 나왔습니다.",
                "그래도 4시간봉은 20선이 60선 위로 올라서며 단기 반등을 시도 중입니다.",
            ]))
        elif t4["cross"][0] == "dead" and t4["cross"][1] <= 6:
            s.append("4시간봉도 20선이 60선 아래로 꺾이는 데드크로스가 나왔습니다.")
        elif t4["st_dir"] == -1:
            s.append(f"4시간봉 슈퍼트렌드는 {P(t4['st_level'])} 위에서 아직 하락 신호입니다.")
        else:
            s.append(f"4시간봉 슈퍼트렌드는 {P(t4['st_level'])} 아래에서 상승 신호를 지키고 있습니다.")
        cons = t4.get("consensus") or {}
        if cons.get("signal") == "long":
            s.append(f"4시간봉은 EMA와 슈퍼트렌드, MACD가 모두 위를 가리키고 ADX도 {round(t4['adx'])}라 추세 합의가 상승으로 모였습니다.")
        elif cons.get("signal") == "short":
            s.append(f"4시간봉은 EMA와 슈퍼트렌드, MACD가 모두 아래를 가리키고 ADX도 {round(t4['adx'])}라 추세 합의가 하락으로 모였습니다.")
        return s

    def osc(self):
        t4 = self.a["tf"]["4h"]
        notes = []
        r = round(t4["rsi"])
        if t4["div"] == "bull":
            notes.append((5, f"RSI는 {r}, 가격은 낮아졌는데 RSI는 올라간 상승 다이버전스입니다"))
        elif t4["div"] == "bear":
            notes.append((5, f"RSI는 {r}, 가격은 높아졌는데 RSI는 내려간 하락 다이버전스입니다"))
        elif t4["rsi_state"] != "중립":
            notes.append((4, f"RSI는 {r}로 {t4['rsi_state']} 구간입니다"))
        else:
            notes.append((2, f"RSI는 {r}로 {'중립보다 살짝 위' if r > 50 else '중립보다 살짝 아래' if r < 50 else '정확히 중립'}입니다"))
        if t4["macd_cross"]:
            w = "위로" if t4["macd_cross"] == "golden" else "아래로"
            notes.append((4, f"MACD는 시그널선을 {w} 막 교차했습니다"))
        elif t4["macd_hist"] > 0:
            notes.append((3, "MACD 히스토그램은 양수" + (", 다만 힘이 약해지고 있습니다" if t4["hist_rising"] is False else ", 매수 힘이 커지는 중입니다")))
        else:
            notes.append((3, "MACD 히스토그램은 음수" + (", 다만 하락 힘은 줄고 있습니다" if t4["hist_rising"] else ", 매도 힘이 이어지는 중입니다")))
        k = round(t4["stoch_k"])
        if t4["stoch_cross"] == "down" and k >= 60:
            notes.append((4, f"스토캐스틱은 {k}에서 꺾이며 단기 과열을 식히는 중입니다"))
        elif t4["stoch_cross"] == "up" and k <= 40:
            notes.append((4, f"스토캐스틱은 {k}에서 고개를 드는 중입니다"))
        elif t4["stoch_state"] != "중립":
            notes.append((3, f"스토캐스틱은 {k}로 {t4['stoch_state']}입니다"))
        if t4["cci_state"] != "중립":
            notes.append((3, f"CCI는 {round(t4['cci'])}로 {t4['cci_state']}입니다"))
        notes.sort(key=lambda x: -x[0])
        chosen = [x[1] for x in notes[:3]]
        lead = self.pick("osc_lead", ["4시간봉 보조지표를 보면, ", "타이밍 지표를 보면, ", "4시간봉 기준으로 "])
        s1 = lead + chosen[0] + "."
        rest = [c for c in chosen[1:]]
        out = [s1]
        if rest:
            out.append(" 그리고 ".join(rest) if len(rest) == 2 and len(rest[0]) < 26 else rest[0])
            out[-1] = out[-1].rstrip(".") + "."
            if len(rest) == 2 and len(rest[0]) >= 26:
                out.append(rest[1] + ".")
        return out[:3]

    def tf(self):
        A = self.a["tf"]
        lab = {k: A[k]["label"] for k in ("1h", "4h", "1d")}
        if len(set(lab.values())) == 1:
            return f"1시간봉, 4시간봉, 일봉 모두 {lab['1h']}로 방향이 한쪽으로 모였습니다."
        return self.pick("tf", [
            f"시간대별로 보면 1시간봉은 {lab['1h']}, 4시간봉은 {lab['4h']}, 일봉은 {lab['1d']}입니다.",
            f"1시간봉은 {lab['1h']}, 4시간봉은 {lab['4h']}, 일봉은 {lab['1d']}로 시간대마다 엇갈립니다.",
        ])

    def levels(self):
        a = self.a
        R, S = a["levels"]["resist"], a["levels"]["support"]
        out = []
        if R and S:
            out.append(self.pick("lv", [
                f"핵심 자리는 위로 {P(R[0]['price'])}, 아래로 {P(S[0]['price'])}입니다.",
                f"지금 봐야 할 자리, 저항은 {P(R[0]['price'])}, 지지는 {P(S[0]['price'])}입니다.",
            ]))
            s_why = [w for w in S[0]["why"] if w][:2]
            r_why = [w for w in R[0]["why"] if w][:2]
            if S[0]["strength"] >= R[0]["strength"] and s_why:
                out.append(f"{fmt_price(S[0]['price'])}달러는 {' 그리고 '.join(_why_ko(s_why))}{'가' if True else ''} 겹치는 자리입니다."
                           .replace("가 겹치는", "이 겹치는" if _final_consonant(_why_ko(s_why)[-1]) else "가 겹치는"))
            elif r_why:
                out.append(f"{fmt_price(R[0]['price'])}달러는 {' 그리고 '.join(_why_ko(r_why))}{'가'} 겹치는 자리입니다."
                           .replace("가 겹치는", "이 겹치는" if _final_consonant(_why_ko(r_why)[-1]) else "가 겹치는"))
        elif S:
            out.append(f"위로는 뚜렷한 저항이 없고, 아래 지지는 {P(S[0]['price'])}입니다.")
        elif R:
            out.append(f"아래로는 뚜렷한 지지가 없고, 위 저항은 {P(R[0]['price'])}입니다.")
        return out

    def scenario(self):
        a = self.a
        R, S = a["levels"]["resist"], a["levels"]["support"]
        out = []
        if len(R) >= 2 and len(S) >= 2:
            out.append(self.pick("sc", [
                f"{j(P(R[0]['price']), '을/를')} 넘기면 {P(R[1]['price'])}까지 열리고, {j(P(S[0]['price']), '을/를')} 내주면 {P(S[1]['price'])}까지 밀릴 수 있습니다.",
                f"{P(R[0]['price'])} 돌파 땐 {P(R[1]['price'])}, {P(S[0]['price'])} 이탈 땐 {P(S[1]['price'])}가 다음 자리입니다.",
            ]))
        elif R and S:
            out.append(f"{P(R[0]['price'])} 돌파냐, {P(S[0]['price'])} 이탈이냐가 다음 방향을 정합니다.")
        lab = a["label"]
        if lab in ("하락 우위", "강한 하락"):
            out.append(self.pick("sc_tone_bear", [
                "종합하면 하락 우위라, 반등이 나와도 저항에서 막히는지 먼저 확인하는 게 좋겠습니다.",
                "종합 점수는 하락 쪽이라, 서두르기보다 지지선 반응을 지켜볼 때입니다.",
            ]))
        elif lab in ("상승 우위", "강한 상승"):
            out.append(self.pick("sc_tone_bull", [
                "종합하면 상승 우위, 다만 저항 돌파를 확인하고 움직여도 늦지 않습니다.",
                "종합 점수는 상승 쪽이지만, 지지선이 깨지면 바로 생각을 바꿔야 합니다.",
            ]))
        else:
            out.append(self.pick("sc_tone_mid", [
                "종합하면 중립, 위아래 자리 중 어느 쪽이 먼저 깨지는지가 관건입니다.",
                "지금은 방향이 정해지지 않은 자리라, 확인 뒤에 움직이는 게 유리합니다.",
            ]))
        return out

    def futures(self):
        f = self.a.get("futures") or {}
        if "funding" not in f:
            return []
        fr = f["funding"]
        s = []
        if fr >= 0.03:
            s.append(f"선물 펀딩비는 {fr:.3f}%로 롱이 과열된 상태입니다.")
        elif fr <= -0.01:
            s.append(f"선물 펀딩비는 {fr:.3f}%로 숏이 더 많아, 숏 청산 반등 가능성도 있습니다.")
        elif abs(fr) < 0.005:
            s.append("선물 펀딩비는 거의 0%로, 한쪽 쏠림이 없습니다.")
        else:
            s.append(f"선물 펀딩비는 {fr:.3f}%로 한쪽으로 쏠리지 않았습니다.")
        if "oi_chg24" in f and abs(f["oi_chg24"]) >= 3:
            w = "늘어" if f["oi_chg24"] > 0 else "줄어"
            s[-1] = s[-1].rstrip(".") + f", 미결제약정은 하루 새 {pct(f['oi_chg24'])} {w}났습니다." \
                if w == "늘어" else s[-1].rstrip(".") + f", 미결제약정은 하루 새 {pct(f['oi_chg24'])} 줄었습니다."
        return s

    def outro(self):
        return self.pick("outro", [
            f"이 영상은 {DISCLAIMER}. 매일 차트 정리가 필요하면 팔로우해 주세요.",
            f"참고용 분석이며 {DISCLAIMER}. 내일도 차트로 찾아오겠습니다.",
            f"이 영상은 {DISCLAIMER}. 다음에 볼 코인은 댓글로 남겨 주세요.",
        ])

    # 장면별 문장의 중요도(첫 문장, 둘째 문장, ...). 길면 낮은 것부터 뺀다.
    PRI = {"hook": [10], "price": [9], "trend": [8, 6], "osc": [7, 4, 3], "tf": [3],
           "levels": [9, 5], "scenario": [9, 6], "futures": [7, 4], "outro": [10]}

    def write(self, max_syll=280) -> list[dict]:
        parts = []
        for sc in SCENES:
            v = getattr(self, sc)()
            k = 0
            for t in (v if isinstance(v, list) else [v]):
                if t:
                    pr = self.PRI[sc][min(k, len(self.PRI[sc]) - 1)]
                    parts.append({"scene": sc, "text": _tidy(t), "_p": pr})
                    k += 1

        for i in range(1, len(parts)):
            if parts[i]["scene"] == "osc" and "4시간봉" in parts[i - 1]["text"]:
                parts[i]["text"] = re.sub(r"^(4시간봉 기준으로 |4시간봉 보조지표를 보면, )", "보조지표를 보면, ", parts[i]["text"])

        def total():
            return sum(hangul_len(to_speech(p["text"])) for p in parts)

        while total() > max_syll:
            low = min(p["_p"] for p in parts)
            if low >= 7:
                break
            i = max(i for i, p in enumerate(parts) if p["_p"] == low)
            parts.pop(i)
        return [{"scene": p["scene"], "text": p["text"]} for p in parts]


def _why_ko(ws):
    m = {"최대 매물대(POC)": "최대 매물대", "거래량 밀집 구간": "거래량 밀집 구간"}
    out = []
    for w in ws:
        w = m.get(w, w)
        if w not in out:
            out.append(w)
    return out


def _tidy(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    t = t.replace(" ,", ",").replace("..", ".")
    if not re.search(r"[.?!]$", t):
        t += "."
    return t


def meta_text(a: dict, parts: list[dict]) -> dict:
    now = dt.datetime.fromtimestamp((a.get("fetched_at") or 0) / 1000, KST) if a.get("fetched_at") else dt.datetime.now(KST)
    n, b = a["name"], a["base"]
    R, S = a["levels"]["resist"], a["levels"]["support"]
    key = f"지지 {fmt_price(S[0]['price'])} · 저항 {fmt_price(R[0]['price'])}" if R and S else a["label"]
    hook = parts[0]["text"].rstrip(".")
    title = f"{hook} | {n} {now:%m/%d} 차트 분석"
    if len(title) > 90:
        title = f"{n} {now:%m/%d} 차트 분석 | {key}"
    tags = [f"#{n}", f"#{b}", "#코인", "#차트분석", "#코인분석", "#shorts"]
    body = "\n".join(p["text"] for p in parts)
    desc = (f"{n}({b}) {now:%Y-%m-%d %H:%M} KST 기준 차트 분석\n{key}\n\n{body}\n\n"
            f"데이터: {a.get('source', '')}\n※ 이 영상은 투자 권유가 아니며, 투자 판단과 책임은 본인에게 있습니다.\n\n" + " ".join(tags))
    return {"title": title[:100], "description": desc, "hashtags": tags,
            "x_text": f"{hook} ({n} {now:%m/%d} {key})\n투자 권유 아님 " + " ".join(tags[:4])}


def write_rule(a: dict, seed=None, avoid=None) -> dict:
    w = Writer(a, seed, avoid)
    parts = w.write()
    m = meta_text(a, parts)
    return {"parts": parts, "engine": "규칙 기반", "used": w.used, **m}


# ---------- AI ----------
def _facts(a: dict) -> dict:
    t = a["tf"]
    R, S = a["levels"]["resist"], a["levels"]["support"]
    f = {
        "코인": a["name"], "현재가": P(a["price"]),
        "24시간 등락": fmt_pct(a["chg24"]), "7일 등락": fmt_pct(a["chg7d"]), "30일 등락": fmt_pct(a["chg30d"], nd=0),
        "24시간 고가": P(a["high24"]), "24시간 저가": P(a["low24"]),
        "종합 판단": a["label"],
        "저항선": [{"가격": P(z["price"]), "근거": z["why"]} for z in R],
        "지지선": [{"가격": P(z["price"]), "근거": z["why"]} for z in S],
    }
    for k, x in t.items():
        f[x["tf_ko"]] = {
            "판단": x["label"], "이평선 배열": x["align"],
            "200이평 위": x["above200"], "20/60 교차": (x["cross"][0] and ("골든크로스" if x["cross"][0] == "golden" else "데드크로스") + f" {x['cross'][1]}봉 전") or "없음",
            "슈퍼트렌드": ("상승" if x["st_dir"] == 1 else "하락") + f" (선 {P(x['st_level'])})",
            "RSI": f"{round(x['rsi'])} ({x['rsi_state']})", "CCI": f"{round(x['cci'])} ({x['cci_state']})",
            "스토캐스틱 K": f"{round(x['stoch_k'])} ({x['stoch_state']})",
            "MACD 히스토그램": ("양수" if x["macd_hist"] > 0 else "음수") + (", 커지는 중" if x["hist_rising"] else ", 줄어드는 중"),
            "RSI 다이버전스": {"bull": "상승 다이버전스", "bear": "하락 다이버전스"}.get(x["div"], "없음"),
            "볼린저 수축": x["squeeze"],
            "ADX": round(x["adx"]) if x.get("adx") == x.get("adx") else None,
            "추세 합의": (x.get("consensus") or {}).get("label", "합의 없음"),
        }
    if a.get("futures"):
        ff = a["futures"]
        f["선물"] = {k2: v for k2, v in {
            "펀딩비": f"{ff['funding']:.3f}%" if "funding" in ff else None,
            "미결제약정 24시간 변화": fmt_pct(ff["oi_chg24"]) if "oi_chg24" in ff else None}.items() if v}
    return f


PROMPT = """너는 한국어 코인 유튜브 쇼츠 대본 작가다. 아래 분석 값만 써서 35~40초(한글 230~260자) 분량의 대본을 써라.

규칙
- 장면 순서: hook(첫 문장, 궁금증을 만드는 한 문장) → price → trend → osc → tf → levels → scenario → futures(값이 있을 때만) → outro
- 숫자는 분석 값에 있는 표기를 그대로 쓴다(예: 47,900달러, +3.2%). 새 숫자를 만들지 않는다.
- 한 문장은 45자 이하, 말하듯 자연스럽게. 매수·매도 지시("사세요", "진입하세요")는 쓰지 않는다.
- outro 에 반드시 "투자 권유가 아닙니다"를 넣는다.
- 지난 영상들과 첫 문장이 겹치지 않게 새로 쓴다. 지난 첫 문장: {recent}
- JSON 만 출력: {{"parts":[{{"scene":"hook","text":"..."}}, ...]}}

분석 값:
{facts}"""


def _allowed_numbers(facts: dict) -> set[str]:
    s = json.dumps(facts, ensure_ascii=False)
    nums = set(n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s))
    nums |= {"1", "4", "12", "20", "24", "30", "35", "40", "50", "60", "70", "80", "100", "120", "200", "7"}
    return nums


def _validate(parts, facts) -> str | None:
    if not isinstance(parts, list) or len(parts) < 5:
        return "문장 수가 너무 적음"
    ok = _allowed_numbers(facts)
    for p in parts:
        if p.get("scene") not in SCENES or not isinstance(p.get("text"), str):
            return f"장면 이름 오류: {p.get('scene')}"
        for n in re.findall(r"\d[\d,]*(?:\.\d+)?", p["text"]):
            if n.replace(",", "") not in ok:
                return f"분석에 없는 숫자: {n}"
    if not any(DISCLAIMER in p["text"] for p in parts):
        return "투자 권유 문구 없음"
    tot = sum(hangul_len(to_speech(p["text"])) for p in parts)
    if tot > 330 or tot < 150:
        return f"길이 벗어남({tot}자)"
    return None


def _call_ai(provider: str, key: str, model: str, prompt: str) -> str:
    if provider == "claude":
        r = requests.post("https://api.anthropic.com/v1/messages", timeout=90, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": model or "claude-haiku-5-5", "max_tokens": 1500,
                  "messages": [{"role": "user", "content": prompt}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"])
    if provider == "gemini":
        m = model or "gemini-2.5-flash"
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                          params={"key": key}, timeout=90,
                          json={"contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.9}})
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]
    raise ValueError(provider)


def write_ai(a: dict, provider: str, key: str, model: str = "", recent_hooks=None, log=print) -> dict | None:
    facts = _facts(a)
    prompt = PROMPT.format(facts=json.dumps(facts, ensure_ascii=False, indent=1),
                           recent=" / ".join((recent_hooks or [])[-5:]) or "없음")
    for attempt in range(2):
        try:
            txt = _call_ai(provider, key, model, prompt)
            m = re.search(r"\{.*\}", txt, re.S)
            parts = json.loads(m.group(0))["parts"]
            parts = [{"scene": p["scene"], "text": _tidy(p["text"])} for p in parts]
            err = _validate(parts, facts)
            if not err:
                meta = meta_text(a, parts)
                return {"parts": parts, "engine": f"AI ({provider})", "used": [], **meta}
            log(f"AI 대본 검사 실패({err}), 다시 시도합니다.")
            prompt += f"\n\n주의: 지난 답은 '{err}' 문제로 버려졌다. 규칙을 지켜 다시 써라."
        except Exception as e:  # noqa: BLE001
            log(f"AI 호출 실패: {e}")
            break
    return None


def write(a: dict, settings: dict, history: list[dict] | None = None, log=print) -> dict:
    history = history or []
    avoid = [u for h in history[-6:] for u in h.get("used", [])]
    prov = settings.get("ai_provider", "none")
    key = settings.get(f"{prov}_key", "") if prov != "none" else ""
    if prov != "none" and key:
        res = write_ai(a, prov, key, settings.get(f"{prov}_model", ""),
                       [h.get("hook", "") for h in history], log)
        if res:
            return res
        log("규칙 기반 대본으로 대신 씁니다.")
    return write_rule(a, avoid=avoid)
