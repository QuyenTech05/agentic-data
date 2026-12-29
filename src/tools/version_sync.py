"""Publish the reviewed synthetic MVP eval snapshot and initial prompt."""

import json
from hashlib import sha256
from pathlib import Path

import httpx

from api.settings import Settings
from tools.telemetry import cloud_client

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "versions/eval-datasets/mvp-v1"
PROMPT = ROOT / "versions/prompts/system/0.1.0"


def checked_cases():
    manifest = DATASET / "checksums.json"
    for name, checksum in json.loads(manifest.read_text()).items():
        if sha256((DATASET / name).read_bytes()).hexdigest() != checksum:
            raise ValueError(f"Snapshot checksum mismatch: {name}")
    cases = [
        json.loads(line)
        for line in (DATASET / "docs/examples/agent-cases.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip()
    ]
    if [case["id"] for case in cases] != [f"E{index:02}" for index in range(1, 91)]:
        raise ValueError("Unexpected case IDs")
    return cases, sha256(manifest.read_bytes()).hexdigest()


def sync_versions(client):
    cases, fingerprint = checked_cases()
    name = DATASET.name
    response = client.get(f"/api/public/v2/datasets/{name}")
    if response.status_code == 404:
        response = client.post(
            "/api/public/v2/datasets",
            json={
                "name": name,
                "description": "90 synthetic MVP cases",
                "metadata": {"snapshot_sha256": fingerprint},
            },
        )
    dataset = response.raise_for_status().json()
    if (dataset.get("metadata") or {}).get("snapshot_sha256") != fingerprint:
        raise ValueError("Cloud dataset snapshot does not match")
    for case in cases:
        item_id = f"{name}-{case['id']}"
        payload = {
            "datasetName": name,
            "id": item_id,
            "input": {key: case[key] for key in ("id", "query", "role", "clock") if key in case},
            "expectedOutput": {"status": case["expect"], "data": case["expected_data"]},
            "metadata": {"group": case["group"]},
        }
        response = client.get(f"/api/public/dataset-items/{item_id}")
        if response.status_code == 404:
            response = client.post("/api/public/dataset-items", json=payload)
        item = response.raise_for_status().json()
        if (
            item["input"] != payload["input"]
            or item.get("expectedOutput") != payload["expectedOutput"]
        ):
            raise ValueError(f"Cloud dataset item differs: {item_id}")
    template = (PROMPT / "system.md").read_text(encoding="utf-8")
    config = json.loads((PROMPT / "config.json").read_text())
    prompt_hash = sha256(json.dumps([template, config], sort_keys=True).encode()).hexdigest()
    label = f"snapshot-{prompt_hash[:16]}"
    response = client.get("/api/public/v2/prompts/agentic-data-system", params={"label": label})
    if response.status_code == 404:
        response = client.post(
            "/api/public/v2/prompts",
            json={
                "name": "agentic-data-system",
                "type": "text",
                "prompt": template,
                "labels": [label],
                "config": config,
            },
        )
    prompt = response.raise_for_status().json()
    if prompt.get("prompt") != template or prompt.get("config") != config:
        raise ValueError("Cloud prompt differs from snapshot")
    return {
        "dataset": {"name": name, "id": dataset["id"], "sha256": fingerprint},
        "prompt": {"name": prompt["name"], "version": prompt["version"], "sha256": prompt_hash},
    }


def main():
    settings = Settings()
    client = cloud_client(settings)
    if client is None:
        raise SystemExit("Set LANGFUSE_PROJECT_ID and LANGFUSE_SECRET_KEY.")
    # The Cloud REST API uses Basic auth, unlike its OTLP endpoint.
    client.auth = httpx.BasicAuth(
        settings.langfuse_project_id, settings.langfuse_secret_key.get_secret_value()
    )
    client.headers.pop("Authorization", None)
    try:
        with client:
            mapping = sync_versions(client)
    except (httpx.HTTPError, ValueError, KeyError) as error:
        response = getattr(error, "response", None)
        status = f" HTTP {response.status_code}" if response is not None else ""
        raise SystemExit(f"Langfuse sync incomplete ({type(error).__name__}){status}.") from None
    print(json.dumps(mapping, indent=2))


if __name__ == "__main__":
    main()
