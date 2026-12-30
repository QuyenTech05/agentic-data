from base64 import b64decode
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from api.auth import CurrentActor, Database
from api.documents import event
from guardrails.analytics import StopAnalysis
from knowledge.ingestion import XLSX_MIME
from tools.documents import Document
from tools.mcp_client import MCPUnavailable
from tools.overtime import (
    REPORT_FIELDS,
    REPORT_ROLES,
    Export,
    OvertimeResult,
)
from tools.telemetry import Outcome, Trace
from workflows.overtime import SourceError, enforce_fields, select_sources, source_info

router = APIRouter()


class OvertimeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: str = Field(pattern=r"^[1-9][0-9]{3}-(?:0[1-9]|1[0-2])$")
    warehouse_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    min_hours: Decimal = Field(default=Decimal("30"), ge=0, max_digits=8, decimal_places=2)

    employee_source: UUID | None = None
    attendance_source: UUID | None = None


def save_trace(db, trace, *, failed=False):
    db.add(trace.finish(failed=failed))
    db.commit()


def joined_overtime(request, actor, employees, attendance, period, warehouse, min_hours):
    return request.app.state.mcp.call(
        actor,
        "join_datasets",
        employees=[
            {key: row[key] for key in ("employee_id", "full_name")} for row in employees.rows
        ],
        attendance=[
            {
                key: row[key]
                for key in ("employee_id", "warehouse_id", "work_date", "overtime_hours")
            }
            for row in attendance.rows
        ],
        period=period,
        warehouse=warehouse,
        min_hours=str(min_hours),
    )


@router.post("/reports/overtime", status_code=201)
def overtime(body: OvertimeInput, request: Request, db: Database, actor: CurrentActor):
    trace = Trace(request.state.request_id, "overtime_report")
    if actor.role not in REPORT_ROLES:
        with trace.step("join_datasets") as step:
            step.outcome, step.executed = Outcome.DENIED, False
        event(request, db, actor, "overtime_report", "deny", reason="forbidden")
        save_trace(db, trace, failed=True)
        raise HTTPException(403, "forbidden")
    try:
        with trace.step("search_datasets_by_date"):
            employees, attendance = select_sources(
                db, actor, body.period, body.employee_source, body.attendance_source
            )
            request.app.state.mcp.call(
                actor,
                "search_datasets_by_date",
                documents=[
                    {
                        "document_id": str(d.id),
                        "data_from": d.data_from.isoformat(),
                        "data_to": d.data_to.isoformat(),
                    }
                    for d in (employees, attendance)
                ],
            )
        with trace.step("join_datasets"):
            rows = joined_overtime(
                request,
                actor,
                employees,
                attendance,
                body.period,
                body.warehouse_id,
                body.min_hours,
            )
    except (SourceError, StopAnalysis, MCPUnavailable) as error:
        reason = error.status if isinstance(error, StopAnalysis) else str(error)
        if isinstance(error, MCPUnavailable):
            reason = "mcp_unavailable"
        event(request, db, actor, "overtime_report", "deny", reason=reason)
        save_trace(db, trace, failed=True)
        if isinstance(error, SourceError) and error.choices:
            return JSONResponse({"detail": reason, "choices": error.choices}, status_code=409)
        if reason == "mcp_unavailable":
            raise HTTPException(503, reason) from error
        raise HTTPException(404 if reason == "not_found" else 409, reason) from error
    result = OvertimeResult(
        created_by=actor.user_id,
        employee_source=employees.id,
        employee_version=employees.published_at,
        attendance_source=attendance.id,
        attendance_version=attendance.published_at,
        period=body.period,
        warehouse_id=body.warehouse_id,
        min_hours=body.min_hours,
    )
    db.add(result)
    db.flush()
    event(request, db, actor, "overtime_report", "allow", result.id)
    save_trace(db, trace)
    return {
        "result_id": result.id,
        "fields": REPORT_FIELDS,
        "rows": [{**row, "overtime_hours": float(row["overtime_hours"])} for row in rows],
        "period": body.period,
        "sources": [employees.id, attendance.id],
        "source_details": [source_info(employees), source_info(attendance)],
    }


class ExportInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result_id: UUID
    format: Literal["xlsx", "csv"]
    fields: list[Literal["employee_id", "full_name", "overtime_hours"]] = Field(
        default_factory=lambda: list(REPORT_FIELDS),
        min_length=1,
        max_length=3,
    )


def available_sources(db, actor, result):
    if not result or result.created_by != actor.user_id or actor.role not in REPORT_ROLES:
        raise HTTPException(404, "not_found")
    docs = {
        doc.id: doc
        for doc in db.scalars(
            select(Document)
            .where(
                Document.id.in_((result.employee_source, result.attendance_source)),
                Document.status == "PUBLISHED",
            )
            .order_by(Document.id)
            .with_for_update(read=True)
        )
    }
    employees, attendance = docs.get(result.employee_source), docs.get(result.attendance_source)
    if (
        employees is None
        or attendance is None
        or employees.published_at != result.employee_version
        or attendance.published_at != result.attendance_version
        or not all(enforce_fields(doc, actor) for doc in (employees, attendance))
    ):
        raise HTTPException(404, "not_found")
    return employees, attendance


@router.post("/exports", status_code=201)
def create_export(body: ExportInput, request: Request, db: Database, actor: CurrentActor):
    try:
        if len(set(body.fields)) != len(body.fields):
            raise HTTPException(422, "invalid_request")
        result = db.get(OvertimeResult, body.result_id)
        available_sources(db, actor, result)
    except HTTPException as error:
        event(request, db, actor, "create_export", "deny", body.result_id, reason=error.detail)
        db.commit()
        raise
    export = Export(result_id=result.id, format=body.format, fields=body.fields)
    db.add(export)
    db.flush()
    event(request, db, actor, "create_export", "allow", export.id)
    db.commit()
    return {"export_id": export.id, "status": "ready"}


@router.get("/exports/{export_id}/download")
def download_export(export_id: UUID, request: Request, db: Database, actor: CurrentActor):
    trace = Trace(request.state.request_id, "overtime_export")
    export = db.get(Export, export_id)
    result = db.get(OvertimeResult, export.result_id) if export else None
    try:
        employees, attendance = available_sources(db, actor, result)
    except HTTPException:
        with trace.step("export_data") as step:
            step.outcome, step.executed = Outcome.DENIED, False
        event(request, db, actor, "download_export", "deny", export_id, reason="forbidden")
        save_trace(db, trace, failed=True)
        raise
    try:
        with trace.step("export_data"):
            rows = joined_overtime(
                request,
                actor,
                employees,
                attendance,
                result.period,
                result.warehouse_id,
                result.min_hours,
            )
            data = b64decode(
                request.app.state.mcp.call(
                    actor,
                    "export_data",
                    rows=rows,
                    format=export.format,
                    columns=export.fields,
                    render=True,
                )
            )
    except (StopAnalysis, MCPUnavailable) as error:
        reason = error.status if isinstance(error, StopAnalysis) else "mcp_unavailable"
        event(request, db, actor, "download_export", "deny", export_id, reason=reason)
        save_trace(db, trace, failed=True)
        raise HTTPException(503 if reason == "mcp_unavailable" else 409, reason) from error
    event(request, db, actor, "download_export", "allow", export_id)
    save_trace(db, trace)
    return Response(
        data,
        media_type=XLSX_MIME if export.format == "xlsx" else "text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="overtime.{export.format}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
