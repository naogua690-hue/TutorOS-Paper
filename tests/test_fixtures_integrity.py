import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = REPO_ROOT / "samples"
DIAGRAMS_DIR = SAMPLES_DIR / "diagrams"
FIXTURES_DIR = SAMPLES_DIR / "fixtures"
TESTS_DIR = REPO_ROOT / "tests"


def semantic_projection(doc: dict) -> dict:
    """Strip sources, server metadata, and normalize entity IDs sequentially."""
    proj = copy.deepcopy(doc)
    proj.pop("sources", None)
    meta = proj.get("meta", {})
    for k in ("id", "revision", "version_digest", "updated_at"):
        meta.pop(k, None)

    for s_idx, sec in enumerate(proj.get("sections", []), start=1):
        sec["id"] = f"sec_{s_idx}"
        for g_idx, grp in enumerate(sec.get("groups", []), start=1):
            grp["id"] = f"grp_{s_idx}_{g_idx}"
            for q_idx, q in enumerate(grp.get("questions", []), start=1):
                q["id"] = f"q_{s_idx}_{g_idx}_{q_idx}"
                for p_idx, part in enumerate(q.get("subparts", []), start=1):
                    part["id"] = f"p_{s_idx}_{g_idx}_{q_idx}_{p_idx}"
    return proj


def test_unicode_codepoint_span_slicing():
    raw_source = (FIXTURES_DIR / "unparsed_blocks.txt").read_text(encoding="utf-8")
    doc = json.loads((FIXTURES_DIR / "unparsed_blocks_expected.json").read_text(encoding="utf-8"))
    blocks = doc["unparsed_blocks"]
    assert len(blocks) >= 5
    for blk in blocks:
        span = blk["span"]
        assert raw_source[span["start"]:span["end"]] == blk["raw"]


def test_three_entries_semantic_equivalence():
    bundle = json.loads((FIXTURES_DIR / "three_entries_equiv.json").read_text(encoding="utf-8"))
    p_paste = semantic_projection(bundle["paste"])
    p_clip = semantic_projection(bundle["clipboard"])
    p_api = semantic_projection(bundle["api"])
    assert p_paste == p_clip == p_api


def test_rectangular_tables_in_samples():
    math_doc = json.loads((SAMPLES_DIR / "math_sample.json").read_text(encoding="utf-8"))
    tables = []
    for sec in math_doc["sections"]:
        for grp in sec["groups"]:
            for m in grp.get("media", []):
                if m.get("type") == "table":
                    tables.append(m)
            for q in grp["questions"]:
                for m in q.get("media", []):
                    if m.get("type") == "table":
                        tables.append(m)
    assert len(tables) >= 1
    for tbl in tables:
        rows = tbl["rows"]
        col_count = len(rows[0])
        assert col_count >= 1
        assert all(len(r) == col_count for r in rows)


def test_diagram_anti_leakage_and_force_spec():
    clean = json.loads((DIAGRAMS_DIR / "geometry_clean.json").read_text(encoding="utf-8"))
    leaking = json.loads((DIAGRAMS_DIR / "geometry_leaking.json").read_text(encoding="utf-8"))
    force = json.loads((DIAGRAMS_DIR / "force_incline.json").read_text(encoding="utf-8"))

    assert clean["right_angles"] == []
    assert clean["equal_segments"] == []
    assert clean["angle_labels"] == []

    # Leaking fixture intentionally marks pending proof targets
    assert len(leaking["right_angles"]) > 0
    assert len(leaking["equal_segments"]) > 0

    assert force["kind"] == "force_diagram"
    assert force["scene"] == "incline"
    assert isinstance(force["forces"], list) and len(force["forces"]) == 3


def test_missing_image_fixture_references_nonexistent_asset():
    doc = json.loads((FIXTURES_DIR / "missing_image.json").read_text(encoding="utf-8"))
    asset_id = doc["sections"][0]["groups"][0]["questions"][0]["media"][0]["asset_id"]
    existing_hashes = {
        hashlib.sha256(p.read_bytes()).hexdigest()
        for p in DIAGRAMS_DIR.glob("*.json")
    }
    assert asset_id not in existing_hashes


def test_zero_absolute_paths_in_samples_and_tests():
    abs_path_re = re.compile(r"(?:[A-Za-z]:\\Users\\|/Users/)")
    for folder in (SAMPLES_DIR, TESTS_DIR):
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix in {".txt", ".json", ".py"}:
                if path.name == "test_fixtures_integrity.py":
                    continue
                content = path.read_text(encoding="utf-8")
                assert not abs_path_re.search(content), f"Absolute user path found in {path}"
