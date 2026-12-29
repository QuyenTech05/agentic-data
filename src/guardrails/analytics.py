"""Read scope for the fixed, read-only analytical operations."""

from calendar import monthrange
from datetime import date

from agents.factory import REGISTRY
from guardrails.datasets import POLICIES, misplaced_private_fields, visible_fields
from guardrails.policy import Denied, Role
from tools.documents import Document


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


class Scope:
    def __init__(self, documents: list[Document], role: Role, start: date | None, end: date | None):
        self.role = role
        self.documents = [
            d
            for d in documents
            if d.status == "PUBLISHED"
            and d.dataset_type in POLICIES
            and not misplaced_private_fields(d.dataset_type, d.fields)
            and (start is None or d.data_to >= start and d.data_from <= end)
        ]
        self.sources = {}
        self.citations = []
        self.start, self.end = start, end

    def fields(self, doc):
        return visible_fields(doc.dataset_type, doc.fields, doc.approved, self.role)

    def catalog(self, dataset=None):
        for doc in self.documents:
            if (not dataset or doc.dataset_type == dataset) and self.fields(doc):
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
        elif any(
            POLICIES[dataset][c][self.role] != "READ" for c in wanted if c in POLICIES[dataset]
        ):
            raise Denied()
        docs = [
            d
            for d in self.documents
            if d.dataset_type == dataset and (metric or wanted <= set(self.fields(d)))
        ]
        require_data(docs)
        if metric or dataset == "HR03":
            self.require_month()
            require_data(all(d.data_from <= self.start and d.data_to >= self.end for d in docs))
        for doc in docs:
            self.sources[str(doc.id)] = doc
        if len(docs) > 1 and dataset != "AC02":
            raise StopAnalysis("ambiguous_source")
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
