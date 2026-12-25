"""Optional desktop bridge. No database, credentials in the browser or automatic retries."""
import re
from backend.setup_ai import current_config_info, modules, settings
from threading import Lock

from fastapi import HTTPException
from backend.local_ai import LLMError
from backend.structured import SYSTEM, SYSTEM_BASE_V2, detect_requested_count, extract_teacher_requirement, unpack

_busy = Lock()
_render_lock = Lock()
_REASONING_SUBJECTS = {"math", "zj_science", "science", "physics", "chemistry", "biology"}
_GEO_SUBJECTS = {"geography"}
_HUMANITIES_SUBJECTS = {"english", "chinese", "zj_social", "social"}
_SMALL_QUIZ_RE = re.compile(r"随堂|小测|小练|默写")
_GEO_REASONING_RE = re.compile(r"高中|高一|高二|高三|自然地理|选考|高考|综合|模拟|压轴|期中|期末")
_HARD_HUMANITIES_RE = re.compile(
    r"高中|高一|高二|高三|中考|高考|选考|压轴|综合测试|综合试卷|模拟卷|期中|期末|全卷|双材料|跨时空"
)
_TARGET_POINTS_RE = re.compile(r"(?:满分|总分|目标总量[^\n]{0,12}?)\s*[:：]?\s*(\d{2,3})\s*分")
_TARGET_COUNT_RE = re.compile(r"(?:目标总量\s*[:：]?\s*|全卷共\s*)(\d{1,3})\s*小题")
_BLUEPRINT_SECTION_LINE_RE = re.compile(r"^\s*\d+\.\s+.+\|\s*type=", re.MULTILINE)
_DURATION_MIN_RE = re.compile(r"(?:时长|时间|用时|建议时间|考试时间)\s*[:：]?\s*(\d{2,3})\s*分钟|(\d{2,3})\s*分钟")


def _extract_points_hint(text: str) -> int | None:
    m = _TARGET_POINTS_RE.search(text or "")
    return int(m.group(1)) if m else None


def _extract_count_hint(text: str) -> int | None:
    m = _TARGET_COUNT_RE.search(text or "")
    return int(m.group(1)) if m else None


def _extract_minutes_hint(text: str) -> int | None:
    m = _DURATION_MIN_RE.search(text or "")
    if not m:
        return None
    raw = m.group(1) or m.group(2)
    return int(raw) if raw else None


def needs_reasoning(subject_id, prompt="", task="generate"):
    """Enable reasoning by complexity: always for STEM; for humanities/geography on complex or multi-section papers."""
    if task != "generate":
        return False
    sid = (subject_id or "").strip().lower()
    text = prompt or ""
    source_req = extract_teacher_requirement(text) or text
    is_small_quiz = bool(_SMALL_QUIZ_RE.search(source_req))
    pts = _extract_points_hint(source_req) or _extract_points_hint(text)
    q_count = _extract_count_hint(text)
    bp_sections = len(_BLUEPRINT_SECTION_LINE_RE.findall(text))
    mins = _extract_minutes_hint(source_req) or _extract_minutes_hint(text)
    is_hard_large = (
        (pts is not None and pts >= 80)
        or (q_count is not None and q_count >= 20)
        or (bp_sections >= 3)
        or (mins is not None and mins >= 60)
        or bool(_HARD_HUMANITIES_RE.search(source_req))
    )

    if sid in _REASONING_SUBJECTS:
        return True
    if sid in _GEO_SUBJECTS:
        return (not is_small_quiz) and (bool(_GEO_REASONING_RE.search(source_req)) or is_hard_large)
    if sid in _HUMANITIES_SUBJECTS:
        return (not is_small_quiz) and is_hard_large
    match = re.search(r"学科\s*[:：]\s*([^\n，,]+)", text)
    if match:
        label = match.group(1).strip()
        if any(k in label for k in ("数学", "科学", "物理", "化学", "生物", "奥数")):
            return True
        if "地理" in label:
            return (not is_small_quiz) and (bool(_GEO_REASONING_RE.search(source_req)) or is_hard_large)
        if any(k in label for k in ("英语", "语文", "社会", "历史", "道法", "政治")):
            return (not is_small_quiz) and is_hard_large
    if re.search(r"(?:生物|遗传).{0,8}(?:概率|计算|比例|基因型|表现型)|奥数", text):
        return True
    return False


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
):
    from backend.design import design_system, instructions, parse_reply
    system = SYSTEM_BASE_V2 if (task == "generate" and authoring_v2) else SYSTEM
    if task == "plan":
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
        if task == "generate" and not effective_limits.get("count"):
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
