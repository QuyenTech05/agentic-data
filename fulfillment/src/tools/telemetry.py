import json
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from time import time_ns
from uuid import UUID, uuid4

import httpx
from sqlalchemy import JSON, DateTime, Index, delete, func, select, text
from sqlalchemy.orm import Mapped, mapped_column

from api.settings import Settings
from tools.database import Base

TRACE_RETENTION = timedelta(days=90)
SPAN_METADATA = frozenset({
    "experiment_id", "intent", "prompt_version", "purpose", "reason", "route", "rubric_version",
    "rule_id", "tool", "variant",
})


class Outcome(StrEnum):
    OK = "ok"
    FAILED = "failed"
    DENIED = "forbidden"


class TraceOutbox(Base):
    __tablename__ = "trace_outbox"
    __table_args__ = (Index("ix_trace_outbox_pending", "created_at", "id",
                            postgresql_where=text("sent_at IS NULL")),)

    id: Mapped[UUID] = mapped_column(primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False,
                               index=True)
    sent_at = mapped_column(DateTime(timezone=True))


@dataclass(frozen=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    cost_source: str = "unknown"

    @classmethod
    def from_rates(cls, input_tokens, output_tokens, input_rate=None, output_rate=None):
        if any(value is None for value in (input_tokens, output_tokens, input_rate, output_rate)):
            return cls(input_tokens, output_tokens)
        cost = (input_tokens * input_rate + output_tokens * output_rate) / Decimal(1_000_000)
        return cls(input_tokens, output_tokens, cost, "configured_rate")


@dataclass
class Step:
    outcome: Outcome = Outcome.OK
    executed: bool = True
    usage: Usage | None = None
    decision: str | None = None
    tool: str | None = None
    attempt: int | None = None
    entries: int | None = None
    result_count: int | None = None


def otlp_attr(key, value):
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    return {"key": key, "value": {"stringValue": value}}


class Trace:
    """Receives only instrumentation metadata from trusted call sites."""

    def __init__(self, request_id: UUID, name: str, *, role=None, policy=None, mode=None):
        self.id = uuid4()
        self.request_id = request_id
        self.name = name
        self.root_id = uuid4().hex[:16]
        self.started_at = time_ns()
        self.spans = []
        self.sequence = 0
        self.context = {key: value for key, value in (
            ("role", role), ("policy_version", policy), ("mode", mode),
        ) if value is not None}
        self.route_recorded = False

    def route(self, route, *, intent=None, rule=None, reason=None):
        if self.route_recorded:
            return
        self.route_recorded = True
        with self.step(f"route.{route}" + (f".{intent}" if intent else ""), kind="span", metadata={
            "route": route, "intent": intent, "rule_id": rule,
            "rubric_version": "1", "reason": reason,
        }):
            pass

    def _span(self, name, kind, started_at, attrs, *, span_id, parent_id=None, failed=False):
        attributes = {
            "langfuse.observation.type": kind,
            "langfuse.trace.name": self.name,
            "langfuse.trace.metadata.request_id": str(self.request_id),
            **attrs,
        }
        span = {
            "traceId": self.id.hex,
            "spanId": span_id,
            "name": name,
            "kind": 1,
            "startTimeUnixNano": str(started_at),
            "endTimeUnixNano": str(max(time_ns(), started_at)),
            "attributes": [otlp_attr(key, value) for key, value in attributes.items()],
            "status": {"code": 2 if failed else 1},
        }
        if parent_id:
            span["parentSpanId"] = parent_id
        return span

    @contextmanager
    def step(self, name: str, *, kind: str = "tool", model: str | None = None, metadata=None):
        self.sequence += 1
        sequence = self.sequence
        started_at = time_ns()
        step = Step()
        try:
            yield step
        except Exception:
            if step.outcome == Outcome.OK:
                step.outcome = Outcome.FAILED
            raise
        finally:
            attrs = {
                "langfuse.observation.metadata.sequence": sequence,
                "langfuse.observation.metadata.outcome": step.outcome,
                "langfuse.observation.metadata.executed": step.executed,
            }
            for key, value in {
                **{key: value for key, value in (metadata or {}).items() if key in SPAN_METADATA},
                "decision": step.decision, "tool": step.tool or (metadata or {}).get("tool"),
                "attempt": step.attempt, "entries": step.entries, "result_count": step.result_count,
            }.items():
                if value is not None:
                    attrs[f"langfuse.observation.metadata.{key}"] = value
            if model is not None:
                attrs["langfuse.observation.model.name"] = model
                usage = step.usage or Usage()
                counts = {
                    key: value
                    for key, value in {
                        "input": usage.input_tokens,
                        "output": usage.output_tokens,
                    }.items()
                    if value is not None
                }
                attrs["langfuse.observation.metadata.cost_source"] = usage.cost_source
                if counts:
                    attrs["langfuse.observation.usage_details"] = json.dumps(counts)
                if usage.cost_usd is not None:
                    attrs["langfuse.observation.cost_details"] = json.dumps(
                        {"total": float(usage.cost_usd)}, allow_nan=False
                    )
                    attrs["langfuse.observation.metadata.currency"] = "USD"
            self.spans.append(
                self._span(
                    name,
                    kind,
                    started_at,
                    attrs,
                    span_id=uuid4().hex[:16],
                    parent_id=self.root_id,
                    failed=step.outcome != Outcome.OK,
                )
            )

    def finish(self, *, failed=False) -> TraceOutbox:
        root = self._span(
            self.name, "span", self.started_at,
            {f"langfuse.trace.metadata.{key}": value for key, value in self.context.items()},
            span_id=self.root_id, failed=failed,
        )
        return TraceOutbox(
            id=self.id,
            payload={
                "resourceSpans": [
                    {
                        "resource": {"attributes": [otlp_attr("service.name", "agentic-data")]},
                        "scopeSpans": [
                            {"scope": {"name": "agentic-data"}, "spans": [root, *self.spans]}
                        ],
                    }
                ],
            },
        )


def expire_traces(db, *, now=None, pending_limit=None):
    cutoff = (now if now is not None else datetime.now(UTC)) - TRACE_RETENTION
    db.execute(delete(TraceOutbox).where(TraceOutbox.created_at <= cutoff))
    if pending_limit is not None:
        excess = (
            select(TraceOutbox.id).where(TraceOutbox.sent_at.is_(None))
            .order_by(TraceOutbox.created_at.desc(), TraceOutbox.id.desc()).offset(pending_limit)
        )
        return db.execute(delete(TraceOutbox).where(TraceOutbox.id.in_(excess))).rowcount
    return 0


def sync_one(db, client: httpx.Client) -> bool:
    row = db.scalar(
        select(TraceOutbox)
        .where(TraceOutbox.sent_at.is_(None), TraceOutbox.created_at > datetime.now(UTC) - TRACE_RETENTION)
        .order_by(TraceOutbox.created_at, TraceOutbox.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if row is None:
        return False
    response = client.post("/api/public/otel/v1/traces", json=row.payload)
    response.raise_for_status()
    if response.content and int(response.json().get("partialSuccess", {}).get("rejectedSpans", 0)):
        raise ValueError("langfuse_rejected_spans")
    row.sent_at = func.now()
    return True


def cloud_client(settings: Settings) -> httpx.Client | None:
    if not (
        settings.langfuse_retention_verified
        and settings.langfuse_project_id
        and settings.langfuse_secret_key
        and settings.langfuse_secret_key.get_secret_value()
    ):
        return None
    return httpx.Client(
        base_url=settings.langfuse_base_url,
        headers={
            "Authorization": f"Bearer {settings.langfuse_secret_key.get_secret_value()}",
            "langfuse-project-id": settings.langfuse_project_id,
            "x-langfuse-ingestion-version": "4",
        },
        timeout=10,
    )
