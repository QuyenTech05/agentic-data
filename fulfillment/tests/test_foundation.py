from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from api.auth import hasher
from api.seed import DEMO_ACCOUNTS
from guardrails.policy import Actor, Denied, Role, require_tool, require_uploader
from tools.database import Account, AuditEvent
from tools.telemetry import Outcome, Trace, TraceOutbox, Usage, sync_one


def test_roles_and_ownership():
    actor = Actor(uuid4(), Role.HR)
    other = Actor(uuid4(), Role.HR)
    require_uploader(actor, actor.user_id)
    with pytest.raises(Denied):
        require_uploader(other, actor.user_id)
    registered = {"reconcile_payments": frozenset({Role.ACCOUNTING})}
    with pytest.raises(Denied):
        require_tool(actor, "reconcile_payments", registered)
    with pytest.raises(Denied):
        require_tool(actor, "delete_document", registered)
    require_tool(Actor(uuid4(), Role.ACCOUNTING), "reconcile_payments", registered)


def test_login_roles_sessions_and_audit(app, client):
    with app.state.database.begin() as db:
        for email, role in DEMO_ACCOUNTS.items():
            db.add(Account(email=email, role=role, password_hash=hasher.hash("test-password")))
    assert client.get("/api/v1/me").status_code == 401
    assert (
        client.post("/api/v1/login", headers={"Origin": "https://other.example"}).status_code == 403
    )
    assert (
        client.post(
            "/api/v1/login",
            json={
                "email": "hr-a@example.test",
                "password": "test-password",
                "role": "FINANCE",
            },
        ).status_code
        == 422
    )
    failure = client.post(
        "/api/v1/login",
        json={
            "email": "hr-a@example.test",
            "password": "invalid-secret",
        },
    )
    assert failure.status_code == 401
    identities = []
    for email, role in DEMO_ACCOUNTS.items():
        response = client.post("/api/v1/login", json={"email": email, "password": "test-password"})
        assert response.status_code == 200
        assert "HttpOnly" in response.headers["Set-Cookie"]
        assert "SameSite=strict" in response.headers["Set-Cookie"]
        assert client.get("/api/v1/me", params={"role": "FINANCE"}).json()["role"] == role
        identities.append(response.json()["user_id"])
    assert len(set(identities)) == 5
    assert client.post("/api/v1/logout").status_code == 204
    assert client.get("/api/v1/me").status_code == 401
    with app.state.database() as db:
        events = db.scalars(select(AuditEvent)).all()
        assert len(events) == 7
        rejected = next(event for event in events if event.decision == "deny")
        assert str(rejected.request_id) == failure.headers["X-Request-ID"]
        assert rejected.reason == "invalid_credentials"
        assert all(event.created_at for event in events)
        assert {event.role for event in events if event.actor_id} == set(Role)


def fake_trace():
    trace = Trace(uuid4(), "agent-demo")
    with trace.step("model", kind="generation", model="demo-model") as step:
        step.usage = Usage.from_rates(100, 50, Decimal("2"), Decimal("4"))
    with trace.step("reconcile_payments") as step:
        step.outcome, step.executed = Outcome.DENIED, False
    with trace.step("get_current_datetime"):
        pass
    return trace.finish()


def test_telemetry_uses_allowlisted_metadata():
    output = fake_trace().payload
    spans = output["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert [span["name"] for span in spans] == [
        "agent-demo",
        "model",
        "reconcile_payments",
        "get_current_datetime",
    ]
    assert all(int(span["endTimeUnixNano"]) >= int(span["startTimeUnixNano"]) for span in spans)
    attrs = {entry["key"]: entry["value"] for entry in spans[1]["attributes"]}
    assert attrs["langfuse.observation.cost_details"] == {"stringValue": '{"total": 0.0004}'}
    assert attrs["langfuse.observation.usage_details"] == {
        "stringValue": '{"input": 100, "output": 50}'
    }
    assert not any(
        "input" in entry["key"] or "output" in entry["key"]
        for span in spans
        for entry in span["attributes"]
    )
    assert Usage.from_rates(100, 50).cost_usd is None


def test_trace_delivery_reuses_payload_after_cloud_failure(app):
    trace = fake_trace()
    with app.state.database.begin() as db:
        db.add(trace)
    attempts = []

    def mock(request):
        attempts.append(request.content)
        assert request.url.path == "/api/public/otel/v1/traces"
        return httpx.Response(503 if len(attempts) == 1 else 200, json={})

    with httpx.Client(
        base_url="https://cloud.langfuse.com", transport=httpx.MockTransport(mock)
    ) as client:
        with pytest.raises(httpx.HTTPStatusError), app.state.database.begin() as db:
            sync_one(db, client)
        with app.state.database.begin() as db:
            assert db.get(TraceOutbox, trace.id).sent_at is None
            assert sync_one(db, client)
        with app.state.database.begin() as db:
            assert db.get(TraceOutbox, trace.id).sent_at is not None
            assert not sync_one(db, client)
    assert attempts[0] == attempts[1]


def test_cloud_versions_restart_without_creating_duplicates():
    from tools.version_sync import sync_versions

    records = {}
    writes = []

    def mock(request):
        import json

        path = request.url.path
        if request.method == "GET":
            return (
                httpx.Response(200, json=records[path]) if path in records else httpx.Response(404)
            )
        payload = json.loads(request.content)
        writes.append(path)
        if path.endswith("/datasets"):
            payload["id"] = "synthetic_dataset_id"
            path += f"/{payload['name']}"
        elif path.endswith("/dataset-items"):
            path += f"/{payload['id']}"
            assert set(payload["input"]) <= {"id", "query", "role", "clock"}
            assert "expectedOutput" in payload
        else:
            payload["version"] = 1
            path += f"/{payload['name']}"
        records[path] = payload
        return httpx.Response(200, json=payload)

    with httpx.Client(
        base_url="https://cloud.langfuse.com", transport=httpx.MockTransport(mock)
    ) as client:
        first = sync_versions(client)
        second = sync_versions(client)
    assert first == second
    assert len(writes) == 92


def test_experiment_metadata_does_not_send_content():
    import json

    from tools.experiment_sync import batches

    metadata = {
        "run_id": "20261229T121314Z-offline-12345678",
        "cases": {
            f"E{i:02d}": {
                "trace_id": uuid4().hex,
                "root_span_id": uuid4().hex[:16],
                "query": "hidden-private",
                "start_ns": 1,
                "end_ns": 2,
            }
            for i in range(1, 91)
        },
    }
    versions = {"prompt": {"version": 1}, "dataset": {"id": "demo"}}
    body, scores = batches(metadata, {"failures": {"E02": ["data"]}}, "project", versions)
    assert len(scores) == 90 and scores[0]["value"] == 1 and scores[1]["value"] == 0
    assert "hidden-private" not in json.dumps([body, scores])
    assert (body, scores) == batches(metadata, {"failures": {"E02": ["data"]}}, "project", versions)
