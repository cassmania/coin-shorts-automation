"""한국어 숫자·이름 도우미: 자막용 표기와 음성용 읽기를 같은 값으로 만든다."""
from __future__ import annotations

import math
import re

COIN_KO = {
    "BTC": "비트코인", "ETH": "이더리움", "XRP": "리플", "SOL": "솔라나", "DOGE": "도지코인",
    "BNB": "바이낸스코인", "ADA": "에이다", "TRX": "트론", "AVAX": "아발란체", "LINK": "체인링크",
    "DOT": "폴카닷", "SUI": "수이", "TON": "톤코인", "SHIB": "시바이누", "PEPE": "페페",
    "LTC": "라이트코인", "BCH": "비트코인캐시", "NEAR": "니어", "APT": "앱토스", "ARB": "아비트럼",
    "OP": "옵티미즘", "ETC": "이더리움클래식", "XLM": "스텔라루멘", "HBAR": "헤데라", "ATOM": "코스모스",
    "UNI": "유니스왑", "AAVE": "에이브", "FIL": "파일코인", "SEI": "세이", "WLD": "월드코인",
    "ENA": "에테나", "ONDO": "온도", "TIA": "셀레스티아", "INJ": "인젝티브", "AXS": "엑시인피니티",
    "SAND": "샌드박스", "KNC": "카이버", "ZK": "지케이싱크", "BIO": "바이오", "TAO": "비텐서",
    "WIF": "도그위프햇", "BONK": "봉크", "TRUMP": "트럼프", "HYPE": "하이퍼리퀴드",
}

LETTER = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                  "에이 비 씨 디 이 에프 지 에이치 아이 제이 케이 엘 엠 엔 오 피 큐 알 에스 티 유 브이 더블유 엑스 와이 지".split()))

ABBR = {
    "RSI": "알에스아이", "CCI": "씨씨아이", "MACD": "맥디", "VPVR": "브이피브이알", "VWAP": "브이웹",
    "OI": "오아이", "ETF": "이티에프", "FOMC": "에프오엠씨", "USDT": "테더", "AI": "에이아이",
    "EMA": "이엠에이", "ADX": "에이디엑스",
}

DIG = "영일이삼사오육칠팔구"
NATIVE = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯", 6: "여섯", 7: "일곱", 8: "여덟", 9: "아홉",
          10: "열", 11: "열한", 12: "열두", 24: "스물네"}


def coin_name(base: str) -> str:
    return COIN_KO.get(base.upper(), base.upper())


def spell_letters(s: str) -> str:
    return "".join(LETTER.get(ch, ch) for ch in s.upper())


def _under_10000(n: int) -> str:
    out = ""
    for unit, name in ((1000, "천"), (100, "백"), (10, "십")):
        d = n // unit
        n %= unit
        if d:
            out += ("" if d == 1 else DIG[d]) + name
    if n:
        out += DIG[n]
    return out


def int_ko(n: int) -> str:
    """정수를 한자어 수사로. 47900 → 사만 칠천구백"""
    if n == 0:
        return "영"
    neg = n < 0
    n = abs(n)
    parts = []
    for unit, name in ((10 ** 12, "조"), (10 ** 8, "억"), (10 ** 4, "만"), (1, "")):
        d = n // unit
        n %= unit
        if d:
            s = _under_10000(d)
            if name == "만" and d == 1:
                s = ""
            parts.append(s + name)
    return ("마이너스 " if neg else "") + " ".join(p for p in parts if p)


def num_ko(s: str) -> str:
    """'47,900' '3.25' '-1.2' 같은 숫자 문자열을 읽기로."""
    s = s.replace(",", "")
    neg = s.startswith("-")
    s = s.lstrip("+-")
    if "." in s:
        a, b = s.split(".", 1)
        r = int_ko(int(a or 0)) + " 점 " + "".join(DIG[int(ch)] for ch in b)
    else:
        r = int_ko(int(s))
    return ("마이너스 " if neg else "") + r


def round_price(p: float) -> float:
    """말로 읽기 좋은 정도로 반올림 (자막과 음성이 같은 값을 쓴다)."""
    a = abs(p)
    if a >= 10000:
        return round(p, -2)
    if a >= 1000:
        return round(p, -1)
    if a >= 100:
        return round(p)
    if a >= 1:
        return round(p, 2)
    if a == 0:
        return 0.0
    d = -int(math.floor(math.log10(a))) + 2  # 유효숫자 3자리
    return round(p, d)


def fmt_price(p: float, exact=False) -> str:
    """자막용 가격 표기. exact=True 면 차트 표기처럼 자세히."""
    if not exact:
        p = round_price(p)
    a = abs(p)
    if a == 0:
        return "0"
    if a >= 1000:
        d = 1 if exact and a < 100000 else 0
    elif a >= 100:
        d = 2 if exact else 0
    elif a >= 1:
        d = 4 if exact else 2
    else:
        d = -int(math.floor(math.log10(a))) + (4 if exact else 2)
    s = f"{p:,.{d}f}"
    if not exact and "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def fmt_pct(v: float, sign=True, nd=1) -> str:
    s = f"{abs(v):.{nd}f}".rstrip("0").rstrip(".") if nd else f"{abs(v):.0f}"
    if s in ("", "0"):
        s = "0"
    if sign:
        return ("+" if v > 0 else "-" if v < 0 else "") + s + "%"
    return s + "%"


_NUM = re.compile(r"(?<![A-Za-z\d])([+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)(\s*)(%|달러|시간|배|개|일선|분|번째|번)?")


def _counter(numstr: str, unit: str) -> str:
    """'4'+'시간' → '네 시간' 처럼 고유어 수사가 맞는 단위."""
    try:
        n = int(numstr.replace(",", ""))
    except ValueError:
        return num_ko(numstr) + " " + unit
    if unit == "시간" and n == 24:  # 사용자 결정(2026-12-18): 24시간은 '이십사 시간'. 시간봉·개수는 고유어 그대로
        return "이십사 시간"
    if unit in ("시간", "개", "번") and n in NATIVE:
        return NATIVE[n] + " " + unit
    if unit == "번째" and n in NATIVE:
        return ("첫" if n == 1 else NATIVE[n]) + " 번째"
    return num_ko(numstr) + " " + unit


def to_speech(text: str) -> str:
    """자막 문장 → TTS 가 정확히 읽을 문장 (숫자·영문 약어를 한글로)."""
    t = text
    t = t.replace("$", "")
    t = re.sub(r"다음 ?FOMC", "다음, FOMC", t)  # '다음, 에프오엠씨' 로 쉬어 읽기
    # '3에서 5개 구간' / '3~5개 구간' → '삼에서 다섯 구간'
    t = re.sub(r"(\d+)\s*(?:~|–|-|에서)\s*(\d+)\s*개 구간",
               lambda m: f"{num_ko(m.group(1))}에서 {NATIVE.get(int(m.group(2)), num_ko(m.group(2)))} 구간", t)
    t = re.sub(r"(\d)\s*[~–-]\s*(\d)", r"\1에서 \2", t)  # 범위 47,000~48,000
    for k in sorted(ABBR, key=len, reverse=True):
        t = re.sub(rf"(?<![A-Za-z]){k}(?![A-Za-z])", ABBR[k], t)

    def rep(m):
        num, sp, unit = m.group(1), m.group(2), m.group(3)
        if unit == "%":
            sign = ""
            if num.startswith("+"):
                sign = "플러스 "
            elif num.startswith("-"):
                sign = "마이너스 "
            return sign + num_ko(num.lstrip("+-")) + " 퍼센트"
        if unit in ("시간", "개", "번째", "번"):
            return _counter(num.lstrip("+"), unit)
        if unit == "달러":
            return num_ko(num.lstrip("+")) + " 달러"
        if unit:
            return num_ko(num.lstrip("+")) + " " + unit if unit != "일선" else num_ko(num.lstrip("+")) + "일선"
        return num_ko(num.lstrip("+")) + sp

    t = _NUM.sub(rep, t)
    # 남은 대문자 영문(티커 등)은 알파벳 이름으로
    t = re.sub(r"\b[A-Z]{2,6}\b", lambda m: spell_letters(m.group(0)), t)
    t = re.sub(r"스물 ?네 시간", "이십사 시간", t)  # 글자로 적힌 것도 통일
    t = re.sub(r"\s+", " ", t).strip()
    return t


def hangul_len(s: str) -> int:
    return sum(1 for ch in s if "가" <= ch <= "힣")
