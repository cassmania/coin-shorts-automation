# 나미 음성 백업

## 설정값
- weights: [0.0653432395524455, 0.9054552366239274, 0, 0.02920152382362717, 0, 0, 0, 0, 0, 0]
- pitch +2.5반음, speed 0.95, tone +1, pause 1
- 하락 원형 발음, 문장 끝 평서문 톤 낮춤, 첫 코인명 -1.5반음(로컬 wrapper)
- 이십사 시간, 삼에서 다섯 구간

## 모델 (139MB, 저장소 제외)
- Supertonic 3 ONNX: duration_predictor/text_encoder/vector_estimator/vocoder.onnx, tts.json, unicode_indexer.bin, voice.bin
- 받는 법: nami.py의 _ensure_model()이 https://cassmania.github.io/coinchart/voice/model/manifest.json 에서 자동 다운로드해 coinshorts/nami_model/에 저장
- 설정 원본: https://cassmania.github.io/coinchart/voice/voices.json

## 웹버전 적용
- coinchart voice 엔진(JS/WASM) 또는 위 모델 URL에서 로드, voices.json 나미 설정 적용
- 기본 음성 나미, 슬라이더(속도/높낮이/볼륨/쉼) 시험듣기·다운로드 반영 검증
- 나미 빠지면 Muse/기기 음성으로 대체하지 말고 나미 복원
