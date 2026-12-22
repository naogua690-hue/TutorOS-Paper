"""Create the desktop shortcut `TutorOS Paper.lnk` pointing to the main checkout.

Never modifies or deletes existing `TutorOS.lnk` or `TutorOS 空白体验版.lnk`.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

MAIN_REPO = Path(__file__).resolve().parents[1]
SHORTCUT_PATH = Path.home() / "Desktop" / "TutorOS Paper.lnk"


def _resolve_pythonw() -> Path:
    env_py = os.environ.get("TUTOROS_PAPER_PYTHONW", "").strip()
    candidates = [
        Path(env_py).expanduser() if env_py else None,
        MAIN_REPO / ".venv" / "Scripts" / "pythonw.exe",
        Path(sys.executable).with_name("pythonw.exe"),
        Path(sys.executable),
    ]
    for cand in candidates:
        if cand and cand.is_file():
            return cand
    return Path(sys.executable)


TARGET_PATH = _resolve_pythonw()
ARGUMENTS = f'"{MAIN_REPO / "launch_paper.pyw"}"'
ICON_LOCATION = f"{MAIN_REPO / 'assets' / 'tutoros-paper-v3.ico'},0"
DESCRIPTION = "TutorOS Paper 备课手记"


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def create_shortcut() -> None:
    if not TARGET_PATH.is_file():
        raise FileNotFoundError(f"pythonw.exe not found: {TARGET_PATH}")

    # Refuse to touch unrelated shortcuts even if edited later.
    if SHORTCUT_PATH.name != "TutorOS Paper.lnk":
        raise ValueError(f"Refusing to write unexpected shortcut name: {SHORTCUT_PATH.name}")

    SHORTCUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    import shutil
    shutil.copyfile(MAIN_REPO/"assets"/"tutoros-paper.ico", MAIN_REPO/"assets"/"tutoros-paper-v3.ico")
    ps_script = "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            "$ws = New-Object -ComObject WScript.Shell",
            f"$sc = $ws.CreateShortcut({_ps_quote(str(SHORTCUT_PATH))})",
            f"$sc.TargetPath = {_ps_quote(str(TARGET_PATH))}",
            f"$sc.Arguments = {_ps_quote(ARGUMENTS)}",
            f"$sc.WorkingDirectory = {_ps_quote(str(MAIN_REPO))}",
            f"$sc.IconLocation = {_ps_quote(ICON_LOCATION)}",
            f"$sc.Description = {_ps_quote(DESCRIPTION)}",
            "$sc.Save()",
            "$chk = $ws.CreateShortcut(" + _ps_quote(str(SHORTCUT_PATH)) + ")",
            "Write-Output ('TargetPath=' + $chk.TargetPath)",
            "Write-Output ('Arguments=' + $chk.Arguments)",
            "Write-Output ('WorkingDirectory=' + $chk.WorkingDirectory)",
            "Write-Output ('IconLocation=' + $chk.IconLocation)",
        ]
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    print(f"Created shortcut: {SHORTCUT_PATH}")
    print(res.stdout.strip())
    import ctypes
    notify = ctypes.windll.shell32.SHChangeNotify
    for path in (MAIN_REPO/"assets"/"tutoros-paper-v3.ico", SHORTCUT_PATH):
        notify(0x2000, 0x5, ctypes.c_wchar_p(str(path)), None)


if __name__ == "__main__":
    create_shortcut()
