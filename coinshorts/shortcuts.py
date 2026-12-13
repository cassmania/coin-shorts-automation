"""바탕화면·시작 메뉴 바로가기.

exe 로 실행할 때마다 바로가기가 '지금 실행 중인 exe' 를 가리키도록 새로 맞춘다.
그래서 새 버전 폴더에서 실행해도 바로가기가 자동으로 새 exe 로 바뀐다.
설정 파일의 "make_shortcuts": false 로 끌 수 있다.
"""
import os
import sys

NAME = "코인 쇼츠 자동화"


def _known_folder(guid: str) -> str:
    """윈도우가 아는 폴더 경로(원드라이브로 옮긴 바탕화면도 정확히 찾음)."""
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    h = guid.strip("{}").split("-")
    g = GUID(int(h[0], 16), int(h[1], 16), int(h[2], 16),
             (ctypes.c_ubyte * 8)(*bytes.fromhex(h[3] + h[4])))
    out = ctypes.c_wchar_p()
    if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) != 0:
        return ""
    path = out.value or ""
    ctypes.windll.ole32.CoTaskMemFree(out)
    return path


def _folders(shell):
    appdata = os.environ.get("APPDATA", "")
    home = os.environ.get("USERPROFILE", "")
    plan = [  # (알려진 폴더 ID, WScript 이름, 마지막 대안)
        ("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}", "Desktop", os.path.join(home, "Desktop")),
        ("{A77F5D77-2E2B-44C3-A6A2-ABA601054A51}", "Programs",
         os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs")),
    ]
    out = []
    for guid, key, fallback in plan:
        p = ""
        try:
            p = _known_folder(guid)
        except Exception:  # noqa: BLE001
            pass
        if not p:
            try:
                p = shell.SpecialFolders(key)
            except Exception:  # noqa: BLE001
                p = ""
        p = p or fallback
        if p:
            os.makedirs(p, exist_ok=True)
            out.append(p)
    return out


def _get(sc, name) -> str:
    try:
        return str(getattr(sc, name) or "")
    except Exception:  # noqa: BLE001
        return ""   # 읽을 수 없으면 새로 쓰게 한다


def ensure(log=print) -> list[str]:
    """바로가기를 만들거나 고친다. 바꾼 바로가기 경로 목록을 돌려준다."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return []
    exe = os.path.abspath(sys.executable)
    folder = os.path.dirname(exe)
    changed = []
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        shell = win32com.client.Dispatch("WScript.Shell")
        want = {"TargetPath": exe, "WorkingDirectory": folder, "IconLocation": f"{exe},0"}
        for d in _folders(shell):
            lnk = os.path.join(d, NAME + ".lnk")
            try:
                sc = shell.CreateShortcut(lnk)
                if os.path.exists(lnk) and all(
                        os.path.normcase(_get(sc, k)) == os.path.normcase(v) for k, v in want.items()):
                    continue   # 이미 지금 exe 를 가리킴
                for k, v in want.items():
                    setattr(sc, k, v)
                sc.Description = "코인 차트 분석 쇼츠 자동화"
                sc.Save()
                changed.append(lnk)
            except Exception as e:  # noqa: BLE001
                log(f"바로가기를 만들지 못했습니다({lnk}): {e}")
    except Exception as e:  # noqa: BLE001
        log(f"바로가기를 만들지 못했습니다: {e}")
    return changed
