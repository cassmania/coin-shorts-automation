# 코인 쇼츠 자동화 (CoinShorts)

코인 심볼만 넣으면 차트를 분석해 **대본 → 음성 → 자막 → 세로 영상(1080×1920)** 을 자동으로 만들고,
영상을 확인한 뒤 버튼을 누르면 유튜브 쇼츠·인스타그램 릴스·쓰레드·X 에 올려 주는 윈도우 프로그램입니다.

- 분석·판단: [coinchart](https://cassmania.github.io/coinchart/) 사이트 원본 수식 그대로(종합 시그널, 1시간·4시간·12시간봉·일봉 방향, 지지·저항 1·2차). 웹판 코드와 같은 캔들로 대조해 차이 0개
- 만들기·올리기 전 현재가 확인: 영상 가격이 현재가와 1% 이상 어긋나면 다시 만들고, 확인이 안 되면 올리지 않음
- 대본: 40초 이하(읽는 문장 한글 215자 이내, 넘으면 말소리만 살짝 빠르게), 제목 40자 이하·코인명 먼저, 매번 다른 첫 문장, 마무리 "돌파와 이탈 중, 어느 쪽일까요? 구독과 좋아요, 댓글 남겨주세요.", 면책은 소리 없이 마지막 자막
- 음성: 나미 음성 기본(Supertonic 3 + 나미 목소리 섞기, 이 PC 안에서 합성, 처음 쓸 때 모델 약 145MB를 한 번 받음), 코인명 첫 언급만 1.5반음 낮게. 빠르기·높낮이·볼륨·문장 사이 쉼 조절과 시험 듣기
- 발음: 24시간 → 이십사 시간, 4시간봉 → 네 시간봉, "3에서 5개 구간" → 삼에서 다섯 구간, "다음 FOMC" → 다음, 에프오엠씨, "하락"은 그대로
- 첫 화면 썸네일: 주황 코인명(한글+영문)만, 재생 단추 바로 아래 정중앙, 2초 유지 후 0.35초 동안 사라짐(방사형 장식 없음)
- 설명 맨 위: 바이낸스 수수료 20% 할인 가입 링크(설정에서 바꿈)
- 올리기: 기본은 "영상 확인 후 버튼" 방식
- 실행하면 바탕화면·시작 메뉴 바로가기를 지금 실행한 exe 로 자동으로 맞춤

> 분석의 예측 정확도는 과거 2년 검증에서 무작위 수준이었습니다: [설명서/정확도_검증.md](설명서/정확도_검증.md)

> 참고용 기술적 분석입니다. 투자 권유가 아니며 영상 안에도 항상 "투자 권유 아님"이 들어갑니다.

## 바로 쓰기

[Releases](../../releases/latest) 에서 `CoinShorts-windows.zip` 을 받아 압축을 풀고 `CoinShorts.exe` 를 더블클릭하세요.
자세한 사용법은 [사용법.md](사용법.md), 업로드 키 받는 법은 [설명서](설명서) 폴더에 있습니다.

## 소스로 실행하기

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py                 # 창으로 실행
.venv\Scripts\python main.py --symbol BTC    # 영상만 만들기
```

## 자동화 도구(AI 에이전트)용 안내

창 없이 명령으로 끝까지 돌릴 수 있습니다. 한 번에 한 코인씩, 또는 쉼표로 여러 코인.

```
# 소스로
python main.py --symbol BTC                 # 영상만 만들기 (올리지 않음)
python main.py --symbol BTC,ETH --upload    # 만든 뒤 "올릴까요? (y/n)" 를 묻고 올리기
python main.py --symbol BTC --upload --yes  # 확인 질문 없이 바로 올리기 (무인 실행용)

# exe 로 (창 모드 exe 라 출력은 data\실행기록.txt 에 남음)
CoinShorts.exe --symbol BTC --upload --yes
```

- 끝나면 `영상\<코인>_<날짜시간>\` 폴더에 `<코인>_shorts_<날짜시간>.mp4`, `thumbnail.jpg`, `대본.txt`, `info.json` 이 생깁니다.
  `info.json` 에 제목·설명·해시태그·분석 값과 올리기 결과(플랫폼별 주소 또는 오류)가 기록됩니다.
- 올리기는 `data\settings.json` 에서 켠 곳에만 합니다. 켜진 곳이 없으면 영상만 만듭니다.
- 걸리는 시간: 나미 음성으로 코인 하나에 약 55~85초(2026-12-19 측정, 이 PC 기준). edge 음성은 약 20~25초. 인터넷 필요(시세·음성).

### 설정 파일 `data\settings.json` (값은 저장소에 없음, 각자 PC 에만)

| 키 | 뜻 |
|---|---|
| `yt_on`, `yt_privacy` | 유튜브 올리기 켜기, 공개 범위(`private` / `unlisted` / `public`) |
| `ig_on`, `ig_user_id`, `ig_token`, `ig_api_version` | 인스타그램 릴스 올리기 (Graph API) |
| `th_on`, `th_user_id`, `th_token` | 쓰레드 올리기 (Threads API). 영상은 인스타 릴스 주소를 그대로 쓰고, 인스타가 꺼져 있으면 공개 유튜브 링크를 글로 올림 |
| `x_on`, `x_api_key`, `x_api_secret`, `x_access_token`, `x_access_secret` | X 올리기 (API v2) |
| `upload_mode` | `confirm`(창에서 확인 후) / `auto`(만들자마자) — 명령 모드에서는 `--upload --yes` 가 우선 |
| `tts_engine`, `voice` | 음성 엔진(`nami` 기본 / `edge` / `sapi`), edge 목소리 |
| `rate`, `pitch_st`, `volume_pct`, `pause_sec` | 빠르기(%), 높낮이(반음), 볼륨(%), 문장 사이 쉼(초) |
| `binance_referral_url` | 설명 맨 위 레퍼럴 링크(비우면 안 넣음) |
| `symbols`, `schedule_on`, `schedule_times` | 창을 켜 둔 동안 정해진 시각에 자동으로 만들기 |
| `make_shortcuts` | 실행할 때 바탕화면·시작 메뉴 바로가기 맞추기 (기본 `true`) |

- 유튜브는 `data\youtube_client_secret.json` 이 필요하고, **처음 한 번은 브라우저에서 계정 허용**을 눌러야 `data\youtube_token.json` 이 생깁니다. 그 뒤로는 무인 실행이 됩니다.
- 창의 **업로드 연결** 탭에서 토큰·키를 붙여넣고 **연결 확인**을 누르면 사용자 ID 를 찾아 채우고 올리기를 켭니다.
- 인스타(IG… 토큰)·쓰레드 토큰은 올릴 때마다 60일 연장됩니다(`ig_refreshed`, `th_refreshed` 에 시각 기록).
- 키 받는 법: `설명서` 폴더.

### 환경 변수

| 이름 | 뜻 |
|---|---|
| `COINSHORTS_DATA` | `data` 폴더 위치 바꾸기 (설정·키·토큰·기록) |
| `COINSHORTS_TEST_TTS=silent` | 시험용: 소리 없는 음성으로 빠르게 영상만 확인 |

### 주의

- 같은 영상을 너무 자주 올리면 플랫폼에서 반복 콘텐츠로 볼 수 있습니다. 하루 1~2번을 권합니다.
- 영상 속 "투자 권유 아님" 문구는 지우지 마세요. AI 음성 사용 표시는 각 플랫폼 정책을 따르세요.

## exe 다시 만들기

- 윈도우 PC: `build\build_exe.bat` (한글 폴더여도 됨: 빈 드라이브 글자로 잠시 붙여 빌드하고, 나미 음성이 죽지 않게 최신 VC 런타임을 exe 옆에 넣음)
- 리눅스(클라우드, Wine): `build/build_wine.sh`

## 구조

| 파일 | 하는 일 |
|---|---|
| `main.py` | 시작점 (창 / 명령 모드) |
| `coinshorts/market.py` | 시세 받기 (바이낸스, 안 되면 바이비트 등) |
| `coinshorts/coinchart.py` | coinchart 분석값(판단·대본 기준)·현재가 확인 |
| `coinshorts/indicators.py`, `analysis.py` | 화면용 지표 계산 |
| `coinshorts/nami.py` | 나미 음성(Supertonic 3, onnxruntime) |
| `coinshorts/script.py`, `korean.py` | coinchart 대본·제목·설명, 읽기용 한국어 변환 |
| `coinshorts/tts.py` | 음성 만들기 |
| `coinshorts/render.py` | 화면 그리기·영상 만들기 |
| `coinshorts/uploaders.py` | 유튜브·인스타·쓰레드·X 올리기 |
| `coinshorts/connect.py` | 계정 연결 확인·토큰 자동 연장 (`python -m coinshorts.connect` 로 자체 점검) |
| `tools/backtest.py` | 분석 정확도 검증 (과거 데이터로 걸어가며 시험) |
| `coinshorts/shortcuts.py` | 바탕화면·시작 메뉴 바로가기 |
| `coinshorts/gui.py` | 프로그램 창 |

개인 자료(`data/` 의 키·토큰·설정)와 만든 영상, 빌드 결과물은 저장소에 올리지 않습니다.

글꼴: Pretendard (SIL Open Font License, `fonts/Pretendard-LICENSE.txt`). 썸네일 명조는 윈도우의 Noto Serif KR(없으면 바탕).

음성 모델: Supertonic 3 (Supertone Inc., OpenRAIL-M, https://huggingface.co/Supertone/supertonic-3). 저장소에 넣지 않고 처음 쓸 때 받습니다. 모델 라이선스의 사용 제한을 따릅니다.
