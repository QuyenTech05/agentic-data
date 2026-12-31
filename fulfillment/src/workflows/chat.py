"""Coordinate authorized operations for one chat turn."""

import re

from agents import factory
from guardrails.analytics import authorize_request
from guardrails.policy import Denied, require_tool
from guardrails.react import model_schemas, observation
from tools.telemetry import Outcome
from workflows.react import InvalidProposal, Planner


class StaleSource(Exception):
    pass


def run_agent(
    settings, actor, docs, query, clock, previous, trace, search, checkpoint, mcp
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

    def call(name):
        require_tool(actor, name, factory.REGISTRY)

    def dispatch(name, args):
        call(name)
        with trace.step(name), trace.step(f"mcp.{name}", kind="span"):
            executed.append(name)
            value = mcp.call(actor, name, **args)
        with trace.step("post_tool", kind="span"):
            summary = observation(name, args, value)
        return value, summary

    def inspect(dataset):
        call("get_schema")
        schemas = model_schemas(docs(None, None, None), actor.role)
        if dataset is None:
            return list(schemas)
        if dataset != "all":
            if dataset not in schemas:
                raise Denied()
            schemas = {dataset: schemas[dataset]}
        return dispatch("get_schema", {"schemas": schemas})[1]

    planner = None
    if settings.llm_provider != "offline":
        using_history = continuation is not None or any(
            phrase in checked_query for phrase in ("tiếp tục", "vừa rồi", "bảng trên", "trước đó")
        )
        planner = Planner(settings, query, trace, lambda: checkpoint(using_history), inspect)

    def choose(actions):
        for name in actions:
            call(name)
        name, proposal = planner.choose(actions)
        value, summary = dispatch(name, {**actions[name], **proposal})
        if name == "get_schema":
            safe = model_schemas(docs(None, None, None), actor.role)
            summary = {key: safe[key] for key in summary if key in safe}
        planner.record(name, proposal, summary)
        return name, value

    def execute(name, **args):
        if not planner or name in {"get_current_datetime", "resolve_date_range"}:
            return dispatch(name, args)[0]
        return choose({name: args})[1]

    try:
        result = continuation or analyze(
            query,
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
        )
        if result["status"] != "ok":
            return result, executed
        data = result["data"]
        if "next_tool" in result:
            name = result["next_tool"]
            call(name)
            conditional = re.search(
                r"nếu (?:có )?(?:từ|ít nhất) (\d+) (?:nhóm|kho|dòng)", checked_query
            )
            count = len(data["rows"]) if name == "export_data" else len(data)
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
            result["answer"] = planner.answer(result["data"])
        return result, executed
    except InvalidProposal:
        return {"status": "invalid_tool_call"}, executed
    except Denied:
        return {"status": "forbidden"}, executed
