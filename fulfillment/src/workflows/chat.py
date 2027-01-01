"""Coordinate authorized operations for one chat turn."""

import re

from agents import factory
from guardrails.analytics import authorize_request
from guardrails.policy import Denied, require_tool
from guardrails.react import model_schemas, observation
from memory.chat import POLICY
from tools.schema_cache import schema_fields
from tools.telemetry import Outcome
from workflows.react import InvalidProposal, Planner


class StaleSource(Exception):
    pass


def run_agent(
    settings, actor, docs, query, clock, previous, trace, search, checkpoint, mcp, *,
    cache=None, reserve_analysis=None, select_model=None, emit_answer=None,
):
    from agents.analysis import analyze, discovery_tool, finish_output

    with trace.step("pre_agent", kind="span") as step:
        try:
            checked_query = authorize_request(query, actor.role, previous)
        except Denied:
            step.outcome = Outcome.DENIED
            trace.route("deny", reason="pre_agent_denied")
            if re.search(r"\b(?:xóa|xoá)\b", query.casefold()):
                return {
                    "status": "forbidden",
                    "answer": (
                        "Bạn không có quyền xóa tệp hoặc giao dịch qua chat. "
                        "Nếu bạn đã tải tệp lên, vào Tài liệu và chọn Gỡ để chuyển tệp vào Thùng rác."
                    ),
                }, []
            return {"status": "forbidden"}, []

    if re.fullmatch(r"(?:cột|trường) nào[.!?]?", checked_query):
        trace.route("clarify", reason="missing_dataset")
        return {"status": "insufficient_data", "answer": "Bạn muốn xem các cột của bảng nào?"}, []

    continuation = None
    instruction = " ".join(checked_query.split())
    if re.search(r"biểu đồ (?:hình |dạng )?(?:tròn|đường|miền|thanh|phân tán|pie|line)\b", instruction):
        trace.route("clarify", reason="unsupported_chart")
        return {
            "status": "unavailable",
            "answer": "Chưa hỗ trợ loại biểu đồ này. Hãy thử yêu cầu vẽ biểu đồ cột.",
        }, []

    if re.fullmatch(
        r"(?:(?:hãy |giúp tôi )?vẽ |tạo )?biểu đồ(?: cột)?(?: cho tôi| giúp tôi)?[.!?]*",
        instruction,
    ):
        data = (previous or {}).get("data", {})
        series = data.get("series", data)
        if (
            isinstance(series, dict)
            and series
            and ((previous or {}).get("grouped") or data.get("chart") == "bar")
            and all(type(value) in (int, float) for value in series.values())
        ):
            continuation = {
                "status": "ok", "data": data if "counts" in data else series,
                "uses_previous": True, "next_tool": "generate_chart",
            }
        else:
            trace.route("clarify", reason="missing_context")
            answer = "Bạn muốn vẽ chỉ số nào và so sánh theo nhóm hoặc thời gian nào?"
            if "hours_notice" in data:
                answer = (
                    f"Quy định vừa tra cứu yêu cầu báo trước {data['hours_notice']} giờ. "
                    "Bạn muốn vẽ chỉ số nào và so sánh theo nhóm nào?"
                )
            return {
                "status": "insufficient_data", "answer": answer,
                "pending_chart": True, "uses_previous": "hours_notice" in data,
            }, []
    resume_chart = (previous or {}).get("pending_chart") and not re.search(
        r"biểu đồ|xuất|hủy|huỷ|không vẽ|thay vào đó|đổi chủ đề", instruction
    )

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
                trace.route("clarify", reason="missing_context")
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
    grouped_result = None

    def call(name):
        require_tool(actor, name, factory.REGISTRY)

    def dispatch(name, args):
        nonlocal grouped_result
        with trace.step("authorize_tool", kind="span", metadata={"tool": name}) as step:
            step.executed = False
            try:
                call(name)
            except Denied:
                step.outcome = Outcome.DENIED
                raise
        with trace.step(name), trace.step(f"mcp.{name}", kind="span", metadata={"tool": name}):
            executed.append(name)
            value = mcp.call(actor, name, **args)
        with trace.step("post_tool", kind="span", metadata={"tool": name}) as step:
            try:
                summary = observation(name, args, value)
            except Denied:
                step.decision = "filtered_out"
                step.outcome = Outcome.DENIED
                raise
            step.decision = "accepted"
            if "row_count" in summary:
                step.result_count = summary["row_count"]
            elif "group_count" in summary:
                step.result_count = summary["group_count"]
        if name in {"aggregate_data", "query_data"} and args.get("group"):
            grouped_result = value
        return value, summary

    def schemas_for_model():
        call("get_schema")
        with trace.step("schema_catalog", kind="span"):
            documents = tuple(docs(None, None, None))
        return schema_fields(cache, trace, actor, POLICY, purpose="model", dataset=None,
                             period=None, documents=documents,
                             load=lambda: model_schemas(documents, actor.role))

    def display_schema(scope, dataset, documents):
        documents = tuple(documents)
        return schema_fields(cache, trace, actor, POLICY, purpose="display", dataset=dataset,
                             period=(scope.start, scope.end), documents=documents,
                             load=lambda: {dataset: [f for doc in documents for f in scope.fields(doc)]})

    def inspect(dataset):
        call("get_schema")
        schemas = schemas_for_model()
        if dataset is None:
            return list(schemas)
        if dataset != "all":
            if dataset not in schemas:
                raise Denied()
            schemas = {dataset: schemas[dataset]}
        return dispatch("get_schema", {"schemas": schemas})[1]

    planner = None
    discovery = None
    if (
        settings.llm_provider != "offline"
        and settings.discovery_routing_enabled
        and continuation is None
    ):
        discovery = discovery_tool(" ".join(checked_query.split()))
    if discovery:
        rules = {
            "get_schema": "schema_explicit", "list_datasets": "dataset_codes",
            "search_datasets_by_date": "explicit_period",
        }
        trace.route("discovery", intent=discovery, rule=rules[discovery], reason="rubric_match")
    elif continuation is not None:
        trace.route("continuation", reason="previous_result")
    else:
        trace.route("react", reason="offline" if settings.llm_provider == "offline" else "planner")
    if settings.llm_provider != "offline" and discovery is None:
        using_history = continuation is not None or any(
            phrase in checked_query for phrase in ("tiếp tục", "vừa rồi", "bảng trên", "trước đó")
        )
        deadline = reserve_analysis() if reserve_analysis else None
        model_settings = select_model() if select_model else settings
        planner = Planner(model_settings, query, trace, lambda: checkpoint(using_history), inspect,
                          deadline=deadline)

    def choose(actions):
        for name in actions:
            call(name)
        name, proposal = planner.choose(actions)
        value, summary = dispatch(name, {**actions[name], **proposal})
        if name == "get_schema":
            safe = schemas_for_model()
            summary = {key: safe[key] for key in summary if key in safe}
        planner.record(name, proposal, summary)
        return name, value

    def execute(name, **args):
        if not planner or name in {"get_current_datetime", "resolve_date_range"}:
            return dispatch(name, args)[0]
        return choose({name: args})[1]

    try:
        result = continuation or analyze(
            " ".join(query.split()) if discovery else query,
            actor.role,
            docs,
            clock,
            previous,
            call,
            search=search,
            execute=execute,
            defer_output=True,
            choose=choose if planner else None,
            begin_period=planner.begin_period if planner else None,
            display_schema=display_schema,
        )
        if result["status"] == "insufficient_data" and ("biểu đồ" in instruction or resume_chart):
            result["answer"] = (
                "Chưa có đủ số liệu được duyệt để vẽ biểu đồ. "
                "Bạn muốn kiểm tra chỉ số nào, trong kỳ nào?"
            )
        if result["status"] != "ok":
            return result, executed
        data = result["data"]
        # Only reuse a grouped tool result, never a mixture of independent metrics.
        if data is grouped_result and data and all(type(v) in (int, float) for v in data.values()):
            result["grouped"] = True
            if resume_chart and "next_tool" not in result:
                result["next_tool"] = "generate_chart"
        if "next_tool" in result:
            name = result["next_tool"]
            call(name)
            conditional = re.search(
                r"nếu (?:có )?(?:từ|ít nhất) (\d+) (?:nhóm|kho|dòng)", checked_query
            )
            count = len(data["rows"]) if name == "export_data" else len(data["series"] if "counts" in data else data)
            should_run = not conditional or count >= int(conditional[1])
            if planner:
                args = {"format": result["format"]} if name == "export_data" else {}
                action, params = planner.choose({name: args}, optional=bool(conditional))
                if (action == name) != should_run:
                    raise InvalidProposal()
                if "format" in params:
                    result["format"] = params["format"]
            if should_run:

                def output(tool, **payload):
                    value, summary = dispatch(tool, payload)
                    if planner:
                        planner.record(tool, params, summary)
                    return value

                finish_output(result, call, output)
            else:
                result.pop("next_tool")
                result.pop("format", None)
        if planner:
            emit = (lambda delta: emit_answer(result, delta)) if emit_answer else None
            result["answer"] = planner.answer(result["data"], emit=emit)
        return result, executed
    except InvalidProposal:
        return {"status": "invalid_tool_call"}, executed
    except Denied:
        return {"status": "forbidden"}, executed
