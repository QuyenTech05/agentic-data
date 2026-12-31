import json
import os
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError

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
