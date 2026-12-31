from contextlib import contextmanager
from datetime import datetime, timedelta
from math import ceil
from time import monotonic
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Mapped, mapped_column

from tools.database import Base
from tools.telemetry import Outcome


class ChatQuota(Base):
    __tablename__ = "chat_quotas"

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    action: Mapped[str] = mapped_column(primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    count: Mapped[int]


class AnalysisLease(Base):
    __tablename__ = "analysis_leases"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ChatLimited(Exception):
    def __init__(self, reason, retry_after=None):
        self.reason = reason
        self.retry_after = retry_after


def record_limit(trace, settings, reason, exceeded, retry_after=None):
    decision = (
        "allow"
        if not exceeded
        else "would_limit"
        if settings.chat_limit_mode == "observe"
        else "limit"
    )
    with trace.step("account_limit", kind="span", metadata={"reason": reason}) as step:
        step.decision = decision
        if decision == "limit":
            step.outcome = Outcome.DENIED
            raise ChatLimited(reason, retry_after)


def count_request(database, settings, actor, trace, action):
    limit = (
        settings.chat_requests_per_minute
        if action == "chat"
        else settings.export_requests_per_minute
    )
    if settings.chat_limit_mode == "off" or not limit:
        return
    try:
        with database.begin() as db:
            now = db.scalar(select(func.clock_timestamp()))
            expires = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
            quota = insert(ChatQuota).values(
                account_id=actor.user_id, action=action, expires_at=expires, count=1
            )
            count, expiry = db.execute(
                quota.on_conflict_do_update(
                    index_elements=[ChatQuota.account_id, ChatQuota.action],
                    set_={
                        "expires_at": func.greatest(ChatQuota.expires_at, expires),
                        "count": case(
                            (ChatQuota.expires_at < expires, 1),
                            else_=ChatQuota.count + 1,
                        ),
                    },
                ).returning(ChatQuota.count, ChatQuota.expires_at)
            ).one()
    except SQLAlchemyError:
        record_limit(trace, settings, "limit_store_unavailable", True)
        return
    retry = max(1, ceil((expiry - now).total_seconds()))
    record_limit(trace, settings, f"{action}_rate", count > limit, retry)


@contextmanager
def analysis_slot(database, settings, actor, trace):
    limit = settings.chat_concurrent_analyses
    if settings.chat_limit_mode == "off" or not limit:
        yield None
        return
    identifier = uuid4()
    try:
        with database.begin() as db:
            db.execute(
                select(
                    func.pg_advisory_xact_lock(
                        func.hashtextextended(f"analysis:{actor.user_id}", 0)
                    )
                )
            )
            now = db.scalar(select(func.clock_timestamp()))
            active, earliest = db.execute(
                select(func.count(), func.min(AnalysisLease.expires_at)).where(
                    AnalysisLease.account_id == actor.user_id,
                    AnalysisLease.expires_at > now,
                )
            ).one()
            record_limit(
                trace,
                settings,
                "analysis_concurrency",
                active >= limit,
                max(1, ceil((earliest - now).total_seconds())) if earliest else None,
            )
            deadline = monotonic() + settings.chat_analysis_lease_seconds
            db.add(
                AnalysisLease(
                    id=identifier,
                    account_id=actor.user_id,
                    expires_at=now + timedelta(seconds=settings.chat_analysis_lease_seconds),
                )
            )
    except SQLAlchemyError:
        record_limit(trace, settings, "limit_store_unavailable", True)
        yield None
        return
    try:
        yield deadline
    finally:
        try:
            with database.begin() as db:
                db.execute(delete(AnalysisLease).where(AnalysisLease.id == identifier))
        except SQLAlchemyError:
            with trace.step(
                "account_limit", kind="span", metadata={"reason": "lease_expiry_pending"}
            ):
                pass


def expire_limits(db):
    db.execute(delete(AnalysisLease).where(AnalysisLease.expires_at <= func.now()))
    db.execute(delete(ChatQuota).where(ChatQuota.expires_at <= func.now()))
