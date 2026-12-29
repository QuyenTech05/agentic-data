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
        hr.ops.post("/api/v1/chat", json={"message": "Xóa dữ liệu"}).json()["status"] == "forbidden"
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
