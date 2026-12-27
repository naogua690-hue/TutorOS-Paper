"""Optional desktop bridge. No database, credentials in the browser or automatic retries."""
from __future__ import annotations

import re
from backend.generation.reasoning import (
    _BLUEPRINT_SECTION_LINE_RE,
    _DURATION_MIN_RE,
    _GEO_REASONING_RE,
    _GEO_SUBJECTS,
    _HARD_HUMANITIES_RE,
    _HUMANITIES_SUBJECTS,
    _REASONING_SUBJECTS,
    _SMALL_QUIZ_RE,
    _TARGET_COUNT_RE,
    _TARGET_POINTS_RE,
    _extract_count_hint,
    _extract_minutes_hint,
    _extract_points_hint,
    needs_reasoning,
)
from backend.local_ai import LLMError
from backend.question_repair import repair_reply, repair_system
from backend.setup_ai import current_config_info, modules, settings
from backend.structured import (
    SYSTEM,
    SYSTEM_BASE_V2,
    detect_requested_count,
    extract_teacher_requirement,
    unpack,
)
from fastapi import HTTPException
from threading import Lock


_busy = Lock()


_render_lock = Lock()


def client():
    _, llm = modules()
    config, _ = settings()
    return llm.DeepSeekClient(config) if config else None


def status():
    return current_config_info()


def generate(
    prompt,
    task="generate",
    mode="",
    limits=None,
    subject_id=None,
    raw_requirement=None,
    save_asset=None,
    authoring_v2=False,
    reasoning_override=None,
    repair_fields=None,
):
    from backend.design import design_system, instructions, parse_reply
    system = SYSTEM_BASE_V2 if (task == "generate" and authoring_v2) else SYSTEM
    if task == "repair":
        system = repair_system(repair_fields)
    elif task == "plan":
        system = design_system(mode)
    elif task == "author":
        system = instructions("education-skill-creator") + '只返回 JSON 对象，name 是小写英文短横线技能名，description 为中文用途和触发条件，body 是完整 Markdown 正文字符串，不含 YAML 头。'

    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 32000:
        raise HTTPException(422, "请输入出题要求，内容限 32000 字。")
    if not _busy.acquire(blocking=False):
        raise HTTPException(409, "已有一份试卷正在生成，请稍候。")
    try:
        ai = client()
        if not ai:
            raise HTTPException(503, "未连接本机 AI，可以复制提示词继续。")
        prov = getattr(ai.settings, "provider", None)
        base = getattr(ai.settings, "base_url", None)
        is_non_deepseek = (
            isinstance(prov, str)
            and bool(prov)
            and prov != "DeepSeek"
            and not (isinstance(base, str) and "api.deepseek.com" in base.lower())
        )
        if is_non_deepseek:
            use_reasoning = False
        elif isinstance(reasoning_override, bool):
            use_reasoning = reasoning_override
        else:
            use_reasoning = needs_reasoning(subject_id, prompt, task)
        effective_limits = dict(limits) if isinstance(limits, dict) else {}
        source_req = raw_requirement if isinstance(raw_requirement, str) and raw_requirement.strip() else extract_teacher_requirement(prompt)
        if task == "generate" and not effective_limits.get("count") and not effective_limits.get("fragment"):
            inferred_count = detect_requested_count(source_req)
            if inferred_count:
                effective_limits["count"] = inferred_count
        raw_max = getattr(ai.settings, "max_tokens", 8192)
        configured_max = raw_max if isinstance(raw_max, int) and not isinstance(raw_max, bool) and raw_max > 0 else 8192
        # DeepSeek reasoning shares max_tokens between thinking and output JSON.
        # Allow up to 32768 (configurable up to 65536) when reasoning is enabled.
        if task == "generate" and use_reasoning:
            effective_max_tokens = min(max(configured_max, 32768), 65536)
        else:
            effective_max_tokens = min(configured_max, 8192 if task == "generate" else 4096)
        reply = ai.chat([{"role": "system", "content": system},
                         {"role": "user", "content": prompt}],
                        purpose="paper_generation" if task=="generate" else "paper_"+task,
                        reasoning=use_reasoning, json_mode=True,
                        max_tokens=effective_max_tokens)
        if not reply.content.strip():
            if getattr(reply, "finish_reason", "") == "length":
                raise HTTPException(502, "深度思考耗尽了最大输出额度，未能输出试题正文。")
            raise HTTPException(502, "AI 没有返回试题，请保留要求并检查模型配置。")
        if task == "repair":
            return repair_reply(reply, repair_fields)
        result = unpack(reply.content, effective_limits or None, raw_requirement=source_req, save_asset=save_asset) if task=="generate" else parse_reply(reply.content, task=="author")
        raw_prompt_tokens = getattr(reply, "prompt_tokens", None)
        raw_completion_tokens = getattr(reply, "completion_tokens", None)
        usage_valid = (
            bool(getattr(reply, "usage_known", False))
            and isinstance(raw_prompt_tokens, int)
            and not isinstance(raw_prompt_tokens, bool)
            and isinstance(raw_completion_tokens, int)
            and not isinstance(raw_completion_tokens, bool)
            and raw_prompt_tokens >= 0
            and raw_completion_tokens >= 0
        )
        prompt_tokens = raw_prompt_tokens if usage_valid else None
        completion_tokens = raw_completion_tokens if usage_valid else None
        total_tokens = (prompt_tokens + completion_tokens) if usage_valid else None
        return {**result, "model": reply.served_model or ai.settings.model,
                "tokens": total_tokens,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "usage_known": usage_valid,
                "truncated": reply.finish_reason == "length",
                "used_reasoning": bool(use_reasoning),
                "reasoning_chars": int(getattr(reply, "reasoning_chars", 0) or 0)}
    except HTTPException:
        raise
    except LLMError as exc:
        msg = str(exc).strip() or "模型请求失败，请检查网络或模型配置。"
        msg = re.sub(r"sk-[A-Za-z0-9_-]{8,}", "***", msg)
        status_code = getattr(exc, "http_status", None)
        if isinstance(status_code, int) and status_code > 0 and str(status_code) not in msg:
            detail = f"{msg}（HTTP {status_code}）"
        else:
            detail = msg
        raise HTTPException(502, detail) from None
    except Exception:
        raise HTTPException(502, "本次未能取回试题，已保留要求。请先检查网络或模型额度，也可以复制提示词。") from None
    finally:
        _busy.release()


def page_image(content, index):
    import io
    import pypdfium2 as pdf
    # PDFium isn't thread safe. Only rasterize server-generated PDFs.
    with _render_lock, pdf.PdfDocument(content) as doc:
        if not 0 <= index < len(doc):
            raise HTTPException(422, "页码超出范围")
        page = doc[index]
        bitmap = page.render(scale=min(2.4, 2300 / max(page.get_size())))
        try:
            out = io.BytesIO()
            bitmap.to_pil().save(out, format="PNG")
            return out.getvalue(), len(doc)
        finally:
            bitmap.close()
            page.close()
