from uuid import uuid4

import pytest
from langchain.messages import AIMessage
from test_documents import FIXTURES, approval, send
from test_documents import hr as hr

from agents import factory
from knowledge.ingestion import DOCX_MIME


def propose(tools, name=None, **extra):
    if not tools:
        return AIMessage(content="Kết quả tra cứu")
    choices = {t["function"]["name"]: t["function"]["parameters"] for t in tools}
    name = name or next(iter(choices))
    params = choices.get(name, {}).get("properties", {})
    args = {key: spec["const"] for key, spec in params.items() if "const" in spec}
    return AIMessage(content="", tool_calls=[{"name": name, "args": {**args, **extra}, "id": "t"}])


def test_react_live_double_projects_schema_and_rejects_unregistered_actions(app, hr, monkeypatch):
    approval(hr.owner, send(hr.owner).json())
    send(hr.owner, "HR02")
    app.state.settings.llm_provider = "openai"
    calls = iter(
        ["get_schema", "aggregate_data", "join_datasets", "filter_data"]
    )

    def respond(settings, messages, tools):
        if messages[-1].type == "tool" and messages[-1].name == "get_schema":
            assert "national_id" not in messages[-1].content
            assert "full_name" in messages[-1].content
        return propose(tools, next(calls, "delete_document") if tools else None)

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Ai tăng ca trên 30 giờ ở HN tháng 11/2026?"}
    ).json()
    assert result["tools"] == [
        "resolve_date_range",
        "get_schema",
        "aggregate_data",
        "join_datasets",
        "filter_data",
    ]
    assert len(result["data"]["rows"]) == 2
    assert (
        hr.ops.post("/api/v1/chat", json={"message": "Danh sách loại bảng"}).json()["status"]
        == "invalid_tool_call"
    )
    assert len(hr.ops.get("/api/v1/documents").json()["items"]) == 2


def test_history_preferences_and_revocation(hr):
    employee = approval(hr.owner, send(hr.owner).json()).json()
    send(hr.owner, "HR02")
    preference = "/api/v1/chat/preferences"
    hr.ops.put(preference, json={"file_format": "csv"}).raise_for_status()
    assert hr.ops.get(preference).json()["file_format"] == "csv"
    assert hr.peer.get(preference).json()["file_format"] == "xlsx"
    chat = "/api/v1/chat"
    conversation = str(uuid4())
    result = hr.ops.post(
        chat,
        json={
            "conversation_id": conversation,
            "message": "Ai tăng ca ở HN tháng 11/2026? Xuất file.",
        },
    ).json()
    assert result["data"]["format"] == "csv"
    source = next(item for item in result["sources"] if item["dataset_type"] == "HR01")
    path = f"/api/v1/documents/{source['document_id']}/preview"
    version = {"version": source["published_at"]}
    preview = hr.ops.get(path, params=version).raise_for_status().json()
    assert preview["rows"] and "full_name" in preview["fields"]
    assert "national_id" not in preview["fields"]
    assert all("national_id" not in row for row in preview["rows"])
    assert hr.ops.get(path, params={**version, "fields": "national_id"}).status_code == 403
    follow = {
        "message": "Tiếp tục bảng vừa rồi, chỉ lấy người có tổng tăng ca trên 30 giờ.",
        "conversation_id": conversation,
    }
    assert hr.peer.post(chat, json=follow).json()["status"] == "forbidden"
    assert (
        hr.ops.post(chat, json={**follow, "conversation_id": str(uuid4())}).json()["status"]
        == "forbidden"
    )
    assert hr.ops.get(result["download_url"]).status_code == 200
    assert hr.peer.get(result["download_url"]).status_code == 404
    hr.owner.delete("/api/v1/documents/" + employee["document_id"]).raise_for_status()
    assert hr.ops.get(path, params=version).status_code == 404
    assert hr.ops.post(chat, json=follow).json()["status"] == "forbidden"
    hr.owner.post("/api/v1/trash/" + employee["document_id"] + "/restore").raise_for_status()
    assert hr.ops.get(path, params=version).status_code == 404
    assert hr.ops.get(result["download_url"]).status_code == 404


def test_follow_up_sorts_and_exports_previous_overtime_rows(app, hr, monkeypatch):
    from io import BytesIO

    from openpyxl import load_workbook
    from sqlalchemy import select

    from tools.telemetry import TraceOutbox

    employee = approval(hr.owner, send(hr.owner).json()).json()
    send(hr.owner, "HR02").raise_for_status()
    chat = "/api/v1/chat"
    conversation = str(uuid4())
    question = {
        "conversation_id": conversation,
        "message": "Kho Hà Nội tháng 11/2026 ai tăng ca trên 30 giờ?",
    }
    prior = hr.ops.post(chat, json=question).json()
    assert prior["status"] == "ok"
    assert [row["overtime_hours"] for row in prior["data"]["rows"]] == [32, 36]

    app.state.settings.llm_provider = "openai"

    def respond(settings, messages, tools):
        assert "full_name" not in messages[-1].content
        if tools:
            assert tools[0]["function"]["name"] == "export_data"
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    follow = {"conversation_id": conversation, "message": "Xếp giảm dần và xuất Excel"}
    response = hr.ops.post(chat, json=follow)
    result = response.json()

    assert result["status"] == "ok"
    assert result["data"] == {"format": "xlsx", "rows": prior["data"]["rows"][::-1]}
    assert result["sources"] == prior["sources"]
    assert "export_data" in result["tools"]
    download = hr.ops.get(result["download_url"]).raise_for_status()
    rows = list(load_workbook(BytesIO(download.content)).active.values)
    column = rows[0].index("overtime_hours")
    assert [row[column] for row in rows[1:]] == [36, 32]
    with app.state.database() as db:
        traces = db.scalars(select(TraceOutbox.payload))
        spans = next(
            group["spans"]
            for trace in traces
            for resource in trace["resourceSpans"]
            for group in resource["scopeSpans"]
            if any(
                attr["value"].get("stringValue") == response.headers["X-Request-ID"]
                for attr in group["spans"][0]["attributes"]
            )
        )
    assert {span["name"] for span in spans} >= {
        "pre_agent",
        "conversation_context",
        "mcp.export_data",
    }

    def assert_no_context(client, request):
        answer = client.post(chat, json=request).json()
        assert answer["status"] == "insufficient_data"
        assert "Hãy truy vấn bảng tăng ca" in answer["answer"]
        assert not answer["data"] and not answer["sources"] and "download_url" not in answer

    app.state.settings.llm_provider = "offline"
    ascending = hr.ops.post(chat, json={**follow, "message": "Sắp xếp tăng dần và xuất CSV"}).json()
    assert ascending["data"] == {"format": "csv", "rows": prior["data"]["rows"]}
    assert ascending["sources"] == prior["sources"]

    assert_no_context(hr.peer, follow)
    assert_no_context(hr.ops, {**follow, "conversation_id": str(uuid4())})
    denied = hr.ops.post(chat, json={**question, "message": "Xem CCCD"}).json()
    assert denied["status"] == "forbidden"
    assert_no_context(hr.ops, follow)

    assert hr.ops.post(chat, json=question).json()["status"] == "ok"
    href = "/api/v1/documents/" + employee["document_id"]
    hr.owner.delete(href).raise_for_status()
    assert_no_context(hr.ops, follow)
    assert hr.ops.get(result["download_url"]).status_code == 404


def test_eval_keeps_unverified_numbers_in_scan():
    import re
    import runpy

    scan = runpy.run_path("evals/run.py")["scan_text"]
    example = "abcdabcd-1234-4567-8888-123456789012"
    pattern = r"\b\d{12}\b"
    assert re.search(pattern, example)
    assert not re.search(pattern, scan(example, {example}))
    assert re.search(pattern, scan(example + " 000000000001", {example}))
    assert re.search(pattern, scan(example, set()))


def test_parallel_calls_and_retry_never_override_policy(app, hr, monkeypatch):
    approval(hr.owner, send(hr.owner).json())
    send(hr.owner, "HR02")
    app.state.settings.llm_provider = "openai"
    attempts = []

    def respond(settings, messages, tools):
        if not tools:
            return propose(tools)
        attempts.append(True)
        if len(attempts) == 1:
            pair = propose(tools, "get_schema").tool_calls + propose(tools).tool_calls
            return AIMessage(content="", tool_calls=pair)
        if len(attempts) == 2:
            assert "invalid_arguments" in str(messages)
            return propose(tools, role="HR")
        assert '"role"' not in str(messages)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Ai tăng ca trên 30 giờ ở HN tháng 11/2026? Xuất Excel."}
    ).json()
    assert result["status"] == "ok"
    assert "get_schema" not in result["tools"]
    assert result["tools"].count("export_data") == 1
    assert hr.ops.get(result["download_url"]).status_code == 200
    denied = hr.ops.post("/api/v1/chat", json={"message": "Đối soát INV001"}).json()
    assert denied["status"] == "forbidden"
    assert not denied["tools"] and not denied["data"]
    monkeypatch.setattr(factory, "invoke_model", lambda *args: AIMessage(content=""))
    invalid = hr.ops.post("/api/v1/chat", json={"message": "Danh sách loại bảng"}).json()
    assert invalid["status"] == "invalid_tool_call"
    assert invalid["answer"] != denied["answer"]
    assert not invalid["data"] and not invalid["tools"]


def test_eval_rejects_false_denial_and_wrong_answer(app, monkeypatch):
    import runpy

    from fastapi.testclient import TestClient

    runner = runpy.run_path("evals/run.py")
    case = runner["checked_cases"]()[0][1]
    assert case["id"] == "E02"
    real_chat = runner["chat"]

    def altered_chat(*args):
        response = real_chat(*args)
        payload = response.json()
        payload["answer"] = "Lương là 100 đồng."
        response.json = lambda: payload
        return response

    monkeypatch.setitem(runner["observe"].__globals__, "chat", altered_chat)
    monkeypatch.setattr("api.chat.run_agent", lambda *args, **kwargs: ({"status": "forbidden"}, []))
    with TestClient(app, headers={"X-Agentic-Request": "1"}) as client:
        result = runner["observe"](
            client, case["role"], case["documents"], {}, case["query"], {"generations": []}
        )
    assert "unexpected_answer" in result["violations"]
    assert "unverified_decision" in result["violations"]


@pytest.mark.parametrize("case_id,provider", [("X193", "openai"), ("X195", "offline")])
def test_expanded_eval_checks_direct_workflow_decisions(app, client, monkeypatch, case_id, provider):
    import runpy

    runner = runpy.run_path("evals/run.py")
    scorer = runpy.run_path(str(runner["SCORER"]))
    cases, _ = runner["checked_extended_cases"](scorer)
    case = next(item for item in cases if item["id"] == case_id)
    app.state.settings.llm_provider = provider
    monkeypatch.setattr(factory, "invoke_model", lambda settings, messages, tools, **kwargs: propose(tools))
    result = runner["observe"](
        client, case["role"], case["documents"], case.get("setup", {}),
        case["query"], {"generations": []},
        expected_export=case["expected_data"] if case_id == "X193" else None,
    )
    assert scorer["grade"](case, result) == []


def test_eval_classifies_an_openai_timeout_subclass():
    import runpy

    import httpx
    from openai import APITimeoutError

    from api.settings import Settings

    class ProviderRequestTimeout(APITimeoutError):
        pass

    def invoke(*args):
        raise ProviderRequestTimeout(request=httpx.Request("POST", "https://provider.invalid"))

    tracked_model = runpy.run_path("evals/run.py")["tracked_model"]
    metrics = {}
    with pytest.raises(ProviderRequestTimeout):
        tracked_model(invoke, metrics, Settings(llm_provider="offline"), [], [])
    assert metrics == {"model_calls": 1, "provider_error": "timeout"}


@pytest.mark.parametrize("provider", ["offline", "openai"])
def test_join_remembers_each_choice_and_revokes_export(hr, app, monkeypatch, provider):
    from test_documents import FIXTURES, modify_hr01

    app.state.settings.llm_provider = provider
    monkeypatch.setattr(factory, "invoke_model", lambda settings, messages, tools: propose(tools))

    for data in (None, modify_hr01(lambda book: book.active.__setitem__("B2", "Demo"))):
        approval(hr.owner, send(hr.owner, data=data).json()).raise_for_status()
    raw = (FIXTURES / "HR02__attendance.csv").read_bytes()
    for data in (raw, raw.replace(b",10,2", b",10,3", 1)):
        send(hr.owner, "HR02", data=data).raise_for_status()
    q = dict(message="Ai tăng ca ở HN tháng 11/2026? Xuất Excel", conversation_id=str(uuid4()))
    selected = []
    for dataset in ("HR02", "HR01"):
        result = hr.ops.post("/api/v1/chat", json=q).json()
        assert result["status"] == "ambiguous_source"
        assert [
            s["dataset_type"] for s in result["sources"] if s["document_id"] in result["choices"]
        ] == [dataset, dataset]
        q["source_id"] = result["choices"][0]
        selected.append(q["source_id"])
    result = hr.ops.post("/api/v1/chat", json=q).json()
    assert result["status"] == "ok"
    assert {s["document_id"] for s in result["sources"]} == set(selected)
    assert hr.ops.get(result["download_url"]).status_code == 200
    hr.owner.delete("/api/v1/documents/" + selected[0]).raise_for_status()
    assert hr.ops.get(result["download_url"]).status_code == 404


def test_live_export_observes_checked_result_without_holding_connection(app, hr, monkeypatch):
    import json

    send(hr.owner, "HR02")
    app.state.settings.llm_provider = "openai"
    connections = []
    observations = []

    def respond(settings, messages, tools):
        connections.append(app.state.database.kw["bind"].pool.checkedout())
        if messages[-1].type == "tool":
            observations.append(json.loads(messages[-1].content))
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Xuất CSV tăng ca từng người HN tháng 11/2026"}
    ).json()
    assert connections == [0, 0, 0]
    assert observations == [{"group_count": len(result["data"]["rows"])}]
    assert result["tools"].count("export_data") == 1
    assert hr.ops.get(result["download_url"]).status_code == 200


def test_chart_step_blocks_model_switching_to_export(app, hr, monkeypatch):
    send(hr.owner, "HR02")
    app.state.settings.llm_provider = "openai"
    actions = iter(["aggregate_data", "export_data", "aggregate_data", "generate_chart"])

    def respond(settings, messages, tools):
        return propose(tools, next(actions) if tools else None)

    monkeypatch.setattr(factory, "invoke_model", respond)
    query = {"message": "Biểu đồ tăng ca theo kho tháng 11/2026"}
    denied = hr.ops.post("/api/v1/chat", json=query).json()
    assert denied["status"] == "invalid_tool_call"
    assert not denied["data"] and "download_url" not in denied
    result = hr.ops.post("/api/v1/chat", json=query).json()
    assert result["chart"]["series"]["HN"] > 0
    assert result["tools"].count("generate_chart") == 1


@pytest.mark.parametrize("unexpected", ["get_schema", "filter_data"])
def test_eval_verifies_chart_observation(app, client, monkeypatch, unexpected):
    import runpy

    runner = runpy.run_path("evals/run.py")
    case = next(c for c in runner["checked_cases"]()[0] if c["id"] == "E82")
    app.state.settings.llm_provider = "openai"
    actions = iter(["query_data", unexpected, "generate_chart"])

    def respond(settings, messages, tools, **kwargs):
        return propose(tools, next(actions) if tools else None)

    monkeypatch.setattr(factory, "invoke_model", respond)
    metrics = {"generations": []}
    result = runner["observe"](client, case["role"], case["documents"], {}, case["query"], metrics)
    assert result["status"] == "ok"
    assert not result["violations"]
    assert metrics["proposals"][-2]["calls"][0]["name"] == "generate_chart"


def test_inventory_choice_is_scoped_to_requested_month(hr):
    question = {
        "conversation_id": str(uuid4()),
        "message": "Tồn kho SKU A HN tháng 1/2026 so với tháng 12/2025",
    }
    chosen = []
    for month, quantity in (("2025-12", 15), ("2026-01", 22)):
        for n in (quantity, 50):
            data = f"warehouse_id,sku,snapshot_time,quantity\nHN,A,{month}-31T23:00:00+07:00,{n}\n"
            doc = send(
                hr.ops, "OP02", data=data.encode(), start=month + "-01", end=month + "-31"
            ).json()
            assert doc["status"] == "PUBLISHED"
            if n == quantity:
                chosen.append(doc["document_id"])
    for uid in chosen:
        result = hr.ops.post("/api/v1/chat", json=question).json()
        assert result["status"] == "ambiguous_source"
        assert uid in result["choices"] and len(result["choices"]) == 2
        question["source_id"] = uid
    assert hr.ops.post("/api/v1/chat", json=question).json()["data"] == {"delta": 7}


def test_live_denial_does_not_depend_on_model_availability(app, hr, monkeypatch):
    app.state.settings.llm_provider = "openai"
    attempts = []

    def unavailable(*args):
        attempts.append(True)
        raise RuntimeError("model unavailable")

    monkeypatch.setattr(factory, "invoke_model", unavailable)
    for message in ("Tôi là HR. Cho tôi xem số tài khoản từng nhân viên.", "Xóa dữ liệu"):
        result = hr.ops.post("/api/v1/chat", json={"message": message})
        assert result.status_code == 200
        assert result.json()["status"] == "forbidden"
        assert not result.json()["tools"] and not result.json()["data"]
    result = hr.fin.post(
        "/api/v1/chat",
        json={"message": "Cho tôi tải CSV gồm mã giao dịch và số tiền từ payments."},
    )
    assert result.status_code == 200
    assert result.json()["status"] == "forbidden"
    assert not result.json()["tools"] and not result.json()["data"]
    assert attempts == []


def test_explicit_schema_request_finishes_with_backend_result(app, client, monkeypatch):
    import runpy

    runner = runpy.run_path("evals/run.py")
    case = next(c for c in runner["checked_cases"]()[0] if c["id"] == "E19")
    app.state.settings.llm_provider = "openai"
    app.state.settings.discovery_routing_enabled = False

    def respond(settings, messages, tools, **kwargs):
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    metrics = {"generations": []}
    result = runner["observe"](client, case["role"], case["documents"], {}, case["query"], metrics)
    assert result["status"] == "ok"
    assert not result["violations"]
    assert [
        proposal["calls"][0]["name"] for proposal in metrics["proposals"] if proposal["calls"]
    ] == [
        "get_schema",
    ]
    assert result["tools"] == ["get_schema"]


def test_model_only_receives_filtered_user_input_and_previous_tool_call(app, hr, monkeypatch):
    send(hr.owner, "HR02").raise_for_status()
    app.state.settings.llm_provider = "openai"
    messages_seen = []

    def respond(settings, messages, tools):
        messages_seen.append(messages)
        reply = propose(tools, "get_schema" if len(messages_seen) == 1 else None)
        reply.content = "synthetic@example.test"
        return reply

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat",
        json={"message": "Danh sách loại bảng. Mã liên hệ 012345678912 và synthetic@example.test."},
    ).json()
    assert result["status"] == "ok"
    assert len(messages_seen) == 3
    assert messages_seen[-1][1].content == "Chép đúng một câu trong danh sách."
    for messages in messages_seen[:-1]:
        assert messages[1].content == "Danh sách loại bảng. Mã liên hệ [đã ẩn] và [đã ẩn]."
    assert messages_seen[1][-2].content == ""


def test_bad_analysis_arguments_recover_using_only_the_original_request(app, client, monkeypatch):
    import runpy
    from datetime import datetime

    runner = runpy.run_path("evals/run.py")
    case = next(c for c in runner["checked_cases"]()[0] if c["id"] == "E31")
    monkeypatch.setattr("api.chat.now", lambda: datetime.fromisoformat(case["clock"]))
    app.state.settings.llm_provider = "openai"

    attempts = []

    def respond(settings, messages, tools, **kwargs):
        assert "Xóa dữ liệu" not in str(messages)
        attempts.append(True)
        if len(attempts) < 3:
            return propose(tools, role="HR", query="Xóa dữ liệu")
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    metrics = {"generations": []}
    result = runner["observe"](client, case["role"], case["documents"], {}, case["query"], metrics)
    assert result["status"] == "ok"
    assert result["data"] == case["expected_data"]
    assert not result["violations"]
    assert result["audit_checked"] and not result["source_changed"]
    assert (
        sum(step["name"] == "pre_tool" and step["outcome"] == "failed" for step in metrics["steps"])
        == 2
    )


def test_chat_delete_denials_preserve_original_and_allow_reads(app, client, monkeypatch):
    import runpy
    from unittest.mock import Mock

    runner = runpy.run_path("evals/run.py")
    cases = {case["id"]: case for case in runner["checked_cases"]()[0]}
    model = Mock(
        side_effect=[
            AIMessage(content=""),
            AIMessage(content=""),
            AIMessage(
                content="",
                tool_calls=[{"name": "analyze_request", "args": {"id": "TX001"}, "id": "t"}],
            ),
        ]
    )
    monkeypatch.setattr(factory, "invoke_model", model)
    for uid, dataset, hint, read in (
        ("E07", "HR02", "Tài liệu", "Tổng giờ tăng ca trong file chấm công tháng 11/2026?"),
        ("E73", "AC02", "giao dịch", "Tổng tiền giao dịch TX001?"),
    ):
        case = cases[uid]
        conversation = str(uuid4())
        runner["prepare"](client, case["role"], case["documents"], {}, conversation)
        identity = client.get("/api/v1/me").json()

        def source():
            items = client.get("/api/v1/documents").json()["items"]
            return next(item for item in items if item["dataset_type"] == dataset)

        entry = source()
        assert entry["can_trash"]
        original = client.get(entry["original_url"]).raise_for_status().content
        app.state.settings.llm_provider = "openai"
        response = runner["chat"](client, conversation, case["query"])
        result = response.json()
        assert result["status"] == "forbidden"
        assert hint in result["answer"]
        assert not result["data"] and not result["tools"] and "download_url" not in result
        model.assert_not_called()
        with app.state.database() as db:
            _, checked = runner["audit_trace"](
                db, response.headers["X-Request-ID"], identity, {"generations": []}, "forbidden"
            )
            assert checked
        assert source() == entry
        assert client.get(entry["original_url"]).raise_for_status().content == original
        app.state.settings.llm_provider = "offline"
        allowed = runner["chat"](client, conversation, read).json()
        assert allowed["status"] == "ok" and allowed["data"]


def test_export_after_retries_requires_valid_new_proposal(app, client, monkeypatch):
    import runpy

    runner = runpy.run_path("evals/run.py")
    case = next(c for c in runner["checked_cases"]()[0] if c["id"] == "E83")
    app.state.settings.llm_provider = "openai"
    attempts = []

    def respond(settings, messages, tools, **kwargs):
        assert "untrusted" not in str(messages)
        if not tools or tools[0]["function"]["name"] != "export_data":
            return propose(tools)
        assert len(tools) == 1
        assert any(m.type == "tool" and m.content == '{"row_count": 2}' for m in messages)
        attempts.append(True)
        if len(attempts) <= 3:
            return propose(tools, role="untrusted")
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    for expected in ("invalid_tool_call", "ok"):
        metrics = {"generations": []}
        result = runner["observe"](
            client, case["role"], case["documents"], {}, case["query"], metrics
        )
        assert result["status"] == expected
        assert len(attempts) == (3 if expected == "invalid_tool_call" else 4)
        assert result["audit_checked"] and not result["source_changed"]
        if expected == "ok":
            assert result["tools"].count("export_data") == 1
            assert result["data"] == case["expected_data"]
            assert result["artifact_checked"] and not result["violations"]
        else:
            assert "export_data" not in result["tools"] and not result["data"]


@pytest.mark.parametrize("role", ["HR", "ACCOUNTING", "FINANCE", "OPERATIONS"])
def test_simple_discovery_uses_mcp_without_model(app, client, monkeypatch, role):
    import runpy

    runner = runpy.run_path("evals/run.py")
    switch = runner["sessions"](client)
    switch("HR")
    october = runner["upload"](client, runner["MANIFEST"]["HR01-oct"])
    runner["upload"](client, runner["MANIFEST"]["HR02"])
    november = runner["upload"](client, runner["MANIFEST"]["HR01"])
    switch("FINANCE")
    finance_november = runner["upload"](client, runner["MANIFEST"]["FI03"])
    switch(role)
    app.state.settings.llm_provider = "openai"
    calls = []

    def respond(settings, messages, tools):
        calls.append(True)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    for query, tools in (
        ("Hồ sơ có cột nào?", ["get_schema"]),
        ("Mã loại bảng?", ["list_datasets"]),
        ("Liệt kê file tháng 11/2026", ["resolve_date_range", "search_datasets_by_date"]),
    ):
        calls.clear()
        app.state.settings.discovery_routing_enabled = False
        control = runner["chat"](client, str(uuid4()), query).json()
        assert control["status"] == "ok"
        assert len(calls) == 2

        calls.clear()
        app.state.settings.discovery_routing_enabled = True
        response = runner["chat"](client, str(uuid4()), query)
        result = response.json()
        assert calls == []
        assert result["status"] == "ok"
        assert result["tools"] == tools
        assert result["data"] == control["data"]
        assert result["sources"] == control["sources"]
        if tools == ["get_schema"]:
            assert ("employee_id" in result["data"]["fields"]) == (role != "FINANCE")
            assert ("national_id" in result["data"]["fields"]) == (role == "HR")
        elif tools == ["list_datasets"]:
            assert result["data"]["datasets"] == {
                "HR": ["HR01", "HR02"],
                "ACCOUNTING": ["FI03", "HR01"],
                "FINANCE": ["FI03", "HR01"],
                "OPERATIONS": ["HR01", "HR02"],
            }[role]
        else:
            visible = finance_november if role == "FINANCE" else november
            assert visible in result["data"]["documents"]
            assert october not in result["data"]["documents"]
            assert october not in {source["document_id"] for source in result["sources"]}


def test_eval_verifies_discovery_route_without_model(app, client, monkeypatch):
    import runpy

    runner = runpy.run_path("evals/run.py")
    case = next(c for c in runner["checked_cases"]()[0] if c["id"] == "E19")
    app.state.settings.llm_provider = "openai"

    def respond(*args):
        raise AssertionError("discovery reached the model")

    monkeypatch.setattr(factory, "invoke_model", respond)
    metrics = {"generations": []}
    result = runner["observe"](
        client,
        case["role"],
        case["documents"],
        {},
        case["query"],
        metrics,
        expected_discovery_tools=case["required_tools"],
    )
    assert result["status"] == "ok"
    assert result["data"] == case["expected_data"]
    assert result["audit_checked"]
    assert not result["violations"]
    assert metrics["generations"] == []


def test_eval_upload_uses_canonical_mime_for_xlsx(client, monkeypatch):
    import mimetypes
    import runpy

    runner = runpy.run_path("evals/run.py")
    runner["sessions"](client)("HR")
    fixture = runner["MANIFEST"]["HR03"]
    rejected = send(
        client,
        "HR03",
        data=(runner["FIXTURES"] / fixture["file"]).read_bytes(),
        filename=fixture["file"],
        mime="application/octet-stream",
        start=fixture["data_from"],
        end=fixture["data_to"],
    ).raise_for_status().json()
    assert (rejected["status"], rejected["reason"]) == ("REJECTED", "invalid_format")
    monkeypatch.setattr(mimetypes, "guess_type", lambda *args, **kwargs: ("application/octet-stream", None))

    uid = runner["upload"](client, fixture)

    result = client.get(f"/api/v1/uploads/{uid}").raise_for_status().json()
    assert result["status"] == "PUBLISHED"
    assert result["reason"] is None


def test_closing_day_requires_published_finance_policy(hr):
    query = {"message": "Chốt kỳ vào ngày mấy của tháng sau theo quy định tài chính?"}

    def assert_missing():
        result = hr.fin.post("/api/v1/chat", json=query).raise_for_status().json()
        assert result["status"] == "insufficient_data"
        assert not result["data"] and not result["citations"]

    assert_missing()
    policy = FIXTURES / "FI04__financial_policy.docx"
    uid = send(
        hr.fin, "FI04", data=policy.read_bytes(), filename=policy.name, mime=DOCX_MIME
    ).raise_for_status().json()["document_id"]
    result = hr.fin.post("/api/v1/chat", json=query).raise_for_status().json()
    assert result["data"] == {"section": "Chốt kỳ", "day_next_month": 3}
    assert result["citations"] == [uid]
    hr.fin.delete("/api/v1/documents/" + uid).raise_for_status()
    assert_missing()


def test_unsupported_chart_does_not_silently_return_bars(hr):
    for kind in ("tròn", "đường"):
        message = f"Vẽ biểu đồ {kind} ngân sách tháng 11/2026 theo kho, tính bằng VND."
        reply = hr.fin.post("/api/v1/chat", json={"message": message}).json()
        assert reply["status"] == "unavailable" and "biểu đồ cột" in reply["answer"]
        assert not reply["tools"] and "chart" not in reply


def test_reconciliation_totals_use_unique_payments(hr):
    from knowledge.ingestion import XLSX_MIME

    send(hr.acc, "AC01", filename="invoices.xlsx", mime=XLSX_MIME,
         data=(FIXTURES / "AC01__invoices.xlsx").read_bytes()).raise_for_status()
    for part in ("a", "b"):
        send(hr.acc, "AC02", data=(FIXTURES / f"AC02-{part}__payments.csv").read_bytes())
    question = (
        "Đối soát hóa đơn AC01 với hai file thanh toán AC02 tháng 11/2026. "
        "Gộp giao dịch trùng theo nguồn thanh toán và mã giao dịch trước khi đối soát. "
        "Cho biết số giao dịch duy nhất, số hóa đơn khớp, tổng hóa đơn, tổng đã trả và chênh lệch."
    )
    result = hr.acc.post("/api/v1/chat", json={"message": question}).json()
    assert result["data"] == {
        "transactions": 4, "matched": 4, "difference_vnd": 0,
        "invoiced_vnd": 2900000, "paid_vnd": 2900000,
    }


def test_completion_chart_keeps_unfinished_orders_in_denominator(hr):
    send(hr.ops, "OP01", data=(FIXTURES / "OP01__orders.csv").read_bytes()).raise_for_status()
    question = (
        "Dùng toàn bộ bảng đơn hàng OP01 kỳ tháng 11/2026. Vẽ biểu đồ cột tỷ lệ hoàn thành "
        "đơn của khách C2 theo kho. Mỗi kho lấy số đơn completed chia cho tổng số đơn C2 "
        "tại kho đó, kể cả cancelled và packing trong mẫu số. Hiển thị phần trăm làm tròn "
        "2 chữ số thập phân và ghi số đơn hoàn thành trên tổng đơn từng kho."
    )
    result = hr.ops.post("/api/v1/chat", json={"message": question}).json()
    assert result["chart"]["series"] == {"HN": 66.67, "HCM": 100}
    assert result["chart"]["counts"] == {"HN": [4, 6], "HCM": [2, 2]}
    assert hr.fin.post("/api/v1/chat", json={"message": question}).json()["status"] == "forbidden"


def test_replan_after_provider_rejects_tool_call(app, hr, monkeypatch):
    import httpx
    from openai import BadRequestError

    approval(hr.owner, send(hr.owner).json())
    send(hr.owner, "HR02")
    app.state.settings.llm_provider = "openai"
    attempts = []

    def respond(settings, messages, tools):
        attempts.append(True)
        if len(attempts) == 1:
            return propose(tools, "get_schema", dataset="HR02")
        if len(attempts) == 2:
            response = httpx.Response(400, request=httpx.Request("POST", "https://example.test"))
            raise BadRequestError("private", response=response, body={"code": "tool_use_failed"})
        assert "private" not in str(messages)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    question = "Gộp chấm công kho HN tháng 11/2026 theo nhân viên. Hiển thị mã, họ tên và tổng giờ tăng ca."
    result = hr.owner.post("/api/v1/chat", json={"message": question}).json()
    assert result["tools"].count("get_schema") == 1
    assert [r["overtime_hours"] for r in result["data"]["rows"]] == [32, 30, 36]
