"""Options for structured."""
from __future__ import annotations

import re
from backend.generation.fields import field
from backend.docx_helpers import unescape_literal_newlines


_EMBEDDED_OPT_LINE_RE = re.compile(r"^\s*([A-H])\s*[.．、:：]\s*(.+?)\s*$")
_INLINE_OPT_SEQ_RE = re.compile(
    r"(?:^|(?<=[\s）)？?。：:]))([A-H])\s*[.．、:：]\s*"
)
_OPTION_PREFIX_RE = re.compile(r"^\s*([A-H])\s*[.．、:：]\s*")
_SUBPART_LINE_START_RE = re.compile(r"^\s*[（(]\s*\d{1,2}\s*[）)]")


def _norm_opt_text(text: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKC", str(text or "")).strip()
    s = _OPTION_PREFIX_RE.sub("", s).strip()
    return re.sub(r"\s+", "", s).lower()


def _strip_opt_prefix(text: str) -> tuple[str | None, str]:
    raw = unescape_literal_newlines(str(text or "")).strip()
    m = _OPTION_PREFIX_RE.match(raw)
    if m:
        return m.group(1), raw[m.end():].strip()
    return None, raw


def _extract_embedded_options(stem: str) -> tuple[str, list[tuple[str, str]]]:
    """Extract a trailing or inline A./B./C./D. option block embedded inside stem."""
    raw = unescape_literal_newlines(str(stem or "")).replace("\r", "").strip()
    if not raw:
        return raw, []
    # 1. Multiline embedded options block at the end of stem
    raw_lines = raw.splitlines()
    opt_lines: list[tuple[str, str]] = []
    cut_idx = len(raw_lines)
    for idx in range(len(raw_lines) - 1, -1, -1):
        stripped = raw_lines[idx].strip()
        if not stripped:
            if opt_lines:
                cut_idx = idx
            continue
        m = _EMBEDDED_OPT_LINE_RE.match(stripped)
        if m:
            opt_lines.append((m.group(1), m.group(2).strip()))
            cut_idx = idx
        else:
            break
    if len(opt_lines) >= 2:
        opt_lines.reverse()
        expected = [chr(65 + k) for k in range(len(opt_lines))]
        if [k for k, _ in opt_lines] == expected:
            cleaned = "\n".join(raw_lines[:cut_idx]).rstrip()
            return cleaned, opt_lines

    # 2. Inline embedded options (e.g. "...（ ） A. xxx  B. yyy  C. zzz  D. www")
    matches = list(_INLINE_OPT_SEQ_RE.finditer(raw))
    if len(matches) >= 3:
        # Find the last contiguous sequence starting with A, B, C...
        for start_i in range(len(matches) - 2, -1, -1):
            if matches[start_i].group(1) != "A":
                continue
            seq = [matches[start_i]]
            for j in range(start_i + 1, len(matches)):
                expected_letter = chr(65 + len(seq))
                if matches[j].group(1) == expected_letter:
                    seq.append(matches[j])
                else:
                    break
            if len(seq) >= 3:
                prefix = raw[: seq[0].start()].rstrip()
                parsed: list[tuple[str, str]] = []
                for idx, m_item in enumerate(seq):
                    seg_end = seq[idx + 1].start() if idx + 1 < len(seq) else len(raw)
                    body = raw[m_item.end() : seg_end].strip()
                    parsed.append((m_item.group(1), body))
                if all(t for _, t in parsed):
                    return prefix, parsed
    return raw, []


def _remap_choice_answer_and_expl(
    answer: str,
    explanation: str,
    mapping: dict[str, str],
) -> tuple[str, str]:
    """Remap choice answer keys and explanation option letter references using old->new mapping."""
    if not mapping or all(k == v for k, v in mapping.items()):
        return answer, explanation

    def _map_ans_token(tok: str) -> str:
        s = tok.strip()
        up = s.upper()
        if up in mapping:
            return mapping[up]
        if up and all(ch in mapping for ch in up):
            return "".join(sorted({mapping[ch] for ch in up}))
        return s

    new_answer = "|".join(_map_ans_token(p) for p in str(answer or "").split("|")) if answer else ""
    new_expl = str(explanation or "")
    if new_expl:
        from backend.print_rules import _remap_explanation_letters
        abcd_map = {k: v for k, v in mapping.items() if k in "ABCD"}
        if set(mapping.keys()) <= set("ABCD") and len(abcd_map) == 4 and all(v in "ABCD" for v in abcd_map.values()):
            new_expl = _remap_explanation_letters(new_expl, abcd_map)
        else:
            # General A-H option reference remapper when extra duplicated options shift keys (e.g. E->D)
            def _repl_ref(m: re.Match) -> str:
                prefix = m.group(1) or ""
                letter = m.group(2)
                suffix = m.group(3) or ""
                return prefix + mapping.get(letter, letter) + suffix

            new_expl = re.sub(
                r"((?:选项|故选|应选|所以选|因此选|本题选|正确答案[是为]|答案[是为]|排除|选择)\s*)([A-H])(?![A-Za-z0-9])()",
                _repl_ref,
                new_expl,
            )
            new_expl = re.sub(
                r"(?<![A-Za-z0-9])()([A-H])(\s*(?:项|选项|正确|错误|不符|符合))",
                _repl_ref,
                new_expl,
            )
    return new_answer, new_expl


def _reconcile_question_options(
    raw_stem: str,
    raw_options: list,
    q_answer: str,
    q_expl: str,
    q_no: int,
) -> tuple[str, list[str], str, str, list[str], list[tuple[str, str]]]:
    """Canonicalize options from stem + options array.
    - Deduplicates identical copies (and extra duplicate entries with answer/explanation remapping).
    - Fails closed (P0 warning + preserves conflicting entries) on substantive conflict.
    Returns (clean_stem, canonical_options, new_answer, new_expl, warnings, conflict_extra_opts).
    """
    notes: list[str] = []
    clean_stem, stem_opts = _extract_embedded_options(raw_stem)
    arr_pairs: list[tuple[str, str]] = []
    if isinstance(raw_options, list):
        for idx, item in enumerate(raw_options):
            explicit_k, txt = _strip_opt_prefix(item)
            arr_pairs.append((explicit_k or chr(65 + idx), txt))

    # Check internal duplicate keys / texts inside raw_options itself (e.g. 8 items = A-D repeated twice)
    if arr_pairs:
        key_seen: dict[str, str] = {}
        internal_conflict = False
        internal_conflict_extra: list[tuple[str, str]] = []
        dedup_pairs: list[tuple[str, str]] = []
        old_to_new: dict[str, str] = {}
        norm_to_new_key: dict[str, str] = {}
        for idx, (k, txt) in enumerate(arr_pairs):
            n_txt = _norm_opt_text(txt)
            orig_slot = chr(65 + idx) if idx < 8 else k
            if k in key_seen:
                if _norm_opt_text(key_seen[k]) != n_txt:
                    internal_conflict = True
                    internal_conflict_extra.append((k, txt))
                    notes.append(
                        f"[P0] 第 {q_no} 题 options 数组中选项 {k} 存在两套冲突内容（“{key_seen[k][:24]}” vs “{txt[:24]}”），已阻断静默合并，请人工核对。"
                    )
                else:
                    # Identical duplicate key copy: map old slot to existing key
                    old_to_new[orig_slot] = k
                continue
            key_seen[k] = txt
            if n_txt and n_txt in norm_to_new_key and len(arr_pairs) > 4:
                old_to_new[k] = norm_to_new_key[n_txt]
                old_to_new[orig_slot] = norm_to_new_key[n_txt]
                continue
            new_k = chr(65 + len(dedup_pairs))
            dedup_pairs.append((new_k, txt))
            old_to_new[k] = new_k
            old_to_new[orig_slot] = new_k
            if n_txt:
                norm_to_new_key[n_txt] = new_k
        if internal_conflict:
            return clean_stem if not stem_opts else unescape_literal_newlines(str(raw_stem or "")).strip(), [t for _, t in dedup_pairs], q_answer, q_expl, notes, internal_conflict_extra
        if len(dedup_pairs) < len(arr_pairs):
            q_answer, q_expl = _remap_choice_answer_and_expl(q_answer, q_expl, old_to_new)
            notes.append(f"第 {q_no} 题检测到重复选项，已自动去重并同步校准答案与解析。")
            arr_pairs = dedup_pairs

    if stem_opts and not arr_pairs:
        return clean_stem, [t for _, t in stem_opts], q_answer, q_expl, notes, []
    if arr_pairs and not stem_opts:
        return unescape_literal_newlines(str(raw_stem or "")).replace("\r", "").strip(), [t for _, t in arr_pairs], q_answer, q_expl, notes, []
    if not stem_opts and not arr_pairs:
        return unescape_literal_newlines(str(raw_stem or "")).replace("\r", "").strip(), [], q_answer, q_expl, notes, []

    # Both stem_opts and arr_pairs exist: compare key-by-key
    arr_by_key = {k: t for k, t in arr_pairs}
    diffs: list[str] = []
    if len(stem_opts) != len(arr_pairs):
        diffs.append(f"项数不同（题干 {len(stem_opts)} 项 vs options {len(arr_pairs)} 项）")
    for sk, st in stem_opts:
        if sk not in arr_by_key:
            diffs.append(f"缺 {sk}")
        elif _norm_opt_text(st) != _norm_opt_text(arr_by_key[sk]):
            diffs.append(f"{sk} 冲突")
    if not diffs:
        # Exact identical copy embedded in stem: safely strip duplicate from stem
        return clean_stem, [t for _, t in arr_pairs], q_answer, q_expl, notes, []

    # Substantive conflict -> Fail-Closed P0! Never silently discard or guess.
    notes.append(
        f"[P0] 第 {q_no} 题题干内嵌选项与 options 数组存在冲突（{'、'.join(diffs[:4])}），已阻断静默覆盖，请人工核对。"
    )
    return clean_stem, [t for _, t in arr_pairs], q_answer, q_expl, notes, stem_opts


def _format_stem_preserving_subparts(stem: str, allow_subparts: bool) -> str:
    """Format multiline stem for paste protocol while keeping subpart lines unindented."""
    text = unescape_literal_newlines(str(stem or "")).strip().replace("\r", "")
    if not text or "\n" not in text:
        return text
    out_lines: list[str] = []
    for idx, ln in enumerate(text.splitlines()):
        if idx == 0:
            out_lines.append(ln)
        elif allow_subparts and _SUBPART_LINE_START_RE.match(ln):
            out_lines.append(ln.lstrip())
        else:
            out_lines.append("  " + ln)
    return "\n".join(out_lines)


def prepare_paper_choices(questions, kind, number, warnings, *, balance=True):
    # Pre-reconcile canonical options BEFORE balance_choices so stem-embedded options
    # are deduplicated cleanly (or fail-closed on conflict) prior to any shuffling.
    reconciled_meta: dict[int, tuple[str, list[str], list[tuple[str, str]]]] = {}
    q_preview_no = number
    for q_idx, q in enumerate(questions):
        if not isinstance(q, dict):
            continue
        q_preview_no += 1
        raw_q_opts = q.get("options") or []
        if not isinstance(raw_q_opts, list):
            raise ValueError
        if kind == "true_false":
            continue
        raw_q_stem = str(q.get("stem") or "")
        raw_q_ans = field(q.get("answer"))
        raw_q_expl = field(q.get("explanation"))
        c_stem, c_opts, c_ans, c_expl, c_notes, conflict_extra = _reconcile_question_options(
            raw_q_stem, raw_q_opts, raw_q_ans, raw_q_expl, q_preview_no
        )
        warnings.extend(c_notes)
        q["stem"] = c_stem
        q["options"] = c_opts
        if c_ans != raw_q_ans:
            q["answer"] = c_ans
        if c_expl != raw_q_expl:
            q["explanation"] = c_expl
        reconciled_meta[q_idx] = (c_stem, c_opts, conflict_extra)

    if not balance:
        return reconciled_meta

    # P2-02: deterministically balance independent 4-option single-choice answers per section (no B,B,B,B runs).
    from backend.print_rules import balance_choices
    choice_rows = []
    choice_targets = []
    for q_idx, q in enumerate(questions):
        if not isinstance(q, dict):
            continue
        _, _, conflict_extra = reconciled_meta.get(q_idx, ("", [], []))
        if conflict_extra:
            # Never shuffle a question with conflicting option sets.
            continue
        q_opts = q.get("options") or []
        q_ans = str(q.get("answer") or "").strip().upper()
        if isinstance(q_opts, list) and len(q_opts) == 4 and q_ans in ("A", "B", "C", "D") and kind != "true_false":
            row = {
                "stem": field(q.get("stem")),
                "options": [field(o) for o in q_opts],
                "answers": [q_ans],
                "explanation": field(q.get("explanation")),
            }
            choice_rows.append(row)
            choice_targets.append(q)
    if len(choice_rows) >= 2:
        balance_choices(choice_rows)
        for q_obj, row in zip(choice_targets, choice_rows):
            q_obj["options"] = row["options"]
            q_obj["answer"] = row["answers"][0]
            q_obj["explanation"] = row["explanation"]

    return reconciled_meta
