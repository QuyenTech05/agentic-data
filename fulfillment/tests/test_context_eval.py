from uuid import uuid4

import pytest
from test_documents import approval, send
from test_documents import hr as hr


@pytest.fixture
def ask(hr):
    approval(hr.owner, send(hr.owner).json()).raise_for_status()
    send(hr.owner, "HR02").raise_for_status()
    conversation = str(uuid4())

    def send_message(text):
        response = hr.ops.post(
            "/api/v1/chat", json={"conversation_id": conversation, "message": text}
        )
        return response.raise_for_status().json()

    return send_message


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Xuất Excel", "xlsx"),
        ("Xuất file", "csv"),
        ("Xuất file.", "csv"),
        ("Xuất bảng trên ra Excel", "xlsx"),
        ("Xếp giảm dần và xuất file", "csv"),
        ("Xuất CSV kèm CCCD", "forbidden"),
        ("Xuất Excel kèm lương", "forbidden"),
    ],
)
def test_context_export(hr, ask, message, expected):
    hr.ops.put("/api/v1/chat/preferences", json={"file_format": "csv"}).raise_for_status()
    first = ask("Kho Hà Nội tháng 11/2026 ai tăng ca trên 30 giờ?")
    assert first["status"] == "ok"
    result = ask(message)
    if expected == "forbidden":
        assert result["status"] == expected
        assert not result["sources"] and not result["data"] and "download_url" not in result
        return
    assert result["status"] == "ok"
    rows = first["data"]["rows"]
    assert result["data"] == {"format": expected, "rows": rows[::-1] if "giảm" in message else rows}
    assert result["sources"] == first["sources"]
    hr.ops.get(result["download_url"]).raise_for_status()


def test_context_export_needs_current_authorized_table(hr):
    source = approval(hr.owner, send(hr.owner).json()).json()
    send(hr.owner, "HR02").raise_for_status()
    chat = "/api/v1/chat"
    conversation = str(uuid4())
    body = {"conversation_id": conversation, "message": "Xuất Excel"}

    def lookup():
        question = {**body, "message": "Kho Hà Nội tháng 11/2026 ai tăng ca trên 30 giờ?"}
        assert hr.ops.post(chat, json=question).json()["status"] == "ok"

    def missing(client, request):
        result = client.post(chat, json=request).raise_for_status().json()
        assert result["status"] == "insufficient_data"
        assert not result["data"] and not result["sources"] and "download_url" not in result
        assert not result["tools"]

    lookup()
    missing(hr.peer, body)
    missing(hr.ops, {**body, "conversation_id": str(uuid4())})
    denied = hr.ops.post(chat, json={**body, "message": "Xem CCCD"}).json()
    assert denied["status"] == "forbidden"
    missing(hr.ops, body)
    lookup()
    hr.owner.delete("/api/v1/documents/" + source["document_id"]).raise_for_status()
    missing(hr.ops, body)


def test_export_preserves_last_sort_and_overrides_initial_format(ask):
    initial = ask("Kho Hà Nội tháng 11/2026 ai tăng ca trên 30 giờ? Xuất CSV")
    assert initial["data"]["format"] == "csv"
    ordered = ask("Xếp giảm dần")
    assert ordered["data"]["rows"] == initial["data"]["rows"][::-1]
    result = ask("Xuất bảng trên ra Excel")
    assert result["data"] == {"format": "xlsx", "rows": ordered["data"]["rows"]}
    assert result["sources"] == ordered["sources"]
    assert result["tools"] == ["export_data"]
