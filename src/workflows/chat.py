"""One bounded graph. Models can inspect visible schemas or request a checked calculation."""

import json
from decimal import Decimal
from typing import TypedDict

from langchain.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph

from agents import factory
from guardrails.datasets import visible_fields
from guardrails.policy import Denied, require_tool
from tools.telemetry import Outcome, Usage


class State(TypedDict):
    messages: list
    action: str
    result: dict
    steps: int


def run_agent(settings, actor, docs, query, clock, previous, trace, search):
    from agents.analysis import analyze

    executed = []
    allowed = [name for name, roles in factory.REGISTRY.items() if actor.role in roles]
    schemas = {}
    for doc in docs:
        fields = visible_fields(doc.dataset_type, doc.fields, doc.approved, actor.role)
        if fields:
            schemas[doc.dataset_type] = fields
    tools = [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
            },
        }
        for name, description in [
            ("inspect_schema", "Xem trường được phép đọc."),
            ("analyze_request", "Thực thi câu hỏi gốc qua các phép tính được cấp quyền."),
        ]
    ]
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

    def plan(state):
        if settings.llm_provider == "offline":
            return {"action": "analyze_request", "steps": 1}
        with trace.step("model", kind="generation", model=settings.llm_model) as step:
            reply = factory.invoke_model(settings, state["messages"], tools)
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
            action = "retry"
            if any(name not in {"inspect_schema", "analyze_request"} for name in names):
                action = "invalid_tool_call"
            elif not reply.invalid_tool_calls and all(c["args"] == {} for c in calls):
                if names == ["inspect_schema", "analyze_request"]:
                    action = "inspect_then_analyze"
                elif names == ["analyze_request"]:
                    action = "analyze_request"
                elif names == ["inspect_schema"] and calls[0].get("id"):
                    action = "inspect_schema"
            if action in ("retry", "invalid_tool_call"):
                step.outcome = Outcome.FAILED
        return {
            "action": action,
            "messages": [*state["messages"], reply],
            "steps": state["steps"] + 1,
        }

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
            if state["action"] in ("inspect_schema", "inspect_then_analyze"):
                call("get_schema")
            if state["action"] == "inspect_schema":
                return {
                    "messages": [
                        *messages,
                        ToolMessage(
                            content=json.dumps(schemas),
                            tool_call_id=messages[-1].tool_calls[0]["id"],
                        ),
                    ]
                }
            if state["action"] in ("analyze_request", "inspect_then_analyze"):
                result = analyze(query, actor.role, docs, clock, previous, call, search=search)
                return {"result": result}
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
        "observe", lambda state: END if state["result"] or state["steps"] >= 3 else "plan"
    )
    messages = [
        SystemMessage(
            content=factory.PROMPT
            + "\nGọi analyze_request với {} để xử lý câu hỏi gốc. Nếu cần schema, gọi inspect_schema với {} ở lượt trước. Mỗi lượt một tool. Không truyền tham số. Phép được phép: "
            + ", ".join(allowed)
        ),
        HumanMessage(content=query),
    ]
    state = graph.compile().invoke({"messages": messages, "result": {}, "action": "", "steps": 0})
    return state["result"] or {"status": "invalid_tool_call"}, executed
