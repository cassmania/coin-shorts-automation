import os
import shutil


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg
        p = imageio_ffmpeg.get_ffmpeg_exe()
        if p and os.path.exists(p):
            return p
    except Exception:  # noqa: BLE001
        pass
    p = shutil.which("ffmpeg")
    if p:
        return p
    raise RuntimeError("ffmpeg 를 찾지 못했습니다. 프로그램 폴더의 _internal 폴더가 있는지 확인하거나 압축을 다시 풀어 주세요.")
