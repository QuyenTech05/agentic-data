"""One bounded graph. Models can inspect visible schemas or request a checked calculation."""

import json
import re
from contextlib import nullcontext
from decimal import Decimal
from typing import TypedDict

from langchain.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, ValidationError

from agents import factory
from guardrails.analytics import authorize_request, requests_schema
from guardrails.datasets import visible_fields
from guardrails.policy import Denied, require_tool
from guardrails.privacy import filter_model_query
from tools.telemetry import Outcome, Usage


class EmptyToolArguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class State(TypedDict):
    messages: list
    action: str
    result: dict
    steps: int
    pending: dict


def run_agent(
    settings, actor, docs, query, clock, previous, trace, search, release_connection, mcp
):
    from agents.analysis import analyze, finish_output

    with trace.step("pre_agent", kind="span") as step:
        try:
            checked_query = authorize_request(query, actor.role, previous)
        except Denied:
            step.outcome = Outcome.DENIED
            if re.search(r"\b(?:xóa|xoá)\b", query.casefold()):
                return {
                    "status": "forbidden",
                    "answer": (
                        "Bạn không có quyền xóa tệp hoặc giao dịch qua chat. "
                        "Nếu bạn đã tải tệp lên, vào Tài liệu và chọn Gỡ để chuyển tệp vào Thùng rác."
                    ),
                }, []
            return {"status": "forbidden"}, []

    schema_only = requests_schema(checked_query)
    continuation = None
    sort = re.fullmatch(
        r"(?:sắp )?xếp (tăng|giảm) dần(?: theo (?:tổng )?giờ(?: tăng ca)?)?"
        r"(?: và xuất(?: file)? (csv|xlsx|excel))?[.!?]?",
        checked_query,
    )
    # Pre-Agent expands "bảng trên" with the original query for permission checks.
    # Match only the current instruction so earlier formats and sorts cannot override it.
    export = re.fullmatch(
        r"xuất(?: bảng (?:trên|vừa rồi))?(?: ra)?(?: file)? (csv|xlsx|excel)[.!?]?",
        query.casefold(),
    )
    if sort or export:
        with trace.step("conversation_context", kind="span") as step:
            rows = (previous or {}).get("data", {}).get("rows", [])
            if not rows or (
                sort and any(type(row.get("overtime_hours")) not in (int, float) for row in rows)
            ):
                step.outcome = Outcome.FAILED
                return {
                    "status": "insufficient_data",
                    "answer": (
                        "Hãy truy vấn bảng tăng ca trong hội thoại này trước khi sắp xếp."
                        if sort
                        else "Hãy truy vấn một bảng trong hội thoại này trước khi xuất file."
                    ),
                }, []
            if sort:
                direction, file_format = sort.groups()
                rows = sorted(
                    rows, key=lambda row: row["overtime_hours"], reverse=direction == "giảm"
                )
            else:
                file_format = export.group(1)
            continuation = {"status": "ok", "data": {"rows": rows}, "uses_previous": True}
            if file_format:
                continuation.update(
                    next_tool="export_data", format="csv" if file_format == "csv" else "xlsx"
                )
    executed = []
    parameters = EmptyToolArguments.model_json_schema()
    parameters.pop("title")
    tools = {
        name: {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": parameters,
            },
        }
        for name, description in [
            ("inspect_schema", "Xem trường được phép đọc."),
            ("analyze_request", "Thực thi câu hỏi gốc qua các phép tính được cấp quyền."),
            ("export_data", "Xuất bảng đã kiểm tra theo định dạng yêu cầu."),
            ("generate_chart", "Vẽ biểu đồ từ các nhóm đã kiểm tra."),
        ]
    }
    current = None

    def finish_step():
        nonlocal current
        if current:
            current.__exit__(None, None, None)
            current = None

    def call(name):
        nonlocal current
        finish_step()
        try:
            require_tool(actor, name, factory.REGISTRY)
        except Denied:
            with trace.step(name if name in factory.REGISTRY else "blocked") as step:
                step.outcome, step.executed = Outcome.DENIED, False
            raise
        current = trace.step(name)
        current.__enter__()
        executed.append(name)

    def execute(name, **args):
        with trace.step(f"mcp.{name}", kind="span"):
            return mcp.call(actor, name, **args)

    def inspect_schemas():
        schemas = {}
        for doc in docs(None, None, None):
            fields = visible_fields(doc.dataset_type, doc.fields, doc.approved, actor.role)
            if fields:
                schemas[doc.dataset_type] = fields
        return execute("get_schema", schemas=schemas)

    def plan(state):
        if settings.llm_provider == "offline":
            return {"action": "analyze_request", "steps": 1}
        with trace.step("model", kind="generation", model=settings.llm_model) as step:
            release_connection()
            pending = state.get("pending")
            if pending:
                offered = [pending["next_tool"]]
            elif state["action"] in {"inspect_schema", "retry"}:
                offered = ["analyze_request"]
            else:
                offered = ["inspect_schema", "analyze_request"]
            reply = factory.invoke_model(settings, state["messages"], [tools[n] for n in offered])
            usage = reply.usage_metadata
            if usage:
                rates = [
                    Decimal(str(rate)) if rate is not None else None
                    for rate in (
                        settings.llm_input_usd_per_million,
                        settings.llm_output_usd_per_million,
                    )
                ]
                step.usage = Usage.from_rates(usage["input_tokens"], usage["output_tokens"], *rates)
            calls = reply.tool_calls
            names = [c["name"] for c in calls]
            valid_arguments = not reply.invalid_tool_calls
            if valid_arguments:
                try:
                    for call_args in calls:
                        EmptyToolArguments.model_validate(call_args["args"])
                except ValidationError:
                    valid_arguments = False
            action = "retry"
            if pending:
                expected = pending["next_tool"]
                valid = names == [expected] and valid_arguments
                action = expected if valid else "invalid_tool_call"
            elif any(name not in offered for name in names):
                action = "invalid_tool_call"
            elif valid_arguments:
                if names == ["inspect_schema", "analyze_request"]:
                    action = "inspect_then_analyze"
                elif names == ["analyze_request"]:
                    action = "analyze_request"
                elif names == ["inspect_schema"] and calls[0].get("id"):
                    action = "inspect_schema"
            if action in ("retry", "invalid_tool_call"):
                step.outcome = Outcome.FAILED
            if (
                action == "retry"
                and state["steps"] == 2
                and names == ["analyze_request"]
                and not reply.invalid_tool_calls
                and not valid_arguments
            ):
                # Discard the proposal. The read-only backend can evaluate the original request.
                action = "backend_analysis"
        messages = state["messages"]
        if action in {"inspect_schema", "analyze_request", "inspect_then_analyze"}:
            checked_calls = [
                {
                    "name": call_name,
                    "args": {},
                    "id": f"call_{state['steps']}_{i}" if c.get("id") else None,
                }
                for i, (call_name, c) in enumerate(zip(names, calls, strict=True))
            ]
            messages = [*messages, AIMessage(content="", tool_calls=checked_calls)]
        return {"action": action, "messages": messages, "steps": state["steps"] + 1}

    def observe(state):
        messages = state["messages"]
        try:
            if state["action"] == "retry":
                # Re-plan from the trusted request. Never replay malformed tool arguments.
                return {
                    "messages": [
                        SystemMessage(
                            content=messages[0].content
                            + "\nLượt trước sai định dạng. Hãy gọi riêng analyze_request với {}."
                        ),
                        messages[1],
                    ]
                }
            action = state["action"]
            if action in {"inspect_schema", "inspect_then_analyze"} and not schema_only:
                call("get_schema")
                schemas = inspect_schemas()
            if action == "inspect_schema" and not schema_only:
                return {
                    "messages": [
                        *messages,
                        ToolMessage(
                            content=json.dumps(schemas),
                            tool_call_id=messages[-1].tool_calls[0]["id"],
                        ),
                    ]
                }
            if action in (
                "analyze_request",
                "inspect_then_analyze",
                "inspect_schema",
                "backend_analysis",
            ):
                fallback = action == "backend_analysis"
                with (
                    trace.step("backend_analysis_fallback", kind="span")
                    if fallback
                    else nullcontext()
                ):
                    if continuation:
                        result = continuation
                        if settings.llm_provider == "offline" and "next_tool" in result:
                            finish_output(result, call, execute)
                    else:
                        result = analyze(
                            query,
                            actor.role,
                            docs,
                            clock,
                            previous,
                            call,
                            search=search,
                            execute=execute,
                            defer_output=settings.llm_provider != "offline",
                        )
                if result["status"] != "ok" or "next_tool" not in result:
                    return {"result": result}
                require_tool(actor, result["next_tool"], factory.REGISTRY)
                if fallback:
                    # Describe the backend's checked analysis, never the rejected proposal.
                    analysis_call = {"name": "analyze_request", "args": {}, "id": "backend_analysis"}
                    messages = [
                        SystemMessage(content=factory.PROMPT),
                        messages[1],
                        AIMessage(content="", tool_calls=[analysis_call]),
                    ]
                calls = messages[-1].tool_calls
                if not all(c.get("id") for c in calls):
                    return {"result": {"status": "invalid_tool_call"}}
                # The model receives only the shape of the checked result.
                if result["next_tool"] == "export_data":
                    summary = {"row_count": len(result["data"]["rows"]), "format": result["format"]}
                else:
                    summary = {"group_count": len(result["data"])}
                observations = [
                    ToolMessage(
                        content=json.dumps(summary if c["name"] == "analyze_request" else {}),
                        name=c["name"],
                        tool_call_id=c["id"],
                    )
                    for c in calls
                ]
                return {"pending": result, "messages": [*messages, *observations]}
            if action in {"export_data", "generate_chart"}:
                return {"result": finish_output(state["pending"], call, execute)}
            return {"result": {"status": "invalid_tool_call"}}
        except Denied:
            return {"result": {"status": "forbidden"}}
        finally:
            finish_step()

    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("observe", observe)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "observe")
    graph.add_conditional_edges(
        "observe",
        lambda state: (
            END if state["result"] or (state["steps"] >= 3 and not state.get("pending")) else "plan"
        ),
    )
    messages = [
        SystemMessage(content=factory.PROMPT),
        HumanMessage(content=filter_model_query(query)),
    ]
    state = graph.compile().invoke({"messages": messages, "result": {}, "action": "", "steps": 0})
    return state["result"] or {"status": "invalid_tool_call"}, executed
