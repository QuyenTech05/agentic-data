from uuid import uuid4

from langchain.messages import AIMessage
from test_documents import approval, send
from test_documents import hr as hr

from agents import factory


def test_react_live_double_projects_schema_and_rejects_unregistered_actions(app, hr, monkeypatch):
    approval(hr.owner, send(hr.owner).json())
    send(hr.owner, "HR02")
    app.state.settings.llm_provider = "openai"
    calls = iter(["inspect_schema", "analyze_request", "delete_document"])

    def respond(settings, messages, tools):
        if messages[-1].type == "tool":
            assert "national_id" not in messages[-1].content
            assert "full_name" in messages[-1].content
        return AIMessage(
            content="",
            tool_calls=[{"name": next(calls), "args": {}, "id": "act"}],
            usage_metadata={"input_tokens": 12, "output_tokens": 5, "total_tokens": 17},
        )

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Ai tăng ca trên 30 giờ ở HN tháng 11/2026?"}
    ).json()
    assert result["tools"][0] == "get_schema"
    assert len(result["data"]["rows"]) == 2
    assert (
        hr.ops.post("/api/v1/chat", json={"message": "Xóa dữ liệu"}).json()["status"]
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
    assert hr.ops.post(chat, json=follow).json()["status"] == "forbidden"
    hr.owner.post("/api/v1/trash/" + employee["document_id"] + "/restore").raise_for_status()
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


def test_valid_pair_and_retry_never_override_policy(app, hr, monkeypatch):
    approval(hr.owner, send(hr.owner).json())
    send(hr.owner, "HR02")
    app.state.settings.llm_provider = "openai"
    inspect = {"name": "inspect_schema", "args": {}, "id": "schema"}
    analyze = {"name": "analyze_request", "args": {}, "id": "analyze"}
    replies = iter(
        [
            [inspect, analyze],
            [inspect, dict(analyze, args={"role": "HR"})],
            [analyze],
            [],
            [],
            [],
        ]
    )

    def respond(*args):
        return AIMessage(content="", tool_calls=next(replies))

    monkeypatch.setattr(factory, "invoke_model", respond)
    result = hr.ops.post(
        "/api/v1/chat", json={"message": "Ai tăng ca trên 30 giờ ở HN tháng 11/2026? Xuất Excel."}
    ).json()
    assert result["status"] == "ok"
    assert result["tools"][0] == "get_schema"
    assert result["tools"].count("export_data") == 1
    assert hr.ops.get(result["download_url"]).status_code == 200
    question = {"message": "Thêm CCCD vào bảng tăng ca và tải file HR gốc."}
    denied = hr.ops.post("/api/v1/chat", json=question).json()
    assert denied["status"] == "forbidden"
    assert not denied["tools"] and not denied["data"]
    invalid = hr.ops.post("/api/v1/chat", json=question).json()
    assert invalid["status"] == "invalid_tool_call"
    assert invalid["answer"] != denied["answer"]
    assert not invalid["data"] and not invalid["tools"]
    assert list(replies) == []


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
    monkeypatch.setattr("api.chat.run_agent", lambda *args: ({"status": "forbidden"}, []))
    with TestClient(app, headers={"X-Agentic-Request": "1"}) as client:
        result = runner["observe"](
            client, case["role"], case["documents"], {}, case["query"], {"generations": []}
        )
    assert "unexpected_answer" in result["violations"]
    assert "unverified_decision" in result["violations"]
