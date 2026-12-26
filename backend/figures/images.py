"""Images for diagrams."""
from __future__ import annotations

from PIL import Image
from io import BytesIO


def inspect_diagram_image(
    raw: bytes,
    *,
    min_width: int = 100,
    min_height: int = 100,
    max_width: int = 8000,
    max_height: int = 8000,
    min_aspect: float = 0.2,
    max_aspect: float = 5.0,
    min_non_white_ratio: float = 0.002,
    max_non_white_ratio: float = 0.90,
    min_dark_ratio: float = 0.001,
    max_dark_ratio: float = 0.65,
    min_contrast: int = 40,
) -> dict:
    """Validate rendered diagram image integrity, dimensions, aspect ratio, and ink balance."""
    verified = verify_image_bytes(raw)
    with Image.open(BytesIO(verified)) as image:
        gray = image.convert("L")
        width, height = gray.size
        if width < min_width or height < min_height:
            raise ValueError(f"题图尺寸过小（{width}×{height}px），无法清晰印刷。")
        if width > max_width or height > max_height:
            raise ValueError(f"题图尺寸过大（{width}×{height}px）。")
        aspect = width / float(height)
        if not (min_aspect <= aspect <= max_aspect):
            raise ValueError(f"题图宽高比异常（{aspect:.2f}），疑似畸变图。")
        hist = gray.histogram()
        total = float(width * height)
        non_white_ratio = sum(hist[:245]) / total
        dark_ratio = sum(hist[:180]) / total
        lo, hi = gray.getextrema()
        contrast = int(hi - lo)
        if non_white_ratio < min_non_white_ratio or dark_ratio < min_dark_ratio:
            raise ValueError("题图几乎为空白或线条过淡，未通过质量检查。")
        if non_white_ratio > max_non_white_ratio or dark_ratio > max_dark_ratio:
            raise ValueError("题图墨量异常偏高（疑似全黑或损坏渲染），未通过质量检查。")
        if contrast < min_contrast:
            raise ValueError(f"题图对比度不足（{contrast}），未通过质量检查。")
    return {
        "width": width,
        "height": height,
        "aspect_ratio": round(aspect, 3),
        "non_white_ratio": round(non_white_ratio, 4),
        "dark_ratio": round(dark_ratio, 4),
        "contrast": contrast,
    }


def verify_image_bytes(raw: bytes) -> bytes:
    """Verify raw bytes represent a valid, decodable image."""
    if not raw or len(raw) > 20 * 1024 * 1024:
        raise ValueError("题图为空或超过 20 MB。")
    try:
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as image:
            if image.width * image.height > 24_000_000 or getattr(image, "is_animated", False):
                raise ValueError("题图须为 2400 万像素以内的静态图片。")
            image.verify()
        with Image.open(BytesIO(raw)) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("题图损坏，无法读取图片。") from exc
    return raw
