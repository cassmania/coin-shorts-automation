"""계정 연결 확인: 토큰·키를 붙여넣고 '연결 확인'을 누르면 사용자 ID·이름을 찾아 채운다.
60일짜리 토큰(인스타 로그인 방식·쓰레드)은 올릴 때마다 연장해 끊기지 않게 한다."""
from __future__ import annotations

import time

import requests

from .uploaders import TH_GRAPH, _ok, ig_graph, youtube_login

# 토큰·키를 만드는 페이지 (창의 '발급 페이지 열기' 단추)
PAGES = {
    "youtube": "https://console.cloud.google.com/apis/credentials",
    "instagram": "https://developers.facebook.com/apps/",
    "threads": "https://developers.facebook.com/apps/",
    "x": "https://developer.x.com/en/portal/projects-and-apps",
}
DAY = 86_400


def instagram(token: str, ver: str = "v23.0") -> dict:
    """{'id': 인스타 사용자 ID, 'name': 사용자 이름}"""
    token = token.strip()
    if not token:
        raise RuntimeError("액세스 토큰을 먼저 붙여넣어 주세요.")
    g = ig_graph(token, ver)
    if token.startswith("IG"):  # 인스타 로그인 방식: 페이스북 페이지 없이 됨
        r = requests.get(f"{g}/me", params={"fields": "user_id,username", "access_token": token}, timeout=20)
        _ok(r, "인스타 연결 확인")
        j = r.json()
        return {"id": str(j.get("user_id") or j["id"]), "name": j.get("username", "")}
    r = requests.get(f"{g}/me/accounts", params={"fields": "instagram_business_account{id,username}",
                                                 "access_token": token}, timeout=20)
    _ok(r, "인스타 연결 확인")
    for pg in r.json().get("data", []):
        ig = pg.get("instagram_business_account")
        if ig:
            return {"id": ig["id"], "name": ig.get("username", "")}
    raise RuntimeError("이 토큰으로 보이는 페이스북 페이지에 인스타그램 프로페셔널 계정이 연결돼 있지 않습니다. "
                       "'설명서/키_받는법_인스타그램.md'의 쉬운 방법(인스타 로그인 방식)을 써 보세요.")


def threads(token: str) -> dict:
    token = token.strip()
    if not token:
        raise RuntimeError("쓰레드 액세스 토큰을 먼저 붙여넣어 주세요.")
    r = requests.get(f"{TH_GRAPH}/me", params={"fields": "id,username", "access_token": token}, timeout=20)
    _ok(r, "쓰레드 연결 확인")
    j = r.json()
    return {"id": str(j["id"]), "name": j.get("username", "")}


def x(keys: dict) -> dict:
    from requests_oauthlib import OAuth1Session
    need = ("x_api_key", "x_api_secret", "x_access_token", "x_access_secret")
    if not all(keys.get(k, "").strip() for k in need):
        raise RuntimeError("X 키 4개를 모두 붙여넣어 주세요.")
    s = OAuth1Session(*(keys[k].strip() for k in need))
    r = s.get("https://api.x.com/2/users/me", timeout=20)
    _ok(r, "X 연결 확인")
    d = r.json()["data"]
    return {"id": d["id"], "name": d.get("username", "")}


def youtube(log=print) -> dict:
    youtube_login(log)
    return {"id": "", "name": "로그인됨"}


def refresh_tokens(s: dict, now: float | None = None, get=requests.get) -> list[str]:
    """하루 넘게 지난 60일 토큰을 연장한다. s 를 바꾸고 알릴 말을 돌려준다(저장은 부르는 쪽에서)."""
    now = now or time.time()
    msgs = []
    jobs = [("ig_token", "ig_refreshed", "인스타", "https://graph.instagram.com/refresh_access_token", "ig_refresh_token"),
            ("th_token", "th_refreshed", "쓰레드", "https://graph.threads.net/refresh_access_token", "th_refresh_token")]
    for key, stamp, name, url, grant in jobs:
        tok = s.get(key, "")
        if not tok or (key == "ig_token" and not tok.startswith("IG")):  # 페이스북 방식 토큰은 이 방법으로 못 늘림
            continue
        if not s.get(stamp):  # 처음 본 토큰: 갓 받은 토큰은 24시간 뒤부터 연장 가능
            s[stamp] = now
            continue
        if now - s[stamp] < DAY:
            continue
        try:
            r = get(url, params={"grant_type": grant, "access_token": tok}, timeout=20)
            _ok(r, f"{name} 토큰 연장")
            s[key] = r.json()["access_token"]
            s[stamp] = now
            msgs.append(f"{name} 토큰을 60일 연장했습니다.")
        except Exception as e:  # noqa: BLE001
            msgs.append(f"{name} 토큰 연장 실패(토큰을 다시 받아야 할 수 있음): {e}")
    return msgs


if __name__ == "__main__":  # 자체 점검: python -m coinshorts.connect
    class R:
        status_code = 200

        def json(self):
            return {"access_token": "IGnew"}
    st = {"ig_token": "IGold", "th_token": "TH", "ig_refreshed": 1.0}
    m = refresh_tokens(st, now=1.0 + DAY + 1, get=lambda *a, **k: R())
    assert st["ig_token"] == "IGnew" and st["ig_refreshed"] == 1.0 + DAY + 1, st
    assert st["th_refreshed"] == 1.0 + DAY + 1 and st["th_token"] == "TH", st  # 처음 본 쓰레드 토큰은 시각만 기록
    assert len(m) == 1
    fb = {"ig_token": "EAAxx", "ig_refreshed": 1.0}
    assert refresh_tokens(fb, now=1e9, get=lambda *a, **k: 1 / 0) == [] and fb["ig_token"] == "EAAxx"
    assert ig_graph("IGx", "v23.0").startswith("https://graph.instagram.com") and "facebook" in ig_graph("EAA", "v23.0")
    print("connect 자체 점검 통과")
