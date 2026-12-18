"""Standalone P1-01 backend self-verification script (strictly isolated from legacy TutorOS)."""
from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import zipfile

REPO = Path(__file__).resolve().parent.parent
sys.path = [str(REPO)] + [p for p in sys.path if "TutorOS\\" not in p or ".venv" in p]

from fastapi.testclient import TestClient
from backend.main import create_app


def main() -> None:
    # 1. Verify zero legacy tutoros imports
    legacy_mods = [m for m in sys.modules if m == "tutoros" or m.startswith("tutoros.")]
    assert not legacy_mods, f"Legacy tutoros imported: {legacy_mods}"
    print("1. CLEAN_IMPORT_OK (zero legacy tutoros)")

    with tempfile.TemporaryDirectory() as tmp:
        app = create_app(data_dir=tmp)
        client = TestClient(app)

        # 2. Health & Host guard
        r = client.get("/api/health")
        assert r.status_code == 200 and r.json()["ok"] is True
        r_bad_host = client.get("/api/health", headers={"host": "evil.example.com"})
        assert r_bad_host.status_code == 403
        print("2. HEALTH_AND_SECURITY_OK")

        # 3. Parse protocol v1 (shared reading + math fraction + stray text + missing answer)
        paste_text = (
            "标题：午间开放日与代数测试\n"
            "大题：阅读理解 | reading | 2\n"
            "说明：读短文，选择正确答案。\n"
            "材料：\n"
            "The garden opens at noon. Mia brings two cups.\n"
            "材料结束\n"
            "1. When does the garden open?\n"
            "A. At noon.\n"
            "B. At night.\n"
            "答案：A\n"
            "解析：文中写明 at noon。\n"
            "2. What does Mia bring?\n"
            "A. Two bags.\n"
            "B. Two cups.\n"
            "这是一行教师备忘游离文本\n"
            "组结束\n"
            "大题：计算 | calculation | 4\n"
            r"3. 计算 $\frac{1}{2}+\sqrt{9}$。" + "\n"
            r"答案：$\frac{7}{2}$" + "\n"
            "解析：先计算根式。\n"
        )

        pr = client.post("/api/parse", json={"raw_source": paste_text, "subject_id": "math"})
        assert pr.status_code == 200, pr.text
        pdata = pr.json()
        draft = pdata["draft"]
        assert pdata["summary"]["question_count"] == 3
        assert pdata["summary"]["unparsed_count"] == 1
        assert pdata["summary"]["missing_answer_count"] == 1
        ub = draft["unparsed_blocks"][0]
        src_str = draft["sources"][0]["raw_source"]
        assert src_str[ub["span"]["start"] : ub["span"]["end"]] == ub["raw"]
        assert any(
            e["code"] == "missing_answer" and "第 2 题缺答案" in e["message"]
            for e in pdata["checks"]["errors"]
        )
        print("3. PARSER_AND_SPAN_OK")

        # 4. Duplicate key & non-finite rejection
        r_dup = client.post(
            "/api/parse",
            content='{"raw_source":"a","raw_source":"b"}',
            headers={"content-type": "application/json"},
        )
        assert r_dup.status_code == 422
        r_nan = client.post(
            "/api/parse",
            content='{"raw_source": NaN}',
            headers={"content-type": "application/json"},
        )
        assert r_nan.status_code == 422
        print("4. STRICT_JSON_REJECT_OK")

        # 5. Declarative diagram render + proof leakage guard
        geom_spec = {
            "kind": "triangle",
            "construct": {"type": "right_triangle", "labels": ["A", "B", "C"], "right_vertex": "A", "legs": [4, 3]},
            "right_angles": ["BAC"],
            "edge_labels": [{"edge": "AB", "text": "4"}, {"edge": "AC", "text": "3"}],
        }
        r_leak = client.post(
            "/api/diagrams/render",
            json={"spec": geom_spec, "stem": "已知AB=4，AC=3，求证∠BAC=90°。", "sanitize": False},
        )
        assert r_leak.status_code == 422, f"Expected proof leak 422, got {r_leak.status_code}"
        r_san = client.post(
            "/api/diagrams/render",
            json={"spec": geom_spec, "stem": "已知AB=4，AC=3，求证∠BAC=90°。", "sanitize": True},
        )
        assert r_san.status_code == 200, r_san.text
        asset_id = r_san.json()["asset_id"]
        assert len(asset_id) == 64
        print("5. DIAGRAM_RENDER_AND_ANTILEAK_OK:", asset_id[:12])

        # Attach diagram to Q3 and fill Q2 answer so all 3 are printable
        draft["sections"][0]["groups"][0]["questions"][1]["answers"] = ["B"]
        draft["sections"][1]["groups"][0]["questions"][0]["media"].append(
            {"type": "image", "asset_id": asset_id, "alt": "几何示意图"}
        )

        # 6. Create -> Reopen -> No-op Save -> Update -> 409 Conflict
        c = client.post("/api/papers", json={"document": draft})
        assert c.status_code == 201, c.text
        doc1 = c.json()["document"]
        pid = doc1["meta"]["id"]
        assert doc1["meta"]["revision"] == 1
        assert len(doc1["meta"]["version_digest"]) == 64

        reopen = client.get(f"/api/papers/{pid}")
        assert reopen.status_code == 200 and reopen.json()["document"] == doc1

        noop = client.put(
            f"/api/papers/{pid}",
            json={
                "document": doc1,
                "expected_revision": 1,
                "expected_digest": doc1["meta"]["version_digest"],
            },
        )
        assert noop.status_code == 200 and noop.json()["document"]["meta"]["revision"] == 1

        doc_edit = json.loads(json.dumps(doc1))
        doc_edit["meta"]["print_profile"] = {"preset": "b4_2", "show_binding_line": True}
        u = client.put(
            f"/api/papers/{pid}",
            json={
                "document": doc_edit,
                "expected_revision": 1,
                "expected_digest": doc1["meta"]["version_digest"],
            },
        )
        assert u.status_code == 200
        doc2 = u.json()["document"]
        assert doc2["meta"]["revision"] == 2

        stale = client.put(
            f"/api/papers/{pid}",
            json={
                "document": doc_edit,
                "expected_revision": 1,
                "expected_digest": doc1["meta"]["version_digest"],
            },
        )
        assert stale.status_code == 409 and stale.json()["current"]["meta"]["revision"] == 2
        print("6. PERSISTENCE_AND_409_LOCK_OK")

        # 7. Locked export: Word + PDF (student & teacher) + 409 stale export + cache hit
        stale_exp = client.post(
            f"/api/papers/{pid}/export",
            json={
                "revision": 1,
                "version_digest": doc1["meta"]["version_digest"],
                "audience": "student",
                "format": "pdf",
                "print_profile": {"preset": "a4_1", "show_binding_line": False},
            },
        )
        assert stale_exp.status_code == 409

        for aud in ("student", "teacher"):
            w = client.post(
                f"/api/papers/{pid}/export",
                json={
                    "revision": 2,
                    "version_digest": doc2["meta"]["version_digest"],
                    "audience": aud,
                    "format": "word",
                    "print_profile": {"preset": "b4_2", "show_binding_line": True},
                },
            )
            assert w.status_code == 200, w.text
            with zipfile.ZipFile(io.BytesIO(w.content)) as zf:
                xml = zf.read("word/document.xml").decode("utf-8")
                core = zf.read("docProps/core.xml").decode("utf-8")
                assert "TutorOS/Print:1" in core
                assert "oMath" in xml, "Missing native OMML in Word!"
                if aud == "student":
                    assert "先计算根式" not in xml, "Teacher explanation leaked into student Word!"
                    assert "文中写明" not in xml, "Teacher explanation leaked into student Word!"
                else:
                    assert "先计算根式" in xml

            pdf = client.post(
                f"/api/papers/{pid}/export",
                json={
                    "revision": 2,
                    "version_digest": doc2["meta"]["version_digest"],
                    "audience": aud,
                    "format": "pdf",
                    "print_profile": {"preset": "b4_2", "show_binding_line": True},
                },
            )
            assert pdf.status_code == 200, pdf.text
            assert pdf.content[:5] == b"%PDF-"
            assert pdf.headers["X-Paper-Revision"] == "2"
            print(
                f"7. EXPORT_{aud.upper()}_WORD_AND_PDF_OK "
                f"(docx={len(w.content)}B, pdf={len(pdf.content)}B, warnings={pdf.headers['X-Typst-Warnings-Count']})"
            )

        # 8. Preview cache hit
        prev = client.post(
            f"/api/papers/{pid}/preview",
            json={
                "revision": 2,
                "version_digest": doc2["meta"]["version_digest"],
                "audience": "student",
                "print_profile": {"preset": "b4_2", "show_binding_line": True},
            },
        )
        assert prev.status_code == 200 and prev.headers["X-Render-Cache"] == "hit"
        print("8. PREVIEW_CACHE_HIT_OK")

        # 9. Grammar / word_bank with passage & non-empty stem must NOT drop questions
        wb_text = (
            "标题：选词填空防丢题验证\n"
            "大题：选词填空 | word_bank | 2\n"
            "材料：\n"
            "A short shared passage about spring.\n"
            "材料结束\n"
            "1. Please fill in the first blank: ____\n"
            "答案：warm\n"
            "2. Please fill in the second blank: ____\n"
            "答案：flowers\n"
        )
        wb_parse = client.post("/api/parse", json={"raw_source": wb_text, "subject_id": "english"}).json()
        wb_save = client.post("/api/papers", json={"document": wb_parse["draft"]}).json()["document"]
        wb_w = client.post(
            f"/api/papers/{wb_save['meta']['id']}/export",
            json={
                "revision": 1,
                "version_digest": wb_save["meta"]["version_digest"],
                "audience": "student",
                "format": "word",
                "print_profile": {"preset": "a4_1", "show_binding_line": False},
            },
        )
        assert wb_w.status_code == 200, wb_w.text
        with zipfile.ZipFile(io.BytesIO(wb_w.content)) as zf:
            xml = zf.read("word/document.xml").decode("utf-8")
            assert "first blank" in xml and "second blank" in xml, "word_bank with passage dropped question stems!"
        print("9. WORD_BANK_NO_DROP_OK")


if __name__ == "__main__":
    main()
    print("ALL_P1_01_SELFTESTS_PASSED")
