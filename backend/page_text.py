"""Local OCR for teacher-selected screenshots. No files or network calls."""
import base64
import io
import re
import subprocess
import sys
from pathlib import Path
from threading import Lock

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

_lock = Lock()


def read_image(raw: bytes) -> str:
    if not sys.platform.startswith("win"):
        raise HTTPException(503, "此设备没有 Windows 识图服务，可对照图片填写原题。")
    if not raw or len(raw) > 8 * 1024 * 1024:
        raise HTTPException(413, "请截取题目所在区域，单张不超过 8 MB。")
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "正在识别另一张图片，请稍后再试。")
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as image:
            w, h = image.size
            if w*h > 16000000:
                raise HTTPException(413, "图片太大，请只截取需要的题目。")
            scale = min(2, 3000/max(w,h))
            buffer = io.BytesIO()
            image.convert("RGB").resize((max(1,int(w*scale)), max(1,int(h*scale)))).save(buffer, "PNG")
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(Path(__file__).with_name("read_page.ps1"))],
            input=base64.b64encode(buffer.getvalue()), capture_output=True, timeout=25,
            creationflags=subprocess.CREATE_NO_WINDOW, check=True)
        text = result.stdout.decode("utf-8").strip()
        return re.sub(r"(?<=[\u3400-\u9fff]) +(?=[\u3400-\u9fff，。？！])", "", text)
    except (Image.DecompressionBombError, UnidentifiedImageError, ValueError):
        raise HTTPException(422, "无法读取图片，请换用 PNG 或 JPEG 截图。") from None
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(503, "本机识图未完成，请检查 Windows 语言包或对照图片填写。") from None
    finally:
        _lock.release()
