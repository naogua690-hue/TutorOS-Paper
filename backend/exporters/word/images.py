"""Images for render word."""
from __future__ import annotations

from PIL import Image, ImageOps
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.part import Part
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree
from backend.figures.quantities import native_svg
from backend.figures.overlay import composite
from backend.diagrams import verify_image_bytes
from backend.exporters.word.common import ImageResolver
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Mm
from io import BytesIO


def _attach_vector(p, pic, svg):
    # Office 2016+ reads the SVG extension. Older Word keeps the PNG fallback.
    package = p.part.package
    name = package.next_partname("/word/media/quantity%d.svg")
    rel = p.part.relate_to(Part(name, "image/svg+xml", svg, package), RT.IMAGE)
    extensions = OxmlElement("a:extLst")
    ext = OxmlElement("a:ext")
    ext.set("uri", "{96DAC541-7B7A-43D3-8B79-37D633B846F1}")
    namespace = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
    node = etree.SubElement(ext, "{%s}svgBlip" % namespace, nsmap={"asvg": namespace})
    node.set(qn("r:embed"), rel)
    extensions.append(ext)
    pic._inline.graphic.graphicData.pic.blipFill.blip.append(extensions)


def _picture(p, image_resolver: ImageResolver | None, block: dict, *, compact: bool = False, ultra_compact: bool = False, width_mm: float | None = None) -> None:
    if image_resolver is None:
        raise ValueError("缺少题图加载器，无法嵌入图片。")
    raw = verify_image_bytes(image_resolver(block))
    if block.get("overlay"):
        raw = composite(raw, block["overlay"])
    max_w = 58.0 if ultra_compact else (68.0 if compact else 105.0)
    max_h = 22.0 if ultra_compact else (26.0 if compact else 50.0)
    if width_mm:
        max_w, max_h = width_mm, width_mm * 0.6
    with Image.open(BytesIO(raw)) as img:
        if img.format == "WEBP" or img.getexif().get(274, 1) != 1:
            normalized = ImageOps.exif_transpose(img)
            output = BytesIO()
            normalized.save(output, "PNG")
            raw = output.getvalue()
            img = normalized
        scale = min(max_w / img.width, max_h / img.height)
        target_w = max(10.0, min(115.0, img.width * scale))
        target_h = img.height * (target_w / img.width)
        if target_h > 95.0:
            target_w *= 95.0 / target_h
        pic = p.add_run().add_picture(BytesIO(raw), width=Mm(target_w))
        pic._inline.docPr.set("descr", block.get("alt", "题图"))
        svg = native_svg(raw)
        if svg:
            _attach_vector(p, pic, svg)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_together = True
