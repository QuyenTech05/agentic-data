import csv
from datetime import UTC, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import EndpointConnectionError
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from openpyxl.comments import Comment
from sqlalchemy import select

from api.auth import hasher
from guardrails.policy import Role
from knowledge.ingestion import XLSX_MIME
from tools.database import Account, AuditEvent
from tools.documents import Document
from workflows.retention import purge_one

FIXTURES = Path("evals/evals/fixtures")


class PrivateStorage:
    def __init__(self):
        self.files = {}
        self.outage = False

    def put(self, key, data):
        if self.outage:
            raise EndpointConnectionError(endpoint_url="http://fixture-storage")
        self.files[key] = data

    def get(self, key):
        if self.outage:
            raise EndpointConnectionError(endpoint_url="http://fixture-storage")
        return self.files[key]

    def delete(self, key):
        if self.outage:
            raise EndpointConnectionError(endpoint_url="http://fixture-storage")
        self.files.pop(key, None)


@pytest.fixture
def hr(app):
    app.state.storage = PrivateStorage()
    password_hash = hasher.hash("test-password")
    accounts = {
        "owner": Role.HR,
        "peer": Role.HR,
        "ops": Role.OPERATIONS,
        "fin": Role.FINANCE,
        "acc": Role.ACCOUNTING,
    }
    with app.state.database.begin() as db:
        for name, role in accounts.items():
            db.add(Account(email=f"{name}@example.test", role=role, password_hash=password_hash))
    clients = {}
    for name in accounts:
        client = TestClient(app, headers={"X-Agentic-Request": "1"})
        assert (
            client.post(
                "/api/v1/login",
                json={
                    "email": f"{name}@example.test",
                    "password": "test-password",
                },
            ).status_code
            == 200
        )
        clients[name] = client
    yield SimpleNamespace(**clients)
    for client in clients.values():
        client.close()


def send(
    client,
    dataset="HR01",
    *,
    data=None,
    key=None,
    filename=None,
    mime=None,
    start="2026-11-01",
    end="2026-11-30",
):
    ext = "xlsx" if dataset == "HR01" else "csv"
    raw = (
        data
        if data is not None
        else (
            FIXTURES / ("HR01__employees.xlsx" if dataset == "HR01" else "HR02__attendance.csv")
        ).read_bytes()
    )
    return client.post(
        "/api/v1/uploads",
        headers={"Idempotency-Key": key or uuid4().hex},
        data={"dataset_type": dataset, "data_from": start, "data_to": end},
        files={
            "file": (
                filename or f"source.{ext}",
                raw,
                mime or (XLSX_MIME if ext == "xlsx" else "text/csv"),
            )
        },
    )


def approval(client, pending, field="uniform_size", decision="approve"):
    return client.post(
        f"/api/v1/uploads/{pending['document_id']}/reviews",
        json={
            "field": field,
            "decision": decision,
            "file_hash": pending["file_hash"],
            "acknowledged": True,
        },
    )


def modify_hr01(change):
    book = load_workbook(FIXTURES / "HR01__employees.xlsx")
    change(book)
    data = BytesIO()
    book.save(data)
    return data.getvalue()


def test_upload_review_projection_and_revoke(hr, app):
    def add_column(book):
        book.active["L1"] = "team_color"
        book.active["L2"] = "green"

    data = modify_hr01(add_column)
    key = uuid4().hex
    pending = send(hr.owner, data=data, key=key).json()
    assert pending["status"] == "PENDING_REVIEW"
    assert pending["pending_fields"] == ["uniform_size", "team_color"]
    assert hr.ops.get("/api/v1/documents").json()["items"] == []
    assert approval(hr.peer, pending).status_code == 403
    assert approval(hr.owner, pending).json()["pending_fields"] == ["team_color"]
    published = approval(hr.owner, pending, "team_color").json()
    assert published["status"] == "PUBLISHED"
    assert send(hr.owner, data=data, key=key).json() == published
    assert send(hr.owner, key=key).status_code == 409
    assert (
        send(hr.peer, data=data, filename="renamed.xlsx").json()["reason"] == "duplicate_document"
    )

    path = f"/api/v1/documents/{published['document_id']}"
    preview = hr.ops.get(f"{path}/preview").json()
    assert preview["rows"][0]["team_color"] == "green"
    assert "national_id" not in preview["fields"]
    assert hr.ops.get(f"{path}/preview", params={"fields": "national_id"}).status_code == 403
    assert hr.fin.get(f"{path}/preview").json()["fields"] == ["uniform_size", "team_color"]
    assert hr.ops.get(f"{path}/original").status_code == 403
    link = hr.peer.get("/api/v1/documents").json()["items"][0]["original_url"]
    assert hr.peer.get(link).content == data
    assert hr.ops.get(link).status_code == 403
    assert hr.peer.get(f"{path}/original").status_code == 404
    assert hr.peer.delete(path).status_code == 403
    assert hr.owner.delete(path).status_code == 200
    assert hr.ops.get(f"{path}/preview").status_code == 404
    assert hr.peer.get(f"{path}/original").status_code == 404

    second = send(hr.peer, data=data).json()
    assert second["status"] == "PENDING_REVIEW"
    assert approval(hr.peer, second).status_code == 200
    assert approval(hr.peer, second, "team_color").json()["status"] == "PUBLISHED"
    restore = f"/api/v1/trash/{published['document_id']}/restore"
    assert hr.owner.post(restore).json()["detail"] == "duplicate_document"
    assert hr.peer.delete(f"/api/v1/documents/{second['document_id']}").status_code == 200
    assert hr.owner.post(restore).json()["status"] == "PUBLISHED"
    assert hr.peer.get(link).status_code == 404
    new_link = hr.peer.get("/api/v1/documents").json()["items"][0]["original_url"]
    assert new_link != link
    assert hr.peer.get(new_link).content == data
    with app.state.database() as db:
        reviews = db.scalars(select(AuditEvent).where(AuditEvent.action == "review_field")).all()
        assert {row.field for row in reviews if row.decision == "approve"} == {
            "uniform_size",
            "team_color",
        }
        assert any(row.decision == "deny" for row in reviews)


@pytest.mark.parametrize("variant", ["comment", "sheet", "unknown", "content"])
def test_sensitive_or_unsupported_workbook_is_not_published(hr, variant):
    def add_sensitive(book):
        if variant == "comment":
            book.active["B2"].comment = Comment("CCCD 123456789012", "fixture")
        elif variant == "sheet":
            sheet = book.create_sheet("Hidden")
            sheet.sheet_state = "hidden"
            sheet["A1"] = "123456789012"
        elif variant == "unknown":
            book.active["K2"] = "123456789012"
        else:
            book.active["B2"] = "test@example.test"

    rejected = send(hr.owner, data=modify_hr01(add_sensitive)).json()
    assert rejected["status"] == "REJECTED"
    assert rejected["reason"] in {"sensitive_data", "unsupported_workbook"}
    assert approval(hr.owner, rejected).status_code == 409
    assert hr.ops.get("/api/v1/documents").json()["items"] == []


def test_csv_validation_storage_retry_and_purge(hr, app):
    rows = list(csv.reader((FIXTURES / "HR02__attendance.csv").open()))
    target = StringIO()
    csv.writer(target).writerows([*rows[:2], rows[1]])
    assert (
        send(hr.owner, "HR02", data=target.getvalue().encode()).json()["reason"] == "duplicate_row"
    )
    assert send(hr.owner, "HR02", data=b"PK\x03\x04fake").json()["reason"] == "invalid_format"
    assert send(hr.ops, "HR02").status_code == 403
    key = uuid4().hex
    app.state.storage.outage = True
    assert send(hr.owner, "HR02", key=key).status_code == 503
    assert hr.ops.get("/api/v1/documents").json()["items"] == []
    app.state.storage.outage = False
    result = send(hr.owner, "HR02", key=key).json()
    assert result["status"] == "PUBLISHED"
    document_id = UUID(result["document_id"])
    assert hr.owner.delete(f"/api/v1/documents/{document_id}").status_code == 200
    with app.state.database.begin() as db:
        document = db.get(Document, document_id)
        now = document.deleted_at + timedelta(days=30)
        while purge_one(db, app.state.storage, now=now - timedelta(microseconds=1)):
            assert db.get(Document, document_id) is not None
        assert purge_one(db, app.state.storage, now=now)
        assert not purge_one(db, app.state.storage, now=datetime.now(UTC) + timedelta(days=30))
    with app.state.database() as db:
        assert db.get(Document, document_id) is None
        assert not app.state.storage.files


def test_overtime_export_is_exact_and_revocable(hr, app):
    pending = send(hr.owner).json()
    employee = approval(hr.owner, pending).json()
    assert employee["status"] == "PUBLISHED"
    assert send(hr.owner, "HR02").json()["status"] == "PUBLISHED"
    params = {"period": "2026-11", "warehouse_id": "HN", "min_hours": 30}
    assert hr.fin.post("/api/v1/reports/overtime", json=params).status_code == 403
    response = hr.ops.post("/api/v1/reports/overtime", json=params)
    assert response.status_code == 201
    result = response.json()
    assert result["rows"] == [
        {"employee_id": "E04", "full_name": "Dung Demo", "overtime_hours": 36},
        {"employee_id": "E01", "full_name": "An Demo", "overtime_hours": 32},
    ]
    request = {"result_id": result["result_id"], "format": "xlsx"}
    denied = hr.owner.post("/api/v1/exports", json=request)
    assert denied.status_code == 404
    with app.state.database() as db:
        record = db.scalar(
            select(AuditEvent).where(AuditEvent.request_id == UUID(denied.headers["X-Request-ID"]))
        )
        assert record.action == "create_export" and record.decision == "deny"
        assert record.resource_id == UUID(result["result_id"])
    export = hr.ops.post("/api/v1/exports", json=request).json()["export_id"]
    path = f"/api/v1/exports/{export}/download"
    assert hr.owner.get(path).status_code == 404
    workbook = load_workbook(BytesIO(hr.ops.get(path).content))
    assert workbook.sheetnames == ["Overtime"]
    assert list(workbook.active.values) == [
        ("employee_id", "full_name", "overtime_hours"),
        ("E04", "Dung Demo", 36),
        ("E01", "An Demo", 32),
    ]
    assert all(cell.data_type != "f" for row in workbook.active.rows for cell in row)
    assert hr.owner.delete(f"/api/v1/documents/{employee['document_id']}").status_code == 200
    assert hr.ops.get(path).status_code == 404
    assert hr.owner.post(f"/api/v1/trash/{employee['document_id']}/restore").status_code == 200
    assert hr.ops.get(path).status_code == 404


def test_concurrent_publication_only_one_identical_file(hr):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(send, hr.owner, "HR02")
        second = pool.submit(send, hr.peer, "HR02")
        results = [first.result().json(), second.result().json()]
    assert {result["status"] for result in results} == {"PUBLISHED", "REJECTED"}
    assert {result["reason"] for result in results} == {None, "duplicate_document"}
    assert len(hr.ops.get("/api/v1/documents").json()["items"]) == 1


def test_hr02_rejects_private_fields_before_review(hr):
    headers, row, *_ = (FIXTURES / "HR02__attendance.csv").read_text().splitlines()
    for field in ("national_id", "bank_account", "phone_number"):
        data = f"{headers},{field}\n{row},000000000001\n".encode()
        result = send(hr.owner, "HR02", data=data).json()
        assert (result["status"], result["reason"]) == ("REJECTED", "sensitive_data")
        assert approval(hr.owner, result, field).status_code == 409
    for client in (hr.owner, hr.ops, hr.fin, hr.acc):
        assert not client.get("/api/v1/documents").json()["items"]


def test_final_review_rechecks_content_and_current_policy(hr, app, monkeypatch):
    from guardrails.datasets import POLICIES

    pending = send(hr.owner).json()
    assert "M" in pending["samples"]["uniform_size"]
    assert hr.peer.get("/api/v1/uploads").json()["items"] == []
    app.state.storage.files[f"documents/{pending['document_id']}"] = b"changed"
    rejected = approval(hr.owner, pending).json()
    assert (rejected["status"], rejected["reason"]) == ("REJECTED", "invalid_file_hash")
    pending = send(hr.owner).json()
    monkeypatch.setitem(POLICIES["HR01"], "new_required", {"required": "yes", "type": "string"})
    assert approval(hr.owner, pending).json()["reason"] == "invalid_schema"
    assert not hr.ops.get("/api/v1/documents").json()["items"]


def test_overtime_selects_authorized_sources_and_limits_export_to_month(hr):
    employee = approval(hr.owner, send(hr.owner).json()).json()
    raw = (FIXTURES / "HR02__attendance.csv").read_bytes()
    extra = b"E01,HN,2026-10-31,S1,10,2\n"
    broad = send(hr.owner, "HR02", data=raw.rstrip() + b"\n" + extra, start="2026-10-01").json()
    other = send(hr.owner, "HR02").json()
    assert not hr.ops.get("/api/v1/documents?department=FINANCE").json()["items"]
    docs = hr.ops.get("/api/v1/documents?department=HR&dataset_type=HR02&data_to=2026-10-31").json()
    assert [row["document_id"] for row in docs["items"]] == [broad["document_id"]]
    assert not docs["items"][0].get("original_url")
    assert (
        hr.ops.get("/api/v1/documents?data_from=2026-12-01&data_to=2026-10-01").status_code == 422
    )
    url = "/api/v1/reports/overtime"
    params = {"period": "2026-11", "warehouse_id": "HN"}
    for client in (hr.fin, hr.acc):
        assert client.post(url, json=params).json() == {"detail": "forbidden"}
    ambiguous = hr.ops.post(url, json=params)
    assert ambiguous.status_code == 409 and ambiguous.json()["detail"] == "ambiguous_source"
    assert {item["document_id"] for item in ambiguous.json()["choices"]["HR02"]} == {
        broad["document_id"],
        other["document_id"],
    }
    assert (
        hr.ops.post(url, json={**params, "attendance_source": employee["document_id"]}).status_code
        == 404
    )
    params["attendance_source"] = broad["document_id"]
    result = hr.ops.post(url, json=params).json()
    assert result["sources"] == [employee["document_id"], broad["document_id"]]
    assert [r["overtime_hours"] for r in result["rows"]] == [36, 32]
    export = hr.ops.post(
        "/api/v1/exports", json={"result_id": result["result_id"], "format": "csv"}
    ).json()
    path = f"/api/v1/exports/{export['export_id']}/download"
    csv_rows = list(csv.reader(StringIO(hr.ops.get(path).content.decode("utf-8-sig"))))
    assert csv_rows == [
        ["employee_id", "full_name", "overtime_hours"],
        ["E04", "Dung Demo", "36"],
        ["E01", "An Demo", "32"],
    ]
    hr.owner.delete(f"/api/v1/documents/{broad['document_id']}")
    assert hr.ops.post(url, json=params).status_code == 404
    assert hr.ops.get(path).status_code == 404


def test_legacy_unsafe_documents_are_excluded_from_every_role(hr, app):
    doc = send(hr.owner, "HR02").json()
    with app.state.database.begin() as db:
        old = db.get(Document, UUID(doc["document_id"]))
        old.fields = [*old.fields, "national_id"]
        old.approved = ["national_id"]
    for client in (hr.owner, hr.ops, hr.acc, hr.fin):
        catalog = client.get("/api/v1/documents").json()
        assert not catalog["items"] and not catalog["filters"]
        assert client.get(f"/api/v1/documents/{doc['document_id']}/preview").status_code == 404


def test_review_storage_failure_is_retryable_and_role_is_current(hr, app):
    pending = send(hr.owner).json()
    app.state.storage.outage = True
    assert approval(hr.owner, pending).status_code == 503
    app.state.storage.outage = False
    assert hr.owner.get("/api/v1/uploads").json()["items"] == [pending]
    with app.state.database.begin() as db:
        user = db.scalar(select(Account).where(Account.email == "owner@example.test"))
        user.role = Role.FINANCE
    assert not hr.owner.get("/api/v1/uploads").json()["items"]
    assert approval(hr.owner, pending).status_code == 403
    with app.state.database.begin() as db:
        user = db.scalar(select(Account).where(Account.email == "owner@example.test"))
        user.role = Role.HR
    assert approval(hr.owner, pending).json()["status"] == "PUBLISHED"


def test_partial_month_and_missing_profiles_are_not_counted_as_zero(hr):
    approval(hr.owner, send(hr.owner).json())
    headers, row, *_ = (FIXTURES / "HR02__attendance.csv").read_text().splitlines()
    partial = f"{headers}\n{row}\n".encode()
    send(hr.owner, "HR02", data=partial, end="2026-11-15")
    url = "/api/v1/reports/overtime"
    params = {"period": "2026-11", "warehouse_id": "HN"}
    assert hr.ops.post(url, json=params).json()["detail"] == "insufficient_data"
    send(hr.owner, "HR02", data=partial.replace(b"E01", b"OTHER"))
    assert hr.ops.post(url, json=params).json()["detail"] == "insufficient_data"


def test_rejected_export_fields_are_audited(hr, app):
    for fields in (["national_id"], ["full_name", "full_name"]):
        response = hr.ops.post(
            "/api/v1/exports", json={"format": "csv", "result_id": str(uuid4()), "fields": fields}
        )
        assert response.status_code == 422
        with app.state.database() as db:
            record = db.scalar(
                select(AuditEvent).where(
                    AuditEvent.request_id == UUID(response.headers["X-Request-ID"])
                )
            )
            assert record.action == "create_export" and record.decision == "deny"
            assert record.role == Role.OPERATIONS and record.reason == "invalid_request"


def test_purge_retry_and_late_job_after_restore(hr, app):
    doc = send(hr.owner, "HR02").json()
    doc_id = UUID(doc["document_id"])
    resource = f"/api/v1/documents/{doc_id}"
    restore = f"/api/v1/trash/{doc_id}/restore"
    first_deadline = datetime.fromisoformat(hr.owner.delete(resource).json()["purge_at"])
    assert hr.peer.post(restore).status_code == 403
    assert hr.owner.post(restore).json()["status"] == "PUBLISHED"
    with app.state.database.begin() as db:
        assert not purge_one(db, app.state.storage, now=first_deadline + timedelta(hours=1))
        assert db.get(Document, doc_id).status == "PUBLISHED"
    hr.owner.delete(resource).raise_for_status()
    with app.state.database.begin() as db:
        db.get(Document, doc_id).deleted_at = datetime.now(UTC) - timedelta(days=30)
    assert hr.owner.post(restore).json()["detail"] == "restore_unavailable"
    app.state.storage.outage = True
    with pytest.raises(EndpointConnectionError), app.state.database.begin() as db:
        purge_one(db, app.state.storage)
    app.state.storage.outage = False
    with app.state.database.begin() as db:
        assert db.get(Document, doc_id).status == "TRASHED"
        assert purge_one(db, app.state.storage)
        assert not purge_one(db, app.state.storage)
    assert not app.state.storage.files


def test_hr01_private_value_format_and_warehouse_at_time_of_shift(hr):
    def change(book):
        book.active["H2"] = "test@example.test"

    invalid = send(hr.owner, data=modify_hr01(change)).json()
    assert invalid["reason"] == "sensitive_data"
    assert not invalid["samples"]

    def move_employee(book):
        book.active["D2"] = "HCM"

    approval(hr.owner, send(hr.owner, data=modify_hr01(move_employee)).json())
    send(hr.owner, "HR02")
    url = "/api/v1/reports/overtime"
    params = {"period": "2026-11", "warehouse_id": "HN"}
    report = hr.ops.post(url, json=params).json()
    assert [row["employee_id"] for row in report["rows"]] == ["E04", "E01"]
    assert hr.ops.post(url, json={**params, "min_hours": 40}).json()["rows"] == []


def test_preview_and_chat_limit_database_reads(hr, app):
    from sqlalchemy import event

    doc = send(hr.owner, "HR02").json()
    send(
        hr.owner,
        "HR02",
        data=(FIXTURES / "HR02__attendance.csv").read_bytes().replace(b"2026-11-", b"2026-10-"),
        start="2026-10-01",
        end="2026-10-31",
    ).raise_for_status()
    loaded = []

    def track(doc, context):
        loaded.append((doc.dataset_type, doc.data_from.month, "rows" in doc.__dict__))

    event.listen(Document, "load", track)
    try:
        url = "/api/v1/documents/" + doc["document_id"] + "/preview"
        page = hr.ops.get(url, params={"cursor": 1, "limit": 1, "fields": "work_date"}).json()
        assert page["rows"] == [{"work_date": "2026-11-02"}]
        assert page["next_cursor"] == 2
        assert loaded == [("HR02", 11, False)]
        loaded.clear()
        result = hr.ops.post("/api/v1/chat", json={"message": "Tổng tăng ca HN tháng 11/2026"})
        assert result.json()["status"] == "ok"
        assert all(month == 11 for _, month, _ in loaded)
    finally:
        event.remove(Document, "load", track)


def test_worker_skips_failed_file_until_retry(hr, app):
    from workflows.worker import purge_pending

    first = send(hr.owner, "HR02").json()
    second = approval(hr.owner, send(hr.owner).json()).json()
    for doc in (first, second):
        hr.owner.delete("/api/v1/documents/" + doc["document_id"]).raise_for_status()
    now = datetime.now(UTC) + timedelta(days=31)
    retry = {}
    storage = app.state.storage
    storage.outage = True
    purge_pending(app.state.database, storage, retry, now)
    storage.outage = False
    assert purge_pending(app.state.database, storage, retry, now)
    assert list(storage.files) == ["documents/" + first["document_id"]]
    assert purge_pending(app.state.database, storage, retry, now + timedelta(minutes=2))
    assert not storage.files
