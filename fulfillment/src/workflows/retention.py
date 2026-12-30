from datetime import UTC, datetime, timedelta
from uuid import uuid4

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import defer

from memory.chat import Turn
from tools.database import audit
from tools.documents import Document

RETENTION = timedelta(days=30)


def purge_one(db, storage, *, now=None, retry=None):
    now = now or datetime.now(UTC)
    cutoff = now - RETENTION
    if retry is None:
        retry = {}
    for key in list(retry):
        if retry[key] <= now:
            del retry[key]
    doc = db.scalar(
        select(Document)
        .options(defer(Document.rows))
        .where(
            Document.id.not_in(list(retry)),
            or_(
                and_(Document.status == "TRASHED", Document.deleted_at <= cutoff),
                and_(Document.status.in_(("STAGED", "REJECTED")), Document.uploaded_at <= cutoff),
            ),
        )
        .order_by(Document.uploaded_at, Document.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if doc is None:
        return False
    try:
        storage.delete(doc.storage_key)
    except (BotoCoreError, ClientError):
        retry[doc.id] = now + timedelta(minutes=1)
        raise
    db.execute(delete(Turn).where(Turn.versions.has_key(str(doc.id))))
    audit(db, uuid4(), None, "purge", "allow", resource_id=doc.id)
    db.delete(doc)
    return True
