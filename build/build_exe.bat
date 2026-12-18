@echo off
chcp 65001 >nul
rem 윈도우 PC에서 exe 를 다시 만드는 스크립트 (build\build_exe.bat 더블클릭 또는 실행, 창 없이 돌릴 때는 nopause 인수)
rem 한글 폴더 그대로 빌드하면 PyInstaller 가 Qt 경로를 ?? 로 읽어 실패한다.
rem 그래서 빈 드라이브 글자(subst)로 저장소를 영문 경로처럼 붙여서 빌드한다.
setlocal
for %%I in ("%~dp0..") do set "REPO=%%~fI"
set "DRV="
for %%D in (W V U T S R Q P) do if not defined DRV if not exist %%D:\ set "DRV=%%D:"
if not defined DRV (echo 빈 드라이브 글자가 없습니다. & goto :fail)
subst %DRV% "%REPO%" || (echo 드라이브 연결^(subst^) 실패 & goto :fail)
pushd %DRV%\
set "WORK=%TEMP%\coinshorts-build-work"

if not exist ".venv\Scripts\python.exe" (
  echo 파이썬 가상환경을 만드는 중...
  py -3.11 -m venv .venv || python -m venv .venv
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt pyinstaller || goto :fail_pop

rem onnxruntime(나미 음성)은 분석 단계에서 불러오면 PyInstaller 가 죽으므로 폴더째 넣는다.
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --windowed --name CoinShorts --icon "%DRV%\build\icon.ico" ^
  --distpath dist --workpath "%WORK%" --specpath "%WORK%" ^
  --add-data "%DRV%\fonts;fonts" ^
  --add-data "%DRV%\.venv\Lib\site-packages\onnxruntime;onnxruntime" --exclude-module onnxruntime ^
  --collect-all edge_tts --collect-all imageio_ffmpeg --collect-data googleapiclient ^
  --hidden-import pyttsx3.drivers.sapi5 --hidden-import comtypes.stream ^
  --hidden-import win32com.client --hidden-import pythoncom --hidden-import pywintypes ^
  --exclude-module tkinter --exclude-module matplotlib main.py
if errorlevel 1 goto :fail_pop

rem PyQt5 가 넣는 VC 런타임(14.26)은 onnxruntime 1.2x+ 에 너무 오래돼 음성 만들 때 프로그램이 죽는다.
rem 이 PC 의 최신 런타임으로 바꿔 넣는다(마이크로소프트 재배포 허용 파일).
for %%N in (msvcp140.dll msvcp140_1.dll vcruntime140.dll vcruntime140_1.dll) do (
  if exist "%SystemRoot%\System32\%%N" (
    copy /y "%SystemRoot%\System32\%%N" "dist\CoinShorts\_internal\%%N" >nul
    if exist "dist\CoinShorts\_internal\PyQt5\Qt5\bin\%%N" copy /y "%SystemRoot%\System32\%%N" "dist\CoinShorts\_internal\PyQt5\Qt5\bin\%%N" >nul
  ) else (
    echo 경고: %%N 이 이 PC 에 없습니다. Visual C++ 재배포 패키지를 설치한 뒤 다시 만드세요.
  )
)

xcopy /e /i /y 설명서 dist\CoinShorts\설명서 >nul
copy /y 사용법.md dist\CoinShorts\사용법.txt >nul
rmdir /s /q "%WORK%" 2>nul
popd
subst %DRV% /d
echo.
echo 완성: dist\CoinShorts\CoinShorts.exe  (CoinShorts 폴더째로 옮겨 쓰세요)
if /i not "%~1"=="nopause" pause
exit /b 0

:fail_pop
popd
subst %DRV% /d
:fail
echo 만들기 실패. 위 메시지를 확인하세요.
if /i not "%~1"=="nopause" pause
exit /b 1
