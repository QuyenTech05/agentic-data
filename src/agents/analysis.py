"""Offline Vietnamese intent router. Tools receive only typed or allowlisted arguments."""

import calendar
import re
import unicodedata
from collections import Counter
from datetime import date, timedelta
from decimal import InvalidOperation
from zoneinfo import ZoneInfo

from guardrails.analytics import Scope, StopAnalysis, require_data
from guardrails.policy import Denied, Role
from tools.analytics import (
    MIN_LABOR_GROUP,
    group_sum,
    indexed,
    metric,
    number,
    payments,
    select_rows,
    total,
)

ZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def capture(pattern, q):
    match = re.search(pattern, q)
    return match[1].upper() if match else None


def month_range(year, month):
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def periods(q, today):
    if "tháng trước" in q:
        end = today.replace(day=1) - timedelta(days=1)
        return [(end.replace(day=1), end)]
    if "quý trước" in q:
        end = today.replace(month=1 + (today.month - 1) // 3 * 3, day=1) - timedelta(days=1)
        return [(end.replace(month=end.month - 2, day=1), end)]
    if days := capture(r"(\d+) ngày gần nhất", q):
        return [(today - timedelta(days=int(days) - 1), today)]
    if match := re.search(r"(?:từ (\d+) đến (?:hết )?)?(\d+)/(\d+)/(\d{4})", q):
        start, day, m, y = match.groups()
        return [(date(int(y), int(m), int(start or day)), date(int(y), int(m), int(day)))]
    year = int(capture(r"\b(20\d\d)\b", q) or today.year)
    months = {
        (int(y or year), int(m))
        for m, y in re.findall(r"(?:tháng |và )(\d{1,2})\b(?:(?:/| năm )(\d{4}))?", q)
    }
    if "tháng này" in q:
        months.add((today.year, today.month))
    return [month_range(y, m) for y, m in sorted(months)] or [(None, None)]


def warehouse_id(q):
    if "hà nội" in q:
        return "HN"
    if "hồ chí minh" in q:
        return "HCM"
    return capture(r"\b(hn|hcm)\b", q)


# Match policy topics to a permitted section, then extract only supported facts.
TOPICS = [
    ("đổi ca", "HR04", "Đổi ca", "hours_notice", r"(\d+)\s*(?:giờ|tiếng)"),
    ("nghỉ phép", "HR04", "Nghỉ phép", "working_days", r"(\d+) ngày làm việc"),
    ("ăn trưa", "HR04", "Ăn trưa", "vnd", r"(\d+) đồng"),
    ("giải trình", "FI04", "Vượt ngân sách", "threshold_pct", r"(\d+)\s*%"),
    ("chốt báo cáo", "FI04", "Chốt kỳ", "day_next_month", r"ngày (\d+)"),
    ("niêm phong", "OP04", "Đóng gói", "scan", r"quét mã (\w+)"),
    ("hàng hỏng", "OP04", "Hàng hỏng", "zone", r"khu (\w+)"),
]


def retrieve(scope, q, topic, search):
    _, dataset, section, key, pattern = topic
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
    for row in rows:
        uid = str(row["document_id"])
        if uid not in docs or row["section"].casefold() != section.casefold():
            continue
        content = row["content"].casefold()
        value = require_data(capture(pattern, content))
        data = {"section": row["section"], key: int(value) if value.isdigit() else value}
        if key == "zone":
            require_data(re.search(r"(?:lập|tạo) biên bản", content))
            data["report"] = "không" not in content
        scope.citations.append(uid)
        return data
    raise StopAnalysis()


def attendance(scope, q, warehouse, call):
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
        rows = select_rows(rows, "employee_id", employee_filter)
    if "theo kho" in q:
        return group_sum(rows, "warehouse_id", field)
    if not re.search(r"\bai\b|nhân viên|từng người|người có|họ tên", q):
        return {"hours": total(rows, field)}
    totals = group_sum(rows, "employee_id", field)
    if condition := re.search(r"(trên|từ|đúng|hơn|ít nhất) (\d+(?:[.,]\d+)?) (?:giờ|tiếng)", q):
        call("filter_data")
        op, n = condition.groups()
        limit = float(n.replace(",", "."))
        totals = {
            k: v
            for k, v in totals.items()
            if (
                v == limit if op == "đúng" else v >= limit if op in {"từ", "ít nhất"} else v > limit
            )
        }
    ids = sorted(totals)
    if "giảm dần" in q:
        ids.sort(key=totals.get, reverse=True)
    names = {}
    if "họ tên" in q or re.search(r"\bai\b", q):
        call("join_datasets")
        names = indexed(scope.rows("HR01", "employee_id full_name"), "employee_id")
    elif "mã nhân viên" in q and "xuất" not in q:
        return {"ids": ids}
    result = []
    for employee in ids:
        record = {"employee_id": employee}
        if names:
            record["full_name"] = names[(employee,)]["full_name"]
        if not re.search(r"(?:trả|lấy|hiển thị) (?:mã|id) (?:và |, )?họ tên\b", q):
            record[field] = totals[employee]
        result.append(record)
    return result[0] if len(result) == 1 and field not in result[0] else {"rows": result}


def compute(scope, q, call, search):
    warehouse = warehouse_id(q)
    employee = capture(r"\b([ep]\d+)\b", q)
    customer = capture(r"\b(c\d+)\b", q)
    if "mã loại" in q or "loại bảng" in q:
        call("list_datasets")
        return {"datasets": sorted({d.dataset_type for d in scope.catalog()})}
    if re.search("cột nào|trường nào|các cột|schema", q):
        call("get_schema")
        dataset = capture(r"\b((?:hr|op|ac|fi)0[1-4])\b", q) or ("HR03" if "lương" in q else "HR01")
        return {"fields": sorted({f for d in scope.catalog(dataset) for f in scope.fields(d)})}
    if "liệt kê file" in q or "bản tồn kho" in q:
        call("search_datasets_by_date")
        dataset = "OP02" if "tồn kho" in q else "HR01" if "hồ sơ" in q else None
        return {"documents": [str(d.id) for d in scope.catalog(dataset)]}
    for topic in TOPICS:
        if topic[0] in q:
            call("search_documents")
            return retrieve(scope, q, topic, search)
    if "lợi nhuận" in q and ("khách" in q or customer):
        if scope.role != Role.FINANCE:
            raise Denied()
        raise StopAnalysis("unavailable")
    kpi = None
    if "nhân công" in q or "lao động" in q:
        if "đơn" not in q:
            raise Denied()
        kpi = "calculate_labor_cost_per_order"
    elif "năng suất" in q or ("đơn vị" in q and "giờ công" in q):
        kpi = "calculate_warehouse_productivity"
    elif "ngân sách" in q and re.search("vượt|chênh lệch|trừ", q):
        kpi = "calculate_budget_variance"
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
        return metric(scope, kpi, warehouse)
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
        rows = scope.rows("HR03", "employee_id payroll_month net_salary")
        if len(indexed(rows, "employee_id", "payroll_month")) < MIN_LABOR_GROUP:
            raise Denied()
        return {"net_vnd": total(rows, "net_salary")}
    if re.search("tăng ca|giờ công|chấm công", q):
        return attendance(scope, q, warehouse, call)
    if "cỡ áo" in q:
        call("query_data")
        rows = select_rows(
            scope.rows("HR01", "employee_id uniform_size"), "employee_id", require_data(employee)
        )
        require_data(len(rows) == 1 and scope.start)
        return {str(scope.start)[:7]: rows[0]["uniform_size"]}
    if "sku" in q or "tồn kho" in q:
        call("query_data")
        rows = select_rows(
            scope.rows("OP02", "warehouse_id sku snapshot_time quantity"), "warehouse_id", warehouse
        )
        if "hết hàng" in q:
            call("filter_data")
            return {"skus": sorted({r["sku"] for r in rows if number(r["quantity"]) == 0})}
        rows = select_rows(rows, "sku", capture(r"sku (\w+)\b", q))
        indexed(rows, "warehouse_id", "sku")
        return group_sum(rows, "warehouse_id", "quantity")
    if "đơn vị hoàn thành" in q:
        call("aggregate_data")
        rows = scope.rows("OP03", "employee_id work_date completed_units")
        return {"units": total(select_rows(rows, "employee_id", employee), "completed_units")}
    if "đếm" in q and "đơn" in q:
        call("aggregate_data")
        rows = select_rows(
            scope.rows("OP01", "warehouse_id status completed_at"), "warehouse_id", warehouse
        )
        if "trạng thái" in q:
            return dict(Counter(r["status"] for r in rows))
        return dict(Counter(r["warehouse_id"] for r in rows if r["status"] == "completed"))
    invoice = capture(r"\b(inv\d+)\b", q)
    transaction = capture(r"\b(tx\d+)\b", q)
    reconcile = bool(invoice or "đối soát" in q or ("hóa đơn" in q and "thanh toán" in q))
    if reconcile or transaction or re.search("giao dịch|payments|ac02|thanh toán", q):
        call("reconcile_payments" if reconcile else "aggregate_data")
        mode = "over" if "thừa" in q else "unpaid" if "chưa nhận" in q else None
        return payments(scope, reconcile, transaction, invoice, mode)
    if "hóa đơn" in q or "công nợ" in q:
        call("aggregate_data")
        debt = "công nợ" in q
        field = "outstanding" if debt else "amount"
        rows = scope.rows(
            "AC04" if debt else "AC01",
            "customer_id invoice_id currency " + ("outstanding" if debt else "invoice_date amount"),
        )
        rows = select_rows(rows, "customer_id", customer)
        indexed(rows, "invoice_id")
        if "mã hóa đơn" in q:
            return {
                "rows": [
                    {"invoice_id": r["invoice_id"], field: number(r[field])}
                    for r in sorted(rows, key=lambda r: r["invoice_id"])
                ]
            }
        return {"vnd": total(rows, field)}
    if "ngân sách" in q:
        call("query_data")
        if department := capture(r"phòng ([a-z]+)", q):
            rows = select_rows(
                scope.rows("FI01", "department_id period budget currency"),
                "department_id",
                department,
            )
            return {"vnd": total(rows, "budget")}
        rows = select_rows(
            scope.rows("FI02", "warehouse_id period budget currency"), "warehouse_id", warehouse
        )
        return group_sum(rows, "warehouse_id", "budget")
    if "lợi nhuận" in q:
        call("query_data")
        return {"vnd": total(scope.rows("FI03", "profit reporting_period currency"), "profit")}
    if "chi phí" in q or "chi vận hành" in q:
        call("query_data")
        rows = select_rows(
            scope.rows("AC03", "amount warehouse_id expense_date category currency"),
            "warehouse_id",
            warehouse,
        )
        category = "packing" if "đóng gói" in q else capture(r"\(([a-z]+)\)", q)
        return {
            "vnd": total(
                select_rows(rows, "category", category.lower() if category else None), "amount"
            )
        }
    raise StopAnalysis()


def finish_output(result, call):
    tool = result.pop("next_tool")
    call(tool)
    if tool == "generate_chart":
        result["data"] = {"chart": "bar", "series": result["data"]}
    else:
        result["data"]["format"] = result.pop("format")
    return result


def analyze(query, role, documents, now, previous, call, search=None, *, defer_output=False):
    q = unicodedata.normalize("NFC", query).casefold()
    now = now.astimezone(ZONE)
    scopes = []
    result = {"status": "ok", "data": {}, "sources": [], "citations": []}
    try:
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
        if "tháng trước" in q or "quý trước" in q or "hôm nay" in q:
            call("get_current_datetime")
        if re.search("tháng|quý|ngày gần nhất|/20", q):
            call("resolve_date_range")
        ranges = periods(q, now.date())
        start, end = ranges[0]
        if start and re.search("hai mốc|bắt đầu và kết thúc|ngày đầu và ngày cuối", q):
            result["data"] = {"start": str(start), "end": str(end)}
            return result
        if not start and "hôm nay" in q:
            result["data"] = {"local": now.isoformat(), "timezone": ZONE.key}
            return result
        answers = []
        for start, end in ranges:
            scope = Scope(documents, role, start, end)
            scopes.append(scope)
            answers.append(compute(scope, q, call, search))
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
            require_data(data and all(isinstance(x, (int, float)) for x in data.values()))
            result["next_tool"] = "generate_chart"
        if re.search(r"\b(csv|excel|xlsx|xuất)\b", q):
            require_data(data.get("rows"))
            result["next_tool"] = "export_data"
            result["format"] = "csv" if "csv" in q else "xlsx"
        result["data"] = data
        if not defer_output and "next_tool" in result:
            finish_output(result, call)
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
