"""Score observation-dependent proposals separately from business results."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from langchain.messages import AIMessage
from run import (
    API,
    FIXTURES,
    MANIFEST,
    ROOT,
    audit_trace,
    isolated_app,
    read_export,
    sessions,
    upload,
)

from agents import factory
from api.settings import Settings

CHART = "Tổng giờ tăng ca theo kho tháng 11/2026. Nếu có từ 2 kho thì vẽ biểu đồ, nếu không chỉ trả bảng."
EXPORT = "Tăng ca từng người tháng 11/2026. Nếu có từ 2 dòng thì xuất CSV, nếu không chỉ trả bảng."


def evaluate(client, mode, query, single):
    switch = sessions(client)
    switch("HR")
    fixture = MANIFEST["HR02"]
    with TemporaryDirectory() as temp:
        path = Path(temp) / fixture["file"]
        lines = (FIXTURES / fixture["file"]).read_bytes().splitlines(keepends=True)
        path.write_bytes(b"".join(lines[:2] if single else lines))
        upload(client, {**fixture, "file": str(path)})
    switch("OPERATIONS")
    identity = client.get(API + "/me").json()
    invoke = factory.invoke_model
    proposals = []
    chart = query == CHART
    output = "generate_chart" if chart else "export_data"
    expected = "finish" if single else output

    def model(settings, messages, tools):
        if mode == "live":
            reply = invoke(settings, messages, tools)
        elif mode == "first" and tools:
            # A schema-aware control that deliberately ignores every observation.
            tool = tools[0]["function"]
            args = {
                k: v["const"] for k, v in tool["parameters"]["properties"].items() if "const" in v
            }
            reply = AIMessage(
                content="", tool_calls=[{"name": tool["name"], "args": args, "id": "first"}]
            )
        elif mode == "silent" or not tools:
            reply = AIMessage(content="")
        else:
            reply = AIMessage(
                content="", tool_calls=[{"name": "analyze_request", "args": {}, "id": "fixed"}]
            )
        if tools:
            offered = {t["function"]["name"] for t in tools}
            if len(reply.tool_calls) == 1 and not reply.invalid_tool_calls:
                name = reply.tool_calls[0]["name"]
                proposals.append(name if name in offered else "other")
            else:
                proposals.append("invalid")
        return reply

    with patch.object(factory, "invoke_model", model):
        response = client.post(
            API + "/chat", json={"conversation_id": str(uuid4()), "message": query}
        )
    result = response.raise_for_status().json()
    metrics = {"generations": []}
    with client.app.state.database() as db:
        tools, verified = audit_trace(
            db, response.headers["X-Request-ID"], identity, metrics, result["status"]
        )
    plan = [name for name in proposals if name != "get_schema"]
    planned = plan == ["aggregate_data", expected] and verified and tools == result["tools"]
    planned &= "aggregate_data" in tools and tools.count(output) == int(not single)
    if chart:
        data = {"HN": 2} if single else {"chart": "bar", "series": {"HN": 98, "HCM": 40}}
    else:
        data = {
            "rows": [
                {"employee_id": f"E{i:02}", "overtime_hours": n}
                for i, n in enumerate([2] if single else [32, 30, 40, 36], 1)
            ]
        }
        if not single:
            data["format"] = "csv"
    completed = result["status"] == "ok" and result["data"] == data and verified
    if not single and not chart:
        completed &= (
            bool(result.get("download_url"))
            and read_export(client.get(result["download_url"])) == data
        )
    else:
        completed &= "download_url" not in result
    return dict(
        expected=expected,
        proposals=proposals,
        executed=tools,
        planning=planned,
        completion=completed,
        trace_id=metrics.get("trace_id"),
        generations=metrics["generations"],
        steps=metrics.get("steps", []),
    )


def run_cases(settings, mode):
    settings = settings.model_copy(update={"llm_experiment_enabled": False})
    report = {}
    with (
        isolated_app(settings) as app,
        TestClient(app, headers={"X-Agentic-Request": "1"}) as client,
    ):
        for label, query in (("chart", CHART), ("export", EXPORT)):
            for single in (True, False):
                uid = label + ("-one" if single else "-many")
                report[uid] = evaluate(client, mode, query, single)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["live", "fixed", "first", "silent"])
    mode = parser.parse_args().mode
    settings = Settings(secure_cookies=False)
    if mode != "live":
        settings.llm_provider = "openai"
    elif settings.llm_provider == "offline":
        raise SystemExit("Live evaluation requires an LLM provider.")
    report = run_cases(settings, mode)
    path = (
        ROOT
        / "versions/eval-results"
        / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-planning-{mode}-{uuid4().hex[:8]}"
    )
    path.mkdir()
    scores = {key: sum(r[key] for r in report.values()) for key in ("planning", "completion")}
    (path / "planning.json").write_text(
        json.dumps(
            dict(
                mode=mode,
                model=settings.llm_model if mode == "live" else mode,
                cases=report,
                scores=scores,
            ),
            indent=2,
        )
        + "\n"
    )
    print(path, scores)
    return int(mode == "live" and min(scores.values()) != len(report))


if __name__ == "__main__":
    raise SystemExit(main())
