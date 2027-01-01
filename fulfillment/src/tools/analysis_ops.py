"""Deterministic operations used by the read-only MCP tool handlers."""

import re
from collections import Counter

from guardrails.analytics import require_data
from guardrails.policy import Denied
from tools.analytics import MIN_LABOR_GROUP, group_sum, indexed, number, select_rows, total


def aggregate(rows, mode, field=None, group=None, unique=(), match_field=None, match=None):
    if match is not None:
        rows = select_rows(rows, match_field, match)
    if unique:
        indexed(rows, *unique)
    if mode == "completion_rate":
        totals = Counter(row["warehouse_id"] for row in rows)
        completed = Counter(row["warehouse_id"] for row in rows if row["status"] == "completed")
        return {
            "series": {key: round(100 * completed[key] / n, 2) for key, n in totals.items()},
            "counts": {key: [completed[key], n] for key, n in totals.items()},
        }
    if mode == "count":
        return dict(Counter(row[group] for row in rows))
    if mode == "group":
        return group_sum(rows, group, field)
    if mode == "invoice_rows":
        return {
            "rows": [
                {"invoice_id": r["invoice_id"], field: number(r[field])}
                for r in sorted(rows, key=lambda r: r["invoice_id"])
            ]
        }
    return total(rows, field)


def filter_rows(rows, field, value, comparison):
    if comparison == "eq":
        return select_rows(rows, field, value)
    compare = {
        "gt": lambda x: x > value,
        "ge": lambda x: x >= value,
        "numeric_eq": lambda x: x == value,
    }[comparison]
    return [r for r in rows if compare(number(r[field]))]


def join_employee_names(rows, ids):
    names = indexed(rows, "employee_id")
    return {employee: names[(employee,)]["full_name"] for employee in ids}


def payroll_summary(rows):
    if len(indexed(rows, "employee_id", "payroll_month")) < MIN_LABOR_GROUP:
        raise Denied()
    return {"net_vnd": total(rows, "net_salary")}


TOPICS = {
    "Đổi ca": ("HR04", "hours_notice", r"(\d+)\s*(?:giờ|tiếng)"),
    "Nghỉ phép": ("HR04", "working_days", r"(\d+) ngày làm việc"),
    "Ăn trưa": ("HR04", "vnd", r"(\d+) đồng"),
    "Vượt ngân sách": ("FI04", "threshold_pct", r"(\d+)\s*%"),
    "Chốt kỳ": ("FI04", "day_next_month", r"ngày (\d+)"),
    "Đóng gói": ("OP04", "scan", r"quét mã (\w+)"),
    "Hàng hỏng": ("OP04", "zone", r"khu (\w+)"),
}


def policy_fact(rows, document_ids, section):
    _, key, pattern = TOPICS[section]
    for row in rows:
        uid = str(row["document_id"])
        if uid not in document_ids or row["section"].casefold() != section.casefold():
            continue
        content = row["content"].casefold()
        match = require_data(re.search(pattern, content))
        value = match[1].upper()
        data = {"section": row["section"], key: int(value) if value.isdigit() else value}
        if key == "zone":
            require_data(re.search(r"(?:lập|tạo) biên bản", content))
            data["report"] = "không" not in content
        return {"data": data, "citation": uid}
    require_data(False)
