from datetime import datetime
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import DateTime, String, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from tools.database import Base
from tools.documents import published_docs

ROOT = Path(__file__).resolve().parents[2]
POLICY = sha256(
    b"".join((ROOT / "config" / name).read_bytes() for name in ("fields.csv", "tools.csv"))
).hexdigest()


class Preference(Base):
    __tablename__ = "chat_preferences"
    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    file_format: Mapped[str] = mapped_column(String(4))


class Turn(Base):
    __tablename__ = "chat_turns"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(index=True)
    conversation_id: Mapped[UUID] = mapped_column(index=True)
    role: Mapped[str]
    policy: Mapped[str]
    versions: Mapped[dict] = mapped_column(JSONB)
    payload: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def valid(self, actor, docs):
        return (
            self.user_id == actor.user_id
            and self.role == actor.role
            and self.policy == POLICY
            and all(
                k in docs and docs[k].published_at.isoformat() == v
                for k, v in self.versions.items()
            )
        )


def previous_turn(db, actor, conversation_id):
    turn = db.scalar(
        select(Turn)
        .where(Turn.user_id == actor.user_id, Turn.conversation_id == conversation_id)
        .order_by(Turn.created_at.desc())
        .limit(1)
    )
    if turn and turn.valid(actor, published_docs(db, turn.versions)):
        return turn
    return None
