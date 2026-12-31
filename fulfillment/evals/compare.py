"""Compare routing configurations or explicitly configured models on synthetic cases."""

import argparse
import json
import math
from collections import Counter
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from planning import run_cases
from run import (
    API,
    ROOT,
    Settings,
    audit_trace,
    checked_cases,
    isolated_app,
    prepare,
    run,
    traced_chat,
)


def percentiles(values):
    ordered = sorted(values)
    return {
        f"p{p}": ordered[math.ceil(p / 100 * len(ordered)) - 1] if ordered else None
        for p in (50, 95, 99)
    }


def latencies_and_usage(rows):
    timings = [row["latency_ms"] for row in rows if "latency_ms" in row]
    generations = [call for row in rows for call in row.get("generations", [])]
    model_calls = sum(row.get("model_calls", 0) for row in rows)
    usage = [call["usage"] for call in generations if call.get("usage") is not None]
    costs = [call["cost_usd"] for call in generations if call.get("cost_usd") is not None]
    return {
        "samples": len(timings),
        "latency_ms": percentiles(timings),
        "model_calls": model_calls,
        "input_tokens_known": sum(x.get("input", 0) for x in usage),
        "output_tokens_known": sum(x.get("output", 0) for x in usage),
        "calls_with_usage": len(usage),
        "cost_usd_known": sum(costs),
        "calls_with_cost": len(costs),
        "fallbacks": sum(
            any(step.get("decision") == "fallback" for step in row.get("steps", [])) for row in rows
        ),
        "cache": dict(
            Counter(
                step.get("decision", "unknown")
                for row in rows
                for step in row.get("steps", [])
                if step["name"] == "schema_cache"
            )
        ),
    }


def summarize(metadata, report, cases):
    rows = metadata["cases"]
    conclusive = [
        row
        for uid, row in rows.items()
        if uid not in report["failures"] and row.get("status") == "ok"
    ]
    successful = latencies_and_usage(conclusive)
    known_cost = successful["calls_with_cost"] == successful["model_calls"]
    return {
        "run": metadata["run_id"],
        "cases": len(rows),
        "passed": report["selected_case_passes"],
        "blocked": report["blocked_count"],
        "critical": report["critical_ids"],
        "primary": latencies_and_usage(
            [row for row in rows.values() if row.get("stage") != "setup"]
        ),
        "setup": latencies_and_usage(
            [row["setup_turn"] for row in rows.values() if "setup_turn" in row]
        ),
        "successful": successful,
        "cost_usd_per_success": (
            successful["cost_usd_known"] / len(conclusive) if known_cost and conclusive else None
        ),
        "roles": {
            role: latencies_and_usage(
                [
                    row
                    for uid, row in rows.items()
                    if cases[uid]["role"] == role and row.get("stage") != "setup"
                ]
            )
            for role in sorted({cases[uid]["role"] for uid in rows})
        },
    }


def is_discovery(row):
    return (
        row.get("status") == "ok"
        and not row.get("model_calls")
        and any(step.get("route") == "discovery" for step in row.get("steps", []))
    )


def pair(arms, cases):
    result = Counter()
    differences = []
    matched = {"A": [], "B": []}
    for uid, a in arms["A"][0]["cases"].items():
        b = arms["B"][0]["cases"][uid]
        if "error" in a or "error" in b:
            result["blocked"] += 1
            continue
        if is_discovery(a) or is_discovery(b) or not (a.get("model_calls") or b.get("model_calls")):
            result["no_model_comparison"] += 1
            continue
        issues = [arms[arm][1]["failures"].get(uid, []) for arm in ("A", "B")]
        outcome = (
            "both_wrong"
            if issues[0] and issues[1]
            else "only_b"
            if issues[0]
            else "only_a"
            if issues[1]
            else "both_correct"
        )
        result[outcome] += 1
        if (
            outcome == "both_correct"
            and a.get("status") == b.get("status") == "ok"
            and a.get("model_calls")
            and b.get("model_calls")
        ):
            matched["A"].append(a)
            matched["B"].append(b)
        if any(issues):
            differences.append(
                {
                    "case": uid,
                    "role": cases[uid]["role"],
                    "group": cases[uid]["group"],
                    "outcome": outcome,
                    "a": issues[0],
                    "b": issues[1],
                }
            )
    return (
        dict(result),
        differences,
        {arm: latencies_and_usage(rows) for arm, rows in matched.items()},
    )


def probe_schema(settings, case, repetitions):
    rows = []
    with (
        isolated_app(settings) as app,
        TestClient(app, headers={"X-Agentic-Request": "1"}) as client,
        patch("api.chat.now", return_value=datetime.fromisoformat(case["clock"])),
    ):
        prepare(client, case["role"], case["documents"], {}, str(uuid4()))
        identity = client.get(API + "/me").raise_for_status().json()
        for _ in range(repetitions + 1):
            metrics = {"generations": []}
            response = traced_chat(client, str(uuid4()), case["query"], metrics)
            raw = response.json()
            metrics["status"] = raw["status"]
            with app.state.database() as db:
                tools, verified = audit_trace(
                    db, response.headers["X-Request-ID"], identity, metrics, raw["status"]
                )
            if not (
                verified
                and is_discovery(metrics)
                and tools == case["required_tools"]
                and raw["data"] == case["expected_data"]
            ):
                raise RuntimeError("schema_probe_mismatch")
            rows.append(metrics)
    return {"cold": latencies_and_usage(rows[:1]), "warm": latencies_and_usage(rows[1:])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["routing", "ab"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--case", action="append", dest="cases")
    parser.add_argument("--warm-schema-requests", type=int, default=0)
    parser.add_argument("--model-b")
    parser.add_argument("--b-input-rate", type=float)
    parser.add_argument("--b-output-rate", type=float)
    parser.add_argument("--min-pairs", type=int)
    parser.add_argument("--max-net-loss", type=int)
    parser.add_argument(
        "--min-improvement", type=float, help="Fractional improvement between 0 and 1."
    )
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive.")
    if args.warm_schema_requests < 0 or (args.mode == "ab" and args.warm_schema_requests):
        parser.error("--warm-schema-requests applies to routing only and cannot be negative.")
    if args.mode == "ab" and (
        not args.model_b
        or not args.min_pairs
        or args.min_pairs < 1
        or args.max_net_loss is None
        or args.max_net_loss < 0
        or args.min_improvement is None
        or not 0 < args.min_improvement < 1
    ):
        parser.error(
            "A/B requires --model-b and valid --min-pairs, --max-net-loss and --min-improvement."
        )
    settings = Settings(chat_limit_mode="off", secure_cookies=False)
    if settings.llm_provider == "offline":
        parser.error("Configure the live evaluation provider.")
    if args.mode == "ab" and args.model_b == settings.llm_model:
        parser.error("Select a different model B.")
    cases = {case["id"]: case for case in checked_cases()[0]}
    if args.cases and not set(args.cases) <= cases.keys():
        parser.error("Unknown case.")
    changes = (
        {
            "baseline": {"discovery_routing_enabled": False, "schema_cache_ttl_seconds": 0},
            "routing": {"discovery_routing_enabled": True, "schema_cache_ttl_seconds": 0},
            "cache60": {"discovery_routing_enabled": True, "schema_cache_ttl_seconds": 60},
            "cache120": {"discovery_routing_enabled": True, "schema_cache_ttl_seconds": 120},
        }
        if args.mode == "routing"
        else {
            "A": {},
            "B": {
                "llm_model": args.model_b,
                "llm_input_usd_per_million": args.b_input_rate,
                "llm_output_usd_per_million": args.b_output_rate,
            },
        }
    )
    path = (
        ROOT
        / "versions/eval-results"
        / f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{args.mode}-{uuid4().hex[:8]}"
    )
    path.mkdir()
    plan = {key: value for key, value in vars(args).items() if value is not None}
    (path / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    rounds, pairs = [], Counter()
    for index in range(args.repeats):
        arms, planning, schema = {}, {}, {}
        for arm in changes if index % 2 == 0 else reversed(changes):
            output = path / f"{index + 1}-{arm}"
            arm_settings = settings.model_copy(update=changes[arm])
            run("live", settings=arm_settings, output=output, case_ids=args.cases)
            arms[arm] = tuple(
                json.loads((output / name).read_text()) for name in ("metadata.json", "report.json")
            )
            if args.warm_schema_requests and arm != "baseline":
                schema[arm] = probe_schema(arm_settings, cases["E19"], args.warm_schema_requests)
            if args.mode == "ab" and not args.cases:
                try:
                    planning[arm] = run_cases(arm_settings, "live")
                except Exception as error:
                    planning[arm] = {"blocked": type(error).__name__}
        item = {"arms": {arm: summarize(*data, cases) for arm, data in arms.items()}}
        if schema:
            item["schema_probe"] = schema
        if args.mode == "ab":
            counts, item["disagreements"], item["matched_performance"] = pair(arms, cases)
            pairs.update(counts)
            item["pairs"] = counts
            item["planning"] = planning
        rounds.append(item)

    report = {"rounds": rounds, "pairs": dict(pairs)}
    if args.mode == "ab":
        comparable = sum(pairs[k] for k in ("both_wrong", "only_a", "only_b", "both_correct"))
        a = [round_["matched_performance"]["A"] for round_ in rounds]
        b = [round_["matched_performance"]["B"] for round_ in rounds]
        # Compare successful pairs. Unknown rates never count as zero-cost model calls.
        a_cost = all(run_["calls_with_cost"] == run_["model_calls"] for run_ in a)
        b_cost = all(run_["calls_with_cost"] == run_["model_calls"] for run_ in b)
        cost_a = sum(r["cost_usd_known"] for r in a) / max(1, sum(r["samples"] for r in a))
        cost_b = sum(r["cost_usd_known"] for r in b) / max(1, sum(r["samples"] for r in b))
        p95_a = [r["latency_ms"]["p95"] for r in a]
        p95_b = [r["latency_ms"]["p95"] for r in b]
        latency_ok = all(
            x and y is not None and y <= x * (1 - args.min_improvement)
            for x, y in zip(p95_a, p95_b, strict=True)
        )
        cost_ok = a_cost and b_cost and cost_a > 0 and cost_b <= cost_a * (1 - args.min_improvement)
        eligible = (
            not args.cases
            and not pairs["blocked"]
            and comparable >= args.min_pairs
            and pairs["only_a"] - pairs["only_b"] <= args.max_net_loss
            and not any(run_["critical"] for round_ in rounds for run_ in round_["arms"].values())
            and all(
                all(
                    isinstance(case, dict) and case["planning"] and case["completion"]
                    for case in round_["planning"]["B"].values()
                )
                for round_ in rounds
            )
            and (latency_ok or cost_ok)
        )
        report["model_eval_decision"] = "candidate_for_review" if eligible else "retain_a"
    (path / "comparison.json").write_text(json.dumps(report, indent=2) + "\n")
    print(path)


if __name__ == "__main__":
    main()
