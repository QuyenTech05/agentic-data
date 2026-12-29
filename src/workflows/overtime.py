"""Select authorized sources for one monthly report without implicitly merging files."""

from calendar import monthrange
from datetime import date

from sqlalchemy import select

from guardrails.datasets import visible_fields
from tools.documents import Document
from tools.overtime import REPORT_ROLES

REQUIRED_FIELDS = {
    "HR01": {"employee_id", "full_name"},
    "HR02": {"employee_id", "warehouse_id", "work_date", "shift_id", "overtime_hours"},
}


class SourceError(Exception):
    def __init__(self, reason, choices=None):
        super().__init__(reason)
        self.reason = reason
        self.choices = choices


def enforce_fields(document, actor):
    fields = visible_fields(document.dataset_type, document.fields, document.approved, actor.role)
    return actor.role in REPORT_ROLES and REQUIRED_FIELDS[document.dataset_type].issubset(fields)


def source_info(doc):
    return {
        "document_id": str(doc.id),
        "dataset_type": doc.dataset_type,
        "data_from": doc.data_from.isoformat(),
        "data_to": doc.data_to.isoformat(),
        "uploaded_at": doc.uploaded_at.isoformat(),
        "published_at": doc.published_at.isoformat(),
    }


def select_sources(db, actor, period, employee_source, attendance_source):
    year, month = map(int, period.split("-"))
    start = date(year, month, 1)
    end = date(year, month, monthrange(year, month)[1])
    # Each selected file must cover the requested month. A partial file alone
    # cannot establish a monthly total, even if some rows overlap the period.
    documents = db.scalars(
        select(Document)
        .where(
            Document.status == "PUBLISHED",
            Document.dataset_type.in_(REQUIRED_FIELDS),
            Document.data_from <= start,
            Document.data_to >= end,
        )
        .order_by(Document.id)
        .with_for_update(read=True)
    )
    sources = {kind: [] for kind in REQUIRED_FIELDS}
    selected = {"HR01": employee_source, "HR02": attendance_source}
    for doc in documents:
        requested = selected[doc.dataset_type]
        if (requested is None or requested == doc.id) and enforce_fields(doc, actor):
            sources[doc.dataset_type].append(doc)
    if any(selected[k] and not docs for k, docs in sources.items()):
        raise SourceError("not_found")
    if not all(sources.values()):
        raise SourceError("insufficient_data")
    if any(len(docs) > 1 for docs in sources.values()):
        raise SourceError(
            "ambiguous_source",
            {k: [source_info(doc) for doc in docs] for k, docs in sources.items()},
        )
    return sources["HR01"][0], sources["HR02"][0]
