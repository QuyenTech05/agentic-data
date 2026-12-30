from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID, uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import (
    APIRouter,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import defer

from api.auth import CurrentActor, Database
from guardrails.datasets import FORMATS, OWNERS, POLICIES, misplaced_private_fields, visible_fields
from guardrails.policy import Denied, Role, require_uploader
from knowledge.ingestion import (
    MAX_BYTES,
    MIMES,
    InvalidUpload,
    parse,
)
from tools.database import audit
from tools.documents import Document, acquire_publish_slot, preview_rows, publish, reject
from workflows.publication import revalidate_and_publish, verified_bytes
from workflows.retention import RETENTION

router = APIRouter()


def event(request, db, actor, action, decision, doc_id=None, *, reason=None, field=None):
    audit(
        db,
        request.state.request_id,
        actor,
        action,
        decision,
        resource_id=doc_id,
        reason=reason,
        field=field,
    )


def owned(request, db, actor, document_id, action):
    document = db.get(Document, document_id, with_for_update=True)
    if document is None:
        raise HTTPException(404, "not_found")
    if action in {"review_field", "upload_status", "restore"} and document.department != actor.role:
        event(request, db, actor, action, "deny", document_id, reason="forbidden")
        db.commit()
        raise HTTPException(403, "forbidden")
    try:
        require_uploader(actor, document.uploaded_by)
    except Denied as error:
        event(request, db, actor, action, "deny", document_id, reason="forbidden")
        db.commit()
        raise HTTPException(403, "forbidden") from error
    return document


def status(document):
    unknown = [field for field in document.fields if field not in POLICIES[document.dataset_type]]
    pending = (
        [field for field in unknown if field not in document.approved]
        if document.status == "PENDING_REVIEW"
        else []
    )
    safe_sample = not misplaced_private_fields(document.dataset_type, document.fields)
    return {
        "document_id": document.id,
        "dataset_type": document.dataset_type,
        "status": document.status,
        "reason": document.reason,
        "file_hash": document.sha256,
        "data_from": document.data_from,
        "data_to": document.data_to,
        "pending_fields": pending,
        "samples": {
            field: [str(row[field])[:80] for row in document.rows[:3] if row.get(field)]
            for field in pending
            if safe_sample
        },
    }


def catalog_entry(document, actor):
    fields = visible_fields(document.dataset_type, document.fields, document.approved, actor.role)
    if not fields:
        return None
    can_download = document.department == actor.role and len(fields) == len(document.fields)
    version = urlencode({"version": document.published_at.isoformat()})
    return {
        "original_url": f"/api/v1/documents/{document.id}/original?{version}"
        if can_download
        else None,
        "document_id": document.id,
        "dataset_type": document.dataset_type,
        "department": document.department,
        "data_from": document.data_from,
        "data_to": document.data_to,
        "uploaded_at": document.uploaded_at,
        "published_at": document.published_at,
        "fields": fields,
        "can_download_original": can_download,
        "can_trash": document.uploaded_by == actor.user_id,
    }


@router.post("/uploads", status_code=202)
def upload(
    request: Request,
    db: Database,
    actor: CurrentActor,
    file: Annotated[UploadFile, File()],
    dataset_type: Annotated[str, Form()],
    data_from: Annotated[date, Form()],
    data_to: Annotated[date, Form()],
    key: Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9_-]{1,100}$")],
):
    if dataset_type not in OWNERS:
        raise HTTPException(422, "invalid_dataset")
    if actor.role != OWNERS[dataset_type]:
        event(request, db, actor, "upload", "deny", reason="forbidden")
        db.commit()
        raise HTTPException(403, "forbidden")
    if data_from > data_to:
        raise HTTPException(422, "invalid_period")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file_too_large")
    checksum = sha256(data).hexdigest()
    db.execute(
        insert(Document)
        .values(
            id=uuid4(),
            department=actor.role,
            dataset_type=dataset_type,
            uploaded_by=actor.user_id,
            data_from=data_from,
            data_to=data_to,
            sha256=checksum,
            idempotency_key=key,
            status="STAGED",
        )
        .on_conflict_do_nothing(constraint="uq_document_upload_key")
    )
    db.commit()

    document = db.scalar(
        select(Document)
        .where(
            Document.uploaded_by == actor.user_id,
            Document.idempotency_key == key,
        )
        .with_for_update()
    )
    if document is None:
        raise HTTPException(409, "upload_expired")
    if (document.dataset_type, document.data_from, document.data_to, document.sha256) != (
        dataset_type,
        data_from,
        data_to,
        checksum,
    ):
        raise HTTPException(409, "idempotency_conflict")
    if document.status != "STAGED":
        return status(document)
    try:
        parsed = parse(
            data, dataset_type, file.filename or "", file.content_type, data_from, data_to
        )
    except InvalidUpload as error:
        reject(document, str(error))
    else:
        if not acquire_publish_slot(db, document):
            reject(document, "duplicate_document")
        else:
            storage(request).put(document.storage_key, data)
            document.fields = parsed.fields
            document.rows = parsed.rows
            if parsed.unknown:
                document.status = "PENDING_REVIEW"
            else:
                publish(document, db)
    event(
        request,
        db,
        actor,
        "upload",
        "deny" if document.reason else "allow",
        document.id,
        reason=document.reason,
    )
    db.commit()
    return status(document)


@router.get("/uploads")
def pending_uploads(db: Database, actor: CurrentActor):
    documents = db.scalars(
        select(Document)
        .where(
            Document.uploaded_by == actor.user_id,
            Document.department == actor.role,
            Document.status == "PENDING_REVIEW",
        )
        .order_by(Document.uploaded_at.desc())
        .limit(100)
    )
    return {"items": [status(document) for document in documents]}


@router.get("/uploads/{document_id}")
def upload_status(document_id: UUID, request: Request, db: Database, actor: CurrentActor):
    return status(owned(request, db, actor, document_id, "upload_status"))


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    decision: Literal["approve", "reject"]
    file_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    acknowledged: StrictBool


@router.post("/uploads/{document_id}/reviews")
def review(document_id: UUID, body: Review, request: Request, db: Database, actor: CurrentActor):
    document = owned(request, db, actor, document_id, "review_field")
    if (
        document.status != "PENDING_REVIEW"
        or document.sha256 != body.file_hash
        or body.field not in status(document)["pending_fields"]
        or (body.decision == "approve" and not body.acknowledged)
    ):
        event(request, db, actor, "review_field", "deny", document_id, reason="invalid_review")
        db.commit()
        raise HTTPException(409, "invalid_review")
    if body.decision == "reject":
        reject(document, "field_rejected")
    else:
        document.approved = [*document.approved, body.field]
        if not status(document)["pending_fields"]:
            try:
                revalidate_and_publish(db, storage(request), document)
            except InvalidUpload as error:
                reject(document, str(error))
                event(request, db, actor, "publish", "deny", document_id, reason=document.reason)
    event(
        request,
        db,
        actor,
        "review_field",
        body.decision,
        document_id,
        reason=document.reason,
        field=body.field,
    )
    db.commit()
    return status(document)


@router.get("/documents")
def catalog(
    db: Database,
    actor: CurrentActor,
    department: Role | None = None,
    dataset_type: str | None = None,
    data_from: date | None = None,
    data_to: date | None = None,
    cursor: UUID | None = None,
):
    statement = (
        select(Document)
        .options(defer(Document.rows))
        .where(Document.status == "PUBLISHED")
        .order_by(Document.id)
    )
    if data_from and data_to and data_from > data_to:
        raise HTTPException(422, "invalid_period")
    if department:
        statement = statement.where(Document.department == department)
    if dataset_type:
        statement = statement.where(Document.dataset_type == dataset_type)
    if data_from:
        statement = statement.where(Document.data_to >= data_from)
    if data_to:
        statement = statement.where(Document.data_from <= data_to)
    if cursor:
        statement = statement.where(Document.id > cursor)
    items = []
    for document in db.scalars(statement.execution_options(yield_per=50)):
        if entry := catalog_entry(document, actor):
            items.append(entry)
            if len(items) > 50:
                break
    options = set()
    if cursor is None:
        for doc in db.execute(
            select(
                Document.department, Document.dataset_type, Document.fields, Document.approved
            ).where(Document.status == "PUBLISHED")
        ):
            if visible_fields(doc.dataset_type, doc.fields, doc.approved, actor.role):
                options.add((doc.department, doc.dataset_type))
    return {
        "filters": [{"department": dept, "dataset_type": kind} for dept, kind in sorted(options)],
        "items": items[:50],
        "next_cursor": items[49]["document_id"] if len(items) > 50 else None,
    }


def published(db, actor, document_id, *, lock=False):
    statement = (
        select(Document)
        .options(defer(Document.rows))
        .where(Document.id == document_id, Document.status == "PUBLISHED")
    )
    if lock:
        statement = statement.with_for_update(read=True)
    document = db.scalar(statement)
    entry = catalog_entry(document, actor) if document else None
    if entry is None:
        raise HTTPException(404, "not_found")
    return document, entry


@router.get("/documents/{document_id}/preview")
def preview(
    document_id: UUID,
    request: Request,
    db: Database,
    actor: CurrentActor,
    version: datetime | None = None,
    fields: Annotated[list[str] | None, Query(max_length=64)] = None,
    cursor: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    document, entry = published(db, actor, document_id, lock=True)
    if version is not None and version != document.published_at:
        raise HTTPException(404, "not_found")
    requested = fields or entry["fields"]
    if not set(requested).issubset(entry["fields"]):
        event(request, db, actor, "preview", "deny", document_id, reason="forbidden")
        db.commit()
        raise HTTPException(403, "forbidden")
    page = preview_rows(db, document_id, cursor, limit)
    rows = [{field: row.get(field) for field in requested} for row in page[:limit]]
    event(request, db, actor, "preview", "allow", document_id)
    db.commit()
    return {
        "fields": requested,
        "rows": rows,
        "next_cursor": cursor + limit if len(page) > limit else None,
    }


@router.get("/documents/{document_id}/original")
def original(
    document_id: UUID,
    request: Request,
    db: Database,
    actor: CurrentActor,
    version: datetime | None = None,
):
    document, entry = published(db, actor, document_id, lock=True)
    if not entry["can_download_original"]:
        event(request, db, actor, "download_original", "deny", document_id, reason="forbidden")
        db.commit()
        raise HTTPException(403, "forbidden")
    if version != document.published_at:
        event(request, db, actor, "download_original", "deny", document_id, reason="stale_link")
        db.commit()
        raise HTTPException(404, "not_found")
    try:
        data = verified_bytes(storage(request), document)
    except InvalidUpload as error:
        event(request, db, actor, "download_original", "deny", document_id, reason=str(error))
        db.commit()
        raise HTTPException(409, str(error)) from error
    event(request, db, actor, "download_original", "allow", document_id)
    db.commit()
    ext = FORMATS[document.dataset_type]
    return Response(
        data,
        media_type=MIMES[ext],
        headers={
            "Content-Disposition": f'attachment; filename="{document.dataset_type}{ext}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/documents/{document_id}")
def trash(document_id: UUID, request: Request, db: Database, actor: CurrentActor):
    document = owned(request, db, actor, document_id, "trash")
    if document.status == "PUBLISHED":
        document.status = "TRASHED"
        if FORMATS[document.dataset_type] == ".docx":
            from knowledge.retrieval import remove_chunks

            remove_chunks(db, document.id)
        document.deleted_at = datetime.now(UTC)
        event(request, db, actor, "trash", "allow", document_id)
        db.commit()
    if document.status != "TRASHED":
        raise HTTPException(409, "invalid_document_state")
    return {"document_id": document.id, "purge_at": document.deleted_at + RETENTION}


@router.get("/trash")
def trash_list(db: Database, actor: CurrentActor):
    documents = db.scalars(
        select(Document)
        .where(
            Document.status == "TRASHED",
            Document.uploaded_by == actor.user_id,
            Document.deleted_at > datetime.now(UTC) - RETENTION,
        )
        .order_by(Document.deleted_at.desc())
        .limit(100)
    )
    return {
        "items": [
            {
                "document_id": doc.id,
                "dataset_type": doc.dataset_type,
                "data_from": doc.data_from,
                "data_to": doc.data_to,
                "deleted_at": doc.deleted_at,
                "purge_at": doc.deleted_at + RETENTION,
            }
            for doc in documents
        ]
    }


@router.post("/trash/{document_id}/restore")
def restore(document_id: UUID, request: Request, db: Database, actor: CurrentActor):
    document = owned(request, db, actor, document_id, "restore")
    if document.status != "TRASHED" or datetime.now(UTC) >= document.deleted_at + RETENTION:
        raise HTTPException(409, "restore_unavailable")
    try:
        revalidate_and_publish(db, storage(request), document)
    except InvalidUpload as error:
        event(request, db, actor, "restore", "deny", document_id, reason=str(error))
        db.commit()
        raise HTTPException(409, str(error)) from error
    event(request, db, actor, "restore", "allow", document_id)
    db.commit()
    return status(document)


def storage(request):
    if request.app.state.storage is None:
        raise HTTPException(503, "storage_unavailable")
    return request.app.state.storage


def storage_error(request, exc: BotoCoreError | ClientError):
    from fastapi.responses import JSONResponse

    return JSONResponse({"detail": "storage_unavailable"}, status_code=503)
