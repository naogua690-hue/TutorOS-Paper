"""Optional desktop bridge. No database, credentials in the browser or automatic retries."""
from backend.setup_ai import modules, settings
from threading import Lock

from fastapi import HTTPException
from backend.structured import SYSTEM, unpack

_busy = Lock()
_render_lock = Lock()


def client():
    _, llm = modules()
    config, _ = settings()
    return llm.DeepSeekClient(config) if config else None


def status():
    try:
        config, source = settings()
        if config:
            return {"available":True, "model":config.model, "source":source}
        return {"available":False, "reason":"missing"}
    except Exception:
        return {"available":False, "reason":"configuration"}


def generate(prompt):
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 32000:
        raise HTTPException(422, "请输入出题要求，内容限 32000 字。")
    if not _busy.acquire(blocking=False):
        raise HTTPException(409, "已有一份试卷正在生成，请稍候。")
    try:
        ai = client()
        if not ai:
            raise HTTPException(503, "未连接本机 AI，可以复制提示词继续。")
        reply = ai.chat([{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": prompt}],
                        purpose="paper_generation", reasoning=True, json_mode=True, max_tokens=min(ai.settings.max_tokens, 8192))
        if not reply.content.strip():
            raise HTTPException(502, "AI 没有返回试题，请保留要求并检查模型配置。")
        return {**unpack(reply.content), "model": reply.served_model or ai.settings.model,
                "tokens": reply.prompt_tokens + reply.completion_tokens if reply.usage_known else None,
                "truncated": reply.finish_reason == "length"}
    except HTTPException:
        raise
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
