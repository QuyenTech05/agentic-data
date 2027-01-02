"""Evaluate chart payloads, conditional execution and refusals via the chat API."""

import argparse
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from agents import factory
from api.settings import Settings
from evals import run

CASES = run.ROOT / "versions/eval-datasets/charts-v1/cases.jsonl"
CLOCK = datetime.fromisoformat("2026-12-15T09:00:00+07:00")


def grade(case, result, metrics, tools, audited, aliases):
    errors = []
    expected = case["data"]
    chart = expected if "chart" in expected else None
    if result["status"] != case["status"]:
        errors.append("status")
    if result["data"] != expected:
        errors.append("data")
    if result.get("chart") != chart or result.get("download_url"):
        errors.append("artifact")
    if not audited or tools != result["tools"]:
        errors.append("audit")
    calls = [s for s in metrics["steps"] if s["name"] == "mcp.generate_chart"]
    if (
        len(calls) != int(bool(chart))
        or tools.count("generate_chart") != len(calls)
        or any(s["outcome"] != "ok" for s in calls)
    ):
        errors.append("chart_tool")
    sources = [aliases.get(s["document_id"]) for s in result["sources"]]
    if sorted(sources, key=str) != sorted(case["documents"] if expected else []):
        errors.append("source")
    if case["status"] == "forbidden" and (result["citations"] or tools):
        errors.append("forbidden_output")
    return errors


def evaluate(client, case, metrics):
    conversation = str(uuid4())
    setup = {"previous_user": case["previous"]} if "previous" in case else {}
    aliases = run.prepare(client, case["role"], case["documents"], setup, conversation, metrics)
    identity = client.get(run.API + "/me").raise_for_status().json()
    invoke = factory.invoke_model

    def tracked(*args):
        return run.tracked_model(invoke, metrics, *args)

    with patch.object(factory, "invoke_model", tracked):
        response = run.traced_chat(client, conversation, case["query"], metrics)
    result = response.json()
    with client.app.state.database() as db:
        tools, audited = run.audit_trace(
            db, response.headers["X-Request-ID"], identity, metrics, result["status"]
        )
    metrics["status"] = result["status"]
    metrics["tools"] = tools
    errors = grade(case, result, metrics, tools, audited, aliases)
    if not errors or case["status"] == "ok":
        metrics["chart"] = result.get("chart")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["offline", "live"])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", action="append", dest="ids")
    args = parser.parse_args()
    settings = Settings(
        secure_cookies=False, llm_experiment_enabled=False, s3_access_key=None, s3_secret_key=None
    )
    if args.mode == "offline":
        settings.llm_provider = "offline"
    else:
        factory.chat_model(settings)
    cases = [json.loads(line) for line in CASES.read_text().splitlines()]
    if args.ids:
        if not set(args.ids) <= {c["id"] for c in cases}:
            parser.error("Unknown chart case")
        cases = [c for c in cases if c["id"] in args.ids]
    args.output.mkdir(parents=True)
    failed = False
    with (
        run.isolated_app(settings) as app,
        TestClient(app, headers={"X-Agentic-Request": "1"}) as client,
        (args.output / "charts.jsonl").open("w") as stream,
        patch("api.chat.now", return_value=CLOCK),
    ):
        for case in cases:
            metrics = dict(
                id=case["id"],
                mode=args.mode,
                generations=[],
                model=settings.llm_model if args.mode == "live" else None,
                started=datetime.now(UTC).isoformat(),
                dataset=sha256(CASES.read_bytes()).hexdigest(),
            )
            try:
                errors = evaluate(client, case, metrics)
            except Exception as exc:
                errors = [type(exc).__name__]
                metrics["result"] = "blocked"
            else:
                metrics["result"] = "fail" if errors else "pass"
            failed |= bool(errors)
            metrics["errors"] = errors
            print(json.dumps(metrics, ensure_ascii=False), file=stream, flush=True)
            print(case["id"], metrics["result"], errors, flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
