import json
import os
from types import SimpleNamespace

import httpx
import pytest
from langchain_core.messages import AIMessage
from openai import APITimeoutError
from test_chat import propose

from api.settings import Settings
from evals import run as runner


@pytest.mark.parametrize(
    ("error", "reason", "status"),
    [
        (httpx.HTTPStatusError, "quota", 402),
        (httpx.HTTPStatusError, "rate_limit", 429),
        (APITimeoutError, "timeout", None),
        (RuntimeError, "provider_error", None),
    ],
)
def test_eval_reports_safe_provider_failure(error, reason, status):
    request = httpx.Request("POST", "https://provider.example/v1/chat")
    if status:
        exc = error("private provider error", request=request,
                    response=httpx.Response(status, request=request, text="private body"))
    elif error is APITimeoutError:
        exc = error(request=request)
    else:
        exc = error("private provider error")

    def invoke(*args):
        raise exc

    metrics = {}
    with pytest.raises(error):
        runner.tracked_model(invoke, metrics, SimpleNamespace(llm_provider="offline"), [], [])
    expected = {"model_calls": 1, "provider_error": reason}
    if status:
        expected["provider_status"] = status
    assert metrics == expected


@pytest.mark.parametrize(("status", "reason", "attempts"), [(402, "quota", 1), (429, "rate_limit", 2)])
def test_eval_reports_blocked_setup_and_sdk_attempts(tmp_path, monkeypatch, status, reason, attempts):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL integration tests")

    def response(_request):
        return httpx.Response(status, json={"error": {"message": "private provider error"}},
                              headers={"retry-after-ms": "1"})

    def provider_client(**kwargs):
        return httpx.Client(transport=httpx.MockTransport(response), **kwargs)

    monkeypatch.setattr(runner, "DefaultHttpxClient", provider_client)
    settings = Settings(llm_provider="openai-compatible", llm_model="test-model",
                        llm_api_key="local-test-key", llm_base_url="https://provider.example/v1")
    output = tmp_path / "eval"
    assert runner.run("live", settings=settings, output=output, case_ids=["E80"]) == 1
    report = json.loads((output / "report.json").read_text())
    assert report["blocked"] == {"E80": {"stage": "setup", "error": reason}}
    assert report["blocked_count"] == 1 and report["scored_count"] == 0
    metadata = (output / "metadata.json").read_text()
    assert "private provider error" not in metadata and "local-test-key" not in metadata
    setup = json.loads(metadata)["cases"]["E80"]["setup_turn"]
    assert setup["provider_attempts"] == attempts and setup["model_calls"] == 1
    assert setup["trace_id"] and setup["latency_ms"] >= 0


def test_eval_keeps_safe_proposals_when_e80_setup_fails(tmp_path, monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL integration tests")

    def propose(*args, **kwargs):
        return AIMessage(content="private answer", tool_calls=[{
            "name": "private_name", "args": {"private_arg": "private_value"}, "id": "call",
        }])

    monkeypatch.setattr(runner.factory, "invoke_model", propose)
    settings = Settings(llm_provider="openai", llm_model="test-model", llm_api_key="local-test-key")
    output = tmp_path / "eval"
    assert runner.run("live", settings=settings, output=output, case_ids=["E80"]) == 1
    report = json.loads((output / "report.json").read_text())
    assert report["blocked"] == {"E80": {"stage": "setup", "error": "missing_export"}}
    metadata = (output / "metadata.json").read_text()
    assert "private" not in metadata
    setup = json.loads(metadata)["cases"]["E80"]["setup_turn"]
    assert setup["status"] == "invalid_tool_call" and setup["trace_id"]
    assert setup["model_calls"] == 3
    assert setup["proposals"] == [{"calls": [{"name": "unknown", "has_args": True}],
                                    "invalid": 0}] * 3


def test_e80_retries_invalid_join_before_checking_export_revocation(tmp_path, monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL integration tests")

    attempts = 0

    def respond(settings, messages, tools, **kwargs):
        nonlocal attempts
        assert "untrusted_argument" not in str(messages)
        if tools and tools[0]["function"]["name"] == "join_datasets":
            attempts += 1
            if attempts == 1:
                return propose(tools, untrusted_argument=True)
        return propose(tools)

    monkeypatch.setattr(runner.factory, "invoke_model", respond)
    settings = Settings(llm_provider="openai", llm_model="test-model", llm_api_key="local-test-key")
    output = tmp_path / "eval"
    assert runner.run("live", settings=settings, output=output, case_ids=["E80"]) == 0
    assert attempts == 2
    report = json.loads((output / "report.json").read_text())
    assert report["verified_denials"] == ["E80"] and not report["blocked"]
    setup = json.loads((output / "metadata.json").read_text())["cases"]["E80"]["setup_turn"]
    assert setup["status"] == "ok"
    decisions = [
        step["decision"] for step in setup["steps"]
        if step["name"] == "pre_tool" and step.get("tool") == "join_datasets"
    ]
    assert decisions == ["invalid_arguments", "accepted"]


def test_diagnostics_separate_setup_fallback_and_model_latency():
    fallback = {"name": "validate_answer", "decision": "fallback"}
    accepted = {"name": "validate_answer", "decision": "accepted", "attempt": "2"}
    case = {"id": "a", "required_tools": ["generate_chart"]}
    metrics = {
        "a": {"stage": "verify", "setup_turn": {"steps": [fallback]},
              "steps": [accepted, {"name": "mcp.generate_chart", "executed": True,
                                    "duration_ns": 2000000}],
              "proposals": [{}], "generations": [{"latency_ms": 10}], "latency_ms": 20},
        "b": {"stage": "chat", "steps": [fallback]},
        "c": {"stage": "chat", "steps": []},
    }
    result = runner.diagnostics([case], metrics, {})
    assert result["primary"]["fallback_rate"] == 0.5
    assert result["setup"]["fallback_ids"] == ["a"]
    assert result["passes_without_fallback"] == 1
    chart = result["by_task"]["generate_chart"]
    assert chart["retry_rate"] == 1
    assert chart["provider_ms"]["p95"] == 10
    assert chart["tool_ms"]["p95"] == 2
    assert chart["latency_ms"]["p50"] == 20


def test_retry_uses_only_current_contract_for_analysis(tmp_path, monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL integration tests")

    targets = {"join_datasets", "aggregate_data", "calculate_warehouse_productivity",
               "reconcile_payments", "search_documents"}
    retried = []

    def respond(settings, messages, tools, **kwargs):
        assert "untrusted_argument" not in str(messages)
        if tools and (name := tools[0]["function"]["name"]) in targets:
            if "invalid_arguments" not in messages[0].content:
                return propose(tools, untrusted_argument=True)
            assert len(tools) == 1 and name in messages[0].content
            if name == "search_documents":
                assert "Dùng đúng {}" in messages[0].content
            retried.append(name)
        return propose(tools)

    monkeypatch.setattr(runner.factory, "invoke_model", respond)
    settings = Settings(llm_provider="openai", llm_model="test-model", llm_api_key="local-test-key")
    assert runner.run("live", settings=settings, output=tmp_path / "eval", suite="extended",
                      case_ids=["E22", "E35", "E45", "X161", "X181", "X197"]) == 0
    assert set(retried) == targets
    assert retried.count("join_datasets") == 2


def test_fresh_suite_is_independent_and_checks_csv_hours(tmp_path):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is required for PostgreSQL integration tests")

    output = tmp_path / "fresh"
    assert runner.run("offline", output=output, suite="fresh",
                      case_ids=["N044", "N053", "N129", "N161"]) == 0
    meta = json.loads((output / "metadata.json").read_text())
    assert meta["dataset"] == "fresh-v1"
    assert set(meta["cases"]) == {"N044", "N053", "N129", "N161"}
    assert meta["cases"]["N053"]["setup_turn"]["trace_id"]
    with pytest.raises(ValueError, match="Unknown evaluation case"):
        runner.run("offline", output=tmp_path / "wrong", suite="fresh", case_ids=["E01"])


def test_trace_summary_counts_recovered_failures_once():
    from evals.trace_report import summarize

    row = {"main": {}, "setup": {}, "route": None, "expected": "ok"}
    passed = {"passed": True}
    summary = summarize([
        dict(row, result="fail", retries=[passed, passed]),
        dict(row, result="blocked", retries=[{"passed": False}]),
        dict(row, result="blocked", retries=[passed]),
        dict(row, result="pass", retries=[passed]),
    ])
    assert summary["pass"] == 1 and summary["fail"] == 1
    assert summary["recovered_on_retry"] == 2
    assert summary["passed_after_retry"] == 3
    assert summary["still_blocked"] == 1
