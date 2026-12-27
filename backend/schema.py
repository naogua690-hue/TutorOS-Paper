"""PaperDocument 1.0 contract validation, RFC 8785 canonical JSON, and SHA-256 version_digest."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker


CONTRACT_PATH = Path(__file__).resolve().parent.parent / "contracts" / "PaperDocument.schema.json"
_SCHEMA_CACHE: dict[str, Any] | None = None
_VALIDATOR_CACHE: Draft202012Validator | None = None


class SchemaValidationError(ValueError):
    """Raised when a PaperDocument payload violates schema or structural rules."""

    def __init__(self, message: str, errors: list[dict[str, Any]] | None = None):
        super().__init__(message)
        self.errors = errors or []


def load_schema() -> dict[str, Any]:
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is None:
        _SCHEMA_CACHE = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    return _SCHEMA_CACHE


def get_validator() -> Draft202012Validator:
    global _VALIDATOR_CACHE
    if _VALIDATOR_CACHE is None:
        _VALIDATOR_CACHE = Draft202012Validator(load_schema(), format_checker=FormatChecker())
    return _VALIDATOR_CACHE


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise SchemaValidationError(f"JSON 中存在重复键：{k}")
        obj[k] = v
    return obj


def _reject_non_finite(token: str) -> Any:
    raise SchemaValidationError(f"JSON 中不允许非有限数值：{token}")


def parse_strict_json(raw: str | bytes) -> Any:
    """Parse JSON while strictly rejecting duplicate keys and NaN/Infinity."""
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(
            raw,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_finite,
        )
    except SchemaValidationError:
        raise
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise SchemaValidationError(f"JSON 解析失败：{exc}") from exc


def _check_finite_numbers(value: Any, path: str = "$") -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SchemaValidationError(f"字段 {path} 包含非有限数值。")
    elif isinstance(value, dict):
        for k, v in value.items():
            _check_finite_numbers(v, f"{path}.{k}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _check_finite_numbers(item, f"{path}[{idx}]")


def _jcs_escape_string(s: str) -> str:
    out = ['"']
    for ch in s:
        code = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif code == 0x08:
            out.append("\\b")
        elif code == 0x0C:
            out.append("\\f")
        elif code == 0x0A:
            out.append("\\n")
        elif code == 0x0D:
            out.append("\\r")
        elif code == 0x09:
            out.append("\\t")
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _jcs_number(num: int | float) -> str:
    if isinstance(num, int) and not isinstance(num, bool):
        return str(num)
    if not math.isfinite(num):
        raise SchemaValidationError("RFC 8785 规范化拒绝非有限数值。")
    if num == 0.0:
        return "0"
    if num.is_integer() and abs(num) < 1e21:
        return str(int(num))
    # Python repr(float) produces the shortest round-trip IEEE 754 representation.
    text = repr(num)
    if "e" in text or "E" in text:
        mantissa, exp = text.lower().split("e", 1)
        exp_val = int(exp)
        sign = "+" if exp_val >= 0 else "-"
        return f"{mantissa}e{sign}{abs(exp_val)}"
    return text


def rfc8785_canonical_json(value: Any) -> str:
    """Serialize a JSON value according to RFC 8785 (JCS)."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _jcs_number(value)
    if isinstance(value, str):
        return _jcs_escape_string(value)
    if isinstance(value, list):
        return "[" + ",".join(rfc8785_canonical_json(item) for item in value) + "]"
    if isinstance(value, dict):
        # RFC 8785 Section 3.2.3: sort property names by UTF-16 code units.
        items = sorted(value.items(), key=lambda kv: kv[0].encode("utf-16-be"))
        return "{" + ",".join(
            f"{_jcs_escape_string(k)}:{rfc8785_canonical_json(v)}" for k, v in items
        ) + "}"
    raise SchemaValidationError(f"不支持规范化的类型：{type(value).__name__}")


def compute_version_digest(doc: dict[str, Any]) -> str:
    """Compute SHA-256 hex digest of RFC 8785 canonical JSON with meta.version_digest omitted."""
    _check_finite_numbers(doc)
    stripped = deepcopy(doc)
    meta = stripped.get("meta")
    if isinstance(meta, dict):
        meta.pop("version_digest", None)
    canonical = rfc8785_canonical_json(stripped).encode("utf-8")
    return sha256(canonical).hexdigest()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def content_fingerprint(doc: dict[str, Any]) -> str:
    """Digest of user-editable content ignoring server-managed revision/digest/updated_at."""
    stripped = deepcopy(doc)
    meta = stripped.get("meta")
    if isinstance(meta, dict):
        for k in ("id", "revision", "version_digest", "updated_at"):
            meta.pop(k, None)
    return sha256(rfc8785_canonical_json(stripped).encode("utf-8")).hexdigest()


def validate_paper_document(doc: dict[str, Any], *, require_digest_match: bool = True) -> None:
    """Validate a PaperDocument 1.0 snapshot against JSON Schema and cross-field invariants."""
    if not isinstance(doc, dict):
        raise SchemaValidationError("PaperDocument 必须是 JSON 对象。")
    _check_finite_numbers(doc)

    version = doc.get("schema_version")
    if not isinstance(version, str) or not version.startswith("1."):
        raise SchemaValidationError(f"不支持的 schema_version 主版本：{version!r}")

    validator = get_validator()
    raw_errors = sorted(validator.iter_errors(doc), key=lambda e: list(e.path))
    if raw_errors:
        formatted = [
            {
                "path": ".".join(str(p) for p in err.path) or "$",
                "message": err.message,
            }
            for err in raw_errors[:20]
        ]
        raise SchemaValidationError(
            f"PaperDocument 结构校验失败（共 {len(raw_errors)} 处）：{formatted[0]['path']}: {formatted[0]['message']}",
            errors=formatted,
        )

    # Cross-field structural checks required by 05-first-build.md
    source_map: dict[str, str] = {}
    for src in doc["sources"]:
        sid = src["id"]
        if sid in source_map:
            raise SchemaValidationError(f"重复的 source id：{sid}")
        source_map[sid] = src["raw_source"]

    entity_ids: set[str] = set()
    for sec in doc["sections"]:
        if sec["id"] in entity_ids:
            raise SchemaValidationError(f"卷内实体 ID 重复：{sec['id']}")
        entity_ids.add(sec["id"])
        for grp in sec["groups"]:
            if grp["id"] in entity_ids:
                raise SchemaValidationError(f"卷内实体 ID 重复：{grp['id']}")
            entity_ids.add(grp["id"])
            _validate_media_list(grp["media"], f"group:{grp['id']}")
            for q in grp["questions"]:
                if q["id"] in entity_ids:
                    raise SchemaValidationError(f"卷内实体 ID 重复：{q['id']}")
                entity_ids.add(q["id"])
                _validate_media_list(q["media"], f"question:{q['id']}")
                opt_keys = [o["key"] for o in q["options"]]
                if len(opt_keys) != len(set(opt_keys)):
                    raise SchemaValidationError(f"题目 {q['id']} 存在重复选项 key。")
                if "span" in q:
                    _validate_span(q["span"], source_map, f"question:{q['id']}")
                for part in q["subparts"]:
                    if part["id"] in entity_ids:
                        raise SchemaValidationError(f"卷内实体 ID 重复：{part['id']}")
                    entity_ids.add(part["id"])
                    _validate_media_list(part["media"], f"part:{part['id']}")

    for idx, ub in enumerate(doc["unparsed_blocks"]):
        raw_slice = _validate_span(ub["span"], source_map, f"unparsed_blocks[{idx}]")
        if ub["raw"] != raw_slice:
            raise SchemaValidationError(
                f"unparsed_blocks[{idx}].raw 与 source 切片不一致。"
            )
        after_id = ub["after_id"]
        if after_id is not None and after_id not in entity_ids:
            raise SchemaValidationError(
                f"unparsed_blocks[{idx}].after_id 引用了不存在的实体：{after_id}"
            )

    if require_digest_match:
        expected = compute_version_digest(doc)
        actual = doc["meta"]["version_digest"]
        if actual != expected:
            raise SchemaValidationError(
                f"meta.version_digest 校验失败：期望 {expected}，实际 {actual}"
            )


def _validate_span(span: dict[str, Any], source_map: dict[str, str], label: str) -> str:
    sid = span["source_id"]
    if sid not in source_map:
        raise SchemaValidationError(f"{label} 引用了不存在的 source_id：{sid}")
    src = source_map[sid]
    start, end = span["start"], span["end"]
    if start < 0 or end <= start or end > len(src):
        raise SchemaValidationError(
            f"{label} 的 span [{start}, {end}) 超出原文长度 {len(src)}。"
        )
    return src[start:end]


def _validate_media_list(media_list: list[dict[str, Any]], label: str) -> None:
    for idx, item in enumerate(media_list):
        if item["type"] == "table":
            rows = item["rows"]
            col_count = len(rows[0])
            if any(len(r) != col_count for r in rows):
                raise SchemaValidationError(f"{label}.media[{idx}] 表格不是规则矩形。")


def strip_external_server_fields(payload: dict[str, Any]) -> dict[str, Any]:
    """Ensure external input cannot dictate server-owned fields on creation."""
    cleaned = deepcopy(payload)
    meta = cleaned.setdefault("meta", {})
    if isinstance(meta, dict):
        for field in ("id", "revision", "version_digest", "updated_at"):
            meta.pop(field, None)
    return cleaned
