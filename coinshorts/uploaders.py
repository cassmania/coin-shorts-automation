"""유튜브 쇼츠·인스타그램 릴스·X 올리기. 모두 사용자 본인의 키·로그인으로만 동작한다."""
from __future__ import annotations

import json
import math
import os
import time

import requests

from .config import DATA_DIR

YT_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
YT_SECRET = os.path.join(DATA_DIR, "youtube_client_secret.json")
YT_TOKEN = os.path.join(DATA_DIR, "youtube_token.json")


# ---------- 유튜브 ----------
def youtube_login(log=print):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    creds = None
    if os.path.exists(YT_TOKEN):
        creds = Credentials.from_authorized_user_file(YT_TOKEN, YT_SCOPES)
    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:  # noqa: BLE001
            creds = None
    if not creds or not creds.valid:
        if not os.path.exists(YT_SECRET):
            raise RuntimeError("youtube_client_secret.json 이 data 폴더에 없습니다. '설명서' 폴더의 '키_받는법_유튜브.txt'를 보세요.")
        log("브라우저가 열리면 유튜브 계정으로 로그인하고 허용을 눌러 주세요.")
        flow = InstalledAppFlow.from_client_secrets_file(YT_SECRET, YT_SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent")
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(YT_TOKEN, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    return creds


def youtube_upload(meta: dict, privacy="private", log=print) -> str:
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    creds = youtube_login(log)
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    title = meta["title"]
    if "#shorts" not in title.lower() and len(title) <= 91:
        title += " #shorts"
    body = {
        "snippet": {"title": title[:100], "description": meta["description"][:4900],
                    "tags": [t.lstrip("#") for t in meta.get("hashtags", [])][:15], "categoryId": "22",
                    "defaultLanguage": "ko"},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(meta["video"], mimetype="video/mp4", resumable=True, chunksize=8 * 1024 * 1024)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        st, resp = req.next_chunk()
        if st:
            log(f"유튜브 올리는 중 {int(st.progress() * 100)}%")
    vid = resp["id"]
    url = f"https://youtube.com/shorts/{vid}"
    log(f"유튜브 완료({privacy}): {url}")
    return url


# ---------- 인스타그램 릴스 (페이스북 로그인 방식 그래프 API) ----------
def instagram_upload(meta: dict, user_id: str, token: str, ver="v23.0", log=print) -> str:
    g = f"https://graph.facebook.com/{ver}"
    cap = meta["description"]
    cap = cap[:2150]
    r = requests.post(f"{g}/{user_id}/media", timeout=60, data={
        "media_type": "REELS", "upload_type": "resumable", "caption": cap, "share_to_feed": "true",
        "access_token": token})
    _ok(r, "인스타 컨테이너 만들기")
    cid = r.json()["id"]
    size = os.path.getsize(meta["video"])
    with open(meta["video"], "rb") as f:
        r = requests.post(f"https://rupload.facebook.com/ig-api-upload/{ver}/{cid}", timeout=600,
                          headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)},
                          data=f)
    _ok(r, "인스타 영상 보내기")
    log("인스타그램이 영상을 처리하는 중…")
    for _ in range(90):
        time.sleep(5)
        s = requests.get(f"{g}/{cid}", params={"fields": "status_code,status", "access_token": token}, timeout=30).json()
        code = s.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"인스타 처리 실패: {s.get('status')}")
    else:
        raise RuntimeError("인스타 처리 시간이 너무 오래 걸립니다. 나중에 다시 시도해 주세요.")
    r = requests.post(f"{g}/{user_id}/media_publish", data={"creation_id": cid, "access_token": token}, timeout=60)
    _ok(r, "인스타 게시")
    mid = r.json()["id"]
    try:
        link = requests.get(f"{g}/{mid}", params={"fields": "permalink", "access_token": token}, timeout=30).json().get("permalink")
    except Exception:  # noqa: BLE001
        link = None
    log(f"인스타그램 완료: {link or mid}")
    return link or mid


# ---------- X ----------
def x_upload(meta: dict, keys: dict, log=print) -> str:
    from requests_oauthlib import OAuth1Session
    s = OAuth1Session(keys["x_api_key"], keys["x_api_secret"], keys["x_access_token"], keys["x_access_secret"])
    base = "https://api.x.com/2"
    path = meta["video"]
    size = os.path.getsize(path)
    r = s.post(f"{base}/media/upload/initialize", json={"media_type": "video/mp4", "total_bytes": size,
                                                         "media_category": "tweet_video"}, timeout=60)
    _ok(r, "X 업로드 시작")
    mid = r.json()["data"]["id"]
    chunk = 4 * 1024 * 1024
    with open(path, "rb") as f:
        for i in range(math.ceil(size / chunk)):
            r = s.post(f"{base}/media/upload/{mid}/append", data={"segment_index": str(i)},
                       files={"media": ("chunk", f.read(chunk), "application/octet-stream")}, timeout=300)
            _ok(r, "X 영상 보내기")
    r = s.post(f"{base}/media/upload/{mid}/finalize", timeout=60)
    _ok(r, "X 업로드 마무리")
    info = (r.json().get("data") or {}).get("processing_info")
    while info and info.get("state") in ("pending", "in_progress"):
        time.sleep(max(2, int(info.get("check_after_secs", 3))))
        r = s.get(f"{base}/media/upload", params={"command": "STATUS", "media_id": mid}, timeout=30)
        _ok(r, "X 처리 확인")
        info = (r.json().get("data") or {}).get("processing_info")
    if info and info.get("state") == "failed":
        raise RuntimeError(f"X 영상 처리 실패: {info}")
    text = meta.get("x_text") or meta["title"]
    r = s.post(f"{base}/tweets", json={"text": text[:280], "media": {"media_ids": [mid]}}, timeout=60)
    _ok(r, "X 글 올리기")
    tid = r.json()["data"]["id"]
    url = f"https://x.com/i/web/status/{tid}"
    log(f"X 완료: {url}")
    return url


def _ok(r, what):
    if r.status_code >= 300:
        try:
            msg = r.json()
        except Exception:  # noqa: BLE001
            msg = r.text[:300]
        hint = ""
        if r.status_code in (401, 403):
            hint = " (키·토큰·권한을 확인해 주세요)"
        if r.status_code == 402 or "credits" in str(msg).lower():
            hint = " (X API 요금제·크레딧이 필요할 수 있습니다)"
        raise RuntimeError(f"{what} 실패 [{r.status_code}]{hint}: {json.dumps(msg, ensure_ascii=False)[:300]}")


def upload_all(meta: dict, s: dict, log=print, only=None) -> dict:
    """설정에서 켠 곳에만 올린다. 결과 주소를 돌려준다."""
    res = {}
    plan = [("youtube", s.get("yt_on")), ("instagram", s.get("ig_on")), ("x", s.get("x_on"))]
    for name, on in plan:
        if not on or (only and name not in only):
            continue
        try:
            if name == "youtube":
                res[name] = youtube_upload(meta, s.get("yt_privacy", "private"), log)
            elif name == "instagram":
                res[name] = instagram_upload(meta, s["ig_user_id"], s["ig_token"], s.get("ig_api_version", "v23.0"), log)
            else:
                res[name] = x_upload(meta, s, log)
        except Exception as e:  # noqa: BLE001
            res[name] = f"실패: {e}"
            log(f"{name} 실패: {e}")
    info = os.path.join(os.path.dirname(meta["video"]), "info.json")
    if os.path.exists(info):
        with open(info, encoding="utf-8") as f:
            m = json.load(f)
        m.setdefault("uploaded", {}).update(res)
        with open(info, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
    return res
