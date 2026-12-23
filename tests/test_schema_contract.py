import copy
import hashlib
import json
from pathlib import Path

import jsonschema
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "contracts" / "PaperDocument.schema.json"
SAMPLES_DIR = REPO_ROOT / "samples"
FIXTURES_DIR = SAMPLES_DIR / "fixtures"


def canonical_json(obj) -> str:
    if isinstance(obj, dict):
        items = sorted(obj.items(), key=lambda kv: kv[0])
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + canonical_json(v) for k, v in items) + "}"
    if isinstance(obj, list):
        return "[" + ",".join(canonical_json(x) for x in obj) + "]"
    if isinstance(obj, float):
        if obj != obj or obj in (float("inf"), float("-inf")):
            raise ValueError("Non-finite float is forbidden in RFC 8785 canonical JSON")
        if obj.is_integer():
            return str(int(obj))
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def compute_version_digest(doc: dict) -> str:
    clone = copy.deepcopy(doc)
    clone["meta"].pop("version_digest", None)
    return hashlib.sha256(canonical_json(clone).encode("utf-8")).hexdigest()


@pytest.fixture(scope="module")
def paper_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "json_path",
    [
        SAMPLES_DIR / "english_sample.json",
        SAMPLES_DIR / "math_sample.json",
        FIXTURES_DIR / "missing_image.json",
        FIXTURES_DIR / "unparsed_blocks_expected.json",
    ],
)
def test_valid_documents_pass_schema_and_digest(paper_schema: dict, json_path: Path):
    doc = json.loads(json_path.read_text(encoding="utf-8"))
    jsonschema.validate(instance=doc, schema=paper_schema)
    assert doc["meta"]["version_digest"] == compute_version_digest(doc)


def test_three_entries_equiv_pass_schema_and_digest(paper_schema: dict):
    bundle = json.loads((FIXTURES_DIR / "three_entries_equiv.json").read_text(encoding="utf-8"))
    for entry in ("paste", "clipboard", "api"):
        doc = bundle[entry]
        jsonschema.validate(instance=doc, schema=paper_schema)
        assert doc["meta"]["version_digest"] == compute_version_digest(doc)


def test_reject_missing_required_fields(paper_schema: dict):
    base = json.loads((SAMPLES_DIR / "english_sample.json").read_text(encoding="utf-8"))
    for top_key in ("meta", "sections", "unparsed_blocks"):
        bad = copy.deepcopy(base)
        bad.pop(top_key)
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate(instance=bad, schema=paper_schema)

    bad_meta = copy.deepcopy(base)
    bad_meta["meta"].pop("title")
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad_meta, schema=paper_schema)


def test_reject_additional_properties(paper_schema: dict):
    bad = json.loads((SAMPLES_DIR / "english_sample.json").read_text(encoding="utf-8"))
    bad["unexpected_extra"] = True
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad, schema=paper_schema)


def test_reject_invalid_option_key(paper_schema: dict):
    bad = json.loads((SAMPLES_DIR / "english_sample.json").read_text(encoding="utf-8"))
    bad["sections"][0]["groups"][0]["questions"][0]["options"][0]["key"] = "Z"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad, schema=paper_schema)


def test_reject_invalid_asset_id(paper_schema: dict):
    bad = json.loads((FIXTURES_DIR / "missing_image.json").read_text(encoding="utf-8"))
    bad["sections"][0]["groups"][0]["questions"][0]["media"][0]["asset_id"] = "not-a-64-hex-sha256"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad, schema=paper_schema)


def test_reject_invalid_version_digest_and_schema_version(paper_schema: dict):
    bad_digest = json.loads((SAMPLES_DIR / "math_sample.json").read_text(encoding="utf-8"))
    bad_digest["meta"]["version_digest"] = "XYZ" * 21 + "A"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad_digest, schema=paper_schema)

    bad_ver = json.loads((SAMPLES_DIR / "math_sample.json").read_text(encoding="utf-8"))
    bad_ver["schema_version"] = "2.0"
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(instance=bad_ver, schema=paper_schema)


def test_canonical_json_rejects_nan_and_inf():
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})
    with pytest.raises(ValueError):
        canonical_json({"x": float("inf")})


def test_canonical_json_normalizes_integer_floats():
    assert canonical_json({"a": 1.0, "b": -0.0}) == '{"a":1,"b":0}'
