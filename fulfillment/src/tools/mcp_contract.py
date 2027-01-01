"""Schemas and execution for the internal MCP tools."""

from base64 import b64encode
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter

from agents.factory import REGISTRY
from guardrails.analytics import METRIC_FIELDS, StopAnalysis
from guardrails.datasets import POLICIES, PRIVATE_FIELDS
from guardrails.policy import Actor, Denied, Role, require_tool
from tools import analysis_ops, analytics
from tools.overtime import REPORT_ROLES, IncompleteReport, render_export, report_rows

Row = dict[str, JsonValue]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Principal(Args):
    user_id: str
    role: str

    def actor(self):
        return Actor(UUID(self.user_id), Role(self.role))


class Datasets(Args):
    datasets: list[str]


class Schemas(Args):
    schemas: dict[str, list[str]]


class DocumentPeriod(Args):
    document_id: str
    data_from: str
    data_to: str


class Documents(Args):
    documents: list[DocumentPeriod]
    start: str | None = None
    end: str | None = None


class Clock(Args):
    now: str


class DateRange(Args):
    question: str = Field(max_length=3040)
    today: str


class Filter(Args):
    rows: list[Row]
    field: str
    value: str | float | int | None
    comparison: Literal["eq", "gt", "ge", "numeric_eq"] = "eq"


class Aggregate(Args):
    rows: list[Row]
    mode: Literal["total", "group", "count", "invoice_rows", "completion_rate"]
    field: str | None = None
    group: str | None = None
    unique: list[str] = Field(default_factory=list)
    match_field: str | None = None
    match: str | None = None


class PaymentRows(Args):
    rows: list[Row]
    transaction: str | None = None


class Reconciliation(PaymentRows):
    invoices: list[Row]
    invoice: str | None = None
    mode: Literal["over", "short", "unpaid"] | None = None
    include_totals: bool = False


class FilterClause(Args):
    field: str
    value: str | None


class Query(Aggregate):
    mode: Literal["total", "group", "count", "invoice_rows", "value", "rows"]
    filters: list[FilterClause] = Field(default_factory=list)
    period: str | None = None


class EmployeeJoin(Args):
    rows: list[Row]
    ids: list[str]


class OvertimeJoin(Args):
    employees: list[Row]
    attendance: list[Row]
    warehouse: str
    min_hours: str
    period: str


class PolicyFact(Args):
    rows: list[Row]
    document_ids: list[str]
    section: str


class Metric(Args):
    rows: dict[str, list[Row]]
    warehouse: str
    period: str = Field(pattern=r"^\d{4}-\d{2}$")


class Payroll(Args):
    rows: list[Row]


class Chart(Args):
    series: dict[str, int | float]


class Export(Args):
    rows: list[Row]
    format: Literal["csv", "xlsx"]
    columns: list[str] | None = None
    render: bool = False


def datasets(data):
    return sorted(set(data.datasets))


def matching_documents(data):
    start = date.fromisoformat(data.start) if data.start else None
    end = date.fromisoformat(data.end) if data.end else None
    return [
        d.document_id
        for d in data.documents
        if (not start or date.fromisoformat(d.data_to) >= start)
        and (not end or date.fromisoformat(d.data_from) <= end)
    ]


def schemas(data):
    return {dataset: sorted(set(fields)) for dataset, fields in data.schemas.items()}


def date_range(data):
    from tools.business_dates import periods

    return [
        [start.isoformat() if start else None, end.isoformat() if end else None]
        for start, end in periods(data.question, date.fromisoformat(data.today))
    ]


def query(data):
    rows = data.rows
    for clause in data.filters:
        rows = analytics.select_rows(rows, clause.field, clause.value)
    if data.mode == "value":
        analysis_ops.require_data(len(rows) == 1 and data.period)
        return {data.period: rows[0][data.field]}
    if data.mode == "rows":
        return rows
    params = data.model_dump(exclude={"filters", "period"})
    params["rows"] = rows
    return analysis_ops.aggregate(**params)


def export(data):
    if data.render:
        fields = data.columns or list(data.rows[0])
        return b64encode(render_export(data.rows, data.format, fields)).decode("ascii")
    return {"rows": data.rows, "format": data.format}


HANDLERS = {
    "list_datasets": (Datasets, datasets),
    "get_schema": (Schemas, schemas),
    "search_datasets_by_date": (Documents, matching_documents),
    "get_current_datetime": (
        Clock,
        lambda data: {
            "local": datetime.fromisoformat(data.now).isoformat(),
            "timezone": "Asia/Ho_Chi_Minh",
        },
    ),
    "resolve_date_range": (DateRange, date_range),
    "query_data": (Query, query),
    "filter_data": (Filter, lambda data: analysis_ops.filter_rows(**data.model_dump())),
    "join_datasets": (
        EmployeeJoin,
        lambda data: analysis_ops.join_employee_names(**data.model_dump()),
    ),
    "aggregate_data": (Aggregate, lambda data: analysis_ops.aggregate(**data.model_dump())),
    "search_documents": (PolicyFact, lambda data: analysis_ops.policy_fact(**data.model_dump())),
    "generate_chart": (Chart, lambda data: {"chart": "bar", "series": data.series}),
    "export_data": (Export, export),
    "calculate_payroll_summary": (Payroll, lambda data: analysis_ops.payroll_summary(data.rows)),
    "reconcile_payments": (
        Reconciliation,
        lambda data: analytics.payments_result(**data.model_dump()),
    ),
    "calculate_labor_cost_per_order": (Metric, None),
    "calculate_warehouse_productivity": (Metric, None),
    "calculate_budget_variance": (Metric, None),
}


AGGREGATE_ARGS = TypeAdapter(Aggregate | PaymentRows)
JOIN_ARGS = TypeAdapter(EmployeeJoin | OvertimeJoin)


def validated_args(name, args):
    if name == "aggregate_data":
        return AGGREGATE_ARGS.validate_python(args)
    if name == "join_datasets":
        return JOIN_ARGS.validate_python(args)
    return HANDLERS[name][0].model_validate(args)


def input_schema(name):
    if name == "aggregate_data":
        return {"type": "object", **AGGREGATE_ARGS.json_schema()}
    if name == "join_datasets":
        return {"type": "object", **JOIN_ARGS.json_schema()}
    return HANDLERS[name][0].model_json_schema()


RESTRICTED_VALUES = PRIVATE_FIELDS | {
    "base_salary",
    "net_salary",
    "overtime_pay",
    "total_labor_cost",
    "deduction",
    "allowance",
}

BUDGET_FIELDS = {
    "FI02": "warehouse_id period budget currency",
    "AC03": "warehouse_id expense_date amount currency expense_id",
}


def check_payload(actor, name, data):
    if isinstance(data, Metric):
        fields = BUDGET_FIELDS if name == "calculate_budget_variance" else METRIC_FIELDS[name]
        if data.rows.keys() != fields.keys() or any(
            set(row) != set(fields[dataset].split()) or row["warehouse_id"] != data.warehouse
            for dataset, rows in data.rows.items()
            for row in rows
        ):
            raise Denied()
    elif isinstance(data, Payroll):
        required = {"employee_id", "payroll_month", "net_salary"}
        if (
            any(row.keys() != required for row in data.rows)
            or len({row["payroll_month"] for row in data.rows}) > 1
        ):
            raise Denied()
    elif isinstance(data, OvertimeJoin):
        if (
            actor.role not in REPORT_ROLES
            or any(row.keys() != {"employee_id", "full_name"} for row in data.employees)
            or any(
                row.keys() != {"employee_id", "warehouse_id", "work_date", "overtime_hours"}
                for row in data.attendance
            )
        ):
            raise Denied()
    elif isinstance(data, PolicyFact):
        dataset, _, _ = analysis_ops.TOPICS[data.section]
        if any(
            POLICIES[dataset][column][actor.role] != "READ" for column in ("section", "content")
        ):
            raise Denied()
    elif isinstance(data, (Aggregate, PaymentRows, Filter, EmployeeJoin, Export)) and any(
        RESTRICTED_VALUES.intersection(row) for row in data.rows
    ):
        raise Denied()


def execute(actor, name, args):
    require_tool(actor, name, REGISTRY)
    data = validated_args(name, args)
    check_payload(actor, name, data)
    if isinstance(data, PaymentRows) and name == "aggregate_data":
        return analytics.payments_result(**data.model_dump())
    if isinstance(data, OvertimeJoin):
        try:
            rows = report_rows(
                data.employees,
                data.attendance,
                data.warehouse,
                Decimal(data.min_hours),
                data.period,
            )
        except IncompleteReport as exc:
            raise StopAnalysis() from exc
        return [{**row, "overtime_hours": analytics.number(row["overtime_hours"])} for row in rows]
    handler = HANDLERS[name][1]
    if handler is None:
        return analytics.metric_result(name, **data.model_dump())
    return handler(data)


def error_payload(error):
    if isinstance(error, Denied):
        return {"error": "forbidden"}
    if isinstance(error, StopAnalysis):
        return {"error": error.status, "details": error.data}
    return {"error": "invalid_tool_call"}
