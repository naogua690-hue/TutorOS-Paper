"""Only this local Windows dialog or loopback同源配置接口 ever receives a teacher-entered key."""
import os
import subprocess
import sys
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from fastapi import HTTPException
from backend.store import default_data_dir

ROOT = Path(__file__).resolve().parents[1]


def tutor_root() -> Path:
    env = os.environ.get("TUTOROS_HOME", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return ROOT.parent / "TutorOS"


TUTOR = tutor_root()
_lock = Lock()
_PROVIDER_ORDER = ("DeepSeek", "Qwen", "Kimi", "OpenAI", "Gemini", "Ark", "Custom")


def modules():
    tutor = tutor_root()
    if not (tutor / "tutoros" / "llm.py").is_file():
        raise RuntimeError("missing tutoros")
    if str(tutor) not in sys.path:
        sys.path.append(str(tutor))
    from tutoros import local_api, llm
    return local_api, llm


def _paper_db_path() -> Path:
    return default_data_dir() / "paper"


def settings():
    api, llm = modules()
    own = api.read_credentials(_paper_db_path())
    if own:
        return own, "Paper"
    return llm.load_settings(tutor_root()), "TutorOS"


def providers_catalog() -> list[dict]:
    """Return safe, non-secret provider presets for UI and native dialog."""
    try:
        api, _ = modules()
        raw_providers = getattr(api, "PROVIDERS", {})
    except Exception:
        return [
            {
                "id": "DeepSeek",
                "name": "DeepSeek",
                "base_url": "https://api.deepseek.com",
                "key_url": "https://platform.deepseek.com/api_keys",
                "models": [
                    {"id": "deepseek-v4-flash", "name": "DeepSeek V4 Flash", "use": "日常练习和普通组卷"},
                    {"id": "deepseek-v4-pro", "name": "DeepSeek V4 Pro", "use": "理科推理强，适合复杂题目"},
                ],
            },
            {
                "id": "Custom",
                "name": "自定义兼容接口",
                "base_url": "",
                "key_url": "",
                "models": [],
            },
        ]

    ordered_keys = [k for k in _PROVIDER_ORDER if k in raw_providers] + [
        k for k in raw_providers if k not in _PROVIDER_ORDER
    ]
    out: list[dict] = []
    for key in ordered_keys:
        preset = raw_providers[key]
        out.append({
            "id": key,
            "name": preset.get("name", key),
            "base_url": preset.get("base_url", ""),
            "key_url": preset.get("key_url", ""),
            "models": [
                {"id": m.get("id", ""), "name": m.get("name", m.get("id", "")), "use": m.get("use", "")}
                for m in (preset.get("models") or [])
            ],
        })
    return out


def current_config_info() -> dict:
    """Return non-secret active AI configuration metadata. Never exposes plaintext API keys."""
    try:
        config, source = settings()
        if config:
            return {
                "available": True,
                "model": config.model,
                "provider": config.provider,
                "base_url": config.base_url,
                "source": source,
                "has_own_key": source == "Paper",
                "masked_key": config.masked_key,
            }
        return {"available": False, "reason": "missing", "has_own_key": False}
    except Exception:
        return {"available": False, "reason": "configuration", "has_own_key": False}


def _resolve_clean_base_url(api, provider: str, base_url: str) -> str:
    raw_url = (base_url or "").strip()
    preset = getattr(api, "PROVIDERS", {}).get(provider) or {}
    if not raw_url:
        raw_url = (preset.get("base_url") or "").strip()
    if not raw_url:
        raise ValueError("请填写接口地址（以 https:// 或 http:// 开头）。")
    return api.normalize_base_url(raw_url)


def save_settings(
    *,
    provider: str = "DeepSeek",
    base_url: str = "",
    model: str = "",
    api_key: str | None = None,
) -> dict:
    """Validate and store encrypted AI settings exclusively under Paper data dir.

    Never modifies TutorOS config files. If api_key is blank, reuses the existing
    Paper or TutorOS key so teachers can switch models/endpoints smoothly.
    """
    api, llm = modules()
    providers = getattr(api, "PROVIDERS", {})
    prov = (provider or "").strip() or "DeepSeek"
    if prov not in providers:
        prov = "Custom"

    clean_url = _resolve_clean_base_url(api, prov, base_url)
    preset = providers.get(prov) or {}
    preset_models = preset.get("models") or []
    clean_model = (model or "").strip()
    if not clean_model and preset_models:
        clean_model = str(preset_models[0].get("id") or "").strip()
    if not clean_model or any(ord(ch) < 33 or ord(ch) > 126 for ch in clean_model):
        raise ValueError("请填写有效的模型名称（不含空格或换行）。")

    key = (api_key or "").strip()
    if not key:
        existing, _ = settings()
        if existing and existing.api_key:
            key = existing.api_key
        else:
            raise ValueError("请先填写 API Key。")
    elif any(not 33 <= ord(ch) <= 126 for ch in key):
        raise ValueError("API Key 格式有误，请复制完整的密钥。")

    # If user overrides a preset's base URL with a custom proxy/compatible host, mark as Custom
    # so provider-specific parameters (like DeepSeek thinking) are not sent unexpectedly.
    preset_url = (preset.get("base_url") or "").rstrip("/")
    effective_provider = prov
    if prov != "Custom" and preset_url and clean_url.rstrip("/") != preset_url:
        if urlsplit(clean_url).hostname != urlsplit(preset_url).hostname:
            effective_provider = "Custom"

    directory = default_data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    llm_settings = llm.LLMSettings(
        api_key=key,
        base_url=clean_url,
        model=clean_model,
        review_model=clean_model,
        provider=effective_provider,
    )
    api.save_configuration(_paper_db_path(), api.APIConfiguration(llm_settings))
    return current_config_info()


def reset_to_tutoros() -> dict:
    """Remove Paper's own encrypted config so Paper falls back to TutorOS config."""
    api, _ = modules()
    path = api.credential_path(_paper_db_path())
    try:
        path.unlink(missing_ok=True)
    except OSError:
        raise ValueError("无法移除 Paper 自定义配置，请检查目录权限。") from None
    return current_config_info()


def configure():
    if sys.platform != "win32" or not (tutor_root() / "tutoros" / "llm.py").is_file():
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
        return {"saved": result.returncode == 0}
    except (OSError, subprocess.TimeoutExpired):
        raise HTTPException(503, "本机设置没有完成，请重试。") from None
    finally:
        _lock.release()


def save_key(value):
    return save_settings(provider="DeepSeek", api_key=value)


def main():
    import tkinter as tk
    from tkinter import messagebox, ttk

    catalog = providers_catalog()
    by_name = {item["name"]: item for item in catalog}
    by_id = {item["id"]: item for item in catalog}
    info = current_config_info()

    window = tk.Tk()
    window.title("TutorOS Paper · 本机出题设置")
    window.iconbitmap(str(ROOT / "assets" / "tutoros-paper.ico"))
    window.configure(bg="#fff9e6", padx=25, pady=20)
    window.resizable(False, False)
    window.option_add("*Font", ("Microsoft YaHei UI", 10))
    saved = False

    tk.Label(window, text="连接出题 AI（支持自定义兼容接口）", font=("Microsoft YaHei UI", 14, "bold"),
             bg="#fff9e6", fg="#164a3d").grid(row=0, column=0, columnspan=2, sticky="w")
    tk.Label(window, text="配置经 Windows 加密后仅供当前账户的 Paper 使用，不会改动 TutorOS。",
             justify="left", bg="#fff9e6", fg="#5c533c").grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 12))

    initial_id = info.get("provider") if info.get("provider") in by_id else (catalog[0]["id"] if catalog else "DeepSeek")
    initial_preset = by_id.get(initial_id, {"name": "DeepSeek", "base_url": "https://api.deepseek.com", "models": []})

    provider_var = tk.StringVar(value=initial_preset["name"])
    url_var = tk.StringVar(value=info.get("base_url") or initial_preset.get("base_url", ""))
    default_model = (initial_preset["models"][0]["id"] if initial_preset.get("models") else "")
    model_var = tk.StringVar(value=info.get("model") or default_model)
    key_var = tk.StringVar(value="")

    tk.Label(window, text="服务商预设", bg="#fff9e6").grid(row=2, column=0, sticky="w", pady=4)
    provider_box = ttk.Combobox(window, textvariable=provider_var, values=[p["name"] for p in catalog],
                                state="readonly", width=40)
    provider_box.grid(row=2, column=1, sticky="ew", pady=4)

    tk.Label(window, text="接口地址", bg="#fff9e6").grid(row=3, column=0, sticky="w", pady=4)
    url_entry = tk.Entry(window, textvariable=url_var, width=44)
    url_entry.grid(row=3, column=1, sticky="ew", ipady=3, pady=4)

    tk.Label(window, text="模型名称", bg="#fff9e6").grid(row=4, column=0, sticky="w", pady=4)
    model_box = ttk.Combobox(window, textvariable=model_var,
                             values=[m["id"] for m in initial_preset.get("models", [])], width=40)
    model_box.grid(row=4, column=1, sticky="ew", pady=4)

    key_label = "API Key（留空沿用）" if info.get("available") else "API Key"
    tk.Label(window, text=key_label, bg="#fff9e6").grid(row=5, column=0, sticky="w", pady=4)
    key_entry = tk.Entry(window, textvariable=key_var, show="●", width=44)
    key_entry.grid(row=5, column=1, sticky="ew", ipady=3, pady=4)

    hint = f"当前密钥：{info.get('source', '')} · {info.get('masked_key', '')}" if info.get("available") else "保存不扣费，实际出题按用量计费。"
    tk.Label(window, text=hint, bg="#fff9e6", fg="#6b6248", font=("Microsoft YaHei UI", 9)).grid(
        row=6, column=0, columnspan=2, sticky="w", pady=(2, 12))

    def on_provider_change(_event=None):
        preset = by_name.get(provider_var.get())
        if not preset:
            return
        if preset.get("base_url"):
            url_var.set(preset["base_url"])
        models = [m["id"] for m in preset.get("models", [])]
        model_box["values"] = models
        if models:
            model_var.set(models[0])

    provider_box.bind("<<ComboboxSelected>>", on_provider_change)

    def do_save():
        nonlocal saved
        preset = by_name.get(provider_var.get()) or {}
        try:
            save_settings(
                provider=preset.get("id", "Custom"),
                base_url=url_var.get(),
                model=model_var.get(),
                api_key=key_var.get() or None,
            )
        except Exception as exc:
            messagebox.showerror("未能保存", str(exc) or "请检查本机配置目录。", parent=window)
            return
        saved = True
        window.destroy()

    def do_reset():
        nonlocal saved
        try:
            reset_to_tutoros()
        except Exception as exc:
            messagebox.showerror("未能恢复", str(exc), parent=window)
            return
        saved = True
        window.destroy()

    btn_frame = tk.Frame(window, bg="#fff9e6")
    btn_frame.grid(row=7, column=0, columnspan=2, sticky="ew", pady=(6, 0))
    tk.Button(btn_frame, text="取消", command=window.destroy).pack(side="left")
    if info.get("has_own_key"):
        tk.Button(btn_frame, text="恢复沿用 TutorOS", command=do_reset).pack(side="left", padx=8)
    tk.Button(btn_frame, text="加密保存", command=do_save, bg="#164a3d", fg="white", padx=12).pack(side="right")

    window.attributes("-topmost", True)
    key_entry.focus_force()
    window.mainloop()
    return 0 if saved else 2


if __name__ == "__main__":
    raise SystemExit(main())
