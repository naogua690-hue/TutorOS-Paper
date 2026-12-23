"""Package the Paper master for Windows, the web and mobile launchers."""
from __future__ import annotations

import shutil
import struct
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
ASSETS_ICO = REPO_ROOT / "assets" / "tutoros-paper.ico"
PUBLIC_ICO = REPO_ROOT / "web" / "public" / "favicon.ico"
ICO_SIZES = (16, 32, 48, 64, 128, 256)


def write_multi_res_ico(out_path: Path) -> None:
    """Write a true multi-resolution ICO containing PNG-compressed layers for all 6 sizes."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    src = Image.open(REPO_ROOT / "assets" / "paper-master.png").convert("RGBA")
    for size in (96, 180, 192, 512):
        src.resize((size,size), Image.Resampling.LANCZOS).save(PUBLIC_ICO.parent / f"paper-{size}.png")
    # Native launcher resources are kept outside the web bundle.
    for density, size in zip(("mdpi","hdpi","xhdpi","xxhdpi","xxxhdpi"),(48,72,96,144,192)):
        folder = REPO_ROOT / "assets" / "android" / f"mipmap-{density}"
        folder.mkdir(parents=True,exist_ok=True)
        icon = src.resize((size,size), Image.Resampling.LANCZOS)
        icon.save(folder / "ic_launcher.png")
        icon.save(folder / "ic_launcher_round.png")

    # Pack PNG-encoded frames directly inside ICO container so every single size
    # (16, 32, 48, 64, 128, 256) is guaranteed present and crystal clear.
    import io

    frames: list[tuple[int, bytes]] = []
    for sz in ICO_SIZES:
        resized = src.resize((sz, sz), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        resized.save(buf, format="PNG")
        frames.append((sz, buf.getvalue()))

    header = struct.pack("<HHH", 0, 1, len(frames))
    dir_entries = bytearray()
    payload = bytearray()
    offset = 6 + 16 * len(frames)

    for sz, png_bytes in frames:
        dim_byte = 0 if sz >= 256 else sz
        dir_entries.extend(
            struct.pack(
                "<BBBBHHII",
                dim_byte,
                dim_byte,
                0,
                0,
                1,
                32,
                len(png_bytes),
                offset,
            )
        )
        payload.extend(png_bytes)
        offset += len(png_bytes)

    out_path.write_bytes(header + bytes(dir_entries) + bytes(payload))


def main() -> None:
    write_multi_res_ico(ASSETS_ICO)
    PUBLIC_ICO.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ASSETS_ICO, PUBLIC_ICO)
    shutil.copyfile(ASSETS_ICO, PUBLIC_ICO.with_name("paper-v3.ico"))
    shutil.copyfile(ASSETS_ICO, ASSETS_ICO.with_name("tutoros-paper-v3.ico"))
    print(f"Generated {ASSETS_ICO} ({ASSETS_ICO.stat().st_size} bytes)")
    print(f"Synced    {PUBLIC_ICO} ({PUBLIC_ICO.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
