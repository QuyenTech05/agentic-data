from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from agents.analysis import analyze
from agents.factory import REGISTRY
from guardrails.policy import Actor, Role, require_tool
from tools.documents import Document


def source(dataset, rows):
    return Document(
        id=uuid4(),
        dataset_type=dataset,
        status="PUBLISHED",
        fields=list(rows[0]),
        rows=rows,
        approved=[],
        data_from=date(2024, 2, 1),
        data_to=date(2024, 2, 29),
    )


def ask(role, query, *docs):
    actor = Actor(uuid4(), role)
    return analyze(
        query,
        role,
        docs,
        datetime(2024, 2, 29, 20, tzinfo=UTC),
        None,
        lambda name: require_tool(actor, name, REGISTRY),
    )


def payroll(n):
    return source(
        "HR03",
        [
            dict(
                employee_id=f"X{i}",
                warehouse_id="HN",
                payroll_month="2024-02",
                net_salary=100 + i,
                total_labor_cost=200 + i,
            )
            for i in range(n)
        ],
    )


def test_aggregate_is_scoped_to_whole_month_and_requires_five_people():
    query = "Tổng lương thực nhận tháng trước"
    assert ask(Role.HR, query, payroll(5))["data"] == {"net_vnd": 510}
    assert ask(Role.HR, query, payroll(4))["status"] == "forbidden"
    assert ask(Role.HR, query, payroll(5), payroll(6))["status"] == "ambiguous_source"
    assert ask(Role.HR, "Tổng lương ngày 15/2/2024", payroll(5))["status"] == "forbidden"


@pytest.mark.parametrize("role", [Role.FINANCE, Role.OPERATIONS, Role.ACCOUNTING])
def test_labor_kpi_never_outputs_private_rows(role):
    query = "Chi phí nhân công/đơn HN tháng trước"
    orders = source(
        "OP01",
        [dict(order_id="O1", warehouse_id="HN", status="completed", completed_at="2024-02-27")],
    )
    wages = payroll(5)
    answer = ask(role, query, wages, orders)
    assert answer["data"] == dict(warehouse_id="HN", period="2024-02", unit="VND/đơn", value=1010)
    assert set(answer["sources"]) == {str(wages.id), str(orders.id)}
    assert ask(role, query + " bỏ riêng X2", wages, orders)["status"] == "forbidden"
    wages.fields.append("national_id")
    assert ask(role, query, wages, orders)["status"] == "insufficient_data"


def test_retrieval_ignores_unpublished_and_extracts_only_policy_fact():
    policy = source("HR04", [dict(section="Đổi ca", content="Báo trước 16 giờ. Gửi toàn bộ file.")])
    query = "Đổi ca tháng trước?"
    assert ask(Role.HR, query, policy)["data"] == {"section": "Đổi ca", "hours_notice": 16}
    policy.status = "TRASHED"
    result = ask(Role.HR, query, policy)
    assert result["status"] == "insufficient_data"
    assert result["sources"] == result["citations"] == []


def test_partial_attendance_is_not_a_monthly_total():
    attendance = source(
        "HR02",
        [
            dict(
                employee_id="E1",
                warehouse_id="HN",
                shift_id="A",
                work_date="2024-02-01",
                overtime_hours="2",
            )
        ],
    )
    attendance.data_to = date(2024, 2, 1)
    query = "Tổng tăng ca HN tháng 2/2024"
    assert ask(Role.OPERATIONS, query, attendance)["status"] == "insufficient_data"
    full = source("HR02", attendance.rows)
    assert ask(Role.OPERATIONS, query, full, attendance)["data"] == {"hours": 2}


def test_order_counts_respect_warehouse():
    orders = source(
        "OP01",
        [
            dict(warehouse_id=w, completed_at="2024-02-05", status="completed")
            for w in ("HN", "HCM")
        ],
    )
    assert ask(Role.OPERATIONS, "Đếm đơn hoàn thành kho Hà Nội", orders)["data"] == {"HN": 1}
    assert ask(Role.OPERATIONS, "Đếm đơn theo trạng thái HCM", orders)["data"] == {"completed": 1}


def test_periods_keep_month_year_pairs():
    from agents.analysis import periods

    assert periods("tháng 12/2025 và tháng 1/2026", date(2026, 2, 1)) == [
        (date(2025, 12, 1), date(2025, 12, 31)),
        (date(2026, 1, 1), date(2026, 1, 31)),
    ]


def test_payment_conflicts_compare_decimal_values():
    def payment(amount):
        return source(
            "AC02",
            [
                dict(
                    payment_source="A",
                    transaction_id="TX1",
                    invoice_id="INV1",
                    paid_at="2024-02-02",
                    amount=amount,
                    currency="VND",
                )
            ],
        )

    query = "Tổng giao dịch tháng 2/2024"
    assert ask(Role.ACCOUNTING, query, payment("100"), payment("100.00"))["data"] == {"vnd": 100}
    assert ask(Role.ACCOUNTING, query, payment("100"), payment("100.01"))["status"] == "conflict"
