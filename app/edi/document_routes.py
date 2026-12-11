"""M1 upload, job status, and authorized evidence access."""
from pathlib import PurePosixPath
from uuid import UUID

from anyio import fail_after
from fastapi import HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException

from app.edi.authorization import audit, audit_denial, workspace_role
from app.edi.ingestion import enqueue, readable_job, retry_job
from app.edi.storage import MAX_BYTES


def document_routes(api, authenticated, originals, prefix):
    @api.post(prefix + "/workspaces/{workspace}/documents", status_code=202)
    async def upload_document(request: Request, workspace: UUID):
        with authenticated(request) as (conn, actor):
            if workspace_role(conn, actor, workspace):
                try:
                    with fail_after(30):
                        content, title, source, security_class, format = await read_upload(request)
                except TimeoutError as exc:
                    raise HTTPException(408, "Upload timed out") from exc
                result, created = enqueue(conn, originals, actor, workspace, title, source, security_class, format, content)
                if created:
                    audit(conn, actor, workspace, "upload_document", result["document_id"])
                return result
            audit_denial(conn, "upload_document", actor=actor)
        raise HTTPException(404, "Workspace unavailable")

    @api.get(prefix + "/jobs/{job}")
    def job_status(request: Request, job: UUID):
        with authenticated(request) as (conn, actor):
            result = readable_job(conn, actor, job)
            if result is not None:
                return result
            audit_denial(conn, "read_job", actor=actor)
        raise HTTPException(404, "Job unavailable")

    @api.post(prefix + "/jobs/{job}/retry", status_code=202)
    def request_retry(request: Request, job: UUID):
        with authenticated(request) as (conn, actor):
            updated = retry_job(conn, actor, job)
            if updated is not None:
                audit(conn, actor, updated["workspace_id"], "retry_job", updated["document_id"])
                return {"job_id": job, "status": "queued"}
            result = readable_job(conn, actor, job)
            if result is not None:
                if result["status"] in ("queued", "running"):
                    return {"job_id": job, "status": result["status"]}
                raise HTTPException(409, "Job is not retryable")
            audit_denial(conn, "retry_job", actor=actor)
        raise HTTPException(404, "Job unavailable")

    @api.get(prefix + "/jobs/{job}/evidence/{index}")
    def evidence(request: Request, job: UUID, index: int):
        with authenticated(request) as (conn, actor):
            result = conn.execute("""
                SELECT j.document_id, j.version_id, j.workspace_id, v.size_bytes, v.sha256,
                       j.ir->'evidence'->%s AS evidence
                FROM edi.ingestion_jobs j
                JOIN edi.versions v ON v.id=j.version_id
                JOIN edi.document_grants g ON (g.workspace_id,g.document_id)=(j.workspace_id,j.document_id)
                JOIN edi.members m ON (m.workspace_id,m.user_id)=(g.workspace_id,g.user_id)
                WHERE j.id=%s AND g.user_id=%s AND v.lifecycle='active'
            """, (index, job, actor)).fetchone() if 0 <= index < 100_000 else None
            if result and result["evidence"] is not None and originals.verified_bytes(
                result["workspace_id"], result["document_id"], result["version_id"],
                result["size_bytes"], result["sha256"],
            ) is not None:
                audit(conn, actor, result["workspace_id"], "read_evidence", result["document_id"])
                return {key: result[key] for key in ("document_id", "version_id", "evidence")}
            audit_denial(conn, "read_evidence", actor=actor)
        raise HTTPException(404, "Evidence unavailable")


async def read_upload(request: Request):
    if request.headers.get("content-type", "").partition(";")[0].lower() != "multipart/form-data":
        raise HTTPException(415, "Expected multipart/form-data")
    total = 0
    too_large = False

    async def limited_receive():
        nonlocal total, too_large
        message = await request.receive()
        total += len(message.get("body", b""))
        if total > MAX_BYTES + 65_536:
            too_large = True
            raise MultiPartException("Upload exceeds the request size limit")
        return message

    bounded = Request(request.scope, receive=limited_receive)
    try:
        async with bounded.form(max_files=1, max_fields=2, max_part_size=1024) as form:
            upload = form.get("file")
            source = form.get("source")
            security_class = form.get("security_class")
            if not isinstance(upload, UploadFile) or not isinstance(source, str) or not source.strip():
                raise HTTPException(422, "A file and source are required")
            if not isinstance(security_class, str) or security_class not in ("public", "internal", "restricted"):
                raise HTTPException(422, "Invalid security class")
            title = PurePosixPath((upload.filename or "").replace("\\", "/")).name
            format = PurePosixPath(title).suffix.lower().removeprefix(".")
            if format not in ("csv", "xlsx", "pdf"):
                raise HTTPException(415, "Unsupported file format")
            if len(title) > 255 or len(source) > 512 or "\0" in title or "\0" in source:
                raise HTTPException(422, "Invalid source metadata")
            content = await upload.read(MAX_BYTES + 1)
            if len(content) > MAX_BYTES:
                raise HTTPException(413, "File exceeds the byte limit")
            if not content:
                raise HTTPException(422, "File is empty")
            return content, title, source, security_class, format
    except HTTPException:
        if too_large:
            raise HTTPException(413, "Upload exceeds the request size limit") from None
        raise
