from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import and_, delete, or_, select

from memory.chat import Turn
from tools.database import audit
from tools.documents import Document

RETENTION = timedelta(days=30)


def purge_one(db, storage, *, now=None):
    cutoff = (now or datetime.now(UTC)) - RETENTION
    doc = db.scalar(
        select(Document)
        .where(
            or_(
                and_(Document.status == "TRASHED", Document.deleted_at <= cutoff),
                and_(Document.status.in_(("STAGED", "REJECTED")), Document.uploaded_at <= cutoff),
            )
        )
        .order_by(Document.uploaded_at, Document.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if doc is None:
        return False
    storage.delete(doc.storage_key)
    db.execute(delete(Turn).where(Turn.versions.has_key(str(doc.id))))
    audit(db, uuid4(), None, "purge", "allow", resource_id=doc.id)
    db.delete(doc)
    return True
