"""Silent Windows desktop launcher for TutorOS Paper (loopback port 18799 only).

Uses dynamic ROOT = Path(__file__).resolve().parent so it works identically
inside git worktrees and in the main TutorOS-Paper checkout.
"""
from __future__ import annotations

import argparse
import json
import ctypes
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path

HOST = "127.0.0.1"
PORT = 18799
URL = f"http://{HOST}:{PORT}/"
HEALTH_URL = f"http://{HOST}:{PORT}/api/health"
READY_TIMEOUT_SEC = 12.0
POLL_INTERVAL_SEC = 0.2

ROOT = Path(__file__).resolve().parent


def _candidate_pythons() -> list[Path]:
    candidates: list[Path] = []
    env_py = os.environ.get("TUTOROS_PAPER_PYTHON", "").strip()
    if env_py:
        candidates.append(Path(env_py).expanduser())
    candidates.extend([
        ROOT / ".venv" / "Scripts" / "python.exe",
        ROOT / ".venv" / "bin" / "python",
    ])
    return candidates

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    Path(os.environ.get("LOCALAPPDATA", "")) / r"Microsoft\Edge\Application\msedge.exe",
)

# Direct loopback opener that bypasses system/environment HTTP proxies
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _log_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
    path = base / "TutorOS-Paper"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_log(message: str) -> Path:
    log_path = _log_dir() / "launcher.log"
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"[{ts}] {message}\n")
    return log_path


def _show_error(title: str, message: str, *, silent: bool = False) -> None:
    log_path = _write_log(f"ERROR: {title} - {message}")
    if sys.stderr is not None:
        try:
            sys.stderr.write(f"{title}: {message}\n(日志: {log_path})\n")
            sys.stderr.flush()
        except Exception:
            pass
    if not silent and os.name == "nt":
        try:
            ctypes.windll.user32.MessageBoxW(
                None,
                f"{message}\n\n日志文件：{log_path}",
                title,
                0x10,  # MB_ICONERROR
            )
        except Exception:
            pass


def _is_healthy(timeout: float = 0.8) -> bool:
    try:
        with _LOCAL_OPENER.open(HEALTH_URL, timeout=timeout) as resp:
            status = json.load(resp)
            if status.get("service") != "tutoros-paper":
                raise RuntimeError("本机 18799 端口被其他服务占用。")
            if status.get("paper_api") != 4:
                raise RuntimeError("检测到旧版 Paper 服务。请先保存试卷，重启电脑后再打开 Paper。")
            return resp.status == 200 and status.get("ok") is True
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False


def _resolve_python() -> Path:
    for candidate in _candidate_pythons():
        if candidate.is_file():
            return candidate
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        sibling = exe.with_name("python.exe")
        if sibling.is_file():
            return sibling
    return exe


def _tail_text(path: Path, max_chars: int = 800) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        if len(text) > max_chars:
            return "..." + text[-max_chars:]
        return text
    except OSError:
        return ""


def _start_backend() -> tuple[subprocess.Popen[bytes], Path]:
    python_exe = _resolve_python()
    if not python_exe.is_file():
        raise FileNotFoundError(f"未找到 Python 解释器：{python_exe}")

    backend_log = _log_dir() / "backend-18799.log"
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    env["no_proxy"] = "127.0.0.1,localhost"

    # Use CREATE_NO_WINDOW without DETACHED_PROCESS (Win32 ignores CREATE_NO_WINDOW
    # if combined with DETACHED_PROCESS), and always bind stdin/stdout/stderr to
    # valid handles so uvicorn never crashes on sys.stderr is None under pythonw.
    creationflags = 0
    if os.name == "nt":
        creationflags = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )

    cmd = [
        str(python_exe),
        "-m",
        "uvicorn",
        "backend.main:app",
        "--host",
        HOST,
        "--port",
        str(PORT),
        "--no-use-colors",
    ]
    _write_log(f"Starting backend: cwd={ROOT} cmd={' '.join(cmd)}")

    log_fh = backend_log.open("ab")
    try:
        header = f"\n--- launch {datetime.now().isoformat(timespec='seconds')} root={ROOT} ---\n"
        log_fh.write(header.encode("utf-8"))
        log_fh.flush()
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=log_fh,
            stderr=log_fh,
            env=env,
            close_fds=True,
            creationflags=creationflags,
        )
    finally:
        # Child inherits its own duplicated handle; close parent handle cleanly.
        log_fh.close()
    return proc, backend_log


def _wait_until_ready(proc: subprocess.Popen[bytes], backend_log: Path) -> None:
    deadline = time.monotonic() + READY_TIMEOUT_SEC
    while time.monotonic() < deadline:
        if _is_healthy():
            _write_log(f"Backend ready on {URL} (pid={proc.pid})")
            return
        exit_code = proc.poll()
        if exit_code is not None:
            detail = _tail_text(backend_log)
            msg = f"TutorOS Paper 后端启动后立即退出（退出码 {exit_code}）。"
            if detail:
                msg += f"\n\n日志片段：\n{detail}"
            raise RuntimeError(msg)
        time.sleep(POLL_INTERVAL_SEC)

    detail = _tail_text(backend_log)
    msg = f"等待 {HEALTH_URL} 就绪超时（{READY_TIMEOUT_SEC:.0f} 秒）。"
    if detail:
        msg += f"\n\n日志片段：\n{detail}"
    raise TimeoutError(msg)


def _open_app_window() -> None:
    for candidate in EDGE_CANDIDATES:
        if candidate.is_file():
            try:
                subprocess.Popen(
                    [str(candidate), f"--app={URL}"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    close_fds=True,
                )
                _write_log(f"Opened Edge app window: {candidate} --app={URL}")
                return
            except OSError as exc:
                _write_log(f"Edge launch failed ({candidate}): {exc}")
    _write_log(f"Edge not found, falling back to default browser: {URL}")
    webbrowser.open(URL)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TutorOS Paper silent launcher")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Ensure backend is running on 127.0.0.1:18799 without opening a browser window.",
    )
    args = parser.parse_args(argv)

    try:
        if _is_healthy():
            _write_log(f"Reusing already running backend on {URL}")
        else:
            proc, backend_log = _start_backend()
            _wait_until_ready(proc, backend_log)
    except Exception as exc:
        _show_error("TutorOS Paper 启动失败", str(exc), silent=args.no_browser)
        return 1

    if not args.no_browser:
        _open_app_window()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
