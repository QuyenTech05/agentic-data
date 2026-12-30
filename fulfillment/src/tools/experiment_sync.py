"""Explicit upload of sanitized eval metadata, never questions or results."""

import argparse
import json
import re
from hashlib import sha256

import httpx

from api.settings import Settings
from tools.telemetry import cloud_client, otlp_attr
from tools.version_sync import PROMPT, ROOT, checked_cases, sync_versions


def batches(metadata, report, project, versions):
    name = metadata["run_id"]
    if not re.fullmatch(r"\d{8}T\d{6}Z-(offline|live)-[0-9a-f]{8}", name):
        raise ValueError("invalid_run")
    dataset = versions["dataset"]["id"]
    key = json.dumps(["langfuse-experiment-v1", project, dataset, name], separators=(",", ":"))
    experiment = sha256(key.encode()).hexdigest()[:16]
    spans = []
    scores = []
    for n in range(1, 91):
        case = f"E{n:02d}"
        item = metadata["cases"][case]
        trace = item["trace_id"]
        root = item["root_span_id"]
        if not re.fullmatch("[0-9a-f]{32}", trace) or not re.fullmatch("[0-9a-f]{16}", root):
            raise ValueError("invalid_trace")
        attrs = {
            "langfuse.trace.name": "chat",
            "langfuse.observation.type": "span",
            "langfuse.experiment.id": experiment,
            "langfuse.experiment.name": name,
            "langfuse.experiment.dataset.id": dataset,
            "langfuse.experiment.item.id": f"mvp-v1-{case}",
            "langfuse.experiment.item.root_observation_id": root,
            "langfuse.observation.metadata.prompt_version": int(versions["prompt"]["version"]),
        }
        spans.append(
            dict(
                traceId=trace,
                spanId=root,
                name="chat",
                kind=1,
                startTimeUnixNano=str(int(item["start_ns"])),
                endTimeUnixNano=str(int(item["end_ns"])),
                attributes=[otlp_attr(k, v) for k, v in attrs.items()],
            )
        )
        scores.append(
            dict(
                id=f"{name}-{case}",
                traceId=trace,
                name="mvp_pass",
                dataType="BOOLEAN",
                value=int(case not in report["failures"]),
            )
        )
    return {"resourceSpans": [{"scopeSpans": [{"spans": spans}]}]}, scores


def sync(run):
    settings = Settings()
    client = cloud_client(settings)
    if not client:
        raise SystemExit("Configure Langfuse Cloud first.")
    path = ROOT / "versions/eval-results" / run
    if path.name != run or path.resolve().parent != (ROOT / "versions/eval-results").resolve():
        raise ValueError("invalid_path")
    metadata = json.loads((path / "metadata.json").read_text())
    report = json.loads((path / "report.json").read_text())
    if (
        metadata["run_id"] != run
        or checked_cases()[1] != metadata["dataset_sha256"]
        or sha256((PROMPT / "system.md").read_bytes()).hexdigest() != metadata["prompt_sha256"]
    ):
        raise ValueError("snapshot_mismatch")
    receipt = path / "cloud.json"
    if receipt.exists():
        raise SystemExit("Check existing submission receipt before retrying.")
    with (
        client,
        httpx.Client(
            base_url=settings.langfuse_base_url,
            auth=(settings.langfuse_project_id, settings.langfuse_secret_key.get_secret_value()),
        ) as api,
    ):
        versions = sync_versions(api)
        spans, scores = batches(metadata, report, settings.langfuse_project_id, versions)
        response = client.post("/api/public/otel/v1/traces", json=spans).raise_for_status()
        if response.content and int(
            response.json().get("partialSuccess", {}).get("rejectedSpans", 0)
        ):
            raise ValueError("trace_rejected")
        response = api.post("/api/public/scores", json=scores).raise_for_status()
        state = "partial" if response.status_code == 207 else "submitted"
        receipt.write_text(
            json.dumps({"state": state, "versions": versions, "run_id": run}, indent=2)
        )
        metadata["cloud"] = state
        (path / "metadata.json").write_text(json.dumps(metadata, indent=2))
        if state == "partial":
            raise SystemExit("Partial acceptance. Inspect Langfuse before retrying.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    sync(parser.parse_args().run)
