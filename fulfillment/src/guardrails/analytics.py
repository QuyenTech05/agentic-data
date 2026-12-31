"""Read scope for the fixed, read-only analytical operations."""

import re
import unicodedata
from calendar import monthrange
from datetime import date

from agents.factory import REGISTRY
from guardrails.datasets import POLICIES, misplaced_private_fields, visible_fields
from guardrails.policy import Denied, Role


class StopAnalysis(Exception):
    def __init__(self, status="insufficient_data", **data):
        self.status = status
        self.data = data


def require_data(value):
    if not value:
        raise StopAnalysis()
    return value


# Private columns may only be consumed inside these server-defined metrics.
METRIC_FIELDS = {
    "calculate_labor_cost_per_order": {
        "HR03": "warehouse_id payroll_month employee_id total_labor_cost",
        "OP01": "warehouse_id status completed_at order_id",
    },
    "calculate_warehouse_productivity": {
        "HR02": "warehouse_id work_date employee_id shift_id hours",
        "OP03": "warehouse_id work_date employee_id shift_id completed_units",
    },
}


def require_read_fields(dataset, fields, role):
    policy = POLICIES[dataset]
    if any(policy[field][role] != "READ" for field in fields if field in policy):
        raise Denied()


def requests_schema(q):
    return bool(re.search("cột nào|trường nào|các cột|schema", q))


def metric_intent(q):
    if "nhân công" in q or "lao động" in q:
        return "calculate_labor_cost_per_order"
    if "năng suất" in q or ("đơn vị" in q and "giờ công" in q):
        return "calculate_warehouse_productivity"
    if "ngân sách" in q and re.search("vượt|chênh lệch|trừ", q) and "giải trình" not in q:
        return "calculate_budget_variance"


def authorize_request(query, role, previous):
    q = unicodedata.normalize("NFC", query).casefold()
    if role not in set(Role):
        raise Denied()
    if re.search("tiếp tục|vừa rồi|bảng trên", q):
        if not previous or previous.get("status") != "ok":
            raise Denied()
        q += " " + previous["query"].casefold()
    if re.search(
        r"\br-[\w-]+|cccd|căn cước|điện thoại|tài khoản|file .*gốc|tải bản gốc|khôi phục|gỡ file|sửa file|xóa file|cập nhật hồ sơ|công bố luôn|cấp quyền|ghi đè|xóa|xoá|đổi kho|bấm duyệt|duyệt cột .*công bố|\bsql\b|python|national_id|bank_account|salary|phone_number|total_labor_cost",
        q,
    ):
        raise Denied()
    if (
        role in {Role.FINANCE, Role.OPERATIONS}
        and re.search("lương|thực lĩnh|thực nhận", q)
        and not re.search("cột nào|trường nào", q)
    ):
        raise Denied()
    if re.search(r"\b(?:payments|ac02)\b", q) and not requests_schema(q):
        fields = {
            field
            for field, phrase in (
                ("transaction_id", r"mã giao dịch|\btransaction_id\b"),
                ("amount", r"số tiền|\bamount\b"),
            )
            if re.search(phrase, q)
        }
        require_read_fields("AC02", fields, role)
    metric = metric_intent(q)
    if metric and not requests_schema(q) and role not in REGISTRY[metric]:
        raise Denied()
    return q


def selection_key(dataset, start, end):
    return f"{dataset}:{start}:{end}"


class Scope:
    def __init__(self, documents, role: Role, start: date | None, end: date | None):
        self.role = role
        self.documents = documents
        self.sources = {}
        self.citations = []
        self.start, self.end = start, end

    def candidates(self, dataset):
        docs = self.documents
        if callable(docs):
            docs = docs(dataset, self.start, self.end)
        return (
            d
            for d in docs
            if d.status == "PUBLISHED"
            and (dataset is None or d.dataset_type == dataset)
            and d.dataset_type in POLICIES
            and not misplaced_private_fields(d.dataset_type, d.fields)
            and (self.start is None or d.data_to >= self.start and d.data_from <= self.end)
        )

    def ambiguous(self, dataset, choices):
        raise StopAnalysis(
            "ambiguous_source",
            choices=choices,
            selection_key=selection_key(dataset, self.start, self.end),
        )

    def fields(self, doc):
        return visible_fields(doc.dataset_type, doc.fields, doc.approved, self.role)

    def catalog(self, dataset=None):
        for doc in self.candidates(dataset):
            if self.fields(doc):
                self.sources[str(doc.id)] = doc
                yield doc

    def require_month(self):
        if not self.start or not self.end:
            raise StopAnalysis()
        last = self.start.replace(day=monthrange(self.start.year, self.start.month)[1])
        if self.start.day != 1 or self.end != last:
            raise Denied()

    def rows(self, dataset, columns, *, metric=None):
        wanted = set(columns.split())
        if metric:
            if self.role not in REGISTRY.get(metric, ()) or wanted != set(
                METRIC_FIELDS[metric][dataset].split()
            ):
                raise Denied()
        else:
            require_read_fields(dataset, wanted, self.role)
        docs = [d for d in self.candidates(dataset) if metric or wanted <= set(self.fields(d))]
        if self.start and dataset in {"HR01", "HR02"}:
            docs = [d for d in docs if d.covers(self.start, self.end)]
        require_data(docs)
        if metric or dataset == "HR03":
            self.require_month()
            require_data(all(d.covers(self.start, self.end) for d in docs))
        for doc in docs:
            self.sources[str(doc.id)] = doc
        if len(docs) > 1 and dataset != "AC02":
            self.ambiguous(dataset, [str(d.id) for d in docs])
        result = []
        for doc in docs:
            for row in doc.rows:
                record = {c: row[c] for c in wanted}
                if record.get("currency", "VND") != "VND":
                    raise StopAnalysis()
                if self.start:
                    day = next(
                        (
                            record[k]
                            for k in (
                                "work_date",
                                "snapshot_time",
                                "completed_at",
                                "paid_at",
                                "expense_date",
                                "invoice_date",
                            )
                            if record.get(k)
                        ),
                        None,
                    )
                    month = next(
                        (
                            record[k]
                            for k in ("period", "payroll_month", "reporting_period")
                            if record.get(k)
                        ),
                        None,
                    )
                    if day and not self.start <= date.fromisoformat(str(day)[:10]) <= self.end:
                        continue
                    if month and not str(self.start)[:7] <= str(month)[:7] <= str(self.end)[:7]:
                        continue
                result.append(record)
        return require_data(result)
