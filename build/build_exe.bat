@echo off
chcp 65001 >nul
rem 윈도우 PC에서 exe 를 다시 만드는 스크립트 (저장소 맨 위 폴더에서 build\build_exe.bat 실행)
cd /d "%~dp0\.."
if not exist ".venv\Scripts\python.exe" (
  echo 파이썬 가상환경을 만드는 중...
  py -3.11 -m venv .venv || python -m venv .venv
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt pyinstaller
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --windowed --name CoinShorts --icon build\icon.ico ^
  --distpath dist --workpath build\work ^
  --add-data "fonts;fonts" --collect-all edge_tts --collect-all imageio_ffmpeg --collect-data googleapiclient ^
  --hidden-import pyttsx3.drivers.sapi5 --hidden-import comtypes.stream ^
  --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes ^
  --exclude-module tkinter --exclude-module matplotlib main.py
if errorlevel 1 (
  echo 만들기 실패. 위 메시지를 확인하세요.
  pause
  exit /b 1
)
xcopy /e /i /y 설명서 dist\CoinShorts\설명서 >nul
copy /y 사용법.md dist\CoinShorts\사용법.txt >nul
echo.
echo 완성: dist\CoinShorts\CoinShorts.exe  (CoinShorts 폴더째로 옮겨 쓰세요)
pause
