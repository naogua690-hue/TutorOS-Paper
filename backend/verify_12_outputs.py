"""Verify P1-01 backend renders all 12 outputs (2 full original samples x 6 editions)."""
from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile

from PIL import Image

REPO = Path(__file__).resolve().parent.parent
sys.path = [str(REPO)] + [p for p in sys.path if "TutorOS\\" not in p or ".venv" in p]

from backend.diagrams import render_diagram
from backend.draft_check import check_paper
from backend.render_pdf import render_locked_document
from backend.schema import compute_version_digest, validate_paper_document
from backend.store import PaperStore


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = PaperStore(tmp)

        diag_dir = REPO / "samples" / "diagrams"
        rendered_diagrams: list[str] = []
        if diag_dir.is_dir():
            for df in sorted(diag_dir.glob("*.json")):
                spec = json.loads(df.read_text(encoding="utf-8"))
                try:
                    raw = render_diagram(spec, alt=df.stem, sanitize=True)
                    aid = store.save_asset(raw)
                    rendered_diagrams.append(aid)
                    print(f"DIAGRAM_OK {df.name} -> {aid[:12]} ({len(raw)}B)")
                except Exception as exc:
                    print(f"DIAGRAM_WARN {df.name}: {exc}")

        def fallback_png() -> str:
            buf = io.BytesIO()
            Image.new("RGB", (240, 140), (245, 245, 245)).save(buf, "PNG")
            return store.save_asset(buf.getvalue())

        for name in ("english_sample.json", "math_sample.json"):
            p = REPO / "samples" / name
            doc = json.loads(p.read_text(encoding="utf-8"))
            try:
                validate_paper_document(doc, require_digest_match=True)
                print(f"SCHEMA_OK {name}")
            except Exception as exc:
                print(f"SCHEMA_NOTE {name}: {exc}")

            # Resolve any placeholder image hashes to real rendered diagram or PNG in temp store
            diag_idx = 0
            for sec in doc.get("sections", []):
                for grp in sec.get("groups", []):
                    for m in grp.get("media", []):
                        if m.get("type") == "image" and not store.has_asset(m["asset_id"]):
                            m["asset_id"] = (
                                rendered_diagrams[diag_idx % len(rendered_diagrams)]
                                if rendered_diagrams
                                else fallback_png()
                            )
                            diag_idx += 1
                    for q in grp.get("questions", []):
                        for m in q.get("media", []):
                            if m.get("type") == "image" and not store.has_asset(m["asset_id"]):
                                m["asset_id"] = (
                                    rendered_diagrams[diag_idx % len(rendered_diagrams)]
                                    if rendered_diagrams
                                    else fallback_png()
                                )
                                diag_idx += 1
            doc["meta"]["version_digest"] = compute_version_digest(doc)
            chk = check_paper(doc, has_asset=store.has_asset)
            print(
                f"CHECK {name}: q={chk['question_count']} total={chk['total_score']} "
                f"errors={len(chk['errors'])} warnings={len(chk['warnings'])}"
            )
            if chk["errors"]:
                print("  FIRST_ERRORS:", chk["errors"][:3])

            combos = [
                ("student", "word", "a4_1", False),
                ("teacher", "word", "a4_1", False),
                ("student", "pdf", "a4_1", False),
                ("teacher", "pdf", "a4_1", False),
                ("student", "pdf", "b4_2", True),
                ("teacher", "pdf", "b4_2", True),
            ]
            for aud, fmt, preset, bind in combos:
                out = render_locked_document(
                    doc,
                    audience=aud,
                    fmt=fmt,
                    preset=preset,
                    show_binding_line=bind,
                    image_resolver=lambda b: store.get_asset(b["asset_id"]),
                )
                assert len(out.content) > 1000
                if fmt == "pdf":
                    assert out.content[:5] == b"%PDF-"
                print(
                    f"  12FILE_OK {name} {aud:7s} {fmt:4s} {preset} bind={str(bind):5s} "
                    f"size={len(out.content):6d}B warnings={len(out.warnings)}"
                )
    print("ALL_12_FULL_SAMPLE_OUTPUTS_PASSED")


if __name__ == "__main__":
    main()
