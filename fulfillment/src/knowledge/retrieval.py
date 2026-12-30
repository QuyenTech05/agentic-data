"""Local lexical embeddings. The source document owns the text and current policy."""

import re
import unicodedata
from hashlib import blake2b

from sqlalchemy import bindparam, select, text
from sqlalchemy.orm import defer

from guardrails.datasets import FORMATS, visible_fields
from tools.documents import Document


def words(value):
    folded = unicodedata.normalize("NFC", value.casefold())
    return set(re.findall(r"\w+", folded))


def embedding(tokens):
    vector = [0] * 512
    for token in tokens:
        key = blake2b(token.encode(), digest_size=4).digest()
        vector[int.from_bytes(key) % len(vector)] += 1
    return str(vector)


def remove_chunks(db, document_id):
    db.execute(text("DELETE FROM document_chunks WHERE document_id=:id"), {"id": document_id})


def index_document(db, document):
    remove_chunks(db, document.id)
    db.execute(
        text("""
            INSERT INTO document_chunks (document_id, ordinal, published_at, embedding)
            VALUES (:id, :ordinal, :published_at, CAST(:embedding AS vector))
        """),
        [
            {
                "id": document.id,
                "ordinal": i,
                "published_at": document.published_at,
                "embedding": embedding(words(row["section"] + " " + row["content"])),
            }
            for i, row in enumerate(document.rows)
        ],
    )


def readable(doc, actor):
    return {"section", "content"}.issubset(
        visible_fields(doc.dataset_type, doc.fields, doc.approved, actor.role)
    )


def search_documents(db, actor, query, document_ids, limit=5):
    """Rank within the selected period's sources. Returned text is untrusted data."""
    terms = words(query)
    if not terms or not document_ids or limit < 1:
        return []
    docx = [key for key, ext in FORMATS.items() if ext == ".docx"]
    statement = (
        select(Document)
        .options(defer(Document.rows))
        .where(
            Document.id.in_(document_ids),
            Document.dataset_type.in_(docx),
            Document.status == "PUBLISHED",
        )
        .order_by(Document.id)
        .execution_options(populate_existing=True)
        .with_for_update(read=True)
    )
    allowed = {doc.id: doc for doc in db.scalars(statement) if readable(doc, actor)}
    if not allowed:
        return []
    ranked = db.execute(
        text("""
            SELECT c.document_id, c.ordinal FROM document_chunks c
            JOIN documents d ON d.id=c.document_id AND c.published_at=d.published_at
            WHERE d.status='PUBLISHED' AND c.document_id IN :ids
            ORDER BY c.embedding <=> CAST(:query AS vector), c.document_id, c.ordinal
            LIMIT 100
        """).bindparams(bindparam("ids", expanding=True)),
        {"ids": list(allowed), "query": embedding(terms)},
    )
    matches = []
    for document_id, ordinal in ranked:
        doc = allowed[document_id]
        row = doc.rows[ordinal]
        if not readable(doc, actor) or not terms.intersection(
            words(row["section"] + " " + row["content"])
        ):
            continue
        matches.append(
            {
                "document_id": str(doc.id),
                "dataset_type": doc.dataset_type,
                "published_at": doc.published_at.isoformat(),
                "section": row["section"],
                "content": row["content"],
            }
        )
        if len(matches) >= min(limit, 20):
            break
    return matches
