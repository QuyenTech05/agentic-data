"""Fixed analyses. No query text, code or field expressions are evaluated."""

from collections import defaultdict
from decimal import Decimal

from guardrails.analytics import METRIC_FIELDS, Scope, StopAnalysis, require_data
from guardrails.datasets import same_payment
from guardrails.policy import Denied

MIN_LABOR_GROUP = 5


def number(value):
    decimal = Decimal(str(value))
    if not decimal.is_finite():
        raise StopAnalysis()
    return int(decimal) if decimal == int(decimal) else float(decimal)


def total(rows, field):
    return number(sum(Decimal(str(row[field])) for row in require_data(rows)))


def select_rows(rows, key, value):
    return require_data([r for r in rows if value is None or r[key] == value])


def group_sum(rows, key, field):
    groups = defaultdict(list)
    for row in rows:
        groups[row[key]].append(row)
    return {name: total(group, field) for name, group in groups.items()}


def indexed(rows, *keys):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in result:
            raise StopAnalysis("conflict")
        result[key] = row
    return result


def metric(scope: Scope, name, warehouse, execute):
    require_data(warehouse)
    scope.require_month()
    if name == "calculate_budget_variance":
        budget = select_rows(
            scope.rows("FI02", "warehouse_id period budget currency"), "warehouse_id", warehouse
        )
        costs = select_rows(
            scope.rows("AC03", "warehouse_id expense_date amount currency expense_id"),
            "warehouse_id",
            warehouse,
        )
        rows = {"FI02": budget, "AC03": costs}
    else:
        rows = {
            dataset: select_rows(scope.rows(dataset, cols, metric=name), "warehouse_id", warehouse)
            for dataset, cols in METRIC_FIELDS[name].items()
        }
    return execute(name, rows=rows, warehouse=warehouse, period=str(scope.start)[:7])


def metric_result(name, rows, warehouse, period):
    if name == "calculate_budget_variance":
        budget, costs = rows["FI02"], rows["AC03"]
        indexed(costs, "expense_id")
        require_data(len(budget) == 1)
        return {"variance_vnd": total(costs, "amount") - total(budget, "budget")}
    if name == "calculate_labor_cost_per_order":
        people = indexed(rows["HR03"], "employee_id")
        if len(people) < MIN_LABOR_GROUP:
            raise Denied()
        orders = indexed(rows["OP01"], "order_id")
        completed = [r for r in orders.values() if r["status"] == "completed"]
        require_data(completed and all(r["completed_at"] for r in completed))
        return {
            "warehouse_id": warehouse,
            "period": period,
            "value": number(Decimal(total(rows["HR03"], "total_labor_cost")) / len(completed)),
            "unit": "VND/đơn",
        }
    keys = ("employee_id", "work_date", "shift_id")
    require_data(indexed(rows["HR02"], *keys).keys() == indexed(rows["OP03"], *keys).keys())
    hours = total(rows["HR02"], "hours")
    require_data(hours > 0)
    return {"units_per_hour": number(total(rows["OP03"], "completed_units") / hours)}


def payments_result(rows, invoices=None, transaction=None, invoice=None, mode=None, include_totals=False):
    unique = {}
    conflicts = set()
    for row in rows:
        key = row["payment_source"], row["transaction_id"]
        if key in unique and not same_payment(unique[key], row):
            conflicts.add(key[1])
        unique[key] = row
    if conflicts:
        raise StopAnalysis("conflict", conflict_ids=sorted(conflicts))
    rows = list(unique.values())
    if invoices is None:
        return {"vnd": total(select_rows(rows, "transaction_id", transaction), "amount")}
    paid = group_sum(rows, "invoice_id", "amount")
    indexed(invoices, "invoice_id")
    balances = {
        r["invoice_id"]: number(r["amount"]) - paid.get(r["invoice_id"], 0) for r in invoices
    }
    require_data(paid.keys() <= balances.keys())
    if mode is None and invoice is None:
        summary = {
            "matched": list(balances.values()).count(0),
            "difference_vnd": sum(balances.values()),
        }
        if include_totals:
            summary.update(
                transactions=len(rows),
                invoiced_vnd=total(invoices, "amount"),
                paid_vnd=total(rows, "amount"),
            )
        return summary
    result = []
    for key, balance in balances.items():
        if invoice and key != invoice:
            continue
        kind = "unpaid" if key not in paid else "over" if balance < 0 else "short"
        if not mode or mode == kind:
            result.append({"invoice_id": key, kind + "_vnd": abs(balance)})
    return result[0] if len(result) == 1 else {"rows": result}
