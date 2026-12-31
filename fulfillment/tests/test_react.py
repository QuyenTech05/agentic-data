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
