"""Optional desktop bridge. No database, credentials in the browser or automatic retries."""
import sys
from pathlib import Path
from threading import Lock

from fastapi import HTTPException
from backend.structured import SYSTEM, unpack

_busy = Lock()
_render_lock = Lock()
_root = Path(__file__).resolve().parents[2] / "TutorOS"


def client():
    if not (_root / "tutoros" / "llm.py").is_file():
        return None
    if str(_root) not in sys.path:
        sys.path.append(str(_root))
    from tutoros.llm import DeepSeekClient, load_settings
    settings = load_settings(_root)
    return DeepSeekClient(settings) if settings else None


def status():
    try:
        ai = client()
        if ai:
            return {"available": True, "model": ai.settings.model}
    except Exception:
        pass
    return {"available": False}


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
                        purpose="paper_generation", json_mode=True, max_tokens=min(ai.settings.max_tokens, 8192))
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
