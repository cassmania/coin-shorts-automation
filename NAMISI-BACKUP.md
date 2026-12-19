# 뉴욕주부 나미시 음성 백업 (2026-12-19 기본 음성 지정)

사용자가 승인한 새 목소리(ETH v3 샘플, "이거야 이거!!!!")를
**뉴욕주부 나미시** 이름으로 정기·수동 쇼츠 기본 음성으로 지정했다.
기존 나미(Supertonic, `coinshorts/nami.py`)와 다른 음성이다. 나미는 옵션으로 유지.

## 구성
- `coinshorts/namisi.py` — 엔진 본체 (엔진명 `namisi`)
- `coinshorts/namisi_ref.wav` — 참조 음성 (톤 맞는 구간만 추출 + 잡음 제거, 10.04초)
  GitHub 백업에는 `coinshorts/namisi_ref.wav.b64`로 보관되며,
  `namisi.py`가 wav가 없을 때 자동 복원한다.
  SHA-256: `b1544150e4afe5fd9a1fed73e8b9c4e19121eea0601a3654a7e7471d84eb11b7`
- 참조 전사: "비트코인은 삼억 팔천 삼백 달러 부근에서 거래되고 있습니다.
  다음, 에프오엠씨 회의는 십이월 십칠일 오후 두 시에 열릴 예정입니다.
  변동성이 커질 수 있으니 삼에서 다섯 구간으로 나눠 대응하세요."
- 모델: Qwen/Qwen3-TTS-12Hz-0.6B-Base (CPU, 전용 venv `~/workspace/tools/qwen-tts-venv`)
- 기본값: `coinshorts/config.py` `tts_engine: "namisi"`,
  `tts.ENGINES["namisi"] = "뉴욕주부 나미시 (기본, 2026-12-19 승인)"`
- 래퍼 `run_user_program.py`가 `tts_engine=namisi`로 강제하고,
  시스템 python3 실행 시 venv python으로 자동 재실행한다.

## v3 방법 (일관성 핵심, 바꾸지 말 것)
- ICL 모드(참조+전사), temperature 0.35, top_k 25, top_p 0.85,
  repetition_penalty 1.08, max_new_tokens 상한(폭주 방지)
- 문장마다 후보 최대 4개 생성, 중앙F0/분산(IQR)/급변/음색중심/말속도 점수화해 최적 선택
  (조기 종료: score<0.72, F0 248~266Hz, CPS 7.2~8.6)
- 문장 앞뒤·중간 '앗' 버스트 제거 + 페이드
- 잡음 제거: highpass 70Hz + afftdn nr=8 + lowpass 11kHz
- 목표 256Hz 쪽으로 최대 ±0.8반음(80%) 조정, 문장별 음량 정규화
- 동일 문장은 캐시 재사용 (`hidden_files/namisi_cache/`, 코인 간 톤 동일)
- 문장 전체 합성 — 첫 코인명 분리·-1.5반음 적용 안 함
- 발음: `korean.to_speech(engine="namisi")` = 나미와 동일 규칙
  (하락 원형, 이십사 시간, 돌파와, 쉼, 한국어 숫자 발음)

## 주의
- 나미 합성 결과를 나미시라고 표시하지 말 것.
- 웹(코인 쇼츠 자동화 웹) 기본 음성도 뉴욕주부 나미시이며,
  웹 오디오 제작 요청은 이 엔진으로 합성해야 한다.
