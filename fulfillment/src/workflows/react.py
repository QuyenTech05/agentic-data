"""One request-local planner. Only verified actions and observations enter its history."""

import json
import re
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
from time import monotonic
from typing import TypedDict

from langchain.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from openai import APIConnectionError, APIStatusError, APITimeoutError, RateLimitError
from pydantic import ValidationError

from agents import factory
from guardrails.privacy import filter_model_query
from guardrails.react import (
    UNVERIFIED_ANSWER,
    Proposal,
    answer_facts,
    answer_options,
    inspection_schema,
    matches_answer_facts,
    proposal_schema,
)
from tools.chat_limits import record_limit
from tools.telemetry import Outcome, Usage

PROMPT_VERSION = sha256(factory.PROMPT.encode()).hexdigest()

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
    def __init__(self, settings, query, trace, checkpoint, inspect, *, deadline=None):
        self.settings = settings
        self.trace = trace
        self.checkpoint = checkpoint
        self.inspect = inspect
        self.deadline = deadline
        self.model_calls = 0
        self.model_tokens = 0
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
            # A premature filter/join must be rejected, but can be replanned
            # while aggregating hours. Only the current options can execute.
            if re.search(r"tăng ca|giờ công", query.casefold()):
                self.retryable.update({"filter_data", "join_datasets"})
        if "biểu đồ" in query.casefold():
            self.retryable.add("generate_chart")
        graph = StateGraph(State)
        graph.add_node("plan", self.plan)
        graph.add_node("observe", self.observe)
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "observe")
        graph.add_conditional_edges("observe", lambda s: END if s["action"] else "plan")
        self.graph = graph.compile()

    def invoke(self, messages, tools, *, streamed_answer=None):
        if self.deadline is not None:
            record_limit(self.trace, self.settings, "analysis_lease_budget",
                         monotonic() + 120 >= self.deadline)
        if self.settings.chat_limit_mode != "off" and self.settings.chat_max_model_calls:
            record_limit(self.trace, self.settings, "model_call_budget",
                         self.model_calls >= self.settings.chat_max_model_calls)
        if self.settings.chat_limit_mode == "enforce" and self.settings.chat_max_model_tokens:
            record_limit(self.trace, self.settings, "model_token_budget",
                         self.model_tokens >= self.settings.chat_max_model_tokens)
        self.checkpoint()
        with self.trace.step(
            "model", kind="generation", model=self.settings.llm_model,
            metadata={"prompt_version": PROMPT_VERSION},
        ) as step:
            self.model_calls += 1
            try:
                reply = (
                    streamed_answer() if streamed_answer else factory.invoke_model(self.settings, messages, tools)
                )
            except RateLimitError:
                step.decision = "provider_rate_limit"
                raise
            except APITimeoutError:
                step.decision = "provider_timeout"
                raise
            except APIStatusError as error:
                step.decision = (
                    "provider_tool_use_failed" if error.code == "tool_use_failed"
                    else f"provider_http_{error.status_code}"
                )
                raise
            except APIConnectionError:
                step.decision = "provider_connection"
                raise
            except Exception:
                step.decision = "model_error"
                raise
            if usage := reply.usage_metadata:
                rates = [
                    Decimal(str(rate)) if rate is not None else None
                    for rate in (
                        self.settings.llm_input_usd_per_million,
                        self.settings.llm_output_usd_per_million,
                    )
                ]
                step.usage = Usage.from_rates(usage["input_tokens"], usage["output_tokens"], *rates)
                self.model_tokens += usage["input_tokens"] + usage["output_tokens"]
        if self.settings.chat_limit_mode != "off" and self.settings.chat_max_model_tokens:
            record_limit(self.trace, self.settings, "model_token_budget",
                         not usage or self.model_tokens > self.settings.chat_max_model_tokens)
        self.checkpoint()
        return reply

    def begin_period(self, start, end):
        self.period_start = len(self.messages)
        self.periods.append(f"{start} – {end}")

    def plan(self, state):
        tools = []
        examples = {}
        options = state["options"]
        # A failed proposal needs a corrected action, not another optional inspection.
        if state["attempts"] and len(options) > 1 and "get_schema" in options:
            options = {k: v for k, v in options.items() if k != "get_schema"}
        # Both operations are required. On retry, narrow the join to matching IDs first.
        if state["attempts"] and options.keys() == {"filter_data", "join_datasets"}:
            options = {"filter_data": options["filter_data"]}
        for name, schema in options.items():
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
        if "aggregate_data" in examples and "export_data" in self.retryable:
            hint += " Tổng hợp trước. Chưa lọc, ghép tên hoặc xuất tệp ở bước này."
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
        if len(examples) == 1 and "get_schema" not in examples:
            name, args = next(iter(examples.items()))
            contract = f"Gọi duy nhất {name} với đối số {json.dumps(args)}. Không thêm khóa."
            if name == "search_documents":
                contract += (
                    " Backend đã chọn tài liệu và mục cần tìm. "
                    "Không truyền query, section hay bất kỳ tham số nào. Dùng đúng {}."
                )
            tools[0]["function"]["description"] += " " + contract
            # With only the join pending, IDs and the join key are already bound by the backend.
            if name == "join_datasets" or (state["attempts"] and name != "export_data"):
                messages = [
                    SystemMessage(content=("invalid_arguments. " if state["attempts"] else "") + contract),
                    HumanMessage(content="Gọi công cụ với đúng {}.") if not args else self.messages[1],
                ]
        try:
            reply = self.invoke(messages, tools)
        except APIStatusError as error:
            # A provider can reject a proposed tool before returning an AIMessage.
            # Replan once with the same authorized options, never replay a tool.
            if state["attempts"] or error.status_code != 400 or error.code != "tool_use_failed":
                raise
            return {"attempts": 1, "action": ""}
        with self.trace.step("pre_tool", kind="span") as step:
            step.executed = False
            step.attempt = state["attempts"] + 1
            calls = reply.tool_calls
            step.decision = "invalid_proposal"
            if not reply.invalid_tool_calls and len(calls) == 1:
                name = calls[0]["name"]
                step.tool = name if name in factory.REGISTRY or name == "finish" else "unknown"
                if name in options:
                    try:
                        args = options[name].model_validate(calls[0]["args"])
                    except ValidationError:
                        step.decision = "invalid_arguments"
                    else:
                        step.decision = "accepted"
                        return {"action": name, "args": args.model_dump()}
                elif (
                    name in factory.REGISTRY
                    and name not in self.retryable
                    and name not in state["options"]
                    and not (
                        "generate_chart" in options
                        and name in {"get_schema", "filter_data", "query_data"}
                    )
                    and not ("join_datasets" in options and name in {"filter_data", "query_data"})
                ):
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

    def answer(self, data, *, emit=None):
        facts = answer_facts(data)
        if facts is not None and emit is None:
            return self.write_verified_answer(facts)
        if facts is None:
            options = answer_options(data)
        elif "day_next_month" in facts:
            options = [f"Ngày {facts['day_next_month']} của tháng sau."]
        else:
            options = [f"Chênh lệch tồn kho là {facts['delta'].replace('.', ',')} đơn vị."]
        # The model may phrase the verified facts only within this closed vocabulary.
        instruction = SystemMessage(content=(
            "Đã hoàn tất. Trả lời bằng đúng một câu phù hợp trong danh sách, không thêm dữ liệu: "
            + json.dumps(options, ensure_ascii=False)
        ))
        messages = [instruction, HumanMessage(content="Chép đúng một câu trong danh sách.")]
        if emit is None:
            reply = self.invoke(messages, [])
        else:
            reply = self.invoke(
                messages, [], streamed_answer=lambda: self.stream_verified_options(messages, options, emit),
            )
        text = reply.content.strip() if isinstance(reply.content, str) else None
        reason = None
        if reply.tool_calls or reply.invalid_tool_calls:
            reason = "unexpected_tool_call"
        elif text is None:
            reason = "non_text_content"
        elif text not in options:
            reason = "outside_options"
        with self.trace.step("validate_answer", kind="span", metadata={"reason": reason}) as step:
            if reason is None:
                step.decision = "accepted"
                return text
            step.outcome = Outcome.FAILED
            step.decision = "fallback"
            return options[0]

    def stream_verified_options(self, messages, options, emit):
        prefix = ""
        reply = None
        with closing(factory.stream_answer(self.settings, messages)) as chunks:
            for chunk in chunks:
                if chunk.tool_call_chunks or not isinstance(chunk.content, str):
                    return AIMessage(content="")
                reply = chunk if reply is None else reply + chunk
                if not chunk.content:
                    continue
                prefix += chunk.content
                if not any(option.startswith(prefix) for option in options):
                    return AIMessage(content="")
                emit(chunk.content)
        return reply if reply is not None else AIMessage(content="")

    def write_verified_answer(self, facts):
        if "day_next_month" in facts:
            fact = f"Chốt kỳ vào ngày {facts['day_next_month']} của tháng sau."
            question = HumanMessage(content="Chốt kỳ vào ngày nào của tháng sau?")
            constraint = "Dùng đúng mẫu: Ngày D của tháng sau. Thay D bằng chữ số đã xác minh."
        else:
            question = HumanMessage(content="Chênh lệch tồn kho là bao nhiêu đơn vị? Trả số có dấu.")
            amount = facts["delta"].replace(".", ",")
            fact = f"Chênh lệch tồn kho đã xác minh là {amount} đơn vị."
            constraint = (
                "Ghi giá trị bằng chữ số, giữ nguyên dấu + hoặc - và cụm 'đơn vị'. "
                "Chỉ nêu chênh lệch, không nhắc lại SKU, kho hoặc kỳ."
            )
        prompt = SystemMessage(
            content=(
                "Trả lời bằng một câu tiếng Việt ngắn. Tự diễn đạt từ dữ kiện đã xác minh. "
                "Không thêm dữ kiện, nguồn, Markdown hoặc gọi công cụ. "
                f"{constraint} {fact}"
            )
        )
        messages = [prompt, question]
        for attempt in (1, 2):
            reply = self.invoke(messages, [])
            text = reply.content.strip() if isinstance(reply.content, str) else None
            reason = None
            if reply.tool_calls or reply.invalid_tool_calls:
                reason = "unexpected_tool_call"
            elif text is None:
                reason = "non_text_content"
            elif not matches_answer_facts(text, facts):
                reason = "unverified_facts"
            with self.trace.step(
                "validate_answer",
                kind="span",
                metadata={
                    "purpose": "verified_facts",
                    "reason": reason,
                },
            ) as step:
                step.attempt = attempt
                if reason is None:
                    step.decision = "accepted"
                    return text
                step.outcome = Outcome.FAILED
                step.decision = "retry" if attempt == 1 else "fallback"
            if attempt == 1:
                messages.append(
                    SystemMessage(
                        content=(
                            "Câu trước chưa được xác minh. Viết lại một câu theo đúng định dạng yêu cầu. "
                            f"{constraint} {fact}"
                        )
                    )
                )
        return UNVERIFIED_ANSWER
