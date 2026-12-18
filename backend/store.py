"""Isolated file-backed persistence for PaperDocument 1.0 with optimistic locking and immutable snapshots."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile
import time
import uuid
from typing import Any

from backend.diagrams import verify_image_bytes
from backend.schema import (
    SchemaValidationError,
    compute_version_digest,
    content_fingerprint,
    rfc8785_canonical_json,
    strip_external_server_fields,
    utc_now_iso,
    validate_paper_document,
)

if os.name == "nt":
    import msvcrt
else:
    import fcntl


_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")


class NotFoundError(LookupError):
    """Raised when a paper, revision, or asset does not exist."""


class ConflictError(RuntimeError):
    """Raised when optimistic lock (expected_revision / expected_digest) fails."""

    def __init__(self, message: str, current: dict[str, Any]):
        super().__init__(message)
        self.current = current


def default_data_dir() -> Path:
    env = os.environ.get("TUTOROS_PAPER_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    local_app = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app:
        return (Path(local_app) / "TutorOS-Paper").resolve()
    return (Path.home() / ".tutoros-paper").resolve()


class PaperStore:
    """Atomic, cross-process locked local store for papers and immutable image assets."""

    def __init__(self, data_dir: Path | str | None = None):
        self.root = Path(data_dir).resolve() if data_dir is not None else default_data_dir()
        self.papers_dir = self.root / "papers"
        self.assets_dir = self.root / "assets"
        self.locks_dir = self.root / "locks"
        self.papers_dir.mkdir(parents=True, exist_ok=True)
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        self.locks_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _assert_safe_id(paper_id: str) -> str:
        if not isinstance(paper_id, str) or not _SAFE_ID_RE.fullmatch(paper_id):
            raise SchemaValidationError(f"非法的试卷 ID：{paper_id!r}")
        return paper_id

    @staticmethod
    def _assert_sha256(digest: str, label: str = "asset_id") -> str:
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            raise SchemaValidationError(f"非法的 {label}：{digest!r}")
        return digest

    def _paper_dir(self, paper_id: str) -> Path:
        return self.papers_dir / self._assert_safe_id(paper_id)

    def _head_path(self, paper_id: str) -> Path:
        return self._paper_dir(paper_id) / "HEAD.json"

    def _snapshot_path(self, paper_id: str, revision: int, digest: str) -> Path:
        self._assert_sha256(digest, "version_digest")
        return self._paper_dir(paper_id) / f"{revision}-{digest}.json"

    @contextmanager
    def _paper_lock(self, paper_id: str, timeout_sec: float = 10.0):
        self._assert_safe_id(paper_id)
        lock_file = self.locks_dir / f"{paper_id}.lock"
        lock_file.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lock_file, "a+b")
        try:
            deadline = time.monotonic() + timeout_sec
            while True:
                try:
                    if os.name == "nt":
                        fh.seek(0)
                        if fh.tell() == 0:
                            fh.write(b"\0")
                            fh.flush()
                            fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"获取试卷 {paper_id} 写锁超时。")
                    time.sleep(0.02)
            yield
        finally:
            try:
                if os.name == "nt":
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            fh.close()

    @staticmethod
    def _atomic_write_bytes(target: Path, data: bytes) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp-", suffix=".part")
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, target)
        except BaseException:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    # --- Immutable content-addressed assets ---

    def save_asset(self, raw: bytes) -> str:
        """Validate image bytes and store immutably by SHA-256."""
        verified = verify_image_bytes(raw)
        asset_id = sha256(verified).hexdigest()
        target = self.assets_dir / asset_id
        if not target.exists():
            self._atomic_write_bytes(target, verified)
        return asset_id

    @staticmethod
    def _bundled_sample_asset(asset_id: str) -> Path:
        return Path(__file__).resolve().parent.parent / "samples" / "assets" / f"{asset_id}.png"

    def has_asset(self, asset_id: str) -> bool:
        if not isinstance(asset_id, str) or not _SHA256_RE.fullmatch(asset_id):
            return False
        return (self.assets_dir / asset_id).is_file() or self._bundled_sample_asset(asset_id).is_file()

    def get_asset(self, asset_id: str) -> bytes:
        self._assert_sha256(asset_id)
        target = self.assets_dir / asset_id
        if target.is_file():
            return verify_image_bytes(target.read_bytes())
        bundled = self._bundled_sample_asset(asset_id)
        if bundled.is_file():
            return verify_image_bytes(bundled.read_bytes())
        raise NotFoundError(f"图形资产不存在：{asset_id}")

    # --- PaperDocument snapshots & HEAD ---

    def _read_head_unlocked(self, paper_id: str) -> dict[str, Any]:
        head_path = self._head_path(paper_id)
        if not head_path.is_file():
            raise NotFoundError(f"试卷不存在：{paper_id}")
        pointer = json.loads(head_path.read_text(encoding="utf-8"))
        snap_path = self._snapshot_path(paper_id, pointer["revision"], pointer["version_digest"])
        if not snap_path.is_file():
            raise NotFoundError(f"试卷快照丢失：{paper_id} r{pointer['revision']}")
        return json.loads(snap_path.read_text(encoding="utf-8"))

    def list_papers(self) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        if not self.papers_dir.is_dir():
            return results
        for pdir in sorted(self.papers_dir.iterdir()):
            if not pdir.is_dir():
                continue
            head_path = pdir / "HEAD.json"
            if not head_path.is_file():
                continue
            try:
                doc = self._read_head_unlocked(pdir.name)
                meta = doc["meta"]
                q_count = sum(
                    len(grp["questions"])
                    for sec in doc["sections"]
                    for grp in sec["groups"]
                )
                results.append(
                    {
                        "id": meta["id"],
                        "title": meta["title"],
                        "subject_id": meta["subject_id"],
                        "revision": meta["revision"],
                        "version_digest": meta["version_digest"],
                        "updated_at": meta["updated_at"],
                        "question_count": q_count,
                    }
                )
            except Exception:
                continue
        results.sort(key=lambda item: item["updated_at"], reverse=True)
        return results

    def get_paper(self, paper_id: str) -> dict[str, Any]:
        self._assert_safe_id(paper_id)
        return self._read_head_unlocked(paper_id)

    def get_snapshot(self, paper_id: str, revision: int, version_digest: str) -> dict[str, Any]:
        self._assert_safe_id(paper_id)
        self._assert_sha256(version_digest, "version_digest")
        snap_path = self._snapshot_path(paper_id, revision, version_digest)
        if not snap_path.is_file():
            raise NotFoundError(f"指定版本快照不存在：{paper_id} r{revision}")
        return json.loads(snap_path.read_text(encoding="utf-8"))

    def get_locked_snapshot(self, paper_id: str, revision: int, version_digest: str) -> dict[str, Any]:
        """Verify against HEAD per 05-first-build.md: 404 if missing, 409 if stale or digest mismatch."""
        self._assert_safe_id(paper_id)
        head = self._read_head_unlocked(paper_id)
        if head["meta"]["revision"] != revision or head["meta"]["version_digest"] != version_digest:
            raise ConflictError(
                f"当前导出/预览版本已过期或摘要不匹配（请求 r{revision}，最新 r{head['meta']['revision']}）。",
                current=head,
            )
        return self.get_snapshot(paper_id, revision, version_digest)

    def list_revisions(self, paper_id: str) -> list[dict[str, Any]]:
        pdir = self._paper_dir(paper_id)
        if not pdir.is_dir():
            raise NotFoundError(f"试卷不存在：{paper_id}")
        revs: list[dict[str, Any]] = []
        for path in pdir.glob("*-*.json"):
            if path.name == "HEAD.json":
                continue
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                meta = doc["meta"]
                revs.append(
                    {
                        "revision": meta["revision"],
                        "version_digest": meta["version_digest"],
                        "updated_at": meta["updated_at"],
                        "title": meta["title"],
                    }
                )
            except Exception:
                continue
        revs.sort(key=lambda r: r["revision"], reverse=True)
        return revs

    def _commit_snapshot_unlocked(self, paper_id: str, doc: dict[str, Any]) -> dict[str, Any]:
        validate_paper_document(doc, require_digest_match=True)
        rev = doc["meta"]["revision"]
        digest = doc["meta"]["version_digest"]
        snap_path = self._snapshot_path(paper_id, rev, digest)
        canonical_bytes = rfc8785_canonical_json(doc).encode("utf-8")
        if not snap_path.exists():
            self._atomic_write_bytes(snap_path, canonical_bytes)
        head_payload = json.dumps(
            {
                "id": paper_id,
                "revision": rev,
                "version_digest": digest,
                "updated_at": doc["meta"]["updated_at"],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        self._atomic_write_bytes(self._head_path(paper_id), head_payload)
        return doc

    def create_paper(self, payload: dict[str, Any]) -> dict[str, Any]:
        """POST /papers: server assigns id, revision=1, updated_at, and version_digest."""
        doc = strip_external_server_fields(payload)
        paper_id = f"paper_{uuid.uuid4().hex[:12]}"
        meta = doc.setdefault("meta", {})
        if not isinstance(meta, dict):
            raise SchemaValidationError("meta 必须是对象。")
        meta["id"] = paper_id
        meta["revision"] = 1
        meta["updated_at"] = utc_now_iso()
        meta["version_digest"] = compute_version_digest(doc)
        with self._paper_lock(paper_id):
            return self._commit_snapshot_unlocked(paper_id, doc)

    def update_paper(
        self,
        paper_id: str,
        payload: dict[str, Any],
        *,
        expected_revision: int,
        expected_digest: str,
    ) -> dict[str, Any]:
        """PUT /papers/{id}: optimistic lock on revision + version_digest; no-op returns HEAD."""
        self._assert_safe_id(paper_id)
        with self._paper_lock(paper_id):
            head = self._read_head_unlocked(paper_id)
            if (
                head["meta"]["revision"] != expected_revision
                or head["meta"]["version_digest"] != expected_digest
            ):
                raise ConflictError(
                    f"保存冲突：当前最新版本为 r{head['meta']['revision']}，请先比较、重新载入或另存副本。",
                    current=head,
                )

            candidate = strip_external_server_fields(payload)
            if content_fingerprint(candidate) == content_fingerprint(head):
                return head

            meta = candidate.setdefault("meta", {})
            if not isinstance(meta, dict):
                raise SchemaValidationError("meta 必须是对象。")
            meta["id"] = paper_id
            meta["revision"] = head["meta"]["revision"] + 1
            meta["updated_at"] = utc_now_iso()
            meta["version_digest"] = compute_version_digest(candidate)
            return self._commit_snapshot_unlocked(paper_id, candidate)

    def restore_revision(
        self,
        paper_id: str,
        *,
        target_revision: int,
        target_digest: str,
        expected_revision: int,
        expected_digest: str,
    ) -> dict[str, Any]:
        """Restore a historical snapshot by committing it as a new revision."""
        historical = self.get_snapshot(paper_id, target_revision, target_digest)
        with self._paper_lock(paper_id):
            head = self._read_head_unlocked(paper_id)
            if (
                head["meta"]["revision"] != expected_revision
                or head["meta"]["version_digest"] != expected_digest
            ):
                raise ConflictError(
                    f"恢复历史冲突：当前最新版本为 r{head['meta']['revision']}。",
                    current=head,
                )
            restored = deepcopy(historical)
            restored["meta"]["id"] = paper_id
            restored["meta"]["revision"] = head["meta"]["revision"] + 1
            restored["meta"]["updated_at"] = utc_now_iso()
            restored["meta"]["version_digest"] = compute_version_digest(restored)
            return self._commit_snapshot_unlocked(paper_id, restored)
