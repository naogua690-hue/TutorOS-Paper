"""Standalone OpenAI-compatible LLM client and local encrypted credential store for TutorOS Paper.

Zero dependency on external repositories. Credentials are stored locally only:
- Windows: encrypted with Windows DPAPI (CryptProtectData, scoped to current user).
- macOS / Linux: stored in a user-only (0600) JSON file or read from environment variables.
"""
from __future__ import annotations

import ctypes as c
from dataclasses import asdict, dataclass
from http.client import HTTPException, IncompleteRead
import json
import os
from pathlib import Path
import socket
from tempfile import NamedTemporaryFile
import ipaddress
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-v4-flash"
PRO_MODEL = "deepseek-v4-pro"
DEFAULT_MAX_TOKENS = 8192
DEFAULT_TIMEOUT = 300


class LLMError(Exception):
    """User-facing Chinese error message; never includes API keys or student content."""


def _preset(name: str, base_url: str, catalog: str, key_url: str, models: list[tuple[str, str, str, bool]]) -> dict:
    return {
        "name": name,
        "base_url": base_url,
        "catalog": catalog,
        "key_url": key_url,
        "models": [
            {"id": ident, "name": label, "use": purpose, "vision": vision}
            for ident, label, purpose, vision in models
        ],
    }


PROVIDERS: dict[str, dict] = {
    "DeepSeek": _preset(
        "DeepSeek",
        "https://api.deepseek.com",
        "https://api-docs.deepseek.com/zh-cn/quick_start/pricing",
        "https://platform.deepseek.com/api_keys",
        [
            ("deepseek-v4-flash", "DeepSeek V4 Flash", "日常练习和普通组卷", False),
            (PRO_MODEL, "DeepSeek V4 Pro", "理科推理强，适合复杂题目", False),
            ("deepseek-chat", "DeepSeek Chat", "通用对话与组卷", False),
            ("deepseek-reasoner", "DeepSeek Reasoner", "深度推理与理科压轴题", False),
        ],
    ),
    "Qwen": _preset(
        "通义千问（阿里云百炼）",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "https://help.aliyun.com/zh/model-studio/models",
        "https://help.aliyun.com/zh/model-studio/get-api-key",
        [
            ("qwen3.6-plus", "千问 3.6 Plus", "试卷识图、长文与备课", True),
            ("qwen-plus", "千问 Plus", "日常备课与文本分析", False),
        ],
    ),
    "Kimi": _preset(
        "Kimi（月之暗面）",
        "https://api.moonshot.cn/v1",
        "https://platform.kimi.com/docs",
        "https://platform.kimi.com/console/api-keys",
        [
            ("kimi-k2.5", "Kimi K2.5", "长文、试卷识图与分析", True),
            ("moonshot-v1-128k", "Moonshot V1 128K", "长篇阅读和材料整理", False),
        ],
    ),
    "Ark": _preset(
        "火山方舟（豆包）",
        "https://ark.cn-beijing.volces.com/api/v3",
        "https://console.volcengine.com/ark/region:cn-beijing/docs/model-list",
        "https://console.volcengine.com/ark/region:cn-beijing/apiKey",
        [
            ("doubao-seed-2-0-lite-260428", "豆包 Seed 2.0 Lite", "试卷识图与日常备课", True),
            ("doubao-seed-2-1-pro-260915", "豆包 Seed 2.1 Pro", "复杂图表与题目分析", True),
        ],
    ),
    "OpenAI": _preset(
        "OpenAI",
        "https://api.openai.com/v1",
        "https://developers.openai.com/api/docs/models",
        "https://platform.openai.com/api-keys",
        [
            ("gpt-6-luna", "GPT-6 Luna", "日常备课与试卷识图", True),
            ("gpt-6.2-sol", "GPT-6.2 Sol", "复杂题目与图文分析", True),
        ],
    ),
    "Gemini": _preset(
        "Google Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "https://aistudio.google.com/docs/models",
        "https://aistudio.google.com/apikey",
        [
            ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "日常备课与试卷识图", True),
            ("gemini-4-hydrogen", "Gemini 4 Hydrogen", "复杂图文与题目分析", True),
        ],
    ),
    "Custom": _preset("自定义兼容接口", "", "", "", []),
}


@dataclass(frozen=True)
class LLMSettings:
    api_key: str
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    review_model: str = DEFAULT_MODEL
    max_tokens: int = DEFAULT_MAX_TOKENS
    timeout: int = DEFAULT_TIMEOUT
    provider: str = "DeepSeek"
    use_vision_model: bool = False

    @property
    def masked_key(self) -> str:
        return "已设置" if self.api_key else ""


@dataclass(frozen=True)
class LLMReply:
    content: str
    finish_reason: str
    prompt_tokens: int
    completion_tokens: int
    usage_known: bool = True
    request_number: int | None = None
    served_model: str | None = None
    total_tokens: int | None = None
    reasoning_chars: int = 0


@dataclass(frozen=True)
class APIConfiguration:
    text: LLMSettings
    vision: LLMSettings | None = None

    def for_slot(self, slot: str = "text") -> LLMSettings:
        return (self.vision or self.text) if slot == "vision" else self.text


def _local_http_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return addr.is_loopback or any(addr in ipaddress.ip_network(net) for net in (
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"
    ))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_base_url(value: str) -> str:
    url = value.strip().rstrip("/").removesuffix("/chat/completions")
    try:
        parts = urllib.parse.urlsplit(url)
        _ = parts.port
        if parts.scheme == "http" and not _local_http_host(parts.hostname or ""):
            raise ValueError
        if (
            parts.scheme in {"http", "https"}
            and parts.hostname
            and not (
                parts.username is not None
                or parts.query
                or parts.fragment
                or any(ch.isspace() for ch in url)
            )
        ):
            return url.rstrip("/")
    except ValueError:
        pass
    raise ValueError("请填写 HTTPS 地址。仅本机和私网 IP 支持 HTTP。")


def provider_settings(
    provider: str,
    key: str,
    model: str | None = None,
    *,
    base_url: str = "",
) -> LLMSettings:
    if provider not in PROVIDERS or not isinstance(key, str) or not key.strip():
        raise LLMError("请选择服务商并填写 API Key。")
    key = key.strip()
    if any(not 33 <= ord(ch) <= 126 for ch in key):
        raise ValueError("API Key 格式有误，请复制完整的密钥。")
    preset = PROVIDERS[provider]
    url = normalize_base_url(base_url) if provider == "Custom" else preset["base_url"]
    resolved_model = (model or (preset["models"][0]["id"] if preset["models"] else "")).strip()
    if not resolved_model:
        raise ValueError("请填写模型名称。")
    return LLMSettings(
        api_key=key,
        base_url=url,
        model=resolved_model,
        review_model=resolved_model,
        provider=provider,
    )


def credential_path(db_path: Path | str) -> Path:
    path = Path(db_path).resolve()
    suffix = ".api.dpapi" if os.name == "nt" else ".api.json"
    return path.with_name(path.name + suffix)


def _protect_windows(data: bytes, *, decrypt: bool = False) -> bytes:
    from ctypes import wintypes as w

    class Blob(c.Structure):
        _fields_ = [("size", w.DWORD), ("data", c.POINTER(c.c_ubyte))]

    buffer = (c.c_ubyte * len(data)).from_buffer_copy(data)
    source = Blob(len(data), buffer)
    destination = Blob()
    crypt = c.WinDLL("crypt32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes = (
        c.POINTER(Blob),
        c.c_void_p,
        c.c_void_p,
        c.c_void_p,
        c.c_void_p,
        w.DWORD,
        c.POINTER(Blob),
    )
    function.restype = w.BOOL
    if not function(c.byref(source), None, None, None, None, 1, c.byref(destination)):
        raise LLMError("Windows 无法读取或保存本机密钥，请重新保存设置。")
    try:
        return c.string_at(destination.data, destination.size)
    finally:
        free = c.WinDLL("kernel32").LocalFree
        free.argtypes = (c.c_void_p,)
        free.restype = c.c_void_p
        free(destination.data)


def _decode_record(raw: bytes) -> dict:
    payload = _protect_windows(raw, decrypt=True) if os.name == "nt" else raw
    record = json.loads(payload.decode("utf-8"))
    if not isinstance(record, dict):
        raise ValueError("invalid record")
    return record


def _encode_record(record: dict) -> bytes:
    raw = json.dumps(record, ensure_ascii=False).encode("utf-8")
    return _protect_windows(raw, decrypt=False) if os.name == "nt" else raw


def read_configuration(db_path: Path | str) -> APIConfiguration | None:
    path = credential_path(db_path)
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        raise LLMError("无法读取此工作区的本机密钥。") from None
    try:
        record = _decode_record(content)
        if record.get("version") == 2:
            return APIConfiguration(
                LLMSettings(**record["text"]),
                LLMSettings(**record["vision"]) if record.get("vision") else None,
            )
        return APIConfiguration(
            provider_settings(
                record["provider"],
                record["key"],
                model=record.get("model"),
                base_url=record.get("base_url", ""),
            )
        )
    except (ValueError, TypeError, KeyError):
        raise LLMError("本机密钥格式无效，请重新配置。") from None


def read_credentials(db_path: Path | str, slot: str = "text") -> LLMSettings | None:
    config = read_configuration(db_path)
    return config.for_slot(slot) if config else None


def save_configuration(db_path: Path | str, config: APIConfiguration) -> None:
    path = credential_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = _encode_record(
        {
            "version": 2,
            "text": asdict(config.text),
            "vision": asdict(config.vision) if config.vision else None,
        }
    )
    temp: Path | None = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=path.name, delete=False) as handle:
            temp = Path(handle.name)
            handle.write(content)
        if os.name != "nt":
            try:
                os.chmod(temp, 0o600)
            except OSError:
                pass
        temp.replace(path)
    except OSError:
        raise LLMError("无法保存此工作区的本机密钥。") from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def load_settings(_root: Path | None = None) -> LLMSettings | None:
    """Fallback to environment variables when no local saved credential exists."""
    env_key = (
        os.environ.get("TUTOROS_PAPER_API_KEY")
        or os.environ.get("DEEPSEEK_API_KEY")
        or os.environ.get("OPENAI_API_KEY")
        or ""
    ).strip()
    if not env_key:
        return None
    if os.environ.get("TUTOROS_PAPER_API_KEY"):
        base_url = (os.environ.get("TUTOROS_PAPER_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
        model = (os.environ.get("TUTOROS_PAPER_MODEL") or DEFAULT_MODEL).strip()
        provider = (os.environ.get("TUTOROS_PAPER_PROVIDER") or "Custom").strip()
    elif os.environ.get("DEEPSEEK_API_KEY"):
        base_url = (os.environ.get("DEEPSEEK_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
        model = (os.environ.get("DEEPSEEK_MODEL") or DEFAULT_MODEL).strip()
        provider = "DeepSeek"
    else:
        base_url = (os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").strip().rstrip("/")
        model = (os.environ.get("OPENAI_MODEL") or "gpt-6-luna").strip()
        provider = "OpenAI"
    return LLMSettings(
        api_key=env_key,
        base_url=base_url,
        model=model,
        review_model=model,
        provider=provider,
    )


def is_flash(model: str | None) -> bool:
    return bool(model and "flash" in model.casefold() and model.casefold().startswith("deepseek"))


def _cap_max_tokens(provider: str, model: str, requested: int, *, reasoning: bool = False) -> int:
    name = (model or "").casefold()
    if name == "deepseek-chat" or (name.startswith("deepseek-v3") and "reasoner" not in name):
        cap = 32768 if reasoning else 8192
    elif is_flash(model) or "reasoner" in name:
        cap = 32768
    elif (
        model == PRO_MODEL
        or provider in {"Gemini", "OpenAI", "Qwen", "Kimi", "Ark"}
        or name.startswith(("gemini-", "gpt-", "qwen3", "kimi-"))
    ):
        cap = 32768
    else:
        cap = 16384
    return max(256, min(int(requested or DEFAULT_MAX_TOKENS), cap))


def _http_message(code: int, provider: str = "DeepSeek") -> str:
    return {
        400: f"{provider} 未接受请求，请核对所选模型。",
        401: f"{provider} 密钥无效，请在 AI 设置中重新填写。",
        402: f"{provider} 账户余额不足，请核对服务商账户。",
        403: f"{provider} 拒绝访问，请核对模型权限或余额。",
        404: f"{provider} 未找到接口或模型，请核对模型名称和接口地址。",
        422: "请求参数不被接受，请核对模型名称和参数配置。",
        429: "请求太频繁，请稍等一分钟再试。",
    }.get(
        code,
        f"{provider} 服务暂时繁忙，请稍后重试。" if code >= 500 else f"{provider} 返回错误代码 {code}。",
    )


class DeepSeekClient:
    """OpenAI-compatible Chat Completions client using Python standard library."""

    def __init__(self, settings: LLMSettings):
        self.settings = settings
        self.open_request = None

    def chat(
        self,
        messages: list[dict],
        *,
        purpose: str = "paper_generation",
        json_mode: bool = True,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float = 0.4,
        timeout: int | None = None,
        reasoning: bool | None = None,
    ) -> LLMReply:
        requested_max = max_tokens or self.settings.max_tokens
        provider = self.settings.provider
        model_name = (model or self.settings.model).strip()
        effective_max = _cap_max_tokens(provider, model_name, requested_max, reasoning=bool(reasoning))
        is_deepseek_host = urllib.parse.urlsplit(self.settings.base_url).hostname == "api.deepseek.com"
        payload: dict = {
            "model": model_name,
            "messages": messages,
            "stream": is_deepseek_host,
            "max_tokens": effective_max,
            "temperature": temperature,
        }
        if is_deepseek_host:
            payload["stream_options"] = {"include_usage": True}

        if is_deepseek_host:
            if is_flash(model_name) or model_name == PRO_MODEL:
                use_reasoning = bool(reasoning)
                payload["thinking"] = {"type": "enabled" if use_reasoning else "disabled"}
                if use_reasoning:
                    payload["reasoning_effort"] = "low"
            elif model_name.casefold() == "deepseek-chat" and reasoning is not None:
                use_reasoning = bool(reasoning)
                payload["thinking"] = {"type": "enabled" if use_reasoning else "disabled"}
        if provider == "Qwen" and model_name.startswith(("qwen3.", "qwen3-vl-")):
            payload["enable_thinking"] = False
        if provider == "Ark" or (provider == "Kimi" and model_name == "kimi-k2.5"):
            payload["thinking"] = {"type": "disabled"}
        if provider == "Kimi" and model_name == "kimi-k2.5":
            payload["temperature"] = 0.6
        if provider == "OpenAI" and model_name.startswith("gpt-6"):
            payload["max_completion_tokens"] = payload.pop("max_tokens")
            payload.pop("temperature", None)
            payload["reasoning_effort"] = "none" if model_name == "gpt-6-luna" and not reasoning else "low"
        if provider == "Gemini" and purpose in {"connection_test", "vision_test"}:
            payload["reasoning_effort"] = "low"
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        req_timeout = timeout or self.settings.timeout
        cur_payload = dict(payload)
        cur_max = effective_max
        while True:
            try:
                return self._send(self._build_request(cur_payload), req_timeout)
            except LLMError as exc:
                err_text = str(exc)
                err_status = getattr(exc, "http_status", None)
                is_400 = err_status == 400 or "未接受请求" in err_text
                if is_400 and "stream_options" in cur_payload and ("stream_options" in err_text or "未接受请求" in err_text):
                    cur_payload = {k: v for k, v in cur_payload.items() if k != "stream_options"}
                    continue
                if cur_max > 8192 and ("max_tokens" in err_text or "未接受请求" in err_text):
                    next_max = 16384 if cur_max > 16384 else 8192
                    cur_max = next_max
                    cur_payload = dict(cur_payload)
                    if "max_completion_tokens" in cur_payload:
                        cur_payload["max_completion_tokens"] = next_max
                    else:
                        cur_payload["max_tokens"] = next_max
                    continue
                raise

    def _build_request(self, payload: dict) -> urllib.request.Request:
        return urllib.request.Request(
            normalize_base_url(self.settings.base_url) + "/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + self.settings.api_key,
            },
            method="POST",
        )

    def _parse_sse(self, response) -> LLMReply:
        content_parts: list[str] = []
        reasoning_chars = 0
        finish_reason = ""
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens: int | None = None
        usage_known = False
        served_model: str | None = None
        saw_done = False

        for raw_line in response:
            if isinstance(raw_line, bytes):
                line = raw_line.decode("utf-8", errors="replace").strip()
            else:
                line = str(raw_line).strip()
            if not line or line.startswith(":"):
                continue
            if not line.startswith("data:"):
                continue
            payload_str = line[5:].strip()
            if not payload_str:
                continue
            if payload_str == "[DONE]":
                saw_done = True
                break
            try:
                chunk = json.loads(payload_str)
            except json.JSONDecodeError:
                raise LLMError(f"{self.settings.provider} 流式返回内容无法识别，请稍后重试。") from None
            if not isinstance(chunk, dict):
                continue
            if chunk.get("error"):
                raise LLMError(f"{self.settings.provider} 流式返回错误，请稍后重试。")
            if isinstance(chunk.get("model"), str):
                served_model = chunk["model"]
            usage = chunk.get("usage")
            if isinstance(usage, dict) and "prompt_tokens" in usage and "completion_tokens" in usage:
                prompt_tokens = int(usage.get("prompt_tokens", 0))
                completion_tokens = int(usage.get("completion_tokens", 0))
                total_tokens = usage.get("total_tokens")
                usage_known = True
            choices = chunk.get("choices") or []
            if not choices:
                continue
            c0 = choices[0]
            delta = c0.get("delta") or {}
            if isinstance(delta.get("reasoning_content"), str):
                reasoning_chars += len(delta["reasoning_content"])
            if isinstance(delta.get("content"), str):
                content_parts.append(delta["content"])
            fr = c0.get("finish_reason")
            if fr:
                finish_reason = str(fr)

        if not saw_done and not finish_reason:
            raise LLMError("服务商流式传输中断，请稍后重试。")
        return LLMReply(
            content="".join(content_parts),
            finish_reason=finish_reason,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            usage_known=usage_known,
            total_tokens=total_tokens,
            served_model=served_model,
            reasoning_chars=reasoning_chars,
        )

    def _send(self, request: urllib.request.Request, timeout: int) -> LLMReply:
        try:
            opener = self.open_request or urllib.request.build_opener(_NoRedirect()).open
            with opener(request, timeout=timeout) as response:
                headers = getattr(response, "headers", None)
                content_type = (headers.get("Content-Type") or "") if headers and hasattr(headers, "get") else ""
                if "text/event-stream" in content_type.lower():
                    return self._parse_sse(response)
                body = response.read()
                data = json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            error = LLMError(_http_message(exc.code, self.settings.provider))
            error.http_status = exc.code  # type: ignore[attr-defined]
            raise error from None
        except IncompleteRead:
            raise LLMError("服务商响应传输中断。") from None
        except (TimeoutError, socket.timeout):
            raise LLMError(f"{self.settings.provider} 超过 {timeout} 秒没有返回，请稍后重试。") from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise LLMError(f"{self.settings.provider} 返回内容无法识别，请稍后重试。") from None
        except (urllib.error.URLError, ConnectionError, HTTPException, ValueError):
            raise LLMError(f"无法连接 {self.settings.provider}，请检查网络和接口地址。") from None
        try:
            choice = data["choices"][0]
            content = choice["message"]["content"] or ""
            if not isinstance(content, str):
                raise TypeError
            usage = data.get("usage") or {}
            raw_rc = choice["message"].get("reasoning_content")
            reasoning_chars = len(raw_rc) if isinstance(raw_rc, str) else 0
            return LLMReply(
                content=content,
                finish_reason=choice.get("finish_reason") or "",
                prompt_tokens=int(usage.get("prompt_tokens", 0)),
                completion_tokens=int(usage.get("completion_tokens", 0)),
                usage_known="prompt_tokens" in usage and "completion_tokens" in usage,
                total_tokens=usage.get("total_tokens"),
                served_model=data.get("model") if isinstance(data.get("model"), str) else None,
                reasoning_chars=reasoning_chars,
            )
        except (KeyError, IndexError, TypeError, ValueError):
            raise LLMError(f"{self.settings.provider} 返回结构异常，请稍后重试。") from None
