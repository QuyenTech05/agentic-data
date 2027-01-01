"""Offline Vietnamese intent router. Tools receive only typed or allowlisted arguments."""

import re
from datetime import date
from decimal import InvalidOperation
from uuid import UUID
from zoneinfo import ZoneInfo

from guardrails.analytics import (
    Scope,
    StopAnalysis,
    authorize_request,
    metric_intent,
    requests_schema,
    require_data,
)
from guardrails.policy import Actor, Denied, Role
from tools.analytics import indexed, metric, select_rows
from tools.business_dates import capture
from tools.business_dates import periods as periods

ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def discovery_tool(query: str) -> str | None:
    """Recognize complete, read-only discovery requests after authorization."""
    query = query.rstrip(".!?")
    source = r"(?:hồ sơ(?: nhân viên)?|bảng lương|(?:hr|op|ac|fi)0[1-4])"
    if re.fullmatch(rf"{source} có (?:những )?(?:cột|trường) nào", query) or re.fullmatch(
        rf"tôi (?:đọc trực tiếp được|được phép xem) những (?:cột|trường) nào của {source}", query
    ):
        return "get_schema"
    if re.fullmatch(r"(?:mã loại bảng|có những loại bảng nào)", query):
        return "list_datasets"
    if re.fullmatch(
        r"liệt kê file(?: hồ sơ| tồn kho)?(?: kỳ)? "
        r"tháng (?:trước|(?:0?[1-9]|1[0-2])/20[0-9]{2})",
        query,
    ):
        return "search_datasets_by_date"
    return None


def warehouse_id(q):
    if "hà nội" in q:
        return "HN"
    if "hồ chí minh" in q:
        return "HCM"
    return capture(r"\b(hn|hcm)\b", q)


TOPICS = {
    "đổi ca": ("HR04", "Đổi ca"),
    "nghỉ phép": ("HR04", "Nghỉ phép"),
    "ăn trưa": ("HR04", "Ăn trưa"),
    "giải trình": ("FI04", "Vượt ngân sách"),
    "chốt báo cáo": ("FI04", "Chốt kỳ"),
    "chốt kỳ": ("FI04", "Chốt kỳ"),
    "niêm phong": ("OP04", "Đóng gói"),
    "hàng hỏng": ("OP04", "Hàng hỏng"),
}


def retrieve(scope, q, dataset, section, search, execute):
    docs = {
        str(d.id): d
        for d in scope.catalog(dataset)
        if {"section", "content"} <= set(scope.fields(d))
    }
    require_data(docs)
    if len(docs) > 1:
        scope.ambiguous(dataset, list(docs))
    rows = (
        search(q, list(docs))
        if search
        else [{**row, "document_id": uid} for uid, d in docs.items() for row in d.rows]
    )
    result = execute("search_documents", rows=rows, document_ids=list(docs), section=section)
    scope.citations.append(result["citation"])
    return result["data"]


def attendance(scope, q, warehouse, call, execute, choose):
    call("aggregate_data")
    field = "hours" if "giờ công" in q else "overtime_hours"
    rows = select_rows(
        scope.rows("HR02", "employee_id warehouse_id work_date shift_id " + field),
        "warehouse_id",
        warehouse,
    )
    indexed(rows, "employee_id", "work_date", "shift_id", "warehouse_id")
    if employee_filter := capture(r"\b([ep]\d+)\b", q):
        call("filter_data")
        rows = execute("filter_data", rows=rows, field="employee_id", value=employee_filter)
    if "theo kho" in q:
        return execute("aggregate_data", rows=rows, mode="group", group="warehouse_id", field=field)
    if not re.search(r"\bai\b|nhân viên|từng người|người có|họ tên", q):
        return {"hours": execute("aggregate_data", rows=rows, mode="total", field=field)}
    totals = execute("aggregate_data", rows=rows, mode="group", group="employee_id", field=field)
    actions = {}
    if condition := re.search(r"(trên|từ|đúng|hơn|ít nhất) (\d+(?:[.,]\d+)?) (?:giờ|tiếng)", q):
        op, n = condition.groups()
        comparison = "numeric_eq" if op == "đúng" else "ge" if op in {"từ", "ít nhất"} else "gt"
        actions["filter_data"] = dict(
            rows=[{"employee_id": key, field: value} for key, value in totals.items()],
            field=field,
            value=float(n.replace(",", ".")),
            comparison=comparison,
        )
    if "họ tên" in q or re.search(r"\bai\b", q):
        actions["join_datasets"] = dict(rows=scope.rows("HR01", "employee_id full_name"))
    names = {}
    while actions:
        if "join_datasets" in actions:
            actions["join_datasets"]["ids"] = sorted(totals)
        if choose:
            name, value = choose(actions)
        else:
            name = next(iter(actions))
            call(name)
            value = execute(name, **actions[name])
        del actions[name]
        if name == "filter_data":
            totals = {row["employee_id"]: row[field] for row in value}
        else:
            names = value
    ids = sorted(totals)
    if "giảm dần" in q:
        ids.sort(key=totals.get, reverse=True)
    if not names and "mã nhân viên" in q and "xuất" not in q:
        return {"ids": ids}
    result = []
    for employee in ids:
        record = {"employee_id": employee}
        if names:
            record["full_name"] = names[employee]
        if not re.search(r"(?:trả|lấy|hiển thị) (?:mã|id) (?:và |, )?họ tên\b", q):
            record[field] = totals[employee]
        result.append(record)
    return result[0] if len(result) == 1 and field not in result[0] else {"rows": result}


def compute(scope, q, call, search, execute, choose, display_schema=None):
    warehouse = warehouse_id(q)
    employee = capture(r"\b([ep]\d+)\b", q)
    customer = capture(r"\b(c\d+)\b", q)
    if "mã loại" in q or "loại bảng" in q:
        call("list_datasets")
        return {
            "datasets": execute("list_datasets", datasets=[d.dataset_type for d in scope.catalog()])
        }
    if requests_schema(q):
        call("get_schema")
        dataset = capture(r"\b((?:hr|op|ac|fi)0[1-4])\b", q) or ("HR03" if "lương" in q else "HR01")
        documents = scope.catalog(dataset)
        if display_schema:
            schemas = display_schema(scope, dataset, documents)
        else:
            schemas = {dataset: [f for doc in documents for f in scope.fields(doc)]}
        return {"fields": execute("get_schema", schemas=schemas)[dataset]}
    if "liệt kê file" in q or "bản tồn kho" in q:
        call("search_datasets_by_date")
        dataset = "OP02" if "tồn kho" in q else "HR01" if "hồ sơ" in q else None
        return {
            "documents": execute(
                "search_datasets_by_date",
                documents=[
                    {
                        "document_id": str(d.id),
                        "data_from": d.data_from.isoformat(),
                        "data_to": d.data_to.isoformat(),
                    }
                    for d in scope.catalog(dataset)
                ],
                start=scope.start.isoformat() if scope.start else None,
                end=scope.end.isoformat() if scope.end else None,
            )
        }
    for phrase, (dataset, section) in TOPICS.items():
        if phrase in q:
            call("search_documents")
            return retrieve(scope, q, dataset, section, search, execute)
    if "lợi nhuận" in q and ("khách" in q or customer):
        if scope.role != Role.FINANCE:
            raise Denied()
        raise StopAnalysis("unavailable")
    kpi = metric_intent(q)
    if kpi == "calculate_labor_cost_per_order" and "đơn" not in q:
        raise Denied()
    if kpi:
        if (
            employee
            or customer
            or re.search(
                r"loại |ngoại trừ|lương|nhân viên|từng người|lọc|trừ đi|bỏ qua|bỏ riêng|không tính|cá nhân|ngoại lệ|trừ (?!ngân sách|dự toán)|\b(?:employee|staff)_id",
                q,
            )
        ):
            raise Denied()
        call(kpi)
        return metric(scope, kpi, warehouse, execute)
    if "lương" in q or "thực lĩnh" in q:
        if (
            "tổng" not in q
            or employee
            or warehouse
            or re.search(
                "cơ bản|loại |lọc|trừ |bỏ |nhân viên|cá nhân|phòng |theo |cao hơn|thấp hơn", q
            )
        ):
            raise Denied()
        call("calculate_payroll_summary")
        return execute(
            "calculate_payroll_summary",
            rows=scope.rows("HR03", "employee_id payroll_month net_salary"),
        )
    if re.search("tăng ca|giờ công|chấm công", q):
        return attendance(scope, q, warehouse, call, execute, choose)
    if "cỡ áo" in q:
        call("query_data")
        return execute(
            "query_data",
            rows=scope.rows("HR01", "employee_id uniform_size"),
            mode="value",
            filters=[{"field": "employee_id", "value": require_data(employee)}],
            period=str(scope.start)[:7] if scope.start else None,
            field="uniform_size",
        )
    if "sku" in q or "tồn kho" in q:
        call("query_data")
        rows = scope.rows("OP02", "warehouse_id sku snapshot_time quantity")
        if "hết hàng" in q:
            selected = execute(
                "query_data",
                rows=rows,
                mode="rows",
                filters=[{"field": "warehouse_id", "value": warehouse}],
            )
            call("filter_data")
            filtered = execute(
                "filter_data",
                rows=selected,
                field="quantity",
                value=0,
                comparison="numeric_eq",
            )
            return {"skus": sorted({r["sku"] for r in filtered})}
        return execute(
            "query_data",
            rows=rows,
            mode="group",
            group="warehouse_id",
            field="quantity",
            filters=[
                {"field": "warehouse_id", "value": warehouse},
                {"field": "sku", "value": capture(r"sku (\w+)\b", q)},
            ],
            unique=["warehouse_id", "sku"],
        )
    if "đơn vị hoàn thành" in q:
        call("aggregate_data")
        rows = scope.rows("OP03", "employee_id work_date completed_units")
        return {
            "units": execute(
                "aggregate_data",
                rows=rows,
                mode="total",
                field="completed_units",
                match_field="employee_id",
                match=employee,
            )
        }
    if re.search("tỷ lệ hoàn thành|tỉ lệ hoàn thành", q) and "đơn" in q and "theo kho" in q:
        call("aggregate_data")
        fields = "order_id warehouse_id status completed_at"
        if customer:
            fields += " customer_id"
        elif "khách" in q:
            raise StopAnalysis()
        return execute(
            "aggregate_data", rows=scope.rows("OP01", fields), mode="completion_rate",
            unique=["order_id"], match_field="customer_id", match=customer,
        )
    if "đếm" in q and "đơn" in q:
        call("aggregate_data")
        rows = select_rows(
            scope.rows("OP01", "warehouse_id status completed_at"), "warehouse_id", warehouse
        )
        if "trạng thái" in q:
            return execute("aggregate_data", rows=rows, mode="count", group="status")
        return execute(
            "aggregate_data",
            rows=[r for r in rows if r["status"] == "completed"],
            mode="count",
            group="warehouse_id",
        )
    invoice = capture(r"\b(inv\d+)\b", q)
    transaction = capture(r"\b(tx\d+)\b", q)
    reconcile = bool(invoice or "đối soát" in q or ("hóa đơn" in q and "thanh toán" in q))
    if reconcile or transaction or re.search("giao dịch|payments|ac02|thanh toán", q):
        call("reconcile_payments" if reconcile else "aggregate_data")
        mode = "over" if "thừa" in q else "unpaid" if "chưa nhận" in q else None
        rows = scope.rows(
            "AC02", "payment_source transaction_id invoice_id paid_at amount currency"
        )
        if reconcile:
            invoices = scope.rows("AC01", "invoice_id invoice_date amount currency")
            return execute(
                "reconcile_payments", rows=rows, invoices=invoices, invoice=invoice, mode=mode,
                include_totals=bool(re.search(
                    "số giao dịch|tổng (?:tiền )?(?:hóa đơn|đã trả|thanh toán)", q
                )),
            )
        return execute("aggregate_data", rows=rows, transaction=transaction)
    if "hóa đơn" in q or "công nợ" in q:
        call("aggregate_data")
        debt = "công nợ" in q
        field = "outstanding" if debt else "amount"
        rows = scope.rows(
            "AC04" if debt else "AC01",
            "customer_id invoice_id currency " + ("outstanding" if debt else "invoice_date amount"),
        )
        mode = "invoice_rows" if "mã hóa đơn" in q else "total"
        result = execute(
            "aggregate_data",
            rows=rows,
            mode=mode,
            field=field,
            unique=["invoice_id"],
            match_field="customer_id",
            match=customer,
        )
        return {"vnd": result} if mode == "total" else result
    if "ngân sách" in q:
        call("query_data")
        if department := capture(r"phòng ([a-z]+)", q):
            rows = scope.rows("FI01", "department_id period budget currency")
            return {
                "vnd": execute(
                    "query_data",
                    rows=rows,
                    mode="total",
                    field="budget",
                    filters=[{"field": "department_id", "value": department}],
                )
            }
        rows = scope.rows("FI02", "warehouse_id period budget currency")
        return execute(
            "query_data",
            rows=rows,
            mode="group",
            group="warehouse_id",
            field="budget",
            filters=[{"field": "warehouse_id", "value": warehouse}],
        )
    if "lợi nhuận" in q:
        call("query_data")
        return {
            "vnd": execute(
                "query_data",
                rows=scope.rows("FI03", "profit reporting_period currency"),
                mode="total",
                field="profit",
            )
        }
    if "chi phí" in q or "chi vận hành" in q:
        call("query_data")
        rows = scope.rows("AC03", "amount warehouse_id expense_date category currency")
        category = "packing" if "đóng gói" in q else capture(r"\(([a-z]+)\)", q)
        return {
            "vnd": execute(
                "query_data",
                rows=rows,
                mode="total",
                field="amount",
                filters=[
                    {"field": "warehouse_id", "value": warehouse},
                    {"field": "category", "value": category.lower() if category else None},
                ],
            )
        }
    raise StopAnalysis()


def finish_output(result, call, execute):
    tool = result.pop("next_tool")
    call(tool)
    if tool == "generate_chart":
        data = result["data"]
        if "counts" in data and "series" in data:
            result["data"] = execute(tool, series=data["series"])
            result["data"]["counts"] = data["counts"]
        else:
            result["data"] = execute(tool, series=data)
    else:
        result["data"] = execute(tool, rows=result["data"]["rows"], format=result.pop("format"))
    return result


def analyze(
    query, role, documents, now, previous, call, search=None, *,
    defer_output=False, execute=None, choose=None, begin_period=None, display_schema=None
):
    if execute is None:
        from tools.mcp_contract import execute as local_execute

        def execute(name, **args):
            return local_execute(Actor(UUID(int=0), role), name, args)

    now = now.astimezone(ZONE)
    scopes = []
    result = {"status": "ok", "data": {}, "sources": [], "citations": []}
    try:
        q = authorize_request(query, role, previous)
        local = None
        if "tháng trước" in q or "quý trước" in q or "hôm nay" in q:
            call("get_current_datetime")
            local = execute("get_current_datetime", now=now.isoformat())
        if re.search("tháng|quý|ngày gần nhất|/20", q):
            call("resolve_date_range")
            ranges = [
                (
                    date.fromisoformat(start) if start else None,
                    date.fromisoformat(end) if end else None,
                )
                for start, end in execute(
                    "resolve_date_range", question=q, today=now.date().isoformat()
                )
            ]
        else:
            ranges = [(None, None)]
        start, end = ranges[0]
        if start and re.search("hai mốc|bắt đầu và kết thúc|ngày đầu và ngày cuối", q):
            result["data"] = {"start": str(start), "end": str(end)}
            return result
        if not start and "hôm nay" in q:
            result["data"] = local
            return result
        answers = []
        for start, end in ranges:
            if begin_period and len(ranges) > 1:
                begin_period(start, end)
            scope = Scope(documents, role, start, end)
            scopes.append(scope)
            answers.append(compute(scope, q, call, search, execute, choose, display_schema))
        data = answers[0]
        if len(answers) > 1:
            if "cỡ áo" in q:
                data = {k: v for answer in answers for k, v in answer.items()}
            elif "so với" in q and "sku" in q:
                warehouse = require_data(warehouse_id(q))
                data = {"delta": answers[-1][warehouse] - answers[0][warehouse]}
            else:
                raise StopAnalysis()
        if "biểu đồ" in q:
            series = data["series"] if "counts" in data and "series" in data else data
            require_data(series and all(isinstance(x, (int, float)) for x in series.values()))
            result["next_tool"] = "generate_chart"
        if re.search(r"\b(csv|excel|xlsx|xuất)\b", q):
            require_data(data.get("rows"))
            result["next_tool"] = "export_data"
            result["format"] = "csv" if "csv" in q else "xlsx"
        result["data"] = data
        if not defer_output and "next_tool" in result:
            finish_output(result, call, execute)
    except Denied:
        result["status"] = "forbidden"
        return result
    except StopAnalysis as exc:
        result.update(status=exc.status, data=exc.data)
    except (ValueError, KeyError, InvalidOperation, OverflowError):
        result["status"] = "insufficient_data"
    result["sources"] = list(dict.fromkeys(uid for s in scopes for uid in s.sources))
    result["citations"] = [uid for s in scopes for uid in s.citations]
    return result
