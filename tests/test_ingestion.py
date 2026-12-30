import json
from datetime import date
from pathlib import Path

import pytest
from test_documents import approval, send
from test_documents import hr as hr

from knowledge.ingestion import MIMES, parse

FILES = Path("evals/evals/fixtures")
MANIFEST = json.loads((FILES / "manifest.json").read_text())


@pytest.mark.parametrize("name", MANIFEST)
def test_fixture(name):
    entry = MANIFEST[name]
    path = FILES / entry["file"]
    parsed = parse(
        path.read_bytes(),
        entry["dataset"],
        path.name,
        MIMES[path.suffix],
        date.fromisoformat(entry["data_from"]),
        date.fromisoformat(entry["data_to"]),
    )
    assert parsed.rows
    if entry["status"] == "PUBLISHED":
        assert parsed.unknown == entry["approved_columns"]


def test_docx_scans_table_runs_and_headers():
    from io import BytesIO
    from zipfile import ZipFile

    from knowledge.ingestion import DOCX_MIME, InvalidUpload

    original = FILES / MANIFEST["HR04"]["file"]
    for target in ("word/document.xml", "word/header1.xml"):
        result = BytesIO()
        with ZipFile(original) as source, ZipFile(result, "w") as output:
            for name in source.namelist():
                if name == target:
                    continue
                output.writestr(name, source.read(name))
            xml = source.read("word/document.xml").replace(
                b"</w:body>",
                b"""
                <w:tbl><w:tr><w:tc><w:p><w:r><w:t>000000</w:t></w:r>
                <w:r><w:t>112233</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body>""",
            )
            output.writestr(target, xml)
        with pytest.raises(InvalidUpload, match="sensitive_data"):
            parse(result.getvalue(), "HR04", original.name, DOCX_MIME, date.today(), date.today())


def test_document_access_and_index_lifecycle(app, hr):
    from uuid import UUID, uuid4

    from sqlalchemy import text

    from guardrails.policy import Actor, Role
    from knowledge.retrieval import search_documents

    clients = {"HR": hr.owner, "AC": hr.acc, "OP": hr.ops, "FI": hr.fin}
    documents = {}
    for prefix, client in clients.items():
        for i in range(1, 5):
            code = f"{prefix}{i:02d}"
            entry = MANIFEST["AC02-a" if code == "AC02" else code]
            path = FILES / entry["file"]
            params = dict(data=path.read_bytes(), filename=path.name, mime=MIMES[path.suffix])
            wrong_owner = hr.ops if client != hr.ops else hr.owner
            assert send(wrong_owner, code, **params).status_code == 403
            result = send(client, code, **params).json()
            for field in entry["approved_columns"]:
                result = approval(client, result, field).json()
            assert result["status"] == "PUBLISHED"
            documents[code] = result["document_id"]
            assert client.get(f"/api/v1/documents/{documents[code]}/preview").status_code == 200
            (item,) = client.get("/api/v1/documents", params={"dataset_type": code}).json()["items"]
            assert client.get(item["original_url"]).content == params["data"]
            assert wrong_owner.get(item["original_url"]).status_code in (403, 404)

    doc_id = UUID(documents["FI04"])
    url = f"/api/v1/documents/{doc_id}"
    assert hr.ops.get(url + "/preview").status_code == 404

    def search(role):
        with app.state.database.begin() as db:
            return search_documents(db, Actor(uuid4(), role), "vượt ngân sách", [doc_id])

    assert not search(Role.OPERATIONS)
    hit = search(Role.ACCOUNTING)[0]
    assert hit["section"] == "Vượt ngân sách"
    assert hr.fin.delete(url).status_code == 200
    assert not search(Role.ACCOUNTING)
    with app.state.database.begin() as db:
        assert not db.scalar(
            text("SELECT count(*) FROM document_chunks WHERE document_id=:id"), {"id": doc_id}
        )
    assert hr.fin.post(f"/api/v1/trash/{doc_id}/restore").status_code == 200
    assert search(Role.ACCOUNTING)[0]["published_at"] != hit["published_at"]


def test_identity_in_payment_and_conflicting_payment():
    from knowledge.ingestion import InvalidUpload

    header, row, *_ = (FILES / MANIFEST["AC02-a"]["file"]).read_text().splitlines()
    for reason, rows in [
        ("sensitive_data", [row.replace("500000", "000000123456")]),
        ("transaction_conflict", [row, row.replace("500000", "500001")]),
        ("duplicate_row", [row, row.replace("500000", "500000.00")]),
    ]:
        with pytest.raises(InvalidUpload, match=reason):
            parse(
                "\n".join([header, *rows]).encode(),
                "AC02",
                "payments.csv",
                "text/csv",
                date(2026, 11, 1),
                date(2026, 11, 30),
            )


def test_index_failure_rolls_back_and_retry_publishes_once(app, hr, monkeypatch):
    from uuid import uuid4

    from sqlalchemy import select

    from knowledge import retrieval
    from tools.documents import Document, DocumentChunk

    path = FILES / MANIFEST["HR04"]["file"]
    key = uuid4().hex
    index = retrieval.index_document

    def upload():
        return send(
            hr.owner,
            "HR04",
            key=key,
            data=path.read_bytes(),
            filename=path.name,
            mime=MIMES[path.suffix],
        )

    def fail_after_write(db, document):
        index(db, document)
        db.flush()
        raise RuntimeError("index interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(retrieval, "index_document", fail_after_write)
        with pytest.raises(RuntimeError, match="index interrupted"):
            upload()
    assert hr.owner.get("/api/v1/documents").json()["items"] == []
    with app.state.database.begin() as db:
        assert db.scalars(select(Document.status)).one() == "STAGED"
        assert db.scalar(select(DocumentChunk.document_id)) is None

    result = upload().json()
    assert result["status"] == "PUBLISHED"
    assert upload().json() == result
    with app.state.database.begin() as db:
        doc_id = db.scalars(select(Document.id)).one()
        assert str(doc_id) == result["document_id"]
        assert set(db.scalars(select(DocumentChunk.document_id))) == {doc_id}
