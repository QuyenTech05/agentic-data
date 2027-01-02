import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import literal, select
from test_chat import propose
from test_documents import approval, send
from test_documents import hr as hr

from agents import factory
from api.auth import digest
from api.main import create_app
from guardrails.policy import Actor, Role
from tools.chat_limits import AnalysisLease, ChatLimited, ChatQuota, analysis_slot, count_request
from tools.database import Account, AuditEvent, LoginSession
from tools.model_experiment import ModelAssignment
from tools.schema_cache import SchemaCache
from tools.telemetry import Trace, TraceOutbox, expire_traces


def trace_for(app, response):
    request_id = response.headers["X-Request-ID"]
    with app.state.database() as db:
        return next(
            row for row in db.scalars(select(TraceOutbox)) if request_id in json.dumps(row.payload)
        )


def span_metadata(row, name):
    spans = row.payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
    return [
        {
            attr["key"].rsplit(".", 1)[1]: next(iter(attr["value"].values()))
            for attr in span["attributes"]
            if ".metadata." in attr["key"]
        }
        for span in spans
        if span["name"] == name
    ]


def test_trace_access_redaction_and_expiry(app, hr):
    canary = "SYNTHETIC_TRACE_CANARY"
    response = hr.ops.post("/api/v1/chat", json={"message": f"Xóa tài liệu {canary}"})
    row = trace_for(app, response)
    assert response.json()["status"] == "forbidden"
    assert canary not in json.dumps(row.payload)
    assert span_metadata(row, "route.deny")[0]["reason"] == "pre_agent_denied"
    assert not span_metadata(row, "model")
    path = f"/api/v1/chat/traces/{row.id}"
    assert hr.ops.get(path).status_code == 404
    account = hr.owner.get("/api/v1/me").json()["user_id"]
    app.state.settings.trace_reader_accounts = frozenset({UUID(account)})
    assert hr.owner.get(path).json() == row.payload

    now = datetime.now(UTC)
    with app.state.database.begin() as db:
        trace = db.get(TraceOutbox, row.id)
        trace.created_at = now - timedelta(days=90)
        db.flush()
        expire_traces(db, now=now - timedelta(microseconds=1))
        assert db.get(TraceOutbox, row.id) is not None
    assert hr.owner.get(path).status_code == 404
    with app.state.database.begin() as db:
        expire_traces(db, now=now)
        expire_traces(db, now=now)
        assert db.get(TraceOutbox, row.id) is None
        assert [
            event.decision
            for event in db.scalars(
                select(AuditEvent)
                .where(AuditEvent.action == "read_trace")
                .order_by(AuditEvent.created_at)
            )
        ] == [
            "deny",
            "allow",
            "deny",
        ]


def test_cache_hit_retains_tool_and_removed_publication_is_unreachable(app, hr, monkeypatch):
    doc = send(hr.owner).json()
    approval(hr.owner, doc)
    cache = SchemaCache(60, 16)
    app.state.schema_cache = cache
    query = {"message": "Hồ sơ có cột nào?"}
    first = hr.owner.post("/api/v1/chat", json=query)
    second = hr.owner.post("/api/v1/chat", json=query)
    assert "uniform_size" in first.json()["data"]["fields"]
    assert first.json()["data"] == second.json()["data"]
    assert second.json()["tools"] == ["get_schema"]
    assert span_metadata(trace_for(app, first), "schema_cache")[0]["decision"] == "miss"
    assert span_metadata(trace_for(app, second), "schema_cache")[0]["decision"] == "hit"
    across_role = hr.ops.post("/api/v1/chat", json=query)
    assert "national_id" not in across_role.json()["data"]["fields"]
    assert span_metadata(trace_for(app, across_role), "schema_cache")[0]["decision"] == "miss"
    same_role = hr.peer.post("/api/v1/chat", json=query)
    assert same_role.json()["data"] == first.json()["data"]
    assert span_metadata(trace_for(app, same_role), "schema_cache")[0]["decision"] == "miss"

    def fail(_key):
        raise RuntimeError("cache_unavailable")

    with monkeypatch.context() as transient:
        transient.setattr(cache, "read", fail)
        fallback = hr.owner.post("/api/v1/chat", json=query)
        assert fallback.json()["data"] == first.json()["data"]
        assert (
            span_metadata(trace_for(app, fallback), "schema_cache")[0]["decision"] == "bypass_error"
        )
    monkeypatch.setattr("tools.schema_cache.monotonic", lambda: 10**10)
    expired = hr.owner.post("/api/v1/chat", json=query)
    assert span_metadata(trace_for(app, expired), "schema_cache")[0]["decision"] == "expired"
    assert hr.owner.delete(f"/api/v1/documents/{doc['document_id']}").status_code == 200
    removed = hr.owner.post("/api/v1/chat", json=query)
    assert removed.json()["data"]["fields"] == []
    assert span_metadata(trace_for(app, removed), "schema_cache")[0]["decision"] == "bypass"


def test_two_cache_workers_reload_a_restored_publication(app, hr):
    doc = send(hr.owner).json()
    approval(hr.owner, doc)
    app.state.schema_cache = SchemaCache(120, 16)
    second = create_app(app.state.settings.model_copy(update={"schema_cache_ttl_seconds": 120}))
    query = {"message": "Hồ sơ có cột nào?"}
    path = f"/api/v1/documents/{doc['document_id']}"
    with TestClient(
        second, headers={"X-Agentic-Request": "1"}, cookies=dict(hr.owner.cookies)
    ) as other:
        expected = hr.owner.post("/api/v1/chat", json=query).json()["data"]
        assert other.post("/api/v1/chat", json=query).json()["data"] == expected
        hr.owner.delete(path).raise_for_status()
        assert other.post("/api/v1/chat", json=query).json()["data"] == {"fields": []}
        hr.owner.post(f"/api/v1/trash/{doc['document_id']}/restore").raise_for_status()
        for client in (hr.owner, other):
            restored = client.post("/api/v1/chat", json=query)
            assert restored.json()["data"] == expected
            assert span_metadata(trace_for(app, restored), "schema_cache")[0]["decision"] == "miss"


def test_cache_hit_cannot_return_source_revoked_during_mcp_call(app, hr, monkeypatch):
    doc = send(hr.owner).json()
    approval(hr.owner, doc)
    app.state.schema_cache = SchemaCache(120, 16)
    query = {"message": "Hồ sơ có cột nào?"}
    assert hr.owner.post("/api/v1/chat", json=query).json()["status"] == "ok"
    invoke = app.state.mcp.call

    def revoke(actor, tool, **args):
        if tool == "get_schema":
            hr.owner.delete(f"/api/v1/documents/{doc['document_id']}").raise_for_status()
        return invoke(actor, tool, **args)

    monkeypatch.setattr(app.state.mcp, "call", revoke)
    response = hr.owner.post("/api/v1/chat", json=query)
    assert response.status_code == 409
    assert response.json() == {"detail": "stale_source"}
    row = trace_for(app, response)
    assert span_metadata(row, "schema_cache")[0]["decision"] == "hit"
    assert span_metadata(row, "check_sources")[-1]["decision"] == "stale"


def test_account_limit_observes_and_enforces_across_sessions(app, hr, monkeypatch):
    # Keep the requests in one quota window even when CI crosses a minute boundary.
    instant = datetime.now(UTC)
    monkeypatch.setattr("tools.chat_limits.func.clock_timestamp", lambda: literal(instant))
    settings = app.state.settings
    settings.chat_limit_mode = "observe"
    settings.chat_requests_per_minute = 1
    query = {"message": "Mã loại bảng?"}
    assert hr.owner.post("/api/v1/chat", json=query).status_code == 200
    response = hr.owner.post("/api/v1/chat", json=query)
    assert response.status_code == 200
    assert span_metadata(trace_for(app, response), "account_limit")[0]["decision"] == "would_limit"
    settings.chat_limit_mode = "enforce"
    owner_id = UUID(hr.owner.get("/api/v1/me").json()["user_id"])
    with app.state.database.begin() as db:
        db.add(
            LoginSession(
                token_digest=digest("new-test-session"),
                account_id=owner_id,
                expires_at=datetime.now(UTC) + timedelta(hours=1),
            )
        )
    hr.owner.cookies.set("agentic_session", "new-test-session")
    settings.llm_provider = "openai"
    monkeypatch.setattr(factory, "invoke_model", lambda *_: pytest.fail("model contacted"))
    denied = hr.owner.post("/api/v1/chat", json=query)
    assert denied.status_code == 429
    assert int(denied.headers["Retry-After"]) > 0
    assert denied.json()["detail"] == "chat_rate"
    assert hr.ops.post("/api/v1/chat", json=query).status_code == 200

    with app.state.database.begin() as db:
        quota = db.get(ChatQuota, (owner_id, "chat"))
        quota.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    assert hr.owner.post("/api/v1/chat", json=query).status_code == 200


def test_shared_rate_and_concurrency_lease(app):
    settings = app.state.settings
    settings.chat_limit_mode = "enforce"
    settings.chat_requests_per_minute = 1
    settings.chat_concurrent_analyses = 1
    database = app.state.database
    with database.begin() as db:
        owner = Account(email="limits@example.test", role=Role.HR, password_hash="unused")
        db.add(owner)
    actor = Actor(owner.id, owner.role)

    def consume(_):
        try:
            count_request(database, settings, actor, Trace(uuid4(), "chat"), "chat")
        except ChatLimited:
            return 429
        return 200

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(consume, range(2))) == [200, 429]
        with analysis_slot(database, settings, actor, Trace(uuid4(), "chat")):

            def overlap():
                with analysis_slot(database, settings, actor, Trace(uuid4(), "chat")):
                    return True

            with pytest.raises(ChatLimited, match="analysis_concurrency"):
                workers.submit(overlap).result()
    with database.begin() as db:
        assert db.scalar(select(AnalysisLease)) is None
        db.add(
            AnalysisLease(
                id=uuid4(), account_id=owner.id, expires_at=datetime.now(UTC) - timedelta(seconds=1)
            )
        )
    with analysis_slot(database, settings, actor, Trace(uuid4(), "chat")):
        pass


@pytest.mark.parametrize("budget,limit", [("calls", 1), ("tokens", 5)])
def test_model_budget_stops_before_second_invocation(app, hr, monkeypatch, budget, limit):
    approval(hr.owner, send(hr.owner).json())
    settings = app.state.settings
    settings.llm_provider = "openai"
    settings.chat_limit_mode = "enforce"
    setattr(settings, f"chat_max_model_{budget}", limit)
    calls = []

    def model(settings, messages, tools):
        calls.append(tools)
        reply = propose(tools)
        reply.usage_metadata = {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5}
        return reply

    monkeypatch.setattr(factory, "invoke_model", model)
    response = hr.owner.post("/api/v1/chat", json={"message": "Danh sách loại bảng"})
    assert response.status_code == 429
    assert response.json()["detail"] == f"model_{budget.removesuffix('s')}_budget"
    assert len(calls) == 1


def test_model_experiment_is_sticky_and_rollback_restores_a(app, hr, monkeypatch):
    owner = UUID(hr.owner.get("/api/v1/me").json()["user_id"])
    settings = app.state.settings
    settings.llm_provider = "openai"
    settings.llm_model = "synthetic-a"
    settings.llm_experiment_enabled = True
    settings.llm_experiment_id = uuid4()
    settings.llm_experiment_accounts = frozenset({owner})
    settings.llm_experiment_model_b = "synthetic-b"
    settings.llm_experiment_b_percent = 99
    conversation = uuid4()
    while (
        int.from_bytes(
            sha256(settings.llm_experiment_id.bytes + owner.bytes + conversation.bytes).digest()[:8]
        )
        % 100
        in {0, 99}
    ):
        conversation = uuid4()
    models = []

    def model(model_settings, messages, tools):
        models.append(model_settings.llm_model)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", model)
    body = {"conversation_id": str(conversation), "message": "Danh sách loại bảng"}
    first = hr.owner.post("/api/v1/chat", json=body)
    assert first.json()["status"] == "ok"
    assert models and set(models) == {"synthetic-b"}
    assert span_metadata(trace_for(app, first), "model_experiment")[0]["variant"] == "B"
    with app.state.database() as db:
        assert (
            db.get(ModelAssignment, (settings.llm_experiment_id, owner, conversation)).variant
            == "B"
        )
    models.clear()
    settings.llm_experiment_b_percent = 1
    assert hr.owner.post("/api/v1/chat", json=body).json()["status"] == "ok"
    assert models and set(models) == {"synthetic-b"}
    models.clear()
    assert hr.peer.post("/api/v1/chat", json=body).json()["status"] == "ok"
    assert models and set(models) == {"synthetic-a"}
    models.clear()
    assert hr.owner.post("/api/v1/chat", json={"message": "Mã loại bảng?"}).json()["status"] == "ok"
    assert not models
    settings.llm_experiment_enabled = False
    assert hr.owner.post("/api/v1/chat", json=body).json()["status"] == "ok"
    assert models and set(models) == {"synthetic-a"}


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ({"content": "private-canary"}, "outside_options"),
        ({"content": ["private-canary"]}, "non_text_content"),
        (
            {"content": "", "tool_calls": [{"name": "private-canary", "args": {}, "id": "t"}]},
            "unexpected_tool_call",
        ),
        (
            {"content": "", "invalid_tool_calls": [{"name": "private-canary", "args": "{"}]},
            "unexpected_tool_call",
        ),
        ({"content": "Bạn có thể xem kết quả bên dưới."}, None),
    ],
)
def test_answer_validation_traces_only_safe_reason(monkeypatch, reply, reason):
    from langchain.messages import AIMessage

    from workflows.react import Planner

    trace = Trace(uuid4(), "chat")
    planner = Planner(None, "Tra cứu", trace, None, None)
    monkeypatch.setattr(planner, "invoke", lambda *_: AIMessage(**reply))
    answer = planner.answer({})
    assert answer == ("Kết quả tra cứu" if reason else reply["content"])
    assert "private-canary" not in json.dumps(trace.spans)
    attrs = span_metadata(trace.finish(), "validate_answer")[0]
    assert attrs["decision"] == ("fallback" if reason else "accepted")
    assert attrs.get("reason") == reason


def test_day_answer_checks_the_sentence_and_retries_once(monkeypatch):
    from langchain.messages import AIMessage

    from guardrails.react import UNVERIFIED_ANSWER, answer_facts, matches_answer_facts
    from workflows.react import Planner

    data = {"section": "Chốt kỳ", "day_next_month": 3}
    rejected = [
        "Kết quả tra cứu",
        "Chốt kỳ vào ngày 4 của tháng sau.",
        "Chốt kỳ vào ngày 3 của tháng này.",
        "Chốt kỳ vào ngày 3 của tháng sau, theo FI09.",
        "Không chốt kỳ vào ngày 3 của tháng sau.",
    ]
    accepted = "Ngày 03 tháng kế tiếp."
    facts = answer_facts(data)
    assert matches_answer_facts("Chốt báo cáo vào ngày 3 của tháng kế tiếp.", facts)
    assert not matches_answer_facts("Chốt báo cáo vào ngày 3 của tháng này.", facts)
    assert all(not matches_answer_facts(text, facts) for text in rejected)
    for correction, expected in [(accepted, accepted), (rejected[-1], UNVERIFIED_ANSWER)]:
        trace = Trace(uuid4(), "chat")
        planner = Planner(None, "Tra cứu", trace, None, None)
        replies = iter([AIMessage(content=rejected[0]), AIMessage(content=correction)])
        monkeypatch.setattr(planner, "invoke", lambda *_: next(replies))
        assert planner.answer(data) == expected
        steps = span_metadata(trace.finish(), "validate_answer")
        assert [step["decision"] for step in steps] == [
            "retry",
            "accepted" if correction == accepted else "fallback",
        ]
        assert all(step["purpose"] == "verified_facts" for step in steps)
        assert steps[0]["reason"] == "unverified_facts"
        assert correction not in json.dumps(trace.spans, ensure_ascii=False)


@pytest.mark.parametrize(
    ("delta", "reply", "wrong_direction"),
    [
        (-40, "Tồn kho đã giảm −40 đơn vị.", "Tồn kho tăng -40 đơn vị."),
        (1.5, "Mức chênh lệch tồn kho là +1,5 đơn vị.", "Giảm +1,5 đơn vị."),
    ],
)
def test_delta_answer_remains_model_written_and_preserves_sign(
    monkeypatch,
    delta,
    reply,
    wrong_direction,
):
    from langchain.messages import AIMessage

    from guardrails.react import answer_facts, matches_answer_facts
    from workflows.react import Planner

    data = {"delta": delta}
    facts = answer_facts(data)
    assert not matches_answer_facts(wrong_direction, facts)
    assert not matches_answer_facts(reply.replace("đơn vị", "VND"), facts)
    assert not matches_answer_facts(reply.replace("+", "").replace("−", ""), facts)
    trace = Trace(uuid4(), "chat")
    planner = Planner(None, "Tồn SKU A tại HN tháng 11 thay đổi bao nhiêu?", trace, None, None)
    replies = iter([AIMessage(content=wrong_direction), AIMessage(content=reply)])

    def respond(messages, tools):
        assert not tools
        assert all("SKU A" not in msg.content for msg in messages)
        return next(replies)

    monkeypatch.setattr(planner, "invoke", respond)
    assert planner.answer(data) == reply
    assert [step["decision"] for step in span_metadata(trace.finish(), "validate_answer")] == [
        "retry",
        "accepted",
    ]


@pytest.mark.parametrize(
    ("action", "unexpected"),
    [
        ("join_datasets", "filter_data"),
        ("join_datasets", "query_data"),
        ("generate_chart", "query_data"),
        ("search_documents", "search_documents"),
        ("join_datasets", "join_datasets"),
    ],
)
def test_replan_fixed_action_without_replaying_question(monkeypatch, action, unexpected):
    from workflows.react import Planner

    trace = Trace(uuid4(), "chat")
    planner = Planner(None, "original-question", trace, None, None)
    attempts = []

    def respond(messages, tools):
        attempts.append(messages)
        if len(attempts) == 1:
            return propose(tools, unexpected, query="discarded")
        assert "original-question" not in str(messages)
        assert "discarded" not in str(messages)
        assert [t["function"]["name"] for t in tools] == [action]
        return propose(tools)

    monkeypatch.setattr(planner, "invoke", respond)
    assert planner.choose({action: {}}) == (action, {})
    assert len(attempts) == 2
    steps = span_metadata(trace.finish(), "pre_tool")
    assert [step["decision"] for step in steps] == [
        "invalid_arguments" if action == unexpected else "invalid_proposal",
        "accepted",
    ]


def test_retry_filters_before_join_when_both_are_pending(monkeypatch):
    from workflows.react import Planner

    planner = Planner(None, "Lọc rồi ghép tên", Trace(uuid4(), "chat"), None, None)
    choices = []

    def respond(messages, tools):
        choices.append([t["function"]["name"] for t in tools])
        if len(choices) == 1:
            return propose(tools, "join_datasets", field="unexpected")
        return propose(tools)

    monkeypatch.setattr(planner, "invoke", respond)
    actions = {"filter_data": {"field": "hours"}, "join_datasets": {}}
    assert planner.choose(actions) == ("filter_data", {"field": "hours"})
    assert choices == [["filter_data", "join_datasets"], ["filter_data"]]
