import csv
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from io import BytesIO, StringIO
from uuid import UUID, uuid4

from openpyxl import Workbook
from sqlalchemy import JSON, DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from guardrails.policy import Role
from tools.database import Base

REPORT_ROLES = frozenset({Role.HR, Role.OPERATIONS})
REPORT_FIELDS = ("employee_id", "full_name", "overtime_hours")


class OvertimeResult(Base):
    __tablename__ = "overtime_results"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_by: Mapped[UUID]
    employee_source: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    employee_version: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attendance_source: Mapped[UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    attendance_version: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period: Mapped[str] = mapped_column(String(7))
    warehouse_id: Mapped[str] = mapped_column(String(32))
    min_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2))


class Export(Base):
    __tablename__ = "exports"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    result_id: Mapped[UUID] = mapped_column(
        ForeignKey("overtime_results.id", ondelete="CASCADE"), index=True
    )
    format: Mapped[str] = mapped_column(String(4))
    fields: Mapped[list] = mapped_column(JSON)


class IncompleteReport(ValueError):
    pass


def report_rows(employee_rows, attendance_rows, warehouse_id, min_hours, period):
    employees = {row["employee_id"]: row["full_name"] for row in employee_rows}
    totals = defaultdict(Decimal)
    for row in attendance_rows:
        if row["warehouse_id"] != warehouse_id or row["work_date"][:7] != period:
            continue
        identifier = row["employee_id"]
        if identifier not in employees:
            raise IncompleteReport("insufficient_data")
        totals[identifier] += Decimal(row["overtime_hours"])
    if not totals:
        raise IncompleteReport("insufficient_data")
    return [
        {"employee_id": identifier, "full_name": employees[identifier], "overtime_hours": total}
        for identifier, total in sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))
        if total > min_hours
    ]


def csv_safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def render_export(rows, format, fields=REPORT_FIELDS):
    if format == "csv":
        buffer = StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(fields)
        writer.writerows([csv_safe(row[field]) for field in fields] for row in rows)
        return buffer.getvalue().encode("utf-8-sig")

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Overtime"
    sheet.append(fields)
    for row_number, row in enumerate(rows, start=2):
        for column_number, field in enumerate(fields, start=1):
            cell = sheet.cell(row=row_number, column=column_number, value=row[field])
            if isinstance(cell.value, str):
                cell.data_type = "s"
    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
