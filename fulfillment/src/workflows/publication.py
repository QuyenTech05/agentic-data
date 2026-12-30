"""Revalidate the locked upload before final approval or restoration."""

from hashlib import sha256

from guardrails.datasets import FORMATS
from knowledge.ingestion import MIMES, InvalidUpload, parse
from tools.documents import acquire_publish_slot, publish


def verified_bytes(storage, document):
    data = storage.get(document.storage_key)
    if sha256(data).hexdigest() != document.sha256:
        raise InvalidUpload("invalid_file_hash")
    return data


def revalidate_and_publish(db, storage, document):
    ext = FORMATS[document.dataset_type]
    parsed = parse(
        verified_bytes(storage, document),
        document.dataset_type,
        f"source{ext}",
        MIMES[ext],
        document.data_from,
        document.data_to,
    )
    if not set(parsed.unknown).issubset(document.approved):
        raise InvalidUpload("review_required")
    if not acquire_publish_slot(db, document):
        raise InvalidUpload("duplicate_document")
    document.fields, document.rows = parsed.fields, parsed.rows
    publish(document, db)
