"""Offline PDF rendering; each call owns its complete Typst root."""
import asyncio
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Literal

from ..ast.schema import RenderProfile, UniversalRenderAST
from ..compiler.ast_compiler import ASTToTypstCompiler
from .fonts import discover_font_dirs
from .sandbox import StagingSandbox

try:
    import typst
except (ImportError, OSError):
    typst = None


@dataclass
class RenderResult:
    pdf_bytes: bytes
    engine_used: Literal["typst-py", "cli"]
    compile_ms: float
    warnings: list[str]
    typst_source: str


class TypstCompilationError(RuntimeError):
    def __init__(self, message, engine, stderr, typst_source_snippet):
        super().__init__(message)
        self.engine = engine
        self.stderr = stderr
        self.typst_source_snippet = typst_source_snippet


def _cli(root, inputs, fonts):
    cmd = ["typst", "compile", "--root", str(root), "--diagnostic-format", "short",
           "--package-path", str(root / "packages"), "--package-cache-path", str(root / "packages")]
    for font in fonts:
        cmd.extend(["--font-path", str(font)])
    for k, v in inputs.items():
        cmd.extend(["--input", f"{k}={v}"])
    proc = subprocess.run([*cmd, str(root / "main.typ"), str(root / "out.pdf")],
                          capture_output=True, encoding="utf8", errors="replace", check=False)
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    return (root / "out.pdf").read_bytes(), proc.stderr.splitlines()


def _compile(root, inputs, fonts, engine):
    if engine == "cli":
        return _cli(root, inputs, fonts)
    pdf, notes = typst.compile_with_warnings(
        str(root / "main.typ"), root=str(root), font_paths=fonts, sys_inputs=inputs,
        package_path=str(root / "packages"), package_cache_path=str(root / "packages"),
    )
    return pdf, [str(n) for n in notes]


from io import BytesIO
from pypdf import PdfReader

_FOOTER_RE = re.compile(r"第\s*\d+\s*页\s*/\s*共\s*\d+\s*页")


def _is_tail_page_visually_blank(pdf_bytes: bytes) -> bool:
    """Return True if the last page has no body text, no images, and only blank pixels above the footer."""
    try:
        import pypdfium2 as pdfium
        with pdfium.PdfDocument(pdf_bytes) as pdf:
            if len(pdf) <= 1:
                return False
            page = pdf[len(pdf) - 1]
            bitmap = page.render(scale=0.5)
            try:
                pil_img = bitmap.to_pil().convert("L")
                w, h = pil_img.size
                # Exclude bottom 10% where footer ("第X页 / 共X页") sits.
                body_crop = pil_img.crop((0, 0, w, max(1, int(h * 0.90))))
                lo, _hi = body_crop.getextrema()
                return lo >= 248
            finally:
                bitmap.close()
                page.close()
    except Exception:
        return False


def _pdf_page_stats(pdf_bytes: bytes) -> tuple[int, int, bool]:
    """Return (page_count, last_page_non_ws_chars, is_tail_blank) for blank/sparse-tail detection."""
    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        if not reader.pages:
            return 0, 0, False
        last_page = reader.pages[-1]
        tail = _FOOTER_RE.sub("", last_page.extract_text() or "")
        tail_chars = len(re.sub(r"\s+", "", tail))
        has_images = False
        try:
            has_images = bool(last_page.images)
        except Exception:
            has_images = False
        is_blank = (len(reader.pages) > 1 and tail_chars == 0 and not has_images
                    and _is_tail_page_visually_blank(pdf_bytes))
        return len(reader.pages), tail_chars, is_blank
    except Exception:
        return 0, 999, False


def _compact_ast_profile(ast: UniversalRenderAST, profile: RenderProfile, *, step: int = 1):
    """Build a gently tightened copy to pull a blank/orphan tail back onto the previous page."""
    from ..ast.schema import PrintMeasures

    new_ast = ast.model_copy(deep=True)
    m = new_ast.header.print_measures or PrintMeasures()
    y_drop = 3.0 if step == 1 else 6.0
    ans_drop = 2.0 if step == 1 else 3.5
    font_drop = 0.5 if step == 1 else 1.2
    new_ast.header.print_measures = m.model_copy(update={
        "y_mm": max(10.0, round(m.y_mm - y_drop, 1)),
        "answer_mm": max(5.2, round(m.answer_mm - ans_drop, 1)),
    })
    new_profile = profile.model_copy(update={
        "font_size_pt": max(9.0, round(profile.font_size_pt - font_drop, 1)),
    })
    return new_ast, new_profile


class TypstPDFRenderer:
    def __init__(self, asset_root=None, bundled_fonts_dir=None):
        self.asset_root = Path(asset_root or ".").resolve()
        self.fonts = [str(p) for p in discover_font_dirs(bundled_fonts_dir)]

    def render(self, ast: UniversalRenderAST, profile: RenderProfile, engine="auto", *, _allow_compact: bool = True) -> RenderResult:
        if engine not in ("auto", "typst-py", "cli"):
            raise ValueError("engine 必须为 auto、typst-py 或 cli")
        selected = ("typst-py" if typst is not None else "cli") if engine == "auto" else engine
        source = ASTToTypstCompiler.compile(ast, profile)
        notes = list(source.warnings)
        sandbox = StagingSandbox(self.asset_root)
        assets = {}
        for key, path in source.referenced_assets.items():
            staged = sandbox.stage_image(path)
            if staged is None:
                notes.append(f"{key}：{sandbox.warnings[-1]}")
            assets[key] = "/" + staged if staged else None
        code = source.typst_code.splitlines()
        package = Path(__file__).resolve().parents[1]
        inputs = dict(source.sys_inputs)
        with TemporaryDirectory(prefix="tutoros-typst-") as directory:
            root = Path(directory)
            for folder in ("templates", "vendor"):
                shutil.copytree(package / folder, root / folder)
            (root / "assets").mkdir()
            (root / "packages").mkdir()
            for key, data in sandbox.assets.items():
                (root / key).write_bytes(data)
            (root / "assets.json").write_text(json.dumps(assets), encoding="utf8")
            start = perf_counter()
            fallbacks = dict(source.formula_fallbacks)
            while True:
                main = "\n".join(code)
                (root / "main.typ").write_text(main, encoding="utf8")
                try:
                    if selected == "typst-py" and typst is None:
                        raise ImportError("typst-py 未安装")
                    if "font-families" not in inputs:
                        if selected == "typst-py":
                            families = typst.Fonts(font_paths=self.fonts).families()
                        else:
                            cmd = ["typst", "fonts"]
                            for path in self.fonts:
                                cmd.extend(["--font-path", path])
                            families = subprocess.check_output(cmd, encoding="utf8").splitlines()
                        inputs["font-families"] = json.dumps(families, ensure_ascii=False)
                    pdf, extra = _compile(root, inputs, self.fonts, selected)
                    if not pdf.startswith(b"%PDF-"):
                        raise RuntimeError("引擎未返回有效 PDF")
                    result = RenderResult(pdf, selected, (perf_counter()-start)*1000,
                                          list(dict.fromkeys([*notes, *extra])), main)
                    if _allow_compact and profile.mode == "student_exam":
                        pages, tail_chars, is_blank = _pdf_page_stats(pdf)
                        if pages > 1 and (is_blank or tail_chars < 180):
                            best = result
                            best_pages = pages
                            best_blank = is_blank
                            for step in (1, 2):
                                c_ast, c_profile = _compact_ast_profile(ast, profile, step=step)
                                compact_res = self.render(c_ast, c_profile, engine=engine, _allow_compact=False)
                                c_pages, _c_tail, c_blank = _pdf_page_stats(compact_res.pdf_bytes)
                                if 0 < c_pages < best_pages or (c_pages == best_pages and best_blank and not c_blank):
                                    best = compact_res
                                    best_pages = c_pages
                                    best_blank = c_blank
                                if not best_blank and best_pages < pages:
                                    break
                                if not is_blank and step == 1:
                                    break
                            return best
                    return result
                except Exception as exc:
                    diagnostic = getattr(exc, "diagnostic", None) or str(exc)
                    # A valid SVG header can still describe geometry the engine cannot draw.
                    bad = re.search(r"assets[/\\]([0-9a-f]{16}\.(?:svg|png|jpg)):\d+", diagnostic)
                    if bad:
                        name = "/assets/" + bad[1]
                        keys = [key for key, path in assets.items() if path == name]
                        if keys:
                            for key in keys:
                                assets[key] = None
                                notes.append(f"{key}：图片无法解码，使用占位框。")
                            (root / "assets.json").write_text(json.dumps(assets), encoding="utf8")
                            continue
                    location = re.search(r"main\.typ:(\d+):", diagnostic)
                    line = int(location[1]) if location else None
                    if line in fallbacks:
                        code[line-1] = fallbacks.pop(line)
                        notes.append(f"第 {line} 行公式无法排版，已保留原文。")
                        continue
                    if selected == "typst-py" and engine == "auto" and shutil.which("typst"):
                        selected = "cli"
                        notes.append("typst-py 编译失败，已切换 CLI。")
                        inputs.pop("font-families", None)
                        continue
                    at = line or 1
                    snippet = "\n".join(f"{i+1}: {code[i]}" for i in range(max(0, at-3), min(len(code), at+2)))
                    raise TypstCompilationError("Typst 编译失败\n" + diagnostic, selected, diagnostic, snippet) from exc

    async def arender(self, ast, profile, engine="auto") -> RenderResult:
        return await asyncio.to_thread(self.render, ast, profile, engine)
