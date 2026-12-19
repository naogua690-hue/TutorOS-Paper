"""Only this local Windows dialog ever receives a teacher-entered key."""
import subprocess
import sys
from pathlib import Path
from threading import Lock

from fastapi import HTTPException
from backend.store import default_data_dir

ROOT = Path(__file__).resolve().parents[1]
TUTOR = ROOT.parent / "TutorOS"
_lock = Lock()


def modules():
    if not (TUTOR / "tutoros" / "llm.py").is_file():
        raise RuntimeError("missing tutoros")
    if str(TUTOR) not in sys.path:
        sys.path.append(str(TUTOR))
    from tutoros import local_api, llm
    return local_api, llm


def settings():
    api, llm = modules()
    own = api.read_credentials(default_data_dir() / "paper")
    if own:
        return own, "Paper"
    return llm.load_settings(TUTOR), "TutorOS"


def configure():
    if sys.platform != "win32" or not (TUTOR / "tutoros" / "llm.py").is_file():
        raise HTTPException(503, "请在已安装 TutorOS 的 Windows 电脑上连接。")
    if not _lock.acquire(False):
        raise HTTPException(409, "请先完成已打开的设置窗口。")
    try:
        exe = Path(sys.executable).with_name("pythonw.exe")
        result = subprocess.run([str(exe), "-B", "-m", "backend.setup_ai"], cwd=ROOT,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=600)
        if result.returncode not in (0, 2):
            raise HTTPException(503, "无法打开本机设置，请检查 TutorOS 安装。")
        return {"saved":result.returncode == 0}
    except (OSError, subprocess.TimeoutExpired):
        raise HTTPException(503, "本机设置没有完成，请重试。") from None
    finally:
        _lock.release()


def save_key(value):
    api, llm = modules()
    directory = default_data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    api.save_configuration(directory / "paper", api.APIConfiguration(llm.LLMSettings(api_key=value)))


def main():
    import tkinter as tk
    from tkinter import messagebox
    window = tk.Tk()
    window.title("TutorOS Paper · 本机出题")
    window.iconbitmap(str(ROOT / "assets" / "tutoros-paper.ico"))
    window.configure(bg="#fff9e6", padx=25, pady=22)
    window.resizable(False, False)
    window.option_add("*Font", ("Microsoft YaHei UI", 11))
    saved = False
    tk.Label(window,text="在这台电脑上连接 DeepSeek", font=("Microsoft YaHei UI",15,"bold"),
             bg="#fff9e6",fg="#164a3d").pack(anchor="w")
    tk.Label(window,text="粘贴你的 API Key。只保存在当前 Windows 账户，\n不会改动 TutorOS 的配置。实际出题按用量计费。",
             justify="left",bg="#fff9e6").pack(anchor="w",pady=12)
    entry=tk.Entry(window,show="●",width=46)
    entry.pack(ipady=6)
    def save():
        nonlocal saved
        key=entry.get().strip()
        if len(key)<12 or not key.isascii() or any(x.isspace() for x in key):
            messagebox.showwarning("请核对", "请粘贴完整的 DeepSeek API Key。",parent=window)
            return
        try:
            save_key(key)
        except Exception:
            messagebox.showerror("未能保存","请检查本机配置目录。",parent=window)
            return
        saved=True
        window.destroy()
    tk.Button(window,text="加密保存",command=save,bg="#164a3d",fg="white").pack(side="right",pady=(16,0))
    tk.Button(window,text="取消",command=window.destroy).pack(side="left",pady=(16,0))
    window.attributes("-topmost",True)
    entry.focus_force()
    window.mainloop()
    return 0 if saved else 2


if __name__=="__main__":
    raise SystemExit(main())
