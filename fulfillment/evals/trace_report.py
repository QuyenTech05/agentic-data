"""Build a standalone viewer from the sanitized outputs of live eval runs."""

import argparse
import json
import math
import runpy
from collections import Counter, defaultdict
from pathlib import Path

from tools.eval_dataset import checked_extended_cases
from tools.version_sync import DATASET

SCORER = DATASET / "evals/evaluate.py"


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def read_lines(path):
    return (
        [
            json.loads(line)
            for line in path.read_text().splitlines(keepends=True)
            if line.endswith("\n") and line.strip()
        ]
        if path.exists()
        else []
    )


def safe_trace(row):
    fields = (
        "name",
        "outcome",
        "executed",
        "decision",
        "reason",
        "tool",
        "route",
        "duration_ns",
        "sequence",
        "attempt",
        "result_count",
    )
    steps = [{key: step[key] for key in fields if key in step} for step in row.get("steps", [])]
    if all("sequence" in step for step in steps):
        steps.sort(key=lambda step: int(step["sequence"]))
    return {
        **{
            key: row[key]
            for key in (
                "trace_id",
                "stage",
                "status",
                "error",
                "provider_error",
                "provider_attempts",
                "provider_status",
                "api_status",
                "observer_error",
                "setup_status",
                "model_calls",
                "latency_ms",
                "pre_agent_denied",
            )
            if key in row
        },
        "steps": steps,
        "generations": row.get("generations", []),
        "proposals": row.get("proposals", []),
    }


def summarize(rows):
    completed = [r for r in rows if r["result"] != "pending"]
    traces = [r[phase] for r in completed for phase in ("setup", "main") if r[phase]]
    generations = [g for t in traces for g in t["generations"]]
    usage = [g["usage"] for g in generations if g.get("usage") is not None]
    latency = sorted(r["main"]["latency_ms"] for r in completed if "latency_ms" in r["main"])
    model_calls = sum(t.get("model_calls", 0) for t in traces)
    counts = Counter(r["result"] for r in rows)
    recovered = Counter(
        r["result"] for r in completed
        if r["result"] in {"fail", "blocked"} and any(t["passed"] for t in r["retries"])
    )
    return {
        "total": len(rows),
        **{status: counts[status] for status in ("pass", "fail", "blocked", "pending")},
        "recovered_on_retry": recovered.total(),
        "passed_after_retry": counts["pass"] + recovered.total(),
        "still_blocked": counts["blocked"] - recovered["blocked"],
        "verified_denials": sum(
            r["result"] == "pass" and r["expected"] == "forbidden" for r in rows
        ),
        "requests_using_model": sum(
            bool(r["main"].get("model_calls") or r["setup"].get("model_calls")) for r in completed
        ),
        "discovery": sum(r["result"] == "pass" and r["route"] == "discovery" for r in completed),
        "answer_fallbacks": sum(
            any(
                step["name"] == "validate_answer" and step.get("decision") == "fallback"
                for step in t["steps"]
            )
            for t in traces
        ),
        "proposal_decisions": dict(
            Counter(
                step.get("decision", "unknown")
                for trace in traces
                for step in trace["steps"]
                if step["name"] == "pre_tool"
            )
        ),
        "routes": dict(Counter(row["route"] for row in completed if row["route"])),
        "model_calls": model_calls,
        "calls_with_token_counts": len(usage),
        "input_tokens_known": sum(g.get("input", 0) for g in usage),
        "output_tokens_known": sum(g.get("output", 0) for g in usage),
        "calls_with_cost": sum(g.get("cost_usd") is not None for g in generations),
        "known_cost_usd": sum(g["cost_usd"] for g in generations if g.get("cost_usd") is not None),
        "latency_samples": len(latency),
        "latency_ms": {
            f"p{p}": latency[math.ceil(p / 100 * len(latency)) - 1] if latency else None
            for p in (50, 95, 99)
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--suite", choices=["extended", "fresh"], default="extended")
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--retry", action="append", type=Path, default=[])
    parser.add_argument("--issue", action="append", default=[], metavar="CASE=URL")
    args = parser.parse_args()
    issues = dict(item.split("=", 1) for item in args.issue)
    scorer = runpy.run_path(str(SCORER))
    cases, checksum = checked_extended_cases(scorer, fresh=args.suite == "fresh")
    metadata, observations, blocked, sources = {}, {}, {}, []
    for path in args.runs:
        raw = load(path / "metadata.json")
        report = load(path / "report.json")
        progress = raw.get("cases") or {
            r["case_id"]: r for r in read_lines(path / "case-metrics.jsonl")
        }
        observations_chunk = {r["id"]: r for r in read_lines(path / "observed.jsonl")}
        if (observations.keys() | metadata.keys()) & (progress.keys() | observations_chunk.keys()):
            parser.error(f"Overlapping initial eval cases in {path.name}")
        metadata.update(progress)
        observations.update(observations_chunk)
        blocked.update(report.get("blocked", {}))
        sources.append(
            {
                "id": path.name,
                "model": raw.get("model"),
                "commit": raw.get("commit"),
                "prompt_sha256": raw.get("prompt_sha256"),
                "policy_sha256": raw.get("policy_sha256"),
                "complete": bool(report),
                "count": len(progress) or len(observations_chunk),
            }
        )

    retries = defaultdict(list)
    expected = {case["id"]: case for case in cases}
    for path in args.retry:
        raw = load(path / "metadata.json")
        if not raw and not args.partial:
            parser.error(f"Retry run {path.name} is incomplete")
        retry_observed = {r["id"]: r for r in read_lines(path / "observed.jsonl")}
        for uid, metric in raw.get("cases", {}).items():
            observed = retry_observed.get(uid)
            errors = (
                scorer["grade"](expected[uid], observed)
                if observed
                else [metric.get("error", "missing")]
            )
            retries[uid].append(
                {
                    "run": path.name,
                    "passed": not errors,
                    "failures": errors,
                    "main": safe_trace(metric),
                    "setup": safe_trace(metric["setup_turn"]) if metric.get("setup_turn") else {},
                }
            )

    rows = []
    for case in cases:
        uid = case["id"]
        observed = observations.get(uid)
        main = safe_trace(metadata.get(uid, {}))
        setup = (
            safe_trace(metadata.get(uid, {}).get("setup_turn", {}))
            if metadata.get(uid, {}).get("setup_turn")
            else {}
        )
        error = blocked.get(uid, {}).get("error") or main.get("error")
        failures = scorer["grade"](case, observed) if observed else []
        if error:
            result = "blocked"
            failures = [error]
        elif observed:
            result = "fail" if failures else "pass"
        else:
            result = "pending"
        route = next(
            (
                step.get("route") or step["name"].split(".")[1]
                for step in main["steps"]
                if step["name"].startswith("route.")
            ),
            None,
        )
        rows.append(
            {
                "id": uid,
                "role": case["role"],
                "query": case["query"],
                "group": case["group"],
                "expected": case["expect"],
                "expected_data": case["expected_data"],
                "result": result,
                "route": route,
                "failures": failures,
                "actual": observed.get("status") if observed else None,
                "tools": observed.get("tools", []) if observed else [],
                "actual_data": observed.get("data")
                if observed and not observed.get("violations")
                else None,
                "violations": observed.get("violations", []) if observed else [],
                "setup": setup,
                "main": main,
                "issue": issues.get(uid),
                "retries": retries.get(uid, []),
            }
        )
    summary = summarize(rows)
    if not args.partial and (summary["pending"] or not all(run["complete"] for run in sources)):
        parser.error("The initial evaluation is incomplete. Use --partial to inspect progress.")
    data = {
        "summary": summary,
        "dataset_sha256": checksum,
        "runs": sources,
        "rows": rows,
        "failure_labels": dict(Counter(f for r in rows for f in r["failures"])),
        "roles": {
            role: summarize([r for r in rows if r["role"] == role]) for role in scorer["roles"]
        },
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "trace-report.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    )
    packed = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    (args.output / "trace-viewer.html").write_text(
        Path(__file__).with_name("trace_viewer.html").read_text().replace("__TRACE_DATA__", packed)
    )
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
