#!/bin/bash
# 리눅스(클라우드)에서 Wine 으로 윈도우 exe 만들기
# 준비: wine64, xvfb, 윈도우용 CPython 3.11 (python-build-standalone) 을 /opt/winpy/python 에 풀어 둠,
#       pip download --platform win_amd64 --python-version 3.11 --only-binary=:all: 로 받은 휠을
#       Wine 파이썬에 설치 (numpy 는 1.26.x: 2.x 는 Wine 9 에서 빌드 중 멈춤)
# 주의: Wine 에서 파이썬 출력은 파일로 바로 넘기지 말고 | cat 을 거칠 것 (표준 입출력 오류)
set -e
cd "$(dirname "$0")/.."
mkdir -p /run/user/0 && chmod 700 /run/user/0
export LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONIOENCODING=utf-8 XDG_RUNTIME_DIR=/run/user/0
export WINEPREFIX=${WINEPREFIX:-/opt/wp} WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=;winedbg.exe=d"
WINPY=${WINPY:-/opt/winpy/python/python.exe}
xvfb-run -a wine64 "$WINPY" -m PyInstaller --noconfirm --windowed --name CoinShorts --icon build/icon.ico \
  --distpath dist --workpath build/work \
  --add-data "fonts;fonts" --collect-all edge_tts --collect-all imageio_ffmpeg --collect-data googleapiclient \
  --hidden-import pyttsx3.drivers.sapi5 --hidden-import comtypes.stream \
  --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes \
  --exclude-module tkinter --exclude-module matplotlib main.py < /dev/null 2>&1 | cat
wineserver -k || true
echo "완성: dist/CoinShorts/CoinShorts.exe"
