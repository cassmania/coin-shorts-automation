# 코인 쇼츠 자동화 (CoinShorts)

코인 심볼만 넣으면 차트를 분석해 **대본 → 음성 → 자막 → 세로 영상(1080×1920)** 을 자동으로 만들고,
영상을 확인한 뒤 버튼을 누르면 유튜브 쇼츠·인스타그램 릴스·X 에 올려 주는 윈도우 프로그램입니다.

- 분석: 이동평균 20/60/120/200, 슈퍼트렌드 10/3, RSI14, CCI20, 스토캐스틱, MACD, 볼린저밴드, VWAP, 거래량 매물대(VPVR), 피보나치, 펀딩비 (1시간·4시간·일봉)
- 대본: 분석 결과로 스스로 작성 (선택: Claude·Gemini 키로 다듬기, 분석에 없는 숫자가 나오면 자동으로 버림)
- 음성: 무료 신경망 음성(edge-tts, 인터넷 필요), 안 되면 윈도우 기본 음성으로 자동 전환
- 올리기: 기본은 "영상 확인 후 버튼" 방식
- 실행하면 바탕화면·시작 메뉴 바로가기를 지금 실행한 exe 로 자동으로 맞춤

> 참고용 기술적 분석입니다. 투자 권유가 아니며 영상 안에도 항상 "투자 권유 아님"이 들어갑니다.

## 바로 쓰기

[Releases](../../releases) 에서 `코인쇼츠자동화_exe.zip` 을 받아 압축을 풀고 `CoinShorts.exe` 를 더블클릭하세요.
자세한 사용법은 [사용법.md](사용법.md), 업로드 키 받는 법은 [설명서](설명서) 폴더에 있습니다.

## 소스로 실행하기

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python main.py                 # 창으로 실행
.venv\Scripts\python main.py --symbol BTC    # 영상만 만들기
```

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
| `coinshorts/uploaders.py` | 유튜브·인스타·X 올리기 |
| `coinshorts/shortcuts.py` | 바탕화면·시작 메뉴 바로가기 |
| `coinshorts/gui.py` | 프로그램 창 |

개인 자료(`data/` 의 키·토큰·설정)와 만든 영상, 빌드 결과물은 저장소에 올리지 않습니다.

글꼴: Pretendard (SIL Open Font License, `fonts/Pretendard-LICENSE.txt`).
