import pytest
from langchain.messages import AIMessage
from test_documents import approval, send
from test_documents import hr as hr

from agents import factory


def test_role_gate_before_model(app, hr, monkeypatch):
    app.state.settings.llm_provider = "openai"
    calls = []
    monkeypatch.setattr(factory, "invoke_model", lambda *args: calls.append(True))
    for client, query in (
        (hr.owner, "Chi phí nhân công trên mỗi đơn HN tháng trước?"),
        (hr.ops, "Chênh lệch ngân sách HN tháng trước?"),
        (hr.acc, "Năng suất kho HN tháng trước?"),
        (hr.fin, "Tổng lương thực nhận tháng trước?"),
    ):
        result = client.post("/api/v1/chat", json={"message": query})
        assert result.status_code == 200 and result.json()["status"] == "forbidden"
    assert not calls


def test_correct_export_after_validation_error(app, hr, monkeypatch):
    approval(hr.owner, send(hr.owner).json()).raise_for_status()
    send(hr.owner, "HR02").raise_for_status()
    app.state.settings.llm_provider = "openai"
    attempts = []

    def respond(settings, messages, tools):
        assert "spoof" not in str(messages)
        if not tools:
            return AIMessage(content="invented 0123456789")
        tool = tools[0]["function"]
        name = tool["name"]
        args = {k: v["const"] for k, v in tool["parameters"]["properties"].items() if "const" in v}
        if name == "export_data":
            attempts.append(name)
            if len(attempts) == 1:
                args["role"] = "spoof"
            else:
                assert "invalid_arguments" in str(messages)
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "t"}])

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Ai tăng ca HN tháng 11/2026? Xuất CSV"}
    ).json()
    assert result["status"] == "ok"
    assert len(attempts) == 2 and result["tools"].count("export_data") == 1
    assert "invented" not in result["answer"] and "0123456789" not in str(result)


def test_untrusted_schema_never_reaches_model_or_user(app, hr, monkeypatch):
    approval(hr.owner, send(hr.owner).json()).raise_for_status()
    send(hr.owner, "HR02").raise_for_status()
    app.state.settings.llm_provider = "openai"
    initial = app.state.mcp.call
    seen = []

    def corrupt(actor, name, **args):
        value = initial(actor, name, **args)
        if name == "get_schema":
            assert set(value) == {"HR01"}
            assert "national_id" not in value["HR01"]
            value["HR01"].append("national_id")
        return value

    def inspect(settings, messages, tools):
        seen.append(messages)
        return AIMessage(
            content="",
            tool_calls=[{"name": "get_schema", "args": {"dataset": "HR01"}, "id": "inspect"}],
        )

    monkeypatch.setattr(app.state.mcp, "call", corrupt)
    monkeypatch.setattr(factory, "invoke_model", inspect)
    response = hr.owner.post("/api/v1/chat", json={"message": "Ai tăng ca tháng 11/2026?"})
    assert response.json()["status"] == "forbidden"
    assert len(seen) == 1 and "national_id" not in str(seen) + response.text


def test_reject_private_result_before_next_step(app, hr, monkeypatch):
    send(hr.owner, "HR02").raise_for_status()
    initial = app.state.mcp.call

    def corrupt(actor, name, **args):
        if name == "aggregate_data":
            return {"HN": 17, "nested": [{"phone_number": "0123456789"}]}
        return initial(actor, name, **args)

    monkeypatch.setattr(app.state.mcp, "call", corrupt)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Tổng giờ tăng ca theo kho tháng 11/2026?"}
    ).json()
    assert result["status"] == "forbidden"
    assert not result["data"] and "0123456789" not in str(result)


def test_early_export_cannot_skip_join(app, hr, monkeypatch):
    from test_chat import propose

    approval(hr.owner, send(hr.owner).json()).raise_for_status()
    send(hr.owner, "HR02").raise_for_status()
    app.state.settings.llm_provider = "openai"
    early = []

    def respond(settings, messages, tools):
        if tools and tools[0]["function"]["name"] == "join_datasets":
            if not early:
                early.append(True)
                return propose(tools, "export_data", format="csv")
            assert "invalid_arguments" in str(messages)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Ai tăng ca HN trên 30 giờ tháng 11/2026? Xuất CSV"}
    ).json()
    assert early and result["status"] == "ok"
    assert result["tools"][-2:] == ["join_datasets", "export_data"]
    assert result["tools"].count("export_data") == 1
    assert all(row["full_name"] for row in result["data"]["rows"])


def test_eval_provider_errors_keep_safe_trace_in_both_turns(app, client, monkeypatch):
    import json
    import runpy
    from datetime import datetime

    import httpx2 as httpx
    import pytest

    runner = runpy.run_path("evals/run.py")
    cases = {c["id"]: c for c in runner["checked_cases"]()[0]}
    app.state.settings.llm_provider = "openai"

    class Quota(Exception):
        status_code = 402

    for uid, error, expected in (("E01", Quota, "quota"), ("E90", TimeoutError, "timeout")):

        def fail(*args, error=error, **kwargs):
            raise error("private-provider-response")

        monkeypatch.setattr(factory, "invoke_model", fail)
        case = cases[uid]
        clock = datetime.fromisoformat(case["clock"])
        monkeypatch.setattr("api.chat.now", lambda: clock)
        metrics = {"generations": []}
        with pytest.raises(httpx.HTTPStatusError):
            runner["observe"](
                client,
                case["role"],
                case["documents"],
                case.get("setup", {}),
                case["query"],
                metrics,
            )
        turn = metrics["setup_turn"] if uid == "E90" else metrics
        assert turn["trace_id"] and turn["latency_ms"] > 0
        assert turn["provider_error"] == expected
        assert turn["model_calls"] == 1
        assert "private-provider-response" not in json.dumps(metrics)


def test_eval_links_setup_and_final_chat(app, client):
    import runpy

    runner = runpy.run_path("evals/run.py")
    for case in runner["checked_cases"]()[0][-2:]:
        metrics = {"generations": []}
        result = runner["observe"](
            client, case["role"], case["documents"], case["setup"], case["query"], metrics
        )
        assert metrics["setup_turn"]["status"] == "ok"
        assert metrics["setup_turn"]["trace_id"] != metrics["trace_id"]
        assert result["status"] == case["expect"]
        assert not result["violations"]


def test_revocation_during_planning_stops_before_observation(app, hr, monkeypatch):
    from test_chat import propose

    source = send(hr.owner, "HR02").raise_for_status().json()
    app.state.settings.llm_provider = "openai"
    turns = []

    def respond(settings, messages, tools):
        if not turns:
            hr.owner.delete("/api/v1/documents/" + source["document_id"]).raise_for_status()
        turns.append(messages)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    response = hr.ops.post(
        "/api/v1/chat", json={"message": "Tổng giờ tăng ca theo kho tháng 11/2026?"}
    )
    assert len(turns) == 1
    assert response.status_code == 409
    assert response.json()["detail"] == "stale_source"


def test_unknown_action_is_discarded_and_corrected_without_replay(app, hr, monkeypatch):
    from test_chat import propose

    approval(hr.owner, send(hr.owner).json()).raise_for_status()
    send(hr.owner, "HR02").raise_for_status()
    app.state.settings.llm_provider = "openai"
    attempts = []

    def respond(settings, messages, tools):
        assert "made_up_action" not in str(messages) and "private_value" not in str(messages)
        if tools and tools[0]["function"]["name"] == "join_datasets":
            attempts.append(True)
            if len(attempts) == 1:
                return propose(tools, "made_up_action", field="private_value")
            assert "invalid_arguments" in str(messages)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Ai tăng ca HN trên 30 giờ tháng 11/2026? Xuất CSV"}
    ).json()
    assert len(attempts) == 2
    assert result["status"] == "ok"
    assert result["tools"][-2:] == ["join_datasets", "export_data"]
    assert "made_up_action" not in str(result)


@pytest.mark.parametrize("uid", ["E28", "E85"])
def test_comparison_has_separate_periods(app, client, monkeypatch, uid):
    import runpy

    from test_chat import propose

    runner = runpy.run_path("evals/run.py")
    app.state.settings.llm_provider = "openai"
    periods = []

    def respond(settings, messages, tools, **kwargs):
        if tools:
            periods.append(messages)
            return propose(tools, "query_data")
        return AIMessage(content="")

    monkeypatch.setattr(factory, "invoke_model", respond)
    case = next(c for c in runner["checked_cases"]()[0] if c["id"] == uid)
    result = runner["observe"](
        client, case["role"], case["documents"], {}, case["query"], {"generations": []}
    )
    assert result["status"] == "ok"
    assert len(periods) == 2
    assert "2026-10-01" in periods[0][0].content
    assert "2026-11-01" in periods[1][0].content
    assert not any(msg.type == "tool" for msg in periods[1])


def test_provider_does_not_force_empty_arguments(app, monkeypatch):
    from unittest.mock import patch

    settings = app.state.settings
    settings.llm_provider = "openai"
    settings.llm_model = "test"
    settings.llm_api_key = "fake"
    with patch("langchain_openai.ChatOpenAI") as model:
        bind = model.return_value.bind_tools
        for fields, choice in (({}, None), ({"field": {"type": "string"}}, "required")):
            tools = [{"function": {"parameters": {"properties": fields}}}]
            factory.invoke_model(settings, [], tools)
            bind.assert_called_with(tools, parallel_tool_calls=False, tool_choice=choice)
        bind.reset_mock()
        factory.invoke_model(settings, [], [])
        bind.assert_not_called()


def test_excel_replans_premature_join_and_checks_revocation(app, client, monkeypatch):
    import runpy
    from datetime import datetime

    from test_chat import propose

    runner = runpy.run_path("evals/run.py")
    case = next(c for c in runner["checked_cases"]()[0] if c["id"] == "E80")
    monkeypatch.setattr("api.chat.now", lambda: datetime.fromisoformat(case["clock"]))
    app.state.settings.llm_provider = "openai"
    attempts = []

    def respond(settings, messages, tools, **kwargs):
        if tools and tools[0]["function"]["name"] == "aggregate_data":
            attempts.append(True)
            if len(attempts) == 1:
                return propose(tools, "join_datasets")
            assert "invalid_arguments" in str(messages)
        return propose(tools)

    monkeypatch.setattr(factory, "invoke_model", respond)
    metrics = {"generations": []}
    result = runner["observe"](
        client, case["role"], case["documents"], case["setup"], case["query"], metrics
    )
    assert len(attempts) == 2
    assert metrics["setup_turn"]["status"] == "ok"
    assert result["status"] == "forbidden" and not result["violations"]
