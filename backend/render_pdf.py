"""Locked-snapshot Word-bridged Typst PDF renderer with strict versioned cache."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from backend.render_word import ImageResolver, filename as paper_filename, render_word_bytes
from backend.to_material import to_material
from backend.word_edition import read_edition
from tutoros_typst.ast import RenderProfile
from tutoros_typst.renderer.fonts import discover_font_dirs
from tutoros_typst.renderer.pdf_renderer import TypstCompilationError, TypstPDFRenderer


RENDERER_VERSION = "p2-diagrams-v1"
_FONT_VERSION = f"fonts-{len(discover_font_dirs())}"


@dataclass(frozen=True)
class RenderOutput:
    content: bytes
    media_type: str
    filename: str
    warnings: list[str]
    engine_used: str
    compile_ms: float
    cache_hit: bool


class RenderCache:
    """Bounded LRU cache keyed by paper version, audience, format, profile, renderer & font version."""

    def __init__(self, max_entries: int = 32):
        self.max_entries = max_entries
        self._store: OrderedDict[tuple[Any, ...], RenderOutput] = OrderedDict()

    def get(self, key: tuple[Any, ...]) -> RenderOutput | None:
        item = self._store.get(key)
        if item is None:
            return None
        self._store.move_to_end(key)
        return RenderOutput(
            content=item.content,
            media_type=item.media_type,
            filename=item.filename,
            warnings=list(item.warnings),
            engine_used=item.engine_used,
            compile_ms=item.compile_ms,
            cache_hit=True,
        )

    def put(self, key: tuple[Any, ...], value: RenderOutput) -> None:
        self._store[key] = value
        self._store.move_to_end(key)
        while len(self._store) > self.max_entries:
            self._store.popitem(last=False)


_CACHE = RenderCache(max_entries=32)


def build_render_profile(
    audience: str,
    preset: str,
    show_binding_line: bool,
    *,
    compact: bool = False,
) -> RenderProfile:
    mode = "student_exam" if audience == "student" else "teacher_solution"
    if preset == "b4_2":
        return RenderProfile(
            mode=mode,
            paper="b4",
            columns=2,
            flipped=True,
            show_binding_line=bool(show_binding_line),
            compact=bool(compact),
        )
    if preset == "a4_1":
        return RenderProfile(
            mode=mode,
            paper="a4",
            columns=1,
            flipped=False,
            show_binding_line=bool(show_binding_line),
            compact=bool(compact),
        )
    raise ValueError(f"不支持的打印版式：{preset}")


def render_locked_document(
    doc: dict[str, Any],
    *,
    audience: str,
    fmt: str,
    preset: str,
    show_binding_line: bool,
    compact: bool = False,
    image_resolver: ImageResolver | None = None,
    skip_signature: str = "",
) -> RenderOutput:
    """Render a locked PaperDocument snapshot to Word (.docx) or Word-bridged Typst PDF."""
    if audience not in ("student", "teacher", "teacher_quick"):
        raise ValueError(f"不支持的受众版本：{audience}")
    if fmt not in ("word", "pdf"):
        raise ValueError(f"不支持的导出格式：{fmt}")

    meta = doc["meta"]
    cache_key = (
        meta["id"],
        meta["revision"],
        meta["version_digest"],
        audience,
        fmt,
        preset,
        bool(show_binding_line),
        bool(compact),
        skip_signature,
        RENDERER_VERSION,
        _FONT_VERSION,
    )
    cached = _CACHE.get(cache_key)
    if cached is not None:
        return cached

    material = to_material(doc, audience=audience)
    docx_bytes = render_word_bytes(material, audience, image_resolver=image_resolver, compact=bool(compact))
    subject_name = material["resolved_spec"].get("subject_name") or "综合"
    title = material["title"]

    if fmt == "word":
        out = RenderOutput(
            content=docx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=paper_filename(subject_name, title, audience, "docx"),
            warnings=[],
            engine_used="python-docx",
            compile_ms=0.0,
            cache_hit=False,
        )
        _CACHE.put(cache_key, out)
        return out

    # P1 locked PDF bridge: Word bytes -> read_edition(...).ast -> TypstPDFRenderer
    from tutoros_typst.renderer.pdf_renderer import _pdf_page_stats

    def _compile_pdf(use_compact: bool) -> tuple[Any, bytes]:
        c_docx = docx_bytes if (use_compact == bool(compact)) else render_word_bytes(
            material, audience, image_resolver=image_resolver, compact=use_compact
        )
        settings = build_render_profile(audience, preset, show_binding_line, compact=use_compact)
        with TemporaryDirectory(prefix="tutoros-paper-pdf-") as directory:
            assets_dir = Path(directory)
            edition = read_edition(c_docx, assets_dir, title)
            ast = edition.ast
            if ast.header.integrated_header and "font_size_pt" not in settings.model_fields_set:
                settings = settings.model_copy(update={"font_size_pt": 9.8 if use_compact else 12.0})
            renderer = TypstPDFRenderer(asset_root=assets_dir)
            try:
                return renderer.render(ast, settings), c_docx
            except TypstCompilationError as exc:
                raise RuntimeError(f"Typst PDF 编译失败：{exc}") from exc

    result, _ = _compile_pdf(bool(compact))
    if not compact:
        pages, tail_chars, is_blank = _pdf_page_stats(result.pdf_bytes)
        should_retry = pages > 1 and (is_blank or (audience == "teacher" and 0 < tail_chars < 180))
        if should_retry:
            compact_result, _ = _compile_pdf(True)
            c_pages, _c_tail, c_blank = _pdf_page_stats(compact_result.pdf_bytes)
            if 0 < c_pages < pages or (c_pages == pages and not c_blank and audience == "student"):
                result = compact_result

    out = RenderOutput(
        content=result.pdf_bytes,
        media_type="application/pdf",
        filename=paper_filename(subject_name, title, audience, "pdf"),
        warnings=list(result.warnings),
        engine_used=result.engine_used,
        compile_ms=float(result.compile_ms),
        cache_hit=False,
    )
    _CACHE.put(cache_key, out)
    return out
