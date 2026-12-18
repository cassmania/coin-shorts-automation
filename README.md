# 코인 쇼츠 자동화 (CoinShorts)

코인 심볼만 넣으면 차트를 분석해 **대본 → 음성 → 자막 → 세로 영상(1080×1920)** 을 자동으로 만들고,
영상을 확인한 뒤 버튼을 누르면 유튜브 쇼츠·인스타그램 릴스·쓰레드·X 에 올려 주는 윈도우 프로그램입니다.

- 분석: 이동평균 20/60/120/200, 슈퍼트렌드 10/3, RSI14, CCI20, 스토캐스틱, MACD, 볼린저밴드, VWAP, 거래량 매물대(VPVR), 피보나치, 펀딩비 (1시간·4시간·일봉)
- 대본: 분석 결과로 스스로 작성 (선택: Claude·Gemini 키로 다듬기, 분석에 없는 숫자가 나오면 자동으로 버림)
- 음성: 무료 신경망 음성(edge-tts, 인터넷 필요), 안 되면 윈도우 기본 음성으로 자동 전환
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
- 걸리는 시간: 코인 하나에 약 20~25초(2026-12-19 측정, 이 PC 기준. 예전 41~52초). 인터넷 필요(시세·음성).

### 설정 파일 `data\settings.json` (값은 저장소에 없음, 각자 PC 에만)

| 키 | 뜻 |
|---|---|
| `yt_on`, `yt_privacy` | 유튜브 올리기 켜기, 공개 범위(`private` / `unlisted` / `public`) |
| `ig_on`, `ig_user_id`, `ig_token`, `ig_api_version` | 인스타그램 릴스 올리기 (Graph API) |
| `th_on`, `th_user_id`, `th_token` | 쓰레드 올리기 (Threads API). 영상은 인스타 릴스 주소를 그대로 쓰고, 인스타가 꺼져 있으면 공개 유튜브 링크를 글로 올림 |
| `x_on`, `x_api_key`, `x_api_secret`, `x_access_token`, `x_access_secret` | X 올리기 (API v2) |
| `upload_mode` | `confirm`(창에서 확인 후) / `auto`(만들자마자) — 명령 모드에서는 `--upload --yes` 가 우선 |
| `ai_provider`, `claude_key`, `gemini_key` | (선택) AI 로 대본 다듬기 |
| `tts_engine`, `voice`, `rate` | 음성 엔진(`edge` / `sapi`), 목소리, 빠르기 |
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

- 윈도우 PC: `build\build_exe.bat`
- 리눅스(클라우드, Wine): `build/build_wine.sh`

## 구조

| 파일 | 하는 일 |
|---|---|
| `main.py` | 시작점 (창 / 명령 모드) |
| `coinshorts/market.py` | 시세 받기 (바이낸스, 안 되면 바이비트 등) |
| `coinshorts/indicators.py`, `analysis.py` | 지표 계산·종합 판단 |
| `coinshorts/script.py`, `korean.py` | 대본 작성·읽기용 한국어 변환 |
| `coinshorts/tts.py` | 음성 만들기 |
| `coinshorts/render.py` | 화면 그리기·영상 만들기 |
| `coinshorts/uploaders.py` | 유튜브·인스타·쓰레드·X 올리기 |
| `coinshorts/connect.py` | 계정 연결 확인·토큰 자동 연장 (`python -m coinshorts.connect` 로 자체 점검) |
| `tools/backtest.py` | 분석 정확도 검증 (과거 데이터로 걸어가며 시험) |
| `coinshorts/shortcuts.py` | 바탕화면·시작 메뉴 바로가기 |
| `coinshorts/gui.py` | 프로그램 창 |

개인 자료(`data/` 의 키·토큰·설정)와 만든 영상, 빌드 결과물은 저장소에 올리지 않습니다.

글꼴: Pretendard (SIL Open Font License, `fonts/Pretendard-LICENSE.txt`).
