from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    HR = "HR"
    ACCOUNTING = "ACCOUNTING"
    FINANCE = "FINANCE"
    OPERATIONS = "OPERATIONS"


@dataclass(frozen=True)
class Actor:
    user_id: UUID
    role: Role


class Denied(Exception):
    pass


def require_tool(actor: Actor, name: str, registered: dict[str, frozenset[Role]]) -> None:
    if actor.role not in registered.get(name, ()):
        raise Denied("forbidden")


def require_uploader(actor: Actor, uploaded_by: UUID) -> None:
    if actor.user_id != uploaded_by:
        raise Denied("forbidden")
