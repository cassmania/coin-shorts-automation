"""코인 차트 쇼츠 자동화

창으로 쓰기:      python main.py
명령으로 쓰기:    python main.py --symbol BTC            (영상만 만들기)
                  python main.py --symbol BTC --upload   (만든 뒤 확인 질문 → 올리기)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# exe(창 모드)로 실행하면 출력 창이 없어 print·오류가 사라진다 → data\실행기록.txt 에 남긴다
if getattr(sys, "frozen", False) and (sys.stdout is None or sys.stderr is None):
    try:
        _d = os.path.join(os.path.dirname(sys.executable), "data")
        os.makedirs(_d, exist_ok=True)
        _log = open(os.path.join(_d, "실행기록.txt"), "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or _log
        sys.stderr = sys.stderr or _log
    except OSError:
        sys.stdout = sys.stdout or open(os.devnull, "w")
        sys.stderr = sys.stderr or open(os.devnull, "w")

# 출력 창의 글자표가 한글을 못 쓰는 경우에도 멈추지 않게 한다
for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass


def cli():
    ap = argparse.ArgumentParser(description="코인 차트 분석 쇼츠 자동화")
    ap.add_argument("--symbol", help="코인 심볼 (예: BTC, ETH). 쉼표로 여러 개")
    ap.add_argument("--upload", action="store_true", help="만든 뒤 설정에서 켠 곳에 올리기(확인 질문 있음)")
    ap.add_argument("--yes", action="store_true", help="올리기 확인 질문 없이 바로 올리기")
    ap.add_argument("--offline", help="(시험용) 시세 파일 폴더")
    a = ap.parse_args()
    if not a.symbol:
        from coinshorts.gui import main
        main()
        return
    from coinshorts import pipeline, uploaders
    from coinshorts.config import load_settings
    s = load_settings()
    for sym in [x.strip() for x in a.symbol.split(",") if x.strip()]:
        meta = pipeline.make_short(sym, s, offline_dir=a.offline)
        if a.upload:
            if not a.yes:
                print(f"\n제목: {meta['title']}\n영상: {meta['video']}")
                if input("이 영상을 올릴까요? (y/n) ").strip().lower() not in ("y", "yes", "ㅇ"):
                    print("올리지 않았습니다.")
                    continue
            print(uploaders.upload_all(meta, s))


if __name__ == "__main__":
    cli()
