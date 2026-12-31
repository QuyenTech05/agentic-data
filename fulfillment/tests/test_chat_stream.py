import asyncio
import json
from threading import Event
from types import SimpleNamespace

from sqlalchemy import select
from test_documents import approval, send
from test_documents import hr as hr

from api import chat
from tools.telemetry import TraceOutbox


def frames(response):
    assert response.headers["content-type"].startswith("text/event-stream")
    parsed = []
    for frame in response.text.strip().split("\n\n"):
        if not frame.startswith("event: "):
            continue
        kind, data = frame.split("\n")
        parsed.append((kind.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    assert parsed[0] == ("progress", {"status": "processing"})
    assert len(parsed) == 2
    return parsed[-1]


def test_stream_uses_chat_policy_and_export_checks(app, hr):
    approval(hr.owner, send(hr.owner).json()).raise_for_status()
    send(hr.owner, "HR02").raise_for_status()
    route = "/api/v1/chat/stream"
    response = hr.ops.post(route, json={
        "message": "Kho Hà Nội tháng 11/2026 ai tăng ca trên 30 giờ? Xuất Excel",
    })
    kind, result = frames(response)
    assert kind == "result" and result["status"] == "ok"
    assert result["data"]["rows"] and result["sources"]
    assert all("national_id" not in row for row in result["data"]["rows"])
    hr.ops.get(result["download_url"]).raise_for_status()

    with app.state.database() as db:
        spans = [span for payload in db.scalars(select(TraceOutbox.payload))
                 for span in payload["resourceSpans"][0]["scopeSpans"][0]["spans"]]
    names = {span["name"] for span in spans if any(
        attr["key"] == "langfuse.trace.metadata.request_id"
        and attr["value"]["stringValue"] == response.headers["X-Request-ID"]
        for attr in span["attributes"]
    )}
    assert {"pre_agent", "authorize_tool", "post_tool", "check_sources"} <= names

    kind, result = frames(hr.ops.post(route, json={"message": "Xuất Excel kèm CCCD"}))
    assert kind == "result" and result["status"] == "forbidden"
    assert not result["sources"] and not result["data"] and "download_url" not in result


def test_stream_omits_internal_error(hr, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("private provider details")

    monkeypatch.setattr(chat, "run_agent", fail)
    response = hr.ops.post("/api/v1/chat/stream", json={"message": "Xem giờ tăng ca"})
    assert frames(response) == ("error", {"status": 503})
    assert "private provider details" not in response.text


def test_stream_withholds_result_when_source_is_revoked(hr, monkeypatch):
    source = approval(hr.owner, send(hr.owner).json()).json()
    send(hr.owner, "HR02").raise_for_status()
    run_agent = chat.run_agent

    def revoke_after_agent(*args, **kwargs):
        result, tools = run_agent(*args, **kwargs)
        assert result["status"] == "ok"
        hr.owner.delete(f'/api/v1/documents/{source["document_id"]}').raise_for_status()
        return result, tools

    monkeypatch.setattr(chat, "run_agent", revoke_after_agent)
    response = hr.ops.post("/api/v1/chat/stream", json={
        "message": "Kho Hà Nội tháng 11/2026 ai tăng ca trên 30 giờ? Xuất Excel",
    })
    assert frames(response) == ("error", {"status": 409})
    assert source["document_id"] not in response.text


def test_disconnect_stops_before_next_checkpoint(monkeypatch):
    from contextlib import nullcontext

    started, resume, stopped = Event(), Event(), Event()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(database=nullcontext)))
    monkeypatch.setattr(chat, "authenticated", lambda *args: object())

    def work(*args, check_connection):
        started.set()
        if resume.wait(5):
            try:
                check_connection()
            except chat.ChatDisconnected:
                stopped.set()
                raise
        return {"answer": "unreleased"}

    monkeypatch.setattr(chat, "resolve_chat", work)

    async def simulate():
        response = await chat.stream_chat(chat.Question(message="test"), request)
        stream = response.body_iterator
        assert (await anext(stream)).startswith("event: progress")
        waiting = asyncio.create_task(anext(stream))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            waiting.cancel()
            await asyncio.gather(waiting, return_exceptions=True)
        finally:
            resume.set()
        assert await asyncio.to_thread(stopped.wait, 5)

    asyncio.run(simulate())
