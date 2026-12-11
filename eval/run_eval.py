"""Evaluate the supported deterministic question grammar on synthetic cases."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.metrics import METRICS
from app.query.parse_question import parse_question


def synthetic_cases():
    for metric, aliases in METRICS.items():
        for scope, phrase in (("consolidated", "hợp nhất"), ("separate", "riêng lẻ")):
            for year in range(2016, 2026):
                yield {
                    "question": f"{aliases[0]} {phrase} của ABC năm {year}",
                    "expected": {"ticker": "ABC", "period": year, "scope": scope, "metric": metric},
                }


def evaluate(cases):
    failures = []
    total = 0
    for case in cases:
        total += 1
        try:
            actual = parse_question(case["question"]).model_dump()
        except ValueError as exc:
            actual = {"error": str(exc)}
        if actual != case["expected"]:
            failures.append({**case, "actual": actual})
    return {"scope": "synthetic template parsing; no database, LLM, financial reports or SQL execution", "total": total, "correct": total - len(failures), "failures": failures}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("runs"))
    args = parser.parse_args()
    report = evaluate(synthetic_cases())
    args.output_dir.mkdir(parents=True, exist_ok=True)
    filename = datetime.now(timezone.utc).strftime("eval-%Y%m%dT%H%M%S") + "-" + uuid4().hex + ".json"  # noqa: UP017
    path = args.output_dir / filename
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"total": report["total"], "correct": report["correct"], "scope": report["scope"], "report": str(path)}, ensure_ascii=False))
    return int(bool(report["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
