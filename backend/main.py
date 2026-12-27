"""Paper loopback server. Optional AI bridge and on-device screenshot recognition."""
from __future__ import annotations

import hashlib
import io
import os
import json
import zipfile
import re
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import FastAPI, HTTPException, Request, UploadFile, File
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from backend import paper_ai
from backend.diagrams import render_diagram, verify_image_bytes
from backend.draft_check import check_paper, plan_export
from backend.exporters.preflight import describe_blockers
from backend.region_specs import RegionSpecStore, extract_spec_summary
from backend.render_pdf import render_locked_document
from backend.schema import SchemaValidationError, parse_strict_json, validate_paper_document
from backend.store import ConflictError, NotFoundError, PaperStore
from backend.text_parser import parse_paste_text


_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def _allowed_target(request: Request) -> bool:
    """Trust only explicit host/port pairs outside loopback. No implicit LAN binding."""
    host = request.headers.get("host", "")
    try:
        target = urlparse(request.scope["scheme"] + "://" + host)
        _ = target.port
        if not host or target.netloc != host or target.username is not None or target.path:
            return False
        if target.hostname in _LOOPBACK:
            return True
        if target.hostname == "testserver" and request.client and request.client.host == "testclient":
            return True
        configured = {item.strip() for item in os.getenv("TUTOROS_PAPER_ALLOWED_ORIGINS", "").split(",")}
        return f"{target.scheme}://{host}" in configured
    except ValueError:
        return False


def create_app(data_dir: Path | str | None = None) -> FastAPI:
    app = FastAPI(title="TutorOS Paper", version="1.0.0-p1")
    store = PaperStore(data_dir=data_dir)
    region_specs = RegionSpecStore(data_dir=store.root)
    app.state.store = store
    app.state.region_specs = region_specs

    @app.middleware("http")
    async def local_security_guard(request: Request, call_next):
        if not _allowed_target(request):
            return JSONResponse(status_code=403, content={"detail": "未授权的本机服务地址。"})
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if request.url.path in {"/api/assets", "/api/papers/import-bundle"}:
                # Reject before multipart parsing and temporary-file spooling.
                limit_mb = 21 if request.url.path == "/api/assets" else 101
                size = request.headers.get("content-length", "")
                if not size.isascii() or not size.isdecimal() or len(size) > 12:
                    return JSONResponse(status_code=411, content={"detail": "请提供上传长度。"})
                if int(size) > limit_mb * 1024 * 1024:
                    return JSONResponse(status_code=413, content={"detail": "上传文件过大。"})
            origin = request.headers.get("origin")
            referer = request.headers.get("referer")
            expected = str(request.base_url).rstrip("/")
            if (origin and origin != expected) or (
                not origin and referer and not referer.startswith(expected + "/")
            ) or (not origin and not referer and request.headers.get("sec-fetch-site") != "same-origin"
                  and not (request.client and request.client.host == "testclient")
                  and request.headers.get("x-paper-action") != "local"):
                return JSONResponse(status_code=403, content={"detail": "请从已授权的 Paper 页面操作。"})
        return await call_next(request)

    async def read_strict_json_body(request: Request) -> dict[str, Any]:
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 16 * 1024 * 1024:
                raise HTTPException(status_code=413, detail="请求体过大。")
            raw.extend(chunk)
        try:
            data = parse_strict_json(bytes(raw))
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not isinstance(data, dict):
            raise HTTPException(status_code=422, detail="请求体必须是 JSON 对象。")
        return data

    def make_image_resolver():
        def resolve(block: dict[str, Any]) -> bytes:
            aid = block.get("asset_id")
            if not aid:
                raise ValueError("题图缺少 asset_id。")
            return store.get_asset(aid)

        return resolve

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        repo_root = Path(__file__).resolve().parent.parent
        for candidate in (
            repo_root / "web" / "dist" / "favicon.ico",
            repo_root / "assets" / "tutoros-paper.ico",
        ):
            if candidate.is_file():
                return Response(
                    content=candidate.read_bytes(),
                    media_type="image/x-icon",
                    headers={"Cache-Control": "public, max-age=86400"},
                )
        return Response(status_code=204)

    @app.get("/api/health")
    def health():
        return {"ok": True, "service": "tutoros-paper", "phase": "p1", "paper_api": 4}

    @app.get("/api/ai/status")
    def api_ai_status():
        return JSONResponse(paper_ai.status(), headers={"Cache-Control": "no-store"})

    @app.get("/api/ai/providers")
    def api_ai_providers():
        from backend.setup_ai import current_config_info, providers_catalog
        return JSONResponse(
            {"providers": providers_catalog(), "current": current_config_info()},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/ai/config")
    async def api_ai_config(request: Request):
        from backend.setup_ai import save_settings
        if (request.headers.get("x-paper-action") != "config" or
                request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "请从本机 Paper 页面保存设置。")
        body = await read_strict_json_body(request)
        try:
            info = await run_in_threadpool(
                save_settings,
                provider=str(body.get("provider") or "DeepSeek"),
                base_url=str(body.get("base_url") or ""),
                model=str(body.get("model") or ""),
                api_key=body.get("api_key") if isinstance(body.get("api_key"), str) else None,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception:
            raise HTTPException(503, "未能保存设置，请检查本机配置目录。") from None
        return JSONResponse(info, headers={"Cache-Control": "no-store"})

    @app.post("/api/ai/reset")
    async def api_ai_reset(request: Request):
        from backend.setup_ai import reset_to_tutoros
        if (request.headers.get("x-paper-action") != "reset" or
                request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "请从本机 Paper 页面操作。")
        try:
            info = await run_in_threadpool(reset_to_tutoros)
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from exc
        return JSONResponse(info, headers={"Cache-Control": "no-store"})

    @app.post("/api/ai/setup")
    async def api_setup(request: Request):
        from backend.setup_ai import configure
        if (request.headers.get("x-paper-action") != "setup" or
                request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "请从本机 Paper 页面连接。")
        return await run_in_threadpool(configure)

    @app.get("/api/region-specs")
    def api_list_region_specs(
        region: str | None = None,
        subject_id: str | None = None,
        grade: str | None = None,
    ):
        specs = region_specs.list_specs(region=region, subject_id=subject_id, grade=grade)
        matched = (
            region_specs.match_spec(region, subject_id, grade or "")
            if region and subject_id
            else None
        )
        candidate_count = (
            len(region_specs.list_specs(region=region, subject_id=subject_id))
            if region and subject_id and not matched and not (grade or "").strip()
            else 0
        )
        return JSONResponse(
            {"specs": specs, "matched": matched, "unmatched_grade_count": candidate_count},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/region-specs")
    async def api_create_region_spec(request: Request):
        body = await read_strict_json_body(request)
        try:
            saved = region_specs.upsert_spec(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"spec": saved}

    @app.put("/api/region-specs/{spec_id}")
    async def api_update_region_spec(spec_id: str, request: Request):
        body = await read_strict_json_body(request)
        try:
            saved = region_specs.upsert_spec(body, spec_id=spec_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"spec": saved}

    @app.delete("/api/region-specs/{spec_id}")
    def api_delete_region_spec(spec_id: str):
        deleted = region_specs.delete_spec(spec_id)
        if not deleted:
            raise HTTPException(404, "未找到该地区规格卡。")
        return {"deleted": True, "id": spec_id}

    @app.post("/api/region-specs/extract")
    async def api_extract_region_spec(request: Request):
        body = await read_strict_json_body(request)
        try:
            spec_text = extract_spec_summary(
                document=body.get("document") if isinstance(body.get("document"), dict) else None,
                raw_text=str(body.get("raw_text") or ""),
                subject_id=str(body.get("subject_id") or "general"),
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"spec_text": spec_text}

    @app.post("/api/ocr")
    async def api_read_page(request: Request):
        from backend.page_text import read_image
        if (request.headers.get("x-paper-action") != "read" or
                request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "请从本机出题页面操作。")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 8 * 1024 * 1024:
                raise HTTPException(413, "单张截图不能超过 8 MB。")
            raw.extend(chunk)
        return {"text": await run_in_threadpool(read_image, bytes(raw))}

    @app.post("/api/ai/generate")
    async def api_ai_generate(request: Request):
        if (request.headers.get("x-paper-action") != "generate" or
                request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "请从本机出题页面操作。")
        body = await read_strict_json_body(request)
        return await run_in_threadpool(
            paper_ai.generate,
            body.get("prompt"),
            limits=body.get("limits"),
            subject_id=body.get("subject_id"),
            raw_requirement=body.get("raw_requirement"),
            save_asset=store.save_asset,
            authoring_v2=bool(body.get("authoring_v2")),
            reasoning_override=body.get("reasoning_override") if isinstance(body.get("reasoning_override"), bool) else None,
        )

    @app.post("/api/ai/repair")
    async def api_ai_repair(request: Request):
        if (request.headers.get("x-paper-action") != "repair" or
                request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "请从本机试卷编辑页操作。")
        body = await read_strict_json_body(request)
        return await run_in_threadpool(
            paper_ai.generate, body.get("prompt"), task="repair",
            repair_fields=body.get("fields"), reasoning_override=False,
        )

    @app.post("/api/repair/check")
    async def api_check_candidate(request: Request):
        # Check the in-memory draft before adding it to history or autosaving.
        from backend.exporters.preflight import collect_unready_p0_items
        doc = await read_strict_json_body(request)
        try:
            validate_paper_document(doc, require_digest_match=False)
        except SchemaValidationError as exc:
            raise HTTPException(422, str(exc)) from exc
        report = check_paper(doc, has_asset=store.has_asset)
        return {"issues": report["issues"], "unready_items": collect_unready_p0_items(doc, report=report)}

    @app.post("/api/design/{task}")
    async def api_design(task: str, request: Request):
        from backend.design import package
        if task not in {"plan","author","package"}:
            raise HTTPException(404)
        if (request.headers.get("x-paper-action") != task or
                request.headers.get("origin") != str(request.base_url).rstrip("/")):
            raise HTTPException(403, "请从本机 Paper 页面操作。")
        data = await read_strict_json_body(request)
        if not isinstance(data, dict):
            raise HTTPException(422,"请检查输入")
        if task == "package":
            return Response(await run_in_threadpool(package, data), media_type="application/zip")
        return await run_in_threadpool(paper_ai.generate, data.get("prompt"), task, data.get("mode"))

    @app.post("/api/parse")
    async def api_parse(request: Request):
        body = await read_strict_json_body(request)
        raw_source = body.get("raw_source", "")
        if not isinstance(raw_source, str):
            raise HTTPException(status_code=422, detail="raw_source 必须是字符串。")
        result = parse_paste_text(
            raw_source,
            subject_id=str(body.get("subject_id") or "general"),
            entry=str(body.get("entry") or "paste"),
            preset=str(body.get("preset") or "a4_1"),
            show_binding_line=bool(body.get("show_binding_line", False)),
        )
        checks = check_paper(result["draft"], has_asset=store.has_asset)
        result["checks"] = checks
        return result

    @app.get("/api/papers")
    def api_list_papers():
        return {"papers": store.list_papers()}

    @app.post("/api/papers", status_code=201)
    async def api_create_paper(request: Request):
        body = await read_strict_json_body(request)
        payload = body["document"] if "document" in body and isinstance(body["document"], dict) else body
        try:
            saved = store.create_paper(payload)
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail={"message": str(exc), "errors": exc.errors}) from exc
        checks = check_paper(saved, has_asset=store.has_asset)
        return {"document": saved, "checks": checks}

    @app.get("/api/papers/{paper_id}")
    def api_get_paper(paper_id: str):
        try:
            doc = store.get_paper(paper_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        checks = check_paper(doc, has_asset=store.has_asset)
        return {"document": doc, "checks": checks}

    @app.put("/api/papers/{paper_id}")
    async def api_update_paper(paper_id: str, request: Request):
        body = await read_strict_json_body(request)
        expected_revision = body.get("expected_revision")
        expected_digest = body.get("expected_digest")
        document = body.get("document")
        if type(expected_revision) is not int or not isinstance(expected_digest, str) or not isinstance(document, dict):
            raise HTTPException(
                status_code=422,
                detail="PUT /api/papers/{id} 必须提供 document、expected_revision 和 expected_digest。",
            )
        try:
            saved = store.update_paper(
                paper_id,
                document,
                expected_revision=expected_revision,
                expected_digest=expected_digest,
            )
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={
                    "error_code": "revision_conflict",
                    "message": str(exc),
                    "current": exc.current,
                },
            )
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail={"message": str(exc), "errors": exc.errors}) from exc
        checks = check_paper(saved, has_asset=store.has_asset)
        return {"document": saved, "checks": checks}

    @app.get("/api/papers/{paper_id}/revisions")
    def api_list_revisions(paper_id: str):
        try:
            revs = store.list_revisions(paper_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"revisions": revs}

    @app.post("/api/papers/{paper_id}/restore")
    async def api_restore_revision(paper_id: str, request: Request):
        body = await read_strict_json_body(request)
        try:
            saved = store.restore_revision(
                paper_id,
                target_revision=int(body["target_revision"]),
                target_digest=str(body["target_digest"]),
                expected_revision=int(body["expected_revision"]),
                expected_digest=str(body["expected_digest"]),
            )
        except KeyError as exc:
            raise HTTPException(status_code=422, detail=f"缺少字段：{exc}") from exc
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"error_code": "revision_conflict", "message": str(exc), "current": exc.current},
            )
        checks = check_paper(saved, has_asset=store.has_asset)
        return {"document": saved, "checks": checks}

    @app.post("/api/assets")
    async def api_upload_asset(file: UploadFile = File(...)):
        raw = await file.read(20 * 1024 * 1024 + 1)
        if len(raw) > 20 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="图片文件过大（上限 20MB）。")
        try:
            asset_id = store.save_asset(raw)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"asset_id": asset_id, "size": len(raw)}

    @app.get("/api/assets/{asset_id}")
    def api_get_asset(asset_id: str):
        try:
            raw = store.get_asset(asset_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except SchemaValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        media_type = "image/png"
        if raw[:3] == b"\xff\xd8\xff":
            media_type = "image/jpeg"
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            media_type = "image/webp"
        return Response(content=raw, media_type=media_type, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    def _collect_asset_ids(doc: dict[str, Any]) -> list[str]:
        seen: list[str] = []

        def include(owner):
            for media in owner.get("media", []):
                aid = media.get("asset_id")
                if media.get("type") == "image" and aid and aid not in seen:
                    seen.append(aid)

        for sec in doc.get("sections", []):
            for grp in sec.get("groups", []):
                include(grp)
                for q in grp.get("questions", []):
                    include(q)
                    for part in q.get("subparts", []):
                        include(part)
        return seen

    @app.get("/api/papers/{paper_id}/bundle")
    def api_export_paper_bundle(paper_id: str):
        try:
            doc = store.get_paper(paper_id)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        asset_ids = _collect_asset_ids(doc)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for asset_id in asset_ids:
                try:
                    raw = store.get_asset(asset_id)
                except (NotFoundError, SchemaValidationError) as exc:
                    raise HTTPException(status_code=422, detail=f"缺少或无效的引用资产 {asset_id}：{exc}") from exc
                ext = "png"
                if raw[:3] == b"\xff\xd8\xff":
                    ext = "jpg"
                elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
                    ext = "webp"
                zf.writestr(f"assets/{asset_id}.{ext}", raw)

            manifest = {
                "format": "tutoros-paper-bundle",
                "version": 1,
                "paper_id": doc["meta"].get("paper_id") or doc["meta"].get("id") or paper_id,
                "title": doc["meta"]["title"],
                "subject_id": doc["meta"]["subject_id"],
                "revision": doc["meta"]["revision"],
                "version_digest": doc["meta"].get("version_digest", ""),
                "asset_ids": asset_ids,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            zf.writestr("paper.json", json.dumps(doc, ensure_ascii=False, indent=2))

        title = str(doc.get("meta", {}).get("title") or paper_id).strip() or paper_id
        safe_title = "".join(ch if ch not in '\\/:*?"<>|' else "_" for ch in title)
        filename = f"{safe_title}.paper.zip"
        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
        )

    @app.post("/api/papers/import-bundle", status_code=201)
    async def api_import_paper_bundle(file: UploadFile = File(...)):
        raw = await file.read(100 * 1024 * 1024 + 1)
        if len(raw) > 100 * 1024 * 1024:
            raise HTTPException(413, "备份超过 100 MB。")
        try:
            zf = zipfile.ZipFile(io.BytesIO(raw), "r")
        except zipfile.BadZipFile as exc:
            raise HTTPException(status_code=422, detail="无效的 .paper.zip 文件。") from exc

        with zf:
            names = set(zf.namelist())
            infos = zf.infolist()
            if len(names) != len(infos):
                raise HTTPException(422, "备份存在重复条目。")
            if len(infos) > 500 or sum(i.file_size for i in infos) > 300 * 1024 * 1024:
                raise HTTPException(413, "备份展开后过大或条目过多。")
            for entry in infos:
                is_json = entry.filename in ("manifest.json", "paper.json")
                if not is_json and not re.fullmatch(r"assets/[a-f0-9]{64}\.(png|jpeg|jpg|webp)", entry.filename):
                    raise HTTPException(422, "备份存在未知条目。")
                if entry.file_size > (16 if is_json else 20) * 1024 * 1024:
                    raise HTTPException(413, "备份条目过大。")

            def read_entry(name):
                try:
                    return zf.read(name)
                except (zipfile.BadZipFile, RuntimeError, EOFError, zlib.error, OSError, ValueError) as exc:
                    raise HTTPException(422, "备份条目损坏或不支持。") from exc

            if "manifest.json" not in names or "paper.json" not in names:
                raise HTTPException(status_code=422, detail="无效的 .paper.zip：缺少 manifest.json 或 paper.json。")
            try:
                manifest = parse_strict_json(read_entry("manifest.json"))
                paper_doc = parse_strict_json(read_entry("paper.json"))
            except (UnicodeDecodeError, SchemaValidationError, RecursionError) as exc:
                raise HTTPException(status_code=422, detail="无效的 .paper.zip：JSON 解析失败。") from exc

            if not isinstance(manifest, dict) or manifest.get("format") != "tutoros-paper-bundle" or manifest.get("version") != 1:
                raise HTTPException(status_code=422, detail="不支持的 .paper.zip 清单格式或版本。")

            try:
                validate_paper_document(paper_doc)
            except SchemaValidationError as exc:
                raise HTTPException(status_code=422, detail=f"paper.json 校验失败：{exc}") from exc

            asset_entries = {
                name.split("/", 1)[1].rsplit(".", 1)[0]: name
                for name in names
                if name.startswith("assets/") and "." in name.split("/", 1)[1]
            }
            if len(asset_entries) != len(names) - 2 or len(asset_entries) > 200:
                raise HTTPException(422, "备份图片重复或超过 200 张。")
            pending = []
            for asset_id in _collect_asset_ids(paper_doc):
                entry_name = asset_entries.get(asset_id)
                if not entry_name:
                    raise HTTPException(status_code=422, detail=f"缺少引用的图片资产：{asset_id}")
                asset_bytes = read_entry(entry_name)
                actual_sha = hashlib.sha256(asset_bytes).hexdigest()
                if actual_sha != asset_id:
                    raise HTTPException(status_code=422, detail=f"图片资产 SHA-256 校验不匹配：{asset_id}")
                try:
                    pending.append(verify_image_bytes(asset_bytes))
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail=str(exc)) from exc

        for asset_bytes in pending:
            store.save_asset(asset_bytes)
        saved = store.create_paper(paper_doc)
        checks = check_paper(saved, has_asset=store.has_asset)
        return {"document": saved, "checks": checks}

    @app.post("/api/diagrams/render")
    async def api_render_diagram(request: Request):
        body = await read_strict_json_body(request)
        spec = body.get("spec")
        alt = str(body.get("alt") or "题图")
        stem = str(body.get("stem") or "")
        answers = body.get("answers")
        sanitize = bool(body.get("sanitize", False))
        try:
            raw = await run_in_threadpool(
                render_diagram, spec, alt=alt, stem=stem, answers=answers, sanitize=sanitize
            )
            asset_id = store.save_asset(raw)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"asset_id": asset_id, "alt": alt, "size": len(raw)}

    @app.post("/api/papers/{paper_id}/preflight")
    async def api_preflight(paper_id: str, request: Request):
        body = await read_strict_json_body(request)
        revision = body.get("revision")
        version_digest = body.get("version_digest")
        if type(revision) is not int or not isinstance(version_digest, str):
            raise HTTPException(status_code=422, detail="必须提供 revision 和 version_digest。")
        try:
            doc = store.get_locked_snapshot(paper_id, revision, version_digest)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"error_code": "revision_conflict", "message": str(exc), "current": exc.current},
            )
        plan = plan_export(doc, has_asset=store.has_asset)
        plan.pop("filtered_doc", None)
        return plan

    async def _handle_render(paper_id: str, body: dict[str, Any], *, is_preview: bool):
        revision = body.get("revision")
        version_digest = body.get("version_digest")
        audience = body.get("audience")
        print_profile = body.get("print_profile")
        fmt = "pdf" if is_preview else body.get("format")
        for field in ("skip_invalid", "allow_unready", "compact"):
            if field in body and type(body[field]) is not bool:
                raise HTTPException(422, f"{field} 必须为布尔值。")
        if isinstance(print_profile, dict) and type(print_profile.get("show_binding_line", False)) is not bool:
            raise HTTPException(422, "show_binding_line 必须为布尔值。")
        skip_invalid = body.get("skip_invalid", False)
        allow_unready = bool(body.get("allow_unready", False))
        compact = bool(body.get("compact", False))

        if (
            type(revision) is not int
            or not isinstance(version_digest, str)
            or audience not in ("student", "teacher", "teacher_quick")
            or not isinstance(print_profile, dict)
            or fmt not in ("word", "pdf")
        ):
            raise HTTPException(
                status_code=422,
                detail="必传参数：revision、version_digest、audience、print_profile（export 另须传 format）。",
            )

        try:
            doc = store.get_locked_snapshot(paper_id, revision, version_digest)
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ConflictError as exc:
            return JSONResponse(
                status_code=409,
                content={"error_code": "revision_conflict", "message": str(exc), "current": exc.current},
            )

        # Print profile must match locked snapshot per 05-first-build.md
        snap_profile = doc["meta"]["print_profile"]
        req_preset = print_profile.get("preset")
        req_binding = bool(print_profile.get("show_binding_line", False))
        if req_preset != snap_profile["preset"] or req_binding != bool(snap_profile["show_binding_line"]):
            return JSONResponse(
                status_code=409,
                content={
                    "error_code": "profile_mismatch",
                    "message": "请求的版式与已保存快照不一致，请先保存最新印刷版式后再预览或导出。",
                    "current": doc,
                },
            )

        plan = plan_export(doc, has_asset=store.has_asset)
        mixed = next((e for e in plan["errors"] if e["code"] == "mixed_editions"), None)
        if mixed:
            return JSONResponse(status_code=422, content={"error_code": mixed["code"], "message": mixed["message"]})
        unready_items = plan.get("unready_items") or []
        unready_ids = plan.get("unready_question_ids") or []
        unready_nos = plan.get("unready_question_nos") or []
        # Draft consent covers exactly the list shown for this locked revision.
        if allow_unready and body.get("acknowledged_unready") != unready_items:
            allow_unready = False
        if not is_preview and unready_items and not allow_unready:
            return JSONResponse(
                status_code=422,
                content={
                    "error_code": "unready_questions_blocked",
                    "message": f"{describe_blockers(unready_items)}已阻断正式导出。请修复后再导出，或经二次确认后按草稿导出。",
                    "unready_question_ids": unready_ids,
                    "unready_question_nos": unready_nos,
                    "unready_items": unready_items,
                    "preflight": {k: v for k, v in plan.items() if k != "filtered_doc"},
                },
            )

        target_doc = doc
        skip_sig = "full"
        if plan["skipped"]:
            only_option_conflict_errors = bool(plan["errors"]) and all(
                e.get("code") == "option_conflict" for e in plan["errors"]
            )
            if not is_preview and not skip_invalid:
                if allow_unready and only_option_conflict_errors:
                    # Explicit draft export with P0 option_conflict acknowledged: keep draft doc with warning headers.
                    target_doc = doc
                    skip_sig = "draft-unready"
                else:
                    return JSONResponse(
                        status_code=422,
                        content={
                            "error_code": "export_confirmation_required",
                            "message": "存在未修复硬错，请确认跳过清单后再导出。",
                            "preflight": {k: v for k, v in plan.items() if k != "filtered_doc"},
                        },
                    )
            else:
                if not plan["can_export"]:
                    return JSONResponse(
                        status_code=422,
                        content={
                            "error_code": "zero_printable_questions",
                            "message": "跳过异常题后没有可打印题目，请先修复原稿。",
                            "preflight": {k: v for k, v in plan.items() if k != "filtered_doc"},
                        },
                    )
                target_doc = plan["filtered_doc"]
                skip_sig = "skip:" + ",".join(s["entity_id"] for s in plan["skipped"])
        elif not plan["can_export"]:
            return JSONResponse(
                status_code=422,
                content={"error_code": "zero_printable_questions", "message": "试卷中没有可打印题目。"},
            )

        try:
            rendered = await run_in_threadpool(
                render_locked_document,
                target_doc,
                audience=audience,
                fmt=fmt,
                preset=req_preset,
                show_binding_line=req_binding,
                compact=compact,
                image_resolver=make_image_resolver(),
                skip_signature=skip_sig,
            )
        except (ValueError, RuntimeError, NotFoundError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        if is_preview and type(body.get("page_index")) is int:
            image, count = await run_in_threadpool(paper_ai.page_image, rendered.content, body["page_index"])
            return Response(content=image, media_type="image/png",
                            headers={"X-Page-Count": str(count), "Cache-Control": "no-store"})

        disp = f"inline; filename*=UTF-8''{quote(rendered.filename, safe='')}" if is_preview else (
            f"attachment; filename*=UTF-8''{quote(rendered.filename, safe='')}"
        )
        response_warnings = list(rendered.warnings)
        if not is_preview and unready_items and allow_unready:
            response_warnings.insert(
                0,
                f"草稿导出告警：{describe_blockers(unready_items)}请修复后再正式印发。",
            )
        headers = {
            "Content-Disposition": disp,
            "X-Paper-Id": paper_id,
            "X-Paper-Revision": str(revision),
            "X-Paper-Digest": version_digest,
            "X-Paper-Audience": audience,
            "X-Paper-Number-Map": json.dumps(plan["number_map"], ensure_ascii=True, separators=(",", ":")),
            "X-Typst-Engine": rendered.engine_used,
            "X-Typst-Compile-Ms": f"{rendered.compile_ms:.1f}",
            "X-Typst-Warnings-Count": str(len(rendered.warnings)),
            "X-Paper-Warnings": quote(json.dumps(response_warnings, ensure_ascii=False), safe=""),
            "X-Render-Cache": "hit" if rendered.cache_hit else "miss",
        }
        if not is_preview and unready_items and allow_unready:
            headers["X-Paper-Unready-Draft"] = "true"
            headers["X-Paper-Unready-Count"] = str(len(unready_items))
            headers["X-Paper-Unready-Questions"] = json.dumps(unready_nos, ensure_ascii=True, separators=(",", ":"))
            headers["X-Paper-Unready-Items"] = quote(json.dumps(unready_items, ensure_ascii=False), safe="")
        return Response(content=rendered.content, media_type=rendered.media_type, headers=headers)

    @app.post("/api/papers/{paper_id}/preview")
    async def api_preview(paper_id: str, request: Request):
        body = await read_strict_json_body(request)
        return await _handle_render(paper_id, body, is_preview=True)

    @app.post("/api/papers/{paper_id}/export")
    async def api_export(paper_id: str, request: Request):
        body = await read_strict_json_body(request)
        return await _handle_render(paper_id, body, is_preview=False)

    # Mount static frontend build when present (built in P1-04)
    dist_dir = Path(__file__).resolve().parent.parent / "web" / "dist"
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="static")

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8790, reload=False)
