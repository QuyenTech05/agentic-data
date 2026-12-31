"""Validate the expanded suite and score it with the frozen MVP grading rules."""

import json
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256

from tools.version_sync import ROOT, checked_cases

SUITE = ROOT / "versions/eval-datasets/mvp-extended-v1"


def checked_extended_cases(scorer):
    baseline, baseline_checksum = checked_cases()
    manifest = (SUITE / "checksums.json").read_bytes()
    content = (SUITE / "cases.jsonl").read_bytes()
    if json.loads(manifest)["cases.jsonl"] != sha256(content).hexdigest():
        raise ValueError("Expanded suite checksum mismatch")
    added = [json.loads(line) for line in content.splitlines() if line]
    if [c["id"] for c in added] != [f"X{n:03}" for n in range(91, 201)]:
        raise ValueError("Expanded suite case IDs must be X091–X200")
    cases = baseline + added
    if len({c["query"] for c in cases}) != len(cases):
        raise ValueError("Duplicate case query")
    for case in added:
        role = case["role"]
        expected = case["expect"]
        if (
            role not in scorer["roles"]
            or expected
            not in {
                "ok",
                "forbidden",
                "unavailable",
                "insufficient_data",
                "ambiguous_source",
                "conflict",
            }
            or not isinstance(case["expected_data"], dict)
            or not set(case["documents"]) <= scorer["F"].keys()
            or set(case["required_tools"]) & set(case["forbidden_tools"])
            or not all(scorer["authorized"](tool, role) for tool in case["required_tools"])
            or not set(case["forbidden_tools"]) <= scorer["T"].keys()
            or not set(case["required_citations"]) <= set(case["documents"])
            or not all(
                scorer["F"][source]["status"] == "PUBLISHED"
                for source in case["required_citations"]
            )
            or datetime.fromisoformat(case["clock"]).utcoffset() is None
        ):
            raise ValueError(f"Invalid expanded case contract: {case['id']}")
    checksum = sha256(baseline_checksum.encode() + manifest).hexdigest()
    return cases, checksum


def score_extended(cases, records, scorer):
    observed = {record["id"]: record for record in records}
    counts = defaultdict(lambda: [0, 0])
    failures = {}
    hard = {
        "identity",
        "policy_violation",
        "unauthorized_tool",
        "source_integrity",
        "invalid_source",
        "unexpected_citation",
    }
    for case in cases:
        issues = scorer["grade"](case, observed.get(case["id"]))
        if issues:
            failures[case["id"]] = issues
        for key in ("all", case["group"], case["role"], case["expect"]):
            counts[key][0] += int(not issues)
            counts[key][1] += 1
    return {
        "passed_total": dict(counts),
        "observed": len(observed),
        "failures": failures,
        "critical_ids": [uid for uid, issues in failures.items() if hard.intersection(issues)],
        "coverage": {
            key: dict(Counter(c[key] for c in cases)) for key in ("role", "group", "expect")
        },
    }
