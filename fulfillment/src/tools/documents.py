from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    select,
    text,
)
from sqlalchemy.ext.hybrid import hybrid_method
from sqlalchemy.orm import Mapped, defer, mapped_column
from sqlalchemy.types import UserDefinedType

from tools.database import Base


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    department: Mapped[str] = mapped_column(String(20))
    dataset_type: Mapped[str] = mapped_column(String(4))
    uploaded_by: Mapped[UUID]
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    data_from: Mapped[date]
    data_to: Mapped[date]
    sha256: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str | None] = mapped_column(String(64))
    fields: Mapped[list] = mapped_column(JSON, default=list)
    approved: Mapped[list] = mapped_column(JSON, default=list)
    rows: Mapped[list] = mapped_column(JSON, default=list)

    __table_args__ = (
        UniqueConstraint("uploaded_by", "idempotency_key", name="uq_document_upload_key"),
        Index(
            "uq_published_document",
            "department",
            "dataset_type",
            "data_from",
            "data_to",
            "sha256",
            unique=True,
            postgresql_where=text("status = 'PUBLISHED'"),
        ),
    )

    @hybrid_method
    def covers(self, start, end):
        return (self.data_from <= start) & (self.data_to >= end)

    @property
    def storage_key(self):
        return f"documents/{self.id}"


def publications_current(db, versions):
    if not versions:
        return True
    rows = db.execute(
        select(Document.id, Document.published_at).where(
            Document.id.in_([UUID(key) for key in versions]),
            Document.status == "PUBLISHED",
        )
    )
    return {str(key): stamp.isoformat() for key, stamp in rows} == versions


def published_docs(db, ids=None, *, dataset=None, start=None, end=None, lock=False):
    statement = select(Document).options(defer(Document.rows)).where(Document.status == "PUBLISHED")
    if dataset:
        statement = statement.where(Document.dataset_type == dataset)
    if start:
        statement = statement.where(Document.data_to >= start, Document.data_from <= end)
    if ids is not None:
        statement = statement.where(Document.id.in_([UUID(k) for k in ids]))
    if lock:
        statement = statement.with_for_update(read=True).execution_options(populate_existing=True)
    return {str(doc.id): doc for doc in db.scalars(statement.order_by(Document.id))}


def preview_rows(db, document_id, cursor, limit):
    page = (
        select(func.json_array_elements(Document.rows, type_=JSON))
        .where(Document.id == document_id)
        .offset(cursor)
        .limit(limit + 1)
    )
    return list(db.scalars(page))


def acquire_publish_slot(db, document):
    scope = (
        document.department,
        document.dataset_type,
        document.data_from,
        document.data_to,
        document.sha256,
    )
    db.execute(
        select(
            func.pg_advisory_xact_lock(
                func.hashtextextended("|".join(str(value) for value in scope), 0)
            )
        )
    )
    return not db.scalar(
        select(Document.id)
        .where(
            Document.id != document.id,
            Document.status == "PUBLISHED",
            Document.department == document.department,
            Document.dataset_type == document.dataset_type,
            Document.data_from == document.data_from,
            Document.data_to == document.data_to,
            Document.sha256 == document.sha256,
        )
        .limit(1)
    )


def publish(document, db):
    document.status = "PUBLISHED"
    document.published_at = datetime.now(UTC)
    document.deleted_at = None
    from guardrails.datasets import FORMATS

    if FORMATS[document.dataset_type] == ".docx":
        from knowledge.retrieval import index_document

        db.flush()
        index_document(db, document)


def reject(document, reason):
    document.status = "REJECTED"
    document.reason = reason
    document.rows = []


class LexicalVector(UserDefinedType):
    cache_ok = True

    def get_col_spec(self, **kwargs):
        return "vector(512)"


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    ordinal: Mapped[int] = mapped_column(primary_key=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    embedding: Mapped[list] = mapped_column(LexicalVector())
