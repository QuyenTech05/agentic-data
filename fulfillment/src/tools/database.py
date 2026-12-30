from datetime import datetime
from typing import ClassVar
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, String, Uuid, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from api.settings import Settings
from guardrails.policy import Actor, Role


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {Role: Enum(Role, native_enum=False, create_constraint=True)}


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str]
    role: Mapped[Role]


class LoginSession(Base):
    __tablename__ = "login_sessions"

    token_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    request_id: Mapped[UUID] = mapped_column(index=True)
    actor_id: Mapped[UUID | None] = mapped_column(Uuid)
    role: Mapped[Role | None]
    resource_id: Mapped[UUID | None] = mapped_column(Uuid)
    action: Mapped[str] = mapped_column(String(64))
    decision: Mapped[str] = mapped_column(String(20))
    field: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def database(settings: Settings) -> sessionmaker:
    engine = create_engine(settings.database_dsn(), pool_pre_ping=True)
    return sessionmaker(engine, expire_on_commit=False)


def audit(
    db,
    request_id,
    actor: Actor | None,
    action,
    decision,
    *,
    reason=None,
    resource_id=None,
    field=None,
):
    db.add(
        AuditEvent(
            request_id=request_id,
            actor_id=actor.user_id if actor else None,
            role=actor.role if actor else None,
            action=action,
            decision=decision,
            reason=reason,
            field=field,
            resource_id=resource_id,
        )
    )
