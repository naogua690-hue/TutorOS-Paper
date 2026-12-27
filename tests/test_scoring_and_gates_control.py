"""Generalized and adversarial control tests for scoring, media/timeline, and parse-loss gates."""
from __future__ import annotations

from decimal import Decimal

from backend.exporters.preflight import collect_unready_p0_items
from backend.quality.checks import check_paper
from backend.quality.scoring import _check_scoring_text_consistency, verified_rubric_scheme


def _single_q_doc(
    *,
    subject_id: str = "physics",
    title: str = "单元测试",
    sec_title: str = "解答题",
    sec_type: str = "solution",
    direction: str = "",
    passage: str = "",
    stem: str = "请完成下列各问。",
    points: int = 12,
    answers: list[str] | None = None,
    explanation: str = "",
    rubric: list[str] | None = None,
    media: list[dict] | None = None,
    unparsed_blocks: list[dict] | None = None,
) -> dict:
    return {
        "schema_version": "1.0",
        "meta": {"id": "ctrl_doc", "title": title, "subject_id": subject_id},
        "sections": [
            {
                "id": "sec_1",
                "title": sec_title,
                "section_type": sec_type,
                "student_direction": direction,
                "score_each": points,
                "groups": [
                    {
                        "id": "grp_1",
                        "passage_body": passage,
                        "media": [],
                        "questions": [
                            {
                                "id": "q_1",
                                "qtype": sec_type,
                                "stem": stem,
                                "options": [],
                                "answers": answers if answers is not None else ["参考答案"],
                                "explanation": explanation,
                                "subparts": [],
                                "rubric": rubric if rubric is not None else [],
                                "media": media if media is not None else [],
                                "points_value": points,
                            }
                        ],
                    }
                ],
            }
        ],
        "unparsed_blocks": unparsed_blocks if unparsed_blocks is not None else [],
    }


def test_control_subpart_prefix_variants_positive_across_subjects():
    """Unseen subjects and varied Chinese subpart header formats with partial tiers/caps pass cleanly."""
    cases = [
        (
            "physics",
            12,
            [
                "问1（5分）：写出欧姆定律公式得2分，代入数据算对得3分；答出1个物理量得2分。",
                "问2（7分）：画对等效电路得3分，算出总功率得4分；只算电流最多得3分。",
            ],
        ),
        (
            "biology",
            12,
            [
                "第（1）小问：3分：写出光合作用场所叶绿体得2分，产物氧气得1分。",
                "第（2）小问（4分）：说明光照强度影响得2分，说明二氧化碳浓度影响得2分。",
                "小问（3）（5分）：提出对照方案得2-3分，完整说明单一变量原则得满分5分。",
            ],
        ),
        (
            "politics",
            12,
            [
                "小问一（6分）：结合材料分析法治保障（3分）；联系公民权利义务（3分）。",
                "小问二（6分）：提出两条可行建议每条3分；只写结论未结合材料最多得3分。",
            ],
        ),
        (
            "geography",
            10,
            [
                "第1问（4分）：指出地形特征（2分）；指出气候类型（2分）；错别字每处扣1分。",
                "第2问（6分）：从水源、交通、市场三方面分析，每点2分。",
            ],
        ),
    ]
    for subj, pts, rubric in cases:
        assert verified_rubric_scheme(rubric, Decimal(pts)) is True, f"Expected pass for {subj}"
        doc = _single_q_doc(subject_id=subj, points=pts, rubric=rubric)
        unready = collect_unready_p0_items(doc)
        assert unready == [], f"Unexpected blocker for {subj}: {unready}"


def test_control_subpart_and_cap_adversarial_mismatches_still_blocked():
    """Genuine subpart sum errors, internal step errors, and whole-question cap errors must still block."""
    # 1) Subpart header sum 4 + 3 + 5 = 12 != 13
    bad_sum = [
        "小问1（4分）：写出公式得4分。",
        "小问2（3分）：代入计算得3分。",
        "小问3（5分）：写出结论得5分。",
    ]
    assert verified_rubric_scheme(bad_sum, Decimal(13)) is False
    codes_1 = {i["code"] for i in collect_unready_p0_items(_single_q_doc(points=13, rubric=bad_sum))}
    assert "rubric_score_mismatch" in codes_1

    # 2) Internal subpart arithmetic mismatch (no tier/cap/deduction): 2 + 2 = 4 != 6
    bad_internal = [
        "第1小问（6分）：要点一（2分）；要点二（2分）。",
        "第2小问（4分）：要点三（4分）。",
    ]
    assert verified_rubric_scheme(bad_internal, Decimal(10)) is False
    codes_2 = {i["code"] for i in collect_unready_p0_items(_single_q_doc(points=10, rubric=bad_internal))}
    assert codes_2 & {"rubric_score_mismatch", "rubric_render_conflict"}

    # 3) Contradictory full-mark mention inside subpart (5 != 4 and 5 != 10)
    bad_fullmark = [
        "小问1（4分）：完整写出得满分5分。",
        "小问2（6分）：完整写出得6分。",
    ]
    assert verified_rubric_scheme(bad_fullmark, Decimal(10)) is False

    # 4) Genuine whole-question cap mismatch ("答出任意2点最多得4分" on a 6-pt question)
    warn = _check_scoring_text_consistency(
        expected=Decimal(6),
        stem="请简要分析原因。",
        answers=["答案"],
        explanation="",
        rubric=["每点2分，答出任意2点最多得4分。"],
    )
    assert warn is not None and "4 分" in warn


def test_control_parallel_equivalent_solutions_positive_and_adversarial():
    """2-way and 3-way parallel full-credit solutions pass; any broken branch must still block."""
    # Positive: 2-way physics
    phys_two = [
        "方法1：由受力平衡列式得3分。",
        "方法1：求得加速度得3分。",
        "方法1：算出最终位移得4分。",
        "方法2：由动能定理列式得5分。",
        "方法2：直接求得最终位移得5分。",
        "两种方法任选一种正确解答均给满分。",
    ]
    assert verified_rubric_scheme(phys_two, Decimal(10)) is True
    assert collect_unready_p0_items(_single_q_doc(subject_id="physics", points=10, rubric=phys_two)) == []

    # Positive: 3-way math
    math_three = [
        "方案一：设未知数列方程得4分；求解并检验得4分。",
        "方案二：利用相似三角形列比例得3分；求边长得3分；作答得2分。",
        "方案三：坐标法建系得4分；联立求解得4分。",
        "以上三种方案任选其一均可拿满分。",
    ]
    assert verified_rubric_scheme(math_three, Decimal(8)) is True
    assert collect_unready_p0_items(_single_q_doc(subject_id="math", points=8, rubric=math_three)) == []

    # Adversarial: Branch 2 only sums to 8 != 10 -> MUST block
    broken_branch = [
        "解法一：列方程得4分。",
        "解法一：解方程并检验得6分。",
        "解法二：列方程得3分。",
        "解法二：解方程并检验得5分。",
    ]
    assert verified_rubric_scheme(broken_branch, Decimal(10)) is False
    codes = {i["code"] for i in collect_unready_p0_items(_single_q_doc(subject_id="math", points=10, rubric=broken_branch))}
    assert codes & {"rubric_score_mismatch", "rubric_render_conflict"}


def test_control_timeline_and_diagram_gate_positive_and_safe_controls():
    """Unseen timeline/diagram prose references block when missing, but pass with inline text timeline or negation."""
    # Must block: missing timeline / diagram
    for subj, stem in [
        ("history", "结合材料一和年代尺，概括近代化探索的阶段特征。"),
        ("geography", "根据上述流程图与示意图，说明水循环的主要环节。"),
        ("biology", "依托下列结构图，写出细胞核的功能。"),
    ]:
        doc = _single_q_doc(subject_id=subj, stem=stem, points=6, rubric=["要点完整得6分。"])
        codes = {i["code"] for i in collect_unready_p0_items(doc)}
        assert "missing_diagram" in codes, f"Expected missing_diagram for {subj}: {stem}"

    # Safe control 1: inline chronological text timeline in passage_body
    text_tl_passage = (
        "材料一 近代化时间轴\n"
        "1861年洋务运动；1898年戊戌变法；1911年辛亥革命；1915年新文化运动。"
    )
    doc_tl = _single_q_doc(
        subject_id="history",
        passage=text_tl_passage,
        stem="阅读材料和时间轴，简述思想解放的演进过程。",
        points=6,
        rubric=["要点完整得6分。"],
    )
    assert collect_unready_p0_items(doc_tl) == []

    # Safe control 2: explicit no-diagram negation
    doc_neg = _single_q_doc(
        subject_id="geography",
        stem="本题纯文字描述无须配图，结合上述示意图概念说明地形影响。",
        points=6,
        rubric=["要点完整得6分。"],
    )
    assert collect_unready_p0_items(doc_neg) == []


def test_control_parse_loss_score_shrink_gate_positive_and_safe_controls():
    """Title duration+score declarations and section total declarations catch parse-loss shrink without false alarms."""
    # 1) Title "45分钟50分" vs actual 38 -> MUST block
    doc_title_shrink = _single_q_doc(
        subject_id="physics",
        title="九年级物理45分钟50分单元检测",
        points=38,
        rubric=["全对得38分。"],
    )
    codes_title = {i["code"] for i in collect_unready_p0_items(doc_title_shrink)}
    assert "declared_total_score_mismatch" in codes_title

    # 2) Title has no score, section direction says "共20分" vs actual 12 + unparsed_blocks -> MUST block
    doc_sec_shrink = _single_q_doc(
        subject_id="history",
        title="专题练习",
        sec_title="材料分析题",
        direction="阅读材料，完成下列2个小题，共20分。",
        points=12,
        rubric=["全对得12分。"],
        unparsed_blocks=[{"raw": "2. 被吞掉的题", "reason": "重复的分值字段", "after_id": "q_1"}],
    )
    unready_sec = collect_unready_p0_items(doc_sec_shrink)
    assert any(i["code"] == "declared_total_score_mismatch" and "疑似解析丢题" in i["message"] for i in unready_sec)

    # 3) Safe control: matching title & matching section total -> MUST PASS
    doc_ok = _single_q_doc(
        subject_id="physics",
        title="九年级物理45分钟20分小测",
        direction="本大题共1小题，共20分。",
        points=20,
        rubric=["全对得20分。"],
    )
    assert collect_unready_p0_items(doc_ok) == []
