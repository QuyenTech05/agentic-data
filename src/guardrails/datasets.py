import csv
from decimal import Decimal
from pathlib import Path

from guardrails.policy import Role

POLICY_FILE = Path(__file__).resolve().parents[2] / "config" / "fields.csv"


def load_policy():
    with POLICY_FILE.open(encoding="utf-8", newline="") as file:
        entries = csv.DictReader(file)
        policies, formats, owners = {}, {}, {}
        for entry in entries:
            dataset = entry["dataset"]
            policies.setdefault(dataset, {})[entry["field"]] = entry
            formats[dataset] = Path(entry["file"]).suffix
            owners[dataset] = Role(entry["owner"])
    return policies, formats, owners


POLICIES, FORMATS, OWNERS = load_policy()


def same_payment(left, right):
    return (
        Decimal(str(left["amount"])) == Decimal(str(right["amount"]))
        and {**left, "amount": right["amount"]} == right
    )


def visible_fields(dataset, fields, approved, role: Role):
    # Previously published documents must also satisfy the current policy.
    if dataset not in POLICIES or misplaced_private_fields(dataset, fields):
        return []
    policy = POLICIES[dataset]
    return [
        field
        for field in fields
        if (
            (field in policy and policy[field][role] == "READ")
            or (field not in policy and field in approved)
        )
    ]


# These exceptions apply only to explicitly declared HR01 fields.
PRIVATE_FIELDS = {"national_id", "phone_number", "bank_account"}


def private_fields(dataset):
    return PRIVATE_FIELDS.intersection(POLICIES[dataset]) if dataset == "HR01" else set()


def misplaced_private_fields(dataset, fields):
    reserved = PRIVATE_FIELDS | {
        "payroll_month",
        "base_salary",
        "net_salary",
        "overtime_pay",
        "total_labor_cost",
        "deduction",
        "allowance",
    }
    return reserved.intersection(fields) - POLICIES[dataset].keys()
