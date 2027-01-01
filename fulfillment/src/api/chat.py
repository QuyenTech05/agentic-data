import asyncio
import json
from base64 import b64decode
from contextlib import ExitStack, aclosing
from datetime import UTC, datetime
from threading import Event
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from api.auth import COOKIE_NAME, CurrentActor, Database, SessionCookie, authenticated, digest
from guardrails.analytics import selection_key
from guardrails.datasets import visible_fields
from knowledge.ingestion import XLSX_MIME
from memory.chat import POLICY, Preference, Turn, previous_turn
from tools.chat_limits import ChatLimited, analysis_slot, count_request
from tools.database import Account, LoginSession, audit
from tools.documents import publications_current, published_docs
from tools.mcp_client import MCPUnavailable
from tools.model_experiment import choose_model
from tools.telemetry import TRACE_RETENTION, Outcome, Trace, TraceOutbox
from workflows.chat import StaleSource, run_agent

router = APIRouter()


def now():
    return datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    conversation_id: UUID = Field(default_factory=uuid4)
    source_id: UUID | None = None
    message: str = Field(min_length=1, max_length=1500)


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_format: Literal["csv", "xlsx"]


@router.get("/chat/preferences")
def preference(db: Database, actor: CurrentActor):
    item = db.get(Preference, actor.user_id)
    return {"file_format": item.file_format if item else "xlsx"}


@router.put("/chat/preferences")
def update_preference(options: Options, db: Database, actor: CurrentActor):
    db.merge(Preference(user_id=actor.user_id, file_format=options.file_format))
    db.commit()
    return options


@router.get("/chat/traces/{trace_id}")
def read_trace(trace_id: UUID, request: Request, db: Database, actor: CurrentActor):
    trace = None
    if actor.user_id in request.app.state.settings.trace_reader_accounts:
        trace = db.scalar(select(TraceOutbox).where(
            TraceOutbox.id == trace_id,
            TraceOutbox.created_at > datetime.now(UTC) - TRACE_RETENTION,
        ))
    audit(db, request.state.request_id, actor, "read_trace", "allow" if trace else "deny",
          resource_id=trace_id)
    db.commit()
    if trace is None:
        raise HTTPException(404, "not_found")
    return trace.payload


ANSWERS = {
    "ok": "Kết quả tra cứu",
    "forbidden": "Bạn không có quyền thực hiện yêu cầu này.",
    "conflict": "Dữ liệu mâu thuẫn. Hãy kiểm tra lại nguồn.",
    "insufficient_data": "Chưa đủ dữ liệu để trả lời.",
    "ambiguous_source": "Có nhiều nguồn cho cùng kỳ. Bạn muốn dùng nguồn nào?",
    "invalid_tool_call": "Trợ lý chưa xử lý được yêu cầu. Bạn có thể thử lại.",
    "unavailable": "Chức năng này chưa khả dụng.",
}


def limit_response(error, db, request, actor, trace, action):
    trace.route("deny", reason=error.reason)
    audit(db, request.state.request_id, actor, action, "deny", reason=error.reason)
    db.add(trace.finish(failed=True))
    db.commit()
    status = 503 if error.reason == "limit_store_unavailable" else 429
    headers = {"Retry-After": str(error.retry_after)} if error.retry_after else None
    raise HTTPException(status, error.reason, headers=headers)


@router.post("/chat")
def chat(body: Question, request: Request, db: Database, actor: CurrentActor):
    return resolve_chat(body, request, db, actor)


class ChatDisconnected(Exception):
    pass


class ChatStream(StreamingResponse):
    async def stream_response(self, send):
        async with aclosing(self.body_iterator):
            await super().stream_response(send)


@router.post("/chat/stream")
async def stream_chat(body: Question, request: Request, token: SessionCookie = None):
    def authenticate():
        with request.app.state.database() as db:
            return authenticated(request, db, token)

    actor = await run_in_threadpool(authenticate)
    disconnected = Event()
    loop = asyncio.get_running_loop()
    outgoing = asyncio.Queue()

    def check_connection():
        if disconnected.is_set():
            raise ChatDisconnected()

    def send_token(delta):
        sent = Event()
        loop.call_soon_threadsafe(outgoing.put_nowait, ("token", {"delta": delta}, sent))
        # Bound how long a slow client can retain the short publication lock.
        if not sent.wait(5):
            disconnected.set()
        check_connection()

    def resolve():
        with request.app.state.database() as db:
            return resolve_chat(
                body, request, db, actor, check_connection=check_connection,
                emit_token=send_token,
            )

    def event(kind, payload):
        return f"event: {kind}\ndata: {json.dumps(jsonable_encoder(payload), ensure_ascii=False)}\n\n"

    async def complete():
        try:
            result = jsonable_encoder(await run_in_threadpool(resolve))
        except HTTPException as error:
            payload = {"status": error.status_code}
            retry_after = (error.headers or {}).get("Retry-After", "")
            if retry_after.isdecimal():
                payload["retry_after"] = int(retry_after)
            outgoing.put_nowait(("error", payload, None))
        except Exception:
            outgoing.put_nowait(("error", {"status": 503}, None))
        else:
            outgoing.put_nowait(("result", result, None))

    async def events():
        task = None
        sent = None
        try:
            yield event("progress", {"status": "processing"})
            task = asyncio.create_task(complete())
            while True:
                try:
                    kind, payload, sent = await asyncio.wait_for(outgoing.get(), timeout=10)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if not sent or not disconnected.is_set():
                    yield event(kind, payload)
                if sent:
                    sent.set()
                    sent = None
                if kind != "token":
                    break
        finally:
            disconnected.set()
            if sent:
                sent.set()
            if task is not None and not task.done():
                task.cancel()

    return ChatStream(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-store", "X-Accel-Buffering": "no",
    })


def resolve_chat(body, request, db, actor, *, check_connection=lambda: None, emit_token=None):
    from knowledge.retrieval import search_documents

    check_connection()
    settings = request.app.state.settings
    trace = Trace(request.state.request_id, "chat", role=actor.role, policy=POLICY,
                  mode="offline" if settings.llm_provider == "offline" else "live")
    database = request.app.state.database
    try:
        count_request(database, settings, actor, trace, "chat")
    except ChatLimited as error:
        limit_response(error, db, request, actor, trace, "chat")
    prior = previous_turn(db, actor, body.conversation_id)
    versions = {}
    selections = {}
    turn_id = uuid4()

    def remember(payload, source_versions):
        db.add(
            Turn(
                id=turn_id,
                user_id=actor.user_id,
                role=actor.role,
                conversation_id=body.conversation_id,
                policy=POLICY,
                versions=source_versions,
                payload=payload,
            )
        )

    def stale_source():
        with trace.step("check_sources", kind="span") as step:
            step.decision = "stale"
            step.outcome = Outcome.DENIED
        remember({"status": "insufficient_data"}, {})
        audit(db, request.state.request_id, actor, "chat", "deny", reason="stale_source")
        db.add(trace.finish(failed=True))
        db.commit()
        raise HTTPException(409, "stale_source")

    def checkpoint(using_history):
        check_connection()
        expected = versions
        if prior and using_history:
            expected = {**versions, **prior.versions}
        with trace.step("check_sources", kind="span") as step:
            if not session_current() or not publications_current(db, expected):
                step.decision = "stale"
                raise StaleSource()
            step.decision = "fresh"
        db.commit()

    def session_current(*, lock=False):
        token = request.cookies.get(COOKIE_NAME)
        if token is None:
            return False
        query = select(Account.role).join(LoginSession, LoginSession.account_id == Account.id).where(
            Account.id == actor.user_id, LoginSession.token_digest == digest(token),
            LoginSession.expires_at > datetime.now(UTC),
        )
        if lock:
            query = query.with_for_update(read=True)
        return db.scalar(query) == actor.role

    def sources(dataset, start, end):
        selected_id = selections.get(selection_key(dataset, start, end))
        docs = published_docs(
            db, [selected_id] if selected_id else None, dataset=dataset, start=start, end=end
        )
        for key, doc in docs.items():
            versions.setdefault(key, doc.published_at.isoformat())
        return docs.values()

    def search(query, document_ids):
        return search_documents(db, actor, query, [UUID(str(k)) for k in document_ids])

    def verified_sources(result):
        refs = {str(k) for k in (*result.get("sources", []), *result.get("citations", []))}
        if prior and (
            result.get("uses_previous")
            or any(word in query.lower() for word in ("tiếp tục", "vừa rồi", "trước đó", "bảng trên"))
        ):
            refs.update(prior.versions)
            versions.update(prior.versions)
        docs = published_docs(db, refs, lock=True) if refs else {}
        data = result.get("data", {}) if result["status"] in ("ok", "conflict") else {}
        if not session_current(lock=True) or (not refs and data.get("rows")) or any(
            k not in docs or docs[k].published_at.isoformat() != versions.get(k) for k in refs
        ):
            raise StaleSource()
        with trace.step("check_sources", kind="span") as step:
            step.decision = "fresh"
        return refs, docs

    def emit_answer(result, delta):
        check_connection()
        verified_sources(result)
        check_connection()
        with trace.step("stream_token", kind="span") as step:
            step.decision = "verified_prefix"
        emit_token(delta)
        db.commit()

    query = body.message
    if body.source_id is not None:
        selected = str(body.source_id)
        if (
            not prior
            or prior.payload["status"] != "ambiguous_source"
            or "selection_key" not in prior.payload
            or prior.payload["query"] != query
            or selected not in prior.payload["choices"]
        ):
            trace.route("deny", reason="invalid_selection")
            audit(db, request.state.request_id, actor, "chat", "deny", reason="invalid_selection")
            db.add(trace.finish(failed=True))
            db.commit()
            raise HTTPException(404, "not_found")
        selections.update(prior.payload.get("selections", {}))
        selections[prior.payload["selection_key"]] = selected
        versions.update({key: prior.versions[key] for key in selections.values()})

    if "xuất" in query.lower() and not any(x in query.lower() for x in ("csv", "xlsx", "excel")):
        query = query.rstrip(".!? ") + " " + preference(db, actor)["file_format"]
    try:
        with ExitStack() as resources:
            raw, tools = run_agent(
                settings, actor, sources, query, now(), prior.payload if prior else None,
                trace, search, checkpoint, request.app.state.mcp,
                cache=request.app.state.schema_cache,
                reserve_analysis=lambda: resources.enter_context(analysis_slot(database, settings, actor, trace)),
                select_model=lambda: choose_model(database, settings, actor, body.conversation_id, trace),
                emit_answer=emit_answer if emit_token else None,
            )
    except ChatLimited as error:
        limit_response(error, db, request, actor, trace, "chat")
    except StaleSource:
        stale_source()
    except ChatDisconnected:
        raise
    except Exception as error:
        db.rollback()
        reason = "mcp_unavailable" if isinstance(error, MCPUnavailable) else "agent_error"
        remember({"status": "unavailable"}, {})
        audit(db, request.state.request_id, actor, "chat", "deny", reason=reason)
        db.add(trace.finish(failed=True))
        db.commit()
        raise HTTPException(503, reason) from error
    check_connection()
    result = jsonable_encoder(raw)
    status = result["status"]
    data = result.get("data", {}) if status in ("ok", "conflict") else {}
    # Avoid locking every document while a model is planning. Check and lock
    # only the actual dependencies again before persisting or returning data.
    try:
        refs, docs = verified_sources(result)
    except StaleSource:
        stale_source()
    public = {
        k
        for k in refs
        if visible_fields(docs[k].dataset_type, docs[k].fields, docs[k].approved, actor.role)
    }
    response = {
        "status": status,
        "data": data,
        "tools": tools,
        "conversation_id": body.conversation_id,
        "answer": result.get("answer") or ANSWERS[status],
        "citations": [k for k in result.get("citations", []) if k in public],
        "sources": [
            {
                "document_id": k,
                "dataset_type": docs[k].dataset_type,
                "data_from": docs[k].data_from,
                "data_to": docs[k].data_to,
                "published_at": docs[k].published_at,
            }
            for k in sorted(public)
        ]
        if status in ("ok", "ambiguous_source")
        else [],
    }
    turn_versions = {k: docs[k].published_at.isoformat() for k in refs}
    payload = {"status": status}
    if result.get("pending_chart"):
        payload["pending_chart"] = True
    if status == "ambiguous_source":
        choices = [k for k in result["data"].get("choices", []) if k in public]
        if choices:
            response["choices"] = choices
            payload.update(
                query=body.message,
                choices=choices,
                selection_key=result["data"]["selection_key"],
                selections=selections,
            )
        else:
            response["answer"] = "Chưa có nguồn thống nhất cho kỳ này. Hãy liên hệ phòng phụ trách."
    if status == "ok":
        if result.get("grouped"):
            payload["grouped"] = True
        payload.update(
            query=prior.payload["query"] if result.get("uses_previous") else query, data=data
        )
        if (
            "export_data" in tools
            and data.get("format") in ("csv", "xlsx")
            and data.get("rows")
            and refs
        ):
            payload["export"] = True
            payload["columns"] = list(data["rows"][0])
            response["download_url"] = f"/api/v1/chat/{turn_id}/download"
        if "generate_chart" in tools and data.get("chart"):
            response["chart"] = data
        response["result_id"] = turn_id
    remember(payload, turn_versions if status == "ok" or "choices" in payload else {})
    audit(
        db,
        request.state.request_id,
        actor,
        "chat",
        "deny" if status in {"forbidden", "invalid_tool_call"} else "allow",
        resource_id=turn_id,
        reason=status,
    )
    with trace.step("result", kind="span", metadata={"reason": status}):
        pass
    db.add(trace.finish(failed=status != "ok"))
    check_connection()
    db.commit()
    return response


@router.get("/chat/{turn_id}/download")
def download(turn_id: UUID, request: Request, db: Database, actor: CurrentActor):
    trace = Trace(request.state.request_id, "download_export", role=actor.role, policy=POLICY)
    try:
        count_request(request.app.state.database, request.app.state.settings, actor, trace, "export")
    except ChatLimited as error:
        limit_response(error, db, request, actor, trace, "download_export")
    if trace.spans:
        db.add(trace.finish())
    turn = db.get(Turn, turn_id)
    if (
        not turn
        or turn.user_id != actor.user_id
        or not turn.payload.get("export")
        or not turn.valid(actor, published_docs(db, turn.versions, lock=True))
    ):
        audit(db, request.state.request_id, actor, "download_export", "deny", resource_id=turn_id)
        db.commit()
        raise HTTPException(404, "not_found")
    data = turn.payload["data"]
    fmt = data["format"]
    rows = data["rows"]
    try:
        content = b64decode(
            request.app.state.mcp.call(
                actor,
                "export_data",
                rows=rows,
                format=fmt,
                columns=turn.payload["columns"],
                render=True,
            )
        )
    except MCPUnavailable as error:
        audit(
            db,
            request.state.request_id,
            actor,
            "download_export",
            "deny",
            resource_id=turn_id,
            reason="mcp_unavailable",
        )
        db.commit()
        raise HTTPException(503, "mcp_unavailable") from error
    audit(db, request.state.request_id, actor, "download_export", "allow", resource_id=turn_id)
    db.commit()
    return Response(
        content,
        media_type=XLSX_MIME if fmt == "xlsx" else "text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="report.{fmt}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
