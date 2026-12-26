import copy
import io
import json
import sys
import zipfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = REPO_ROOT / "samples"
FIXTURES_DIR = SAMPLES_DIR / "fixtures"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _import_backend_module(mod_name: str):
    try:
        return pytest.importorskip(f"backend.{mod_name}", reason=f"backend.{mod_name} not ready")
    except (ImportError, ModuleNotFoundError) as exc:
        pytest.skip(f"backend.{mod_name} unavailable: {exc}")


def _iter_questions(doc: dict):
    for sec in doc.get("sections", []):
        for grp in sec.get("groups", []):
            for q in grp.get("questions", []):
                yield sec, grp, q


def test_backend_text_parser_english_and_math():
    text_parser = _import_backend_module("text_parser")

    eng_raw = (SAMPLES_DIR / "english_sample.txt").read_text(encoding="utf-8")
    eng_res = text_parser.parse_paste_text(eng_raw, subject_id="english")
    eng_doc = eng_res["draft"]
    eng_qs = list(_iter_questions(eng_doc))
    assert len(eng_qs) == 7
    assert any(grp.get("passage_body") for _, grp, _ in eng_qs)

    math_raw = (SAMPLES_DIR / "math_sample.txt").read_text(encoding="utf-8")
    math_res = text_parser.parse_paste_text(math_raw, subject_id="math")
    math_doc = math_res["draft"]
    math_qs = list(_iter_questions(math_doc))
    assert len(math_qs) == 6
    assert any("$" in q["stem"] for _, _, q in math_qs)


def test_backend_text_parser_boundary_fixtures():
    text_parser = _import_backend_module("text_parser")

    # 1. unparsed_blocks.txt
    unparsed_raw = (FIXTURES_DIR / "unparsed_blocks.txt").read_text(encoding="utf-8")
    unparsed_doc = text_parser.parse_paste_text(unparsed_raw)["draft"]
    assert len(unparsed_doc["unparsed_blocks"]) >= 1
    for blk in unparsed_doc["unparsed_blocks"]:
        span = blk["span"]
        assert unparsed_raw[span["start"]:span["end"]] == blk["raw"]

    # 2. missing_answers.txt
    missing_raw = (FIXTURES_DIR / "missing_answers.txt").read_text(encoding="utf-8")
    missing_doc = text_parser.parse_paste_text(missing_raw)["draft"]
    missing_qs = [q for _, _, q in _iter_questions(missing_doc)]
    assert len(missing_qs) == 2
    assert missing_qs[0]["answers"] == ["A"]
    assert missing_qs[1]["answers"] == []

    # 3. unclosed_passage.txt (V1.1 auto-closes unclosed passage on subsequent question with warning)
    unclosed_raw = (FIXTURES_DIR / "unclosed_passage.txt").read_text(encoding="utf-8")
    unclosed_res = text_parser.parse_paste_text(unclosed_raw)
    unclosed_doc = unclosed_res["draft"]
    unclosed_qs = [q for _, _, q in _iter_questions(unclosed_doc)]
    assert len(unclosed_qs) == 2
    assert any(w.get("code") == "passage_auto_closed" for w in unclosed_res.get("warnings", []))

    # 4. broken_math.txt
    broken_raw = (FIXTURES_DIR / "broken_math.txt").read_text(encoding="utf-8")
    broken_doc = text_parser.parse_paste_text(broken_raw, subject_id="math")["draft"]
    broken_qs = [q for _, _, q in _iter_questions(broken_doc)]
    assert len(broken_qs) == 2
    assert "\\unknowncmd{x}" in broken_qs[1]["stem"]


def test_backend_draft_check_and_plan_export():
    draft_check = _import_backend_module("draft_check")
    text_parser = _import_backend_module("text_parser")

    missing_doc = json.loads((FIXTURES_DIR / "missing_image.json").read_text(encoding="utf-8"))
    report = draft_check.check_paper(missing_doc, has_asset=lambda _: False)
    assert any(err["level"] == "error" and err["code"] == "missing_image" for err in report["errors"])

    plan = draft_check.plan_export(missing_doc, has_asset=lambda _: False)
    assert len(plan["skipped"]) >= 1
    assert plan["printable_question_count"] == 0

    broken_raw = (FIXTURES_DIR / "broken_math.txt").read_text(encoding="utf-8")
    broken_doc = text_parser.parse_paste_text(broken_raw, subject_id="math")["draft"]
    broken_report = draft_check.check_paper(broken_doc)
    all_issues = broken_report["errors"] + broken_report["warnings"]
    assert any(issue["code"] == "broken_math" for issue in all_issues)


def test_backend_store_conflict_lock_and_reopen(tmp_path: Path):
    store_mod = _import_backend_module("store")
    store = store_mod.PaperStore(tmp_path)

    doc = json.loads((SAMPLES_DIR / "english_sample.json").read_text(encoding="utf-8"))
    created = store.create_paper(copy.deepcopy(doc))
    paper_id = created["meta"]["id"]
    assert created["meta"]["revision"] == 1
    assert len(created["meta"]["version_digest"]) == 64

    reopened = store.get_paper(paper_id)
    assert reopened == created

    modified = copy.deepcopy(created)
    modified["meta"]["title"] = "高一英语期中综合能力检测（修订版）"
    updated = store.update_paper(
        paper_id,
        modified,
        expected_revision=1,
        expected_digest=created["meta"]["version_digest"],
    )
    assert updated["meta"]["revision"] == 2
    assert updated["meta"]["version_digest"] != created["meta"]["version_digest"]

    with pytest.raises(store_mod.ConflictError):
        store.update_paper(
            paper_id,
            modified,
            expected_revision=1,
            expected_digest=created["meta"]["version_digest"],
        )


def test_backend_to_material_and_word_pdf_exports(tmp_path: Path):
    to_mat = _import_backend_module("to_material")
    render_word = _import_backend_module("render_word")
    main_mod = _import_backend_module("main")
    fastapi_testclient = pytest.importorskip("fastapi.testclient")

    eng_doc = json.loads((SAMPLES_DIR / "english_sample.json").read_text(encoding="utf-8"))
    stu_mat = to_mat.to_material(eng_doc, audience="student")
    tea_mat = to_mat.to_material(eng_doc, audience="teacher")

    # Student material must strip answers, explanation, rubric, sources, unparsed_blocks
    assert "sources" not in stu_mat
    assert "unparsed_blocks" not in stu_mat
    for sec in stu_mat["resolved_spec"]["sections"]:
        for q in sec.get("questions", []):
            assert q.get("answers", []) == []
            assert q.get("explanation", "") == ""
            assert q.get("rubric", []) == []

    # Word bank with shared passage must keep question stems
    wb_secs = [sec for sec in stu_mat["resolved_spec"]["sections"] if sec.get("section_type") == "word_bank"]
    assert len(wb_secs) == 1
    assert any("备选词" in str(sec) for sec in stu_mat["paper"]["sections"])

    # Teacher material keeps answers/explanations
    tea_qs = [
        q
        for sec in tea_mat["paper"]["sections"]
        for grp in sec.get("groups", [])
        for q in grp.get("questions", [])
    ]
    assert any(q.get("answers") for q in tea_qs)

    # Both Word and PDF use this material projection. Quick copies omit teaching notes.
    quick = to_mat.to_material(eng_doc, audience="teacher_quick")
    quick_qs = [
        q for sec in quick["paper"]["sections"]
        for group in sec["groups"] for q in group["questions"]
    ]
    assert [q["answers"] for q in quick_qs] == [q["answers"] for q in tea_qs]
    assert all(not q["explanation"] and "rubric" not in q["payload"] for q in quick_qs)
    quick_docx = render_word.render_word_bytes(quick, "teacher_quick")
    with zipfile.ZipFile(io.BytesIO(quick_docx)) as zf:
        quick_xml = zf.read("word/document.xml").decode("utf-8")
        assert "简答版" in quick_xml and "教师速讲版" not in quick_xml

    # Word export (.docx) checks on math_sample (with native oMath)
    math_doc = json.loads((SAMPLES_DIR / "math_sample.json").read_text(encoding="utf-8"))
    # Strip image media for pure Word oMath check without needing PNG assets
    math_no_img = copy.deepcopy(math_doc)
    for _, _, q in _iter_questions(math_no_img):
        q["media"] = [m for m in q.get("media", []) if m.get("type") != "image"]

    stu_docx = render_word.render_word_bytes(to_mat.to_material(math_no_img, audience="student"), "student")
    tea_docx = render_word.render_word_bytes(to_mat.to_material(math_no_img, audience="teacher"), "teacher")

    with zipfile.ZipFile(io.BytesIO(stu_docx)) as zf:
        core_xml = zf.read("docProps/core.xml").decode("utf-8")
        doc_xml = zf.read("word/document.xml").decode("utf-8")
        assert "TutorOS/Print:1" in core_xml
        assert "oMath" in doc_xml
        assert "利用垂直定义与勾股定理即可得证" not in doc_xml

    with zipfile.ZipFile(io.BytesIO(tea_docx)) as zf:
        tea_xml = zf.read("word/document.xml").decode("utf-8")
        assert "利用垂直定义与勾股定理即可得证" in tea_xml

    # FastAPI TestClient PDF export + 409 stale revision check
    app = main_mod.create_app(data_dir=tmp_path)
    client = fastapi_testclient.TestClient(app)
    resp_create = client.post("/api/papers", json=eng_doc)
    assert resp_create.status_code in (200, 201)
    body = resp_create.json()
    created = body.get("document", body)
    paper_id = created["meta"]["id"]
    rev = created["meta"]["revision"]
    digest = created["meta"]["version_digest"]

    resp_pdf = client.post(
        f"/api/papers/{paper_id}/export",
        json={
            "revision": rev,
            "version_digest": digest,
            "audience": "student",
            "format": "pdf",
            "print_profile": {"preset": "a4_1", "show_binding_line": False},
        },
    )
    assert resp_pdf.status_code == 200
    assert resp_pdf.content.startswith(b"%PDF-")
    assert resp_pdf.headers.get("X-Paper-Revision") == str(rev)

    resp_stale = client.post(
        f"/api/papers/{paper_id}/export",
        json={
            "revision": rev + 99,
            "version_digest": digest,
            "audience": "student",
            "format": "pdf",
            "print_profile": {"preset": "a4_1", "show_binding_line": False},
        },
    )
    assert resp_stale.status_code == 409


def test_paper_zip_bundle_roundtrip_and_validation(tmp_path: Path):
    import io
    import zipfile
    from fastapi.testclient import TestClient
    from backend.main import create_app

    app = create_app(data_dir=tmp_path)
    client = TestClient(app)

    from PIL import Image

    png_buf = io.BytesIO()
    Image.new("RGB", (2, 2), color=(255, 0, 0)).save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()
    up_resp = client.post("/api/assets", files={"file": ("fig.png", png_bytes, "image/png")})
    assert up_resp.status_code == 200
    asset_id = up_resp.json()["asset_id"]

    doc = json.loads((SAMPLES_DIR / "math_sample.json").read_text(encoding="utf-8"))
    doc["meta"]["title"] = "离线包测试卷"
    doc["sections"][0]["groups"][0]["questions"][0]["media"] = [
        {"type": "image", "asset_id": asset_id, "alt": "几何图"}
    ]
    create_resp = client.post("/api/papers", json=doc)
    assert create_resp.status_code == 201, create_resp.text
    paper_id = create_resp.json()["document"]["meta"]["id"]

    bundle_resp = client.get(f"/api/papers/{paper_id}/bundle")
    assert bundle_resp.status_code == 200
    assert bundle_resp.headers["content-type"].startswith("application/zip")

    with zipfile.ZipFile(io.BytesIO(bundle_resp.content), "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        assert "paper.json" in names
        assert f"assets/{asset_id}.png" in names

    # Import into a fresh isolated store
    app2 = create_app(data_dir=tmp_path / "store2")
    client2 = TestClient(app2)
    imp_resp = client2.post(
        "/api/papers/import-bundle",
        files={"file": ("test.paper.zip", bundle_resp.content, "application/zip")},
    )
    assert imp_resp.status_code == 201
    imported_doc = imp_resp.json()["document"]
    assert imported_doc["meta"]["title"] == "离线包测试卷"
    assert client2.get(f"/api/assets/{asset_id}").status_code == 200

    # Invalid ZIP returns 422
    bad_resp = client2.post(
        "/api/papers/import-bundle",
        files={"file": ("bad.paper.zip", b"not-a-zip", "application/zip")},
    )
    assert bad_resp.status_code == 422
