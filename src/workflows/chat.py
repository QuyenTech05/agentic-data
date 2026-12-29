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
        action = "stop"
        if (
            len(calls) == 1
            and not calls[0]["args"]
            and calls[0]["name"] in ("inspect_schema", "analyze_request")
        ):
            action = calls[0]["name"]
        return {
            "action": action,
            "messages": [*state["messages"], reply],
            "steps": state["steps"] + 1,
        }

    def observe(state):
        messages = state["messages"]
        try:
            if state["action"] == "inspect_schema":
                call("get_schema")
                return {
                    "messages": [
                        *messages,
                        ToolMessage(
                            content=json.dumps(schemas),
                            tool_call_id=messages[-1].tool_calls[0]["id"],
                        ),
                    ]
                }
            if state["action"] == "analyze_request":
                result = analyze(query, actor.role, docs, clock, previous, call, search=search)
                return {"result": result}
            return {"result": {"status": "forbidden"}}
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
            + "\nGọi analyze_request để tính, có thể xem schema trước. Phép được phép: "
            + ", ".join(allowed)
        ),
        HumanMessage(content=query),
    ]
    state = graph.compile().invoke({"messages": messages, "result": {}, "action": "", "steps": 0})
    return state["result"] or {"status": "unavailable"}, executed
