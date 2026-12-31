"""One request-local planner. Only verified actions and observations enter its history."""

import json
import re
from decimal import Decimal
from typing import TypedDict

from langchain.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from agents import factory
from guardrails.privacy import filter_model_query
from guardrails.react import Proposal, answer_options, inspection_schema, proposal_schema
from tools.telemetry import Outcome, Usage

DESCRIPTIONS = {
    "finish": "Giữ kết quả hiện có, không tạo thêm đầu ra.",
    "get_schema": "Chỉ dùng khi cần xem trường của một nguồn trước phép tính.",
    "join_datasets": "Ghép tên từ hồ sơ được phép bằng khóa do backend giữ. Gọi với {}.",
}


class InvalidProposal(Exception):
    pass


class State(TypedDict):
    options: dict
    attempts: int
    action: str
    args: dict


class Planner:
    def __init__(self, settings, query, trace, checkpoint, inspect):
        self.settings = settings
        self.trace = trace
        self.checkpoint = checkpoint
        self.inspect = inspect
        self.messages = [
            SystemMessage(content=factory.PROMPT),
            HumanMessage(content=filter_model_query(query)),
        ]
        self.periods = []
        self.period_start = len(self.messages)
        self.sequence = 0
        self.retryable = set()
        if re.search(r"\b(xuất|xlsx|excel|csv)\b", query.casefold()):
            self.retryable.add("export_data")
        if "biểu đồ" in query.casefold():
            self.retryable.add("generate_chart")
        graph = StateGraph(State)
        graph.add_node("plan", self.plan)
        graph.add_node("observe", self.observe)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "observe")
        graph.add_conditional_edges("observe", lambda s: END if s["action"] else "plan")
        self.graph = graph.compile()

    def invoke(self, messages, tools):
        self.checkpoint()
        with self.trace.step("model", kind="generation", model=self.settings.llm_model) as step:
            reply = factory.invoke_model(self.settings, messages, tools)
            if usage := reply.usage_metadata:
                rates = [
                    Decimal(str(rate)) if rate is not None else None
                    for rate in (
                        self.settings.llm_input_usd_per_million,
                        self.settings.llm_output_usd_per_million,
                    )
                ]
                step.usage = Usage.from_rates(usage["input_tokens"], usage["output_tokens"], *rates)
        self.checkpoint()
        return reply

    def begin_period(self, start, end):
        self.period_start = len(self.messages)
        self.periods.append(f"{start} – {end}")

    def plan(self, state):
        tools = []
        examples = {}
        for name, schema in state["options"].items():
            parameters = schema.model_json_schema()
            for field in parameters["properties"].values():
                if "const" in field:
                    field["enum"] = [field["const"]]
            examples[name] = {
                k: v["const"] for k, v in parameters["properties"].items() if "const" in v
            }
            tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": name,
                        "description": DESCRIPTIONS.get(
                            name, "Thực hiện trên phạm vi đã được cấp quyền của yêu cầu này."
                        ),
                        "parameters": parameters,
                    },
                }
            )
        hint = (
            "invalid_arguments. Lệnh trước bị loại. Không lặp bước đã xong. "
            if state["attempts"]
            else ""
        )
        hint += "Lượt này chỉ chọn một trong các lệnh sau, dùng đúng đối số JSON: "
        hint += json.dumps(examples)
        if "join_datasets" in examples:
            hint += " Backend tự sắp xếp kết quả. Chỉ cần ghép tên bằng join_datasets({})."
        if self.periods:
            hint += (
                f" Kỳ đang xử lý {self.periods[-1]}. "
                f"Các kỳ đã xử lý {self.periods[:-1]}. Mỗi kỳ cần truy vấn riêng, "
                "cùng tool cho kỳ khác là bước mới. Hãy gọi tool ngay."
            )
        # The same action in an earlier period must not look like a completed step here.
        messages = [
            SystemMessage(content=factory.PROMPT + "\n" + hint),
            self.messages[1],
            *self.messages[self.period_start:],
        ]
        reply = self.invoke(messages, tools)
        with self.trace.step("pre_tool", kind="span") as step:
            calls = reply.tool_calls
            if not reply.invalid_tool_calls and len(calls) == 1:
                name = calls[0]["name"]
                if name in state["options"]:
                    try:
                        args = state["options"][name].model_validate(calls[0]["args"])
                    except ValidationError:
                        pass
                    else:
                        return {"action": name, "args": args.model_dump()}
                elif name in factory.REGISTRY and name not in self.retryable:
                    step.outcome = Outcome.DENIED
                    raise InvalidProposal()
                # Unknown, repeated or premature calls never reach MCP or message history.
            step.outcome = Outcome.FAILED
            if state["attempts"] >= 2:
                raise InvalidProposal()
            return {"attempts": state["attempts"] + 1, "action": ""}

    def observe(self, state):
        if state["action"] == "get_schema" and len(state["options"]) > 1:
            self.record("get_schema", state["args"], self.inspect(state["args"]["dataset"]))
            self.inspect = None
            options = dict(state["options"])
            del options["get_schema"]
            return {"action": "", "options": options, "attempts": 0}
        return {}

    def choose(self, actions, *, optional=False):
        options = {name: proposal_schema(name, args) for name, args in actions.items()}
        if optional:
            options["finish"] = Proposal
        elif self.inspect and not {"export_data", "generate_chart", "get_schema"} & options.keys():
            datasets = self.inspect(None)
            if datasets:
                options["get_schema"] = inspection_schema(datasets)
        state = self.graph.invoke({"options": options, "attempts": 0, "action": "", "args": {}})
        return state["action"], state["args"]

    def record(self, name, args, summary):
        self.sequence += 1
        self.retryable.add(name)
        call = {"name": name, "args": args, "id": f"step_{self.sequence}"}
        self.messages.extend(
            [
                AIMessage(content="", tool_calls=[call]),
                ToolMessage(name=name, content=json.dumps(summary), tool_call_id=call["id"]),
            ]
        )

    def answer(self, data):
        options = answer_options(data)
        # The model may phrase the verified facts only within this closed vocabulary.
        messages = [
            *self.messages,
            SystemMessage(
                content=(
                    "Đã hoàn tất. Trả lời bằng đúng một câu phù hợp trong danh sách, không thêm dữ liệu: "
                    + json.dumps(options, ensure_ascii=False)
                )
            ),
        ]
        reply = self.invoke(messages, [])
        text = reply.content.strip() if isinstance(reply.content, str) else ""
        with self.trace.step("validate_answer", kind="span") as step:
            if not reply.tool_calls and not reply.invalid_tool_calls and text in options:
                return text
            step.outcome = Outcome.FAILED
            return options[0]
