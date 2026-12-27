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


def test_control_parser_no_swallow_next_question_with_inline_score_after_rubric():
    """Rubric state must NOT swallow the next sequential question (even with '(6分)') while keeping numbered rubric sub-items."""
    from backend.parsing.parser import parse_paste_text

    # Unseen subject (Geography) where Q5 has rubric, followed by Q6 "(2) ...（6分）" and Q7 "(3) ...（10分）"
    raw_geo = (
        "标题：八年级地理阶段测验（共30分）\n"
        "大题：一、选择题 | 选择题 | 2\n"
        "1. 题1\nA. 甲\nB. 乙\n答案：A\n"
        "2. 题2\nA. 甲\nB. 乙\n答案：B\n"
        "3. 题3\nA. 甲\nB. 乙\n答案：A\n"
        "4. 题4\nA. 甲\nB. 乙\n答案：B\n"
        "大题：二、综合分析题 | 简答题 | 6\n"
        "材料：\n某流域近年降水与径流变化记录。\n材料结束\n"
        "5. （1）概括该流域降水变化特征。（6分）\n"
        "分值：6\n"
        "答案：降水呈波动下降趋势。\n"
        "解析：读材料即可概括。\n"
        "评分：答出波动下降得4分，结合数据得2分。\n"
        "6. （2）分析人类活动对径流的影响。（6分）\n"
        "分值：6\n"
        "答案：上游修建水库和农业引水导致下游径流减少。\n"
        "解析：结合流域开发分析。\n"
        "评分：答出修建水库得3分，答出农业引水得3分。\n"
        "7. （3）提出流域可持续治理建议。（10分）\n"
        "分值：10\n"
        "答案：节水灌溉、生态补水、立法保护。\n"
        "解析：多维度提出治理措施。\n"
        "评分：\n"
        "1. 节水措施得4分\n"
        "2. 生态修复得3分\n"
        "3. 制度保障得3分\n"
    )
    res = parse_paste_text(raw_geo, subject_id="geography")
    doc = res["draft"]
    qs = [q for s in doc["sections"] for g in s["groups"] for q in g["questions"]]
    assert len(qs) == 7
    assert doc["unparsed_blocks"] == []
    # Numbered rubric sub-items (1., 2., 3.) inside Q7 must remain inside Q7.rubric
    assert len(qs[6]["rubric"]) == 3
    assert collect_unready_p0_items(doc) == []

    # Substantive parse-loss unparsed block MUST block even when title has no declared total score
    doc_loss = _single_q_doc(
        subject_id="biology",
        title="生物随堂小练",
        points=6,
        rubric=["全对得6分。"],
        unparsed_blocks=[{"raw": "分值：8", "reason": "重复的分值字段", "after_id": "q_1"}],
    )
    assert any(i["code"] == "parse_loss" for i in collect_unready_p0_items(doc_loss))


def test_control_borderless_pipe_table_positive_and_negative():
    """Borderless pipe tables satisfy table references across subjects, while prose pipes still trigger missing_table."""
    # Positive: 4-col borderless pipe table in unseen Biology passage
    doc_bio = _single_q_doc(
        subject_id="biology",
        passage=(
            "下表记录了不同光照强度下某植物光合速率变化：\n"
            "组别 | 光照强度/klx | 温度/℃ | 产氧速率\n"
            "1 | 2 | 25 | 1.2\n"
            "2 | 6 | 25 | 3.5\n"
            "3 | 10 | 25 | 4.8"
        ),
        stem="根据上表数据，分析光照强度对产氧速率的影响。",
        points=4,
        rubric=["答出正相关趋势得2分。", "引用两组数据说明得2分。"],
    )
    assert collect_unready_p0_items(doc_bio) == []

    # Negative: single prose line with '|' is NOT a table -> MUST still trigger missing_table
    doc_prose_pipe = _single_q_doc(
        subject_id="biology",
        passage="实验分组包括：对照组 | 实验组，请结合上表数据回答。",
        stem="根据上表数据得出结论。",
        points=4,
        rubric=["答出结论得4分。"],
    )
    codes = {i["code"] for i in collect_unready_p0_items(doc_prose_pipe)}
    assert "missing_table" in codes


def test_control_repeated_subpart_headers_and_auxiliary_rubric_lines():
    """Repeated subpart headers with consistent totals and auxiliary partial/zero/note lines pass; conflicts still block."""
    # 1) Repeated subpart header across split lines (unseen Politics 12 pts = 4 + 3 + 5)
    rubric_split_ok = [
        "小问1（4分）：答出两点基本原则，每点2分。",
        "小问2（3分）：结合材料说明制度优势得3分。",
        "小问3（5分）：提出可行建议并论证得5分。",
        "小问3（5分）补充档：若仅从社区层面提出具体方案且理由充分，得3-4分。",
        "小问3（5分）扣分细则：脱离材料扣1分；无具体举措得0-1分。",
    ]
    assert verified_rubric_scheme(rubric_split_ok, Decimal("12")) is True
    assert _check_scoring_text_consistency(
        expected=Decimal("12"), stem="", answers=[], explanation="", rubric=rubric_split_ok
    ) is None

    # Adversarial 1: same subpart ID declares conflicting totals (5 vs 4) -> MUST FAIL
    rubric_split_conflict = [
        "小问1（4分）：答出两点基本原则，每点2分。",
        "小问2（3分）：结合材料说明制度优势得3分。",
        "小问3（5分）：提出可行建议并论证得5分。",
        "小问3（4分）补充档：脱离材料扣1分。",
    ]
    assert verified_rubric_scheme(rubric_split_conflict, Decimal("12")) is False
    assert _check_scoring_text_consistency(
        expected=Decimal("12"), stem="", answers=[], explanation="", rubric=rubric_split_conflict
    ) is not None

    # 2) Primary lines + downgraded partial + zero-credit + scoreless note + parenthetical '或' (unseen Biology 4 pts)
    doc_aux_ok = _single_q_doc(
        subject_id="biology",
        stem="说明酶活性受温度影响的原因。",
        points=4,
        rubric=[
            "答出低温抑制活性，或高温破坏空间结构导致失活，得2分。",
            "结合实验数据说明最适温度（如37℃或35℃）附近活性最高，得2分。",
            "只笼统答“温度影响酶活性”而未区分高低温机制的得1分。",
            "答“低温导致酶永久变性”不得分。",
            "说明：等价表述均可给满分，不因术语细微差异扣分。",
        ],
    )
    assert collect_unready_p0_items(doc_aux_ok) == []

    # Adversarial 2: downgraded partial line exceeds expected OR primary sum mismatches -> MUST FAIL
    doc_aux_bad = _single_q_doc(
        subject_id="biology",
        stem="说明酶活性受温度影响的原因。",
        points=4,
        rubric=[
            "答出低温抑制活性得2分。",
            "答出高温失活得3分。",
            "说明：等价表述均可给满分。",
        ],
    )
    codes_bad = {i["code"] for i in collect_unready_p0_items(doc_aux_bad)}
    assert "rubric_score_mismatch" in codes_bad


def test_codex_audit_counterexamples_scoring_exemption_and_optional_subparts():
    """Verify Codex audit counterexamples: explanation total cannot mask rubric sum error; optional-choice subparts do not false-alarm."""
    # Counterexample #2: 10-pt question with rubric 6 + 6 = 12 AND explanation "本题满分10分" -> MUST still trigger rubric_score_mismatch
    doc_masked_error = _single_q_doc(
        subject_id="math",
        stem="解方程并说明过程。",
        points=10,
        explanation="本题满分10分，先列式再计算。",
        rubric=["列式得6分。", "计算得6分。"],
    )
    codes_masked = {i["code"] for i in collect_unready_p0_items(doc_masked_error)}
    assert "rubric_score_mismatch" in codes_masked

    # Counterexample A: 6-pt question with mutually exclusive optional subparts ("任选一题作答") -> MUST NOT trigger subpart_score_sum_mismatch
    doc_optional_choice = _single_q_doc(
        subject_id="history",
        stem="以下两题任选一题作答。\n（1）说明原因（6分）\n（2）分析影响（6分）",
        points=6,
        rubric=["任选一题完整作答得6分。"],
    )
    codes_optional = {i["code"] for i in collect_unready_p0_items(doc_optional_choice)}
    assert "subpart_score_sum_mismatch" not in codes_optional

    # Guardrail: optional choice where a single option exceeds question points (8 > 6) -> MUST still flag subpart_score_sum_mismatch
    doc_optional_overflow = _single_q_doc(
        subject_id="history",
        stem="以下两题任选一题作答。\n（1）说明原因（8分）\n（2）分析影响（6分）",
        points=6,
        rubric=["任选一题完整作答得6分。"],
    )
    codes_overflow = {i["code"] for i in collect_unready_p0_items(doc_optional_overflow)}
    assert "subpart_score_sum_mismatch" in codes_overflow
