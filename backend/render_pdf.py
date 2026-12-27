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


RENDERER_VERSION = "k12-evidence-v2"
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


def _pdf_tail_content_ratio(pdf_bytes: bytes) -> float:
    """Measure the vertical extent (0..1) of visible ink on the last page, excluding the bottom footer."""
    try:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(pdf_bytes) as pdf:
            if len(pdf) == 0:
                return 0.0
            page = pdf[len(pdf) - 1]
            bitmap = page.render(scale=1.0)
            try:
                pil_img = bitmap.to_pil().convert("L")
                w, h = pil_img.size
                if h <= 0 or w <= 0:
                    return 0.0
                # Ignore bottom 9% footer zone ("第 X 页 / 共 Y 页")
                crop_h = max(1, int(h * 0.91))
                body = pil_img.crop((0, 0, w, crop_h))
                # Invert so ink pixels are bright, then locate bounding box
                from PIL import ImageOps
                inv = ImageOps.invert(body).point(lambda px: 255 if px > 18 else 0)
                bbox = inv.getbbox()
                if bbox is None:
                    return 0.0
                return min(1.0, float(bbox[3]) / float(crop_h))
            finally:
                bitmap.close()
                page.close()
    except Exception:
        return 1.0


def _density_warning(material: dict, pages: int, tail_ratio: float) -> str:
    """A review signal only. Long essays, multi-step work and media need their space."""
    from backend.response_layout import grid_for
    total = small = 0
    for spec, section in zip(material["resolved_spec"]["sections"], material["paper"]["sections"]):
        for group in section["groups"]:
            for q in group["questions"]:
                total += 1
                if not group.get("passage_body") and grid_for(q, spec["section_type"], spec["title"]):
                    small += 1
    if small >= 8 and small * 2 >= total and total < pages * 6:
        return f"学生卷共 {pages} 页，含 {small} 道短练习，平均每页不足 6 题，请核对演算区和分页。"
    if pages > 1 and tail_ratio < 0.18:
        return f"学生卷末页正文较少（共 {pages} 页），请核对是否为必要作答区。"
    return ""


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

    def _compile_pdf(use_compact: bool, use_ultra: bool = False) -> tuple[Any, bytes]:
        if use_compact == bool(compact) and not use_ultra:
            c_docx = docx_bytes
        else:
            c_docx = render_word_bytes(
                material,
                audience,
                image_resolver=image_resolver,
                compact=use_compact or use_ultra,
                ultra_compact=use_ultra,
            )
        settings = build_render_profile(audience, preset, show_binding_line, compact=use_compact or use_ultra)
        with TemporaryDirectory(prefix="tutoros-paper-pdf-") as directory:
            assets_dir = Path(directory)
            edition = read_edition(c_docx, assets_dir, title)
            ast = edition.ast
            if ast.header.integrated_header and "font_size_pt" not in settings.model_fields_set:
                # Bring the regular answer edition closer to the Word type size
                # before considering a drastic squeeze for a sparse final page.
                regular_pt = 11.0 if audience == "teacher" else 12.0
                target_pt = 8.0 if use_ultra else (8.6 if use_compact else regular_pt)
                settings = settings.model_copy(update={"font_size_pt": target_pt})
            renderer = TypstPDFRenderer(asset_root=assets_dir)
            try:
                return renderer.render(ast, settings), c_docx
            except TypstCompilationError as exc:
                raise RuntimeError(f"Typst PDF 编译失败：{exc}") from exc

    result, _ = _compile_pdf(bool(compact), False)
    extra_warnings: list[str] = []
    pages, tail_chars, is_blank = _pdf_page_stats(result.pdf_bytes)
    if pages > 1:
        tail_ratio = _pdf_tail_content_ratio(result.pdf_bytes)
        if not compact:
            should_retry = is_blank or (audience == "teacher" and (tail_ratio < 0.28 or 0 < tail_chars < 220))
            if should_retry:
                compact_result, _ = _compile_pdf(True, False)
                c_pages, _c_tail, c_blank = _pdf_page_stats(compact_result.pdf_bytes)
                if 0 < c_pages < pages or (c_pages == pages and not c_blank and audience == "student"):
                    result = compact_result
                    pages, tail_chars, is_blank = c_pages, _c_tail, c_blank
                    tail_ratio = _pdf_tail_content_ratio(result.pdf_bytes)
                    extra_warnings.append("已自动收紧版面以消除尾页空白（PDF 版面可能比 Word 更紧凑，主观题已保留最低书写空间）。")
                # Tier 2 gentle ultra-compact retry if teacher edition still leaves a sparse orphan tail
                if audience == "teacher" and pages > 1 and (is_blank or tail_ratio < 0.28 or 0 < tail_chars < 220):
                    ultra_result, _ = _compile_pdf(True, True)
                    u_pages, _u_tail, _u_blank = _pdf_page_stats(ultra_result.pdf_bytes)
                    if 0 < u_pages < pages:
                        result = ultra_result
                        if not extra_warnings:
                            extra_warnings.append("已自动收紧教师卷版面以消除尾页零散溢出。")
        elif pages == 2 and tail_ratio < 0.50:
            # Tier 2 gentle press so a slightly overflowing compact paper fits 1 page while keeping writable floor
            ultra_result, _ = _compile_pdf(True, True)
            u_pages, _u_tail, _u_blank = _pdf_page_stats(ultra_result.pdf_bytes)
            if u_pages == 1:
                result = ultra_result
                extra_warnings.append("紧凑省纸模式已微调行距收束至单页，并保留主观题最低书写空间。")

    if audience == "student" and pages > 1:
        count, _, _ = _pdf_page_stats(result.pdf_bytes)
        density = _density_warning(material, count, _pdf_tail_content_ratio(result.pdf_bytes))
        if density:
            extra_warnings.append(density)

    out = RenderOutput(
        content=result.pdf_bytes,
        media_type="application/pdf",
        filename=paper_filename(subject_name, title, audience, "pdf"),
        warnings=[*list(result.warnings), *extra_warnings],
        engine_used=result.engine_used,
        compile_ms=float(result.compile_ms),
        cache_hit=False,
    )
    _CACHE.put(cache_key, out)
    return out
