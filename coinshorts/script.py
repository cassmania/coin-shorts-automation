"""대본: coinchart 분석값으로만 쓴다(웹판 writeScript 와 같은 규칙).

- 40초 이하: 읽는 문장(발음 변환본) 한글 215자 이내. 넘으면 중요도 낮은 문장부터 뺀다.
  첫 문장·가격·시간봉 방향·핵심 자리(1·2차 저항, 1차 지지)·마무리는 빼지 않는다.
- 제목 40자 이하, 코인명 먼저, 숫자 중간에서 자르지 않는다.
- 매번 다른 첫 문장(최근 같은 코인 영상의 첫 문장은 피함).
- 마무리 음성은 고정 문구, 면책은 소리 없이 마지막 자막으로만.
- 종합 점수는 화면 배지로만, 읽지 않는다.
- 설명 맨 위는 바이낸스 수수료 20% 할인 가입 링크(설정값).
"""
from __future__ import annotations

import datetime as dt
import random

from .coinchart import levels_for
from .korean import fmt_pct, fmt_price, hangul_len, to_speech

DISCLAIMER = "이 영상은 투자 권유가 아닙니다."
OUTRO = "돌파와 이탈 중, 어느 쪽일까요? 구독과 좋아요, 댓글 남겨주세요."
MAX_SPEECH_HANGUL = 215  # 문장 사이 쉼 포함 약 40초
TITLE_MAX = 40
KST = dt.timezone(dt.timedelta(hours=9))
TF_KO = {"1h": "1시간봉", "4h": "4시간봉", "12h": "12시간봉", "1d": "일봉"}


def P(x: float) -> str:
    return fmt_price(x) + "달러"


def pct(v: float) -> str:
    return fmt_pct(abs(v), sign=False)


def write(a: dict, v: dict, recent_hooks: list[str] | None = None, referral_url: str = "",
          rnd: random.Random | None = None) -> dict:
    r = rnd or random.Random()
    recent = set(recent_hooks or [])

    def pick(opts):
        fresh = [o for o in opts if o not in recent]
        return r.choice(fresh or opts)

    n = a["name"]
    lv = levels_for(v)
    R = [z["price"] for z in lv["resist"]]
    S = [z["price"] for z in lv["support"]]
    main, summ = v["main"]["label"], v["summary"]["label"]
    if v["summary"]["state"] == "CONFLICT":
        hook = pick([f"{n}, 시간봉 방향이 엇갈립니다. 어느 쪽이 이길까요?",
                     f"{n}, 단기와 큰 흐름이 따로 놉니다. 핵심만 보겠습니다.",
                     f"방향이 갈리는 {n}, 꼭 봐야 할 자리가 있습니다."])
    elif main == "상승 우위":
        hook = pick([f"{n}, 상승 우위입니다. 저항을 넘길 수 있을까요?",
                     f"{n} 종합 시그널은 상승 우위, 다음 자리는 어디일까요?"])
    elif main == "하락 우위":
        hook = pick([f"{n}, 하락 우위입니다. 지지에서 멈출 수 있을까요?",
                     f"{n} 종합 시그널은 하락 우위, 어디서 멈출지가 관건입니다."])
    else:
        hook = pick([f"{n}, 종합은 관망입니다. 어느 쪽으로 기울까요?",
                     f"{n}, 방향을 고르는 자리입니다. 핵심만 짚어 드립니다."])
    ch, lp = v["chg24Pct"], v["livePrice"]
    if ch is None or abs(ch) < 1:
        price_s = f"지금 가격은 {P(lp)}, 하루 동안 큰 움직임은 없었습니다."
    else:
        w = "올랐습니다" if ch > 0 else "내렸습니다"
        price_s = pick([f"지금 {P(lp)}, 24시간 동안 {pct(ch)} {w}.", f"현재 {P(lp)}로 하루 사이 {pct(ch)} {w}."])
    trend_s = (f"종합과 전체 흐름 모두 {main}입니다." if main == summ
               else f"종합 시그널은 {main}, 전체 흐름은 {summ}입니다.")
    r1, r4 = v["tf"]["1h"]["rsi"], v["tf"]["4h"]["rsi"]
    osc_s = (f"RSI는 1시간봉 {round(r1)}, 4시간봉 {round(r4)}입니다." if r1 is not None and r4 is not None
             else "보조지표는 방향을 확정하지 못한 상태입니다.")
    groups = []  # 1시간봉→4시간봉→12시간봉→일봉 순서, 같은 방향끼리 묶어 읽기
    for k in ("1h", "4h", "12h", "1d"):
        lab = v["tf"][k]["label"]
        if groups and groups[-1][1] == lab:
            groups[-1][0].append(TF_KO[k])
        else:
            groups.append([[TF_KO[k]], lab])
    tf_s = ", ".join(f"{'과 '.join(ns)}은 {lab}" for ns, lab in groups) + "입니다."
    raw = [("hook", hook, 10), ("price", price_s, 9), ("trend", trend_s, 6), ("osc", osc_s, 4), ("tf", tf_s, 8)]
    if R and S:
        r2 = f", 그 위는 {P(R[1])}" if len(R) >= 2 else ""
        raw.append(("levels", pick([f"저항은 {P(R[0])}{r2}, 지지는 {P(S[0])}입니다.",
                                    f"핵심 자리는 위로 {P(R[0])}{r2}, 아래로 {P(S[0])}입니다."]), 9))
        if len(R) >= 2 and len(S) >= 2:
            raw.append(("scenario", f"위로 열리면 {P(R[1])}, 아래로 밀리면 {P(S[1])}가 다음 자리입니다.", 7))
        tone = {"상승 우위": "종합하면 상승 우위, 저항 돌파 확인이 먼저입니다.",
                "하락 우위": "종합하면 하락 우위, 반등해도 저항 확인이 먼저입니다."}.get(
            main, "종합하면 관망, 먼저 깨지는 쪽을 확인하세요.")
        raw.append(("scenario", tone, 5))
    raw.append(("outro", OUTRO, 10))
    parts = [{"scene": s, "text": t, "_p": p} for s, t, p in raw]

    def total():
        return sum(hangul_len(to_speech(p["text"])) for p in parts)
    while total() > MAX_SPEECH_HANGUL:
        low = min(p["_p"] for p in parts)
        if low >= 8:
            break
        parts.pop(max(i for i, p in enumerate(parts) if p["_p"] == low))
    parts = [{"scene": p["scene"], "text": p["text"]} for p in parts]
    parts.append({"scene": "outro", "text": DISCLAIMER, "silent": True})  # 면책: 소리 없이 자막만
    return {"parts": parts, "engine": "coinchart 대본", "used": [], **meta_text(a, v, parts, referral_url)}


def title_for(n: str, main: str, lv: dict, now: dt.datetime, key: str) -> str:
    R, S = lv["resist"], lv["support"]
    if main == "하락 우위" and S:
        q = f"지지 {fmt_price(S[0]['price'])} 지킬까?"
    elif main == "상승 우위" and R:
        q = f"저항 {fmt_price(R[0]['price'])} 넘길까?"
    else:
        q = key
    for c in (f"{n} {main} {now:%m/%d}, {q}", f"{n} {main}, {q}", f"{n} 차트 분석 {now:%m/%d} | {key}", f"{n} {main}"):
        if len(c) <= TITLE_MAX:
            return c
    return n[:TITLE_MAX]


def meta_text(a: dict, v: dict, parts: list[dict], referral_url: str = "") -> dict:
    fa = a.get("fetched_at")
    now = dt.datetime.fromtimestamp(fa / 1000, KST) if fa else dt.datetime.now(KST)
    n, b = a["name"], a["base"]
    lv = levels_for(v)
    R, S = lv["resist"], lv["support"]
    key = f"지지 {fmt_price(S[0]['price'])} · 저항 {fmt_price(R[0]['price'])}" if R and S else v["main"]["label"]
    title = title_for(n, v["main"]["label"], lv, now, key)
    tags = [f"#{n}", f"#{b}", "#shorts", "#차트분석"]
    body = "\n".join(p["text"] for p in parts if not p.get("silent"))
    top = f"바이낸스 수수료 20% 할인 가입: {referral_url}\n\n" if referral_url else ""
    desc = (f"{top}{n}({b}) {now:%Y-%m-%d %H:%M} KST 기준 차트 분석\n{key}\n"
            f"{n} 1시간봉·4시간봉·12시간봉·일봉 방향과 지지·저항 핵심 자리 정리입니다.\n\n{body}\n\n"
            f"데이터: {a.get('source', '')}\n※ 이 영상은 투자 권유가 아니며, 투자 판단과 책임은 본인에게 있습니다.\n\n"
            + " ".join(tags))
    hook = parts[0]["text"].rstrip(".")
    return {"title": title, "description": desc, "hashtags": tags,
            "x_text": f"{hook} ({n} {now:%m/%d} {key})\n투자 권유 아님 " + " ".join(tags)}
