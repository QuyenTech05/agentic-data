"""Load the synthetic fixtures through their owning departments’ upload endpoints."""

import json
from pathlib import Path

import httpx

from api.settings import Settings
from guardrails.datasets import OWNERS
from knowledge.ingestion import MIMES

FIXTURES = Path(__file__).resolve().parents[2] / "evals" / "evals" / "fixtures"


def upload_fixtures(client, role):
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    for key, entry in manifest.items():
        dataset = entry["dataset"]
        if OWNERS[dataset] != role or not (key == dataset or key in {"AC02-a", "AC02-b"}):
            continue
        name = entry["file"]
        mime = MIMES[Path(name).suffix]
        with (FIXTURES / name).open("rb") as file:
            result = (
                client.post(
                    "/uploads",
                    headers={"Idempotency-Key": f"demo-nov-2026-{key}"},
                    data={
                        "dataset_type": dataset,
                        "data_from": entry["data_from"],
                        "data_to": entry["data_to"],
                    },
                    files={"file": (name, file, mime)},
                )
                .raise_for_status()
                .json()
            )
        if set(result["pending_fields"]) - set(entry["approved_columns"]):
            raise SystemExit("Unexpected fixture columns")
        for field in result["pending_fields"]:
            result = (
                client.post(
                    f"/uploads/{result['document_id']}/reviews",
                    json={
                        "field": field,
                        "decision": "approve",
                        "file_hash": result["file_hash"],
                        "acknowledged": True,
                    },
                )
                .raise_for_status()
                .json()
            )
        if result["status"] != "PUBLISHED" and result["reason"] != "duplicate_document":
            raise SystemExit(f"{dataset} demo fixture status: {result['status']}")


def main():
    settings = Settings()
    if not settings.demo_password or not settings.demo_password.get_secret_value():
        raise SystemExit("Set DEMO_PASSWORD.")
    with httpx.Client(
        base_url=f"{settings.app_origin}/api/v1",
        headers={"X-Agentic-Request": "1", "Origin": settings.app_origin},
    ) as client:
        for role in sorted(set(OWNERS.values())):
            user = "hr-a" if role == "HR" else role.lower()
            client.post(
                "/login",
                json={
                    "email": f"{user}@example.test",
                    "password": settings.demo_password.get_secret_value(),
                },
            ).raise_for_status()
            try:
                upload_fixtures(client, role)
            finally:
                client.post("/logout").raise_for_status()


if __name__ == "__main__":
    main()
