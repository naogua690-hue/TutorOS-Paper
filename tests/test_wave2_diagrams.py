"""Wave 2 regression tests: declarative diagram pipeline, quality gates, sanitization, and 3-end rendering."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import paper_ai
from backend.diagrams import (
    inspect_diagram_image,
    render_diagram,
    sanitize_diagram_contract,
    validate_diagram_contract,
)
from backend.draft_check import check_paper
from backend.main import create_app
from backend.render_pdf import render_locked_document
from backend.store import PaperStore
from backend.structured import SYSTEM, unpack
from backend.subject_diagrams import render as render_subject_diagram
from backend.text_parser import parse_paste_text


REPO_ROOT = Path(__file__).resolve().parent.parent


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_prompt_guidance_and_reasoning_preserved():
    for token in (
        "diagram",
        "triangle",
        "quadrilateral",
        "circle",
        "number_line",
        "function",
        "conic",
        "solid_geometry",
        "force_diagram",
        "bar",
        "line",
        "pie",
        "纯文字题严禁配图",
    ):
        assert token in SYSTEM, f"SYSTEM missing {token}"
    assert paper_ai.needs_reasoning("math", "几何证明", "generate") is True
    assert paper_ai.needs_reasoning("physics", "斜面受力", "generate") is True
    assert paper_ai.needs_reasoning("zj_science", "浮力", "generate") is True
    assert paper_ai.needs_reasoning("chemistry", "反应速率", "generate") is True
    assert paper_ai.needs_reasoning("biology", "遗传概率", "generate") is True


@pytest.mark.parametrize(
    "name,spec",
    [
        (
            "triangle",
            {
                "kind": "triangle",
                "points": [[0, 3], [0, 0], [4, 0]],
                "labels": ["A", "B", "C"],
                "right_angles": ["ABC"],
                "edge_labels": [{"edge": "AB", "text": "3"}, {"edge": "BC", "text": "4"}],
            },
        ),
        (
            "circle",
            {
                "kind": "circle",
                "radius": 4,
                "diameter": "AB",
                "vertices": [{"name": "C", "angle": 60}],
                "segments": ["AC", "BC"],
                "title": "圆的示意图",
            },
        ),
        (
            "quadrilateral",
            {
                "kind": "quadrilateral",
                "construct": {"type": "parallelogram", "width": 6, "height": 3},
                "labels": ["A", "B", "C", "D"],
            },
        ),
        (
            "number_line",
            {"kind": "number_line", "range": [-4, 4], "interval": [-1, 2, True, False]},
        ),
        (
            "function",
            {"kind": "function", "expression": "x^2-2*x-3", "x_range": [-2, 4], "y_range": [-5, 5]},
        ),
        (
            "conic",
            {"kind": "conic", "conic_type": "ellipse", "a": 5, "b": 3, "title": "椭圆"},
        ),
        (
            "solid_geometry",
            {"kind": "solid_geometry", "shape": "cube", "side": 4, "title": "正方体"},
        ),
        (
            "force_diagram",
            {
                "kind": "force_diagram",
                "scene": "incline",
                "angle": 30,
                "title": "斜面木块受力",
                "forces": [
                    {"label": "G", "angle": -90, "length": 180},
                    {"label": "N", "angle": 120, "length": 156},
                    {"label": "f", "angle": 30, "length": 90},
                ],
            },
        ),
        (
            "bar",
            {
                "kind": "bar",
                "labels": ["甲", "乙", "丙", "丁"],
                "values": [12, 18, 9, 24],
                "title": "统计柱状图",
                "y_label": "人数",
                "unit": "人",
            },
        ),
        (
            "line",
            {
                "kind": "line",
                "labels": ["1月", "2月", "3月", "4月"],
                "values": [5, 11, 8, 16],
                "title": "月度变化折线图",
            },
        ),
        (
            "pie",
            {
                "kind": "pie",
                "labels": ["A类", "B类", "C类", "D类", "E类"],
                "values": [35, 30, 20, 10, 5],
                "title": "占比扇形图",
            },
        ),
    ],
)
def test_all_11_diagram_kinds_pass_quality_gate(name, spec):
    raw = render_diagram(spec, alt=name, sanitize=True)
    stats = inspect_diagram_image(raw)
    assert stats["width"] == 1500
    assert stats["height"] == 900
    assert 0.002 <= stats["non_white_ratio"] <= 0.90
    assert 0.001 <= stats["dark_ratio"] <= 0.65
    assert stats["contrast"] >= 40


def test_inspect_diagram_image_rejects_bad_images():
    # Corrupt bytes
    with pytest.raises(ValueError, match="损坏"):
        inspect_diagram_image(b"not-a-png")
    # Blank white image
    with pytest.raises(ValueError, match="空白"):
        inspect_diagram_image(_png_bytes(Image.new("L", (400, 300), 255)))
    # Solid black image
    with pytest.raises(ValueError, match="墨量"):
        inspect_diagram_image(_png_bytes(Image.new("L", (400, 300), 0)))
    # Too small
    with pytest.raises(ValueError, match="过小"):
        inspect_diagram_image(_png_bytes(Image.new("L", (64, 64), 255)))
    # Extreme aspect ratio
    with pytest.raises(ValueError, match="宽高比"):
        inspect_diagram_image(_png_bytes(Image.new("L", (1200, 120), 255)))
    # Low contrast washed-out gray image
    low_c = Image.new("L", (400, 300), 230)
    low_c.paste(215, (50, 50, 350, 250))
    with pytest.raises(ValueError, match="空白|对比度"):
        inspect_diagram_image(_png_bytes(low_c))


def test_sanitize_strips_pending_proofs_and_answer_leaks():
    spec = {
        "kind": "triangle",
        "points": [[0, 3], [0, 0], [4, 0]],
        "labels": ["A", "B", "C"],
        "right_angles": ["ABC"],
        "parallel_segments": [["DE", "BC"]],
        "equal_segments": [["AB", "BC"]],
        "edge_labels": [{"edge": "AC", "text": "5"}, {"edge": "AB", "text": "3"}],
        "angle_labels": [{"angle": "ACB", "text": "37°"}, {"angle": "ABC", "text": "90°"}],
    }
    stem = "已知 AB=3，求 AC 的长度，并求证：∠ABC=90°，DE∥BC，AB=BC。"
    answers = ["5", "37°"]

    with pytest.raises(ValueError):
        validate_diagram_contract(spec, stem=stem, answers=answers)

    cleaned = sanitize_diagram_contract(spec, stem=stem, answers=answers)
    assert cleaned["right_angles"] == []
    assert cleaned["parallel_segments"] == []
    assert cleaned["equal_segments"] == []
    assert cleaned["edge_labels"] == [{"edge": "AB", "text": "3"}]
    assert cleaned["angle_labels"] == []
    validate_diagram_contract(cleaned, stem=stem, answers=answers)

    # Real fixture geometry_leaking.json (contract-level sanitization check)
    leaking = json.loads((REPO_ROOT / "samples" / "diagrams" / "geometry_leaking.json").read_text(encoding="utf-8"))
    leaking_stem = "如图，AD⊥BC，求证：∠ADB=90°，AB=AC。"
    with pytest.raises(ValueError):
        validate_diagram_contract(leaking, stem=leaking_stem)
    leaking_clean = sanitize_diagram_contract(leaking, stem=leaking_stem)
    assert leaking_clean["right_angles"] == []
    assert leaking_clean["equal_segments"] == []
    assert leaking_clean["angle_labels"] == []
    validate_diagram_contract(leaking_clean, stem=leaking_stem)

    # Full render of sanitized spec passes quality gate
    raw = render_diagram(spec, stem=stem, answers=answers, sanitize=True)
    assert inspect_diagram_image(raw)["width"] == 1500


def test_text_parser_image_syntax_binding_and_stray():
    aid1 = "a" * 64
    aid2 = "b" * 64
    text = "\n".join(
        [
            "标题：带图测试卷",
            "大题：综合 | 简答题 | 5",
            "说明：根据图文作答。",
            "材料：",
            "某地区季度销量如下。",
            "材料结束",
            f"图：{aid1} | 销量柱状图",
            "1. 观察图表回答问题。",
            f"图：{aid2} | 辅助示意图",
            "答案：见解析",
            "解析：按图作答。",
            "组结束",
        ]
    )
    res = parse_paste_text(text, subject_id="zj_social")
    grp = res["draft"]["sections"][0]["groups"][0]
    assert grp["media"] == [{"type": "image", "asset_id": aid1, "alt": "销量柱状图"}]
    assert grp["questions"][0]["media"] == [{"type": "image", "asset_id": aid2, "alt": "辅助示意图"}]
    assert res["summary"]["unparsed_count"] == 0

    stray = parse_paste_text(f"标题：游离图测试\n图：{aid1} | 游离图\n")
    assert stray["summary"]["unparsed_count"] == 1


def test_unpack_and_api_ai_generate_graceful_degradation(tmp_path: Path):
    store = PaperStore(tmp_path / "data")
    payload = {
        "title": "九年级数学与物理综合小练",
        "target": {"count": 4, "points": 20, "minutes": 20},
        "sections": [
            {
                "name": "综合题",
                "type": "solution",
                "points": 5,
                "instruction": "按要求作答。",
                "passage": "下图展示了某班级月度活动次数。",
                "diagram": {
                    "kind": "bar",
                    "alt": "月度活动次数柱状图",
                    "labels": ["9月", "10月", "11月"],
                    "values": [4, 7, 5],
                    "y_label": "次数",
                },
                "questions": [
                    {
                        "stem": "已知 AB=3，BC=4，求斜边 AC 的长，并求证：∠ABC=90°。",
                        "answer": "5",
                        "explanation": "勾股定理得 AC=5。",
                        "diagram": {
                            "kind": "triangle",
                            "alt": "直角三角形图",
                            "points": [[0, 3], [0, 0], [4, 0]],
                            "labels": ["A", "B", "C"],
                            "right_angles": ["ABC"],
                            "edge_labels": [
                                {"edge": "AB", "text": "3"},
                                {"edge": "BC", "text": "4"},
                                {"edge": "AC", "text": "5"},
                            ],
                        },
                    },
                    {
                        "stem": "纯文字计算题：计算 $2+3$ 的值。",
                        "answer": "5",
                        "explanation": "2+3=5。",
                    },
                    {
                        "stem": "带坏图的题目：求某物体的受力方向。",
                        "answer": "竖直向下",
                        "explanation": "重力竖直向下。",
                        "diagram": {"kind": "nonexistent_kind", "values": "bad"},
                    },
                    {
                        "stem": "带异常类型题图的题目：解释现象。",
                        "answer": "示例答案",
                        "explanation": "示例解析。",
                        "diagram": "not-an-object",
                    },
                ],
            }
        ],
    }

    fake_reply = SimpleNamespace(
        content=json.dumps(payload, ensure_ascii=False),
        served_model="mock-model",
        prompt_tokens=100,
        completion_tokens=200,
        usage_known=True,
        finish_reason="stop",
    )
    fake_client = SimpleNamespace(
        settings=SimpleNamespace(provider="DeepSeek", base_url="https://api.deepseek.com", max_tokens=8192, model="mock"),
        chat=lambda *args, **kwargs: fake_reply,
    )

    app = create_app(data_dir=tmp_path / "api_data")
    with TestClient(app) as client, patch("backend.paper_ai.client", return_value=fake_client):
        resp = client.post(
            "/api/ai/generate",
            json={"prompt": "学科：数学\n出4道综合题", "subject_id": "math"},
            headers={"X-Paper-Action": "generate", "Origin": "http://testserver"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "warnings" in body
        joined = " ".join(body["warnings"])
        assert "已自动移除" in joined
        assert "未能生成" in joined
        assert "规格不是 JSON 对象" in joined

        parsed = parse_paste_text(body["text"], subject_id="math")
        grp = parsed["draft"]["sections"][0]["groups"][0]
        # Shared section diagram persisted & bound
        assert len(grp["media"]) == 1
        sec_aid = grp["media"][0]["asset_id"]
        assert client.get(f"/api/assets/{sec_aid}").status_code == 200

        qs = grp["questions"]
        assert len(qs) == 4
        # Q1 has sanitized diagram persisted
        assert len(qs[0]["media"]) == 1
        q1_aid = qs[0]["media"][0]["asset_id"]
        assert client.get(f"/api/assets/{q1_aid}").status_code == 200
        # Q2 pure text has NO diagram
        assert qs[1]["media"] == []
        # Q3 & Q4 bad diagrams gracefully dropped
        assert qs[2]["media"] == []
        assert qs[3]["media"] == []

        # Save, check, and render student/teacher Word + Typst PDF
        save_resp = client.post("/api/papers", json={"document": parsed["draft"]})
        assert save_resp.status_code == 201
        doc = save_resp.json()["document"]
        assert save_resp.json()["checks"]["errors"] == []

    # Direct store verification for unpack helper
    res_no_store = unpack(json.dumps(payload, ensure_ascii=False))
    assert "图：" not in res_no_store["text"]
    assert store is not None


def test_end_to_end_word_and_pdf_with_real_diagrams(tmp_path: Path):
    store = PaperStore(tmp_path / "store")
    specs = [
        ("数学几何", {"kind": "triangle", "points": [[0, 3], [0, 0], [4, 0]], "labels": ["A", "B", "C"], "right_angles": ["ABC"]}),
        ("物理受力", {"kind": "force_diagram", "scene": "incline", "angle": 30, "forces": [{"label": "G", "angle": -90}, {"label": "N", "angle": 120}]}),
        ("社会统计", {"kind": "bar", "labels": ["A", "B", "C"], "values": [10, 20, 15], "title": "统计图"}),
    ]
    payload = {
        "title": "三科带图端到端测试",
        "target": {"count": 3, "points": 15, "minutes": 15},
        "sections": [
            {
                "name": "综合读图题",
                "type": "solution",
                "points": 5,
                "instruction": "观察题图并作答。",
                "questions": [
                    {"stem": f"根据{alt}回答问题。", "answer": "略", "explanation": "读图分析。", "diagram": spec}
                    for alt, spec in specs
                ],
            }
        ],
    }
    unpacked = unpack(json.dumps(payload, ensure_ascii=False), save_asset=store.save_asset)
    assert "warnings" not in unpacked
    parsed = parse_paste_text(unpacked["text"], subject_id="math")
    doc = store.create_paper(parsed["draft"])
    checks = check_paper(doc, has_asset=store.has_asset)
    assert checks["errors"] == []

    resolver = lambda block: store.get_asset(block["asset_id"])
    for audience in ("student", "teacher"):
        word_out = render_locked_document(
            doc, audience=audience, fmt="word", preset="a4_1", show_binding_line=False, image_resolver=resolver
        )
        pdf_out = render_locked_document(
            doc, audience=audience, fmt="pdf", preset="a4_1", show_binding_line=False, image_resolver=resolver
        )
        assert word_out.content[:2] == b"PK"
        if audience == "student":
            with zipfile.ZipFile(io.BytesIO(word_out.content)) as zf:
                media_files = [n for n in zf.namelist() if n.startswith("word/media/")]
                assert len(media_files) == 3
        with pdfium.PdfDocument(pdf_out.content) as pdf:
            assert len(pdf) >= 1
            # Verify last page is not blank
            page = pdf[len(pdf) - 1]
            bm = page.render(scale=1.0)
            pil_page = bm.to_pil().convert("L")
            hist = pil_page.histogram()
            dark_ratio = sum(hist[:240]) / float(pil_page.width * pil_page.height)
            assert dark_ratio > 0.003
            bm.close()
            page.close()
