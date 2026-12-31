from hashlib import sha256
from uuid import UUID

from sqlalchemy import ForeignKey
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from tools.database import Base


class ModelAssignment(Base):
    __tablename__ = "model_assignments"

    experiment_id: Mapped[UUID] = mapped_column(primary_key=True)
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    conversation_id: Mapped[UUID] = mapped_column(primary_key=True)
    variant: Mapped[str]
    model: Mapped[str]


def choose_model(database, settings, actor, conversation_id, trace):
    if not settings.llm_experiment_enabled or actor.user_id not in settings.llm_experiment_accounts:
        return settings
    experiment = settings.llm_experiment_id
    key = (experiment, actor.user_id, conversation_id)
    with database.begin() as db:
        assignment = db.get(ModelAssignment, key)
        if assignment is None:
            bucket = (
                int.from_bytes(sha256(b"".join(value.bytes for value in key)).digest()[:8]) % 100
            )
            variant = "B" if bucket < settings.llm_experiment_b_percent else "A"
            model = settings.llm_experiment_model_b if variant == "B" else settings.llm_model
            db.execute(
                insert(ModelAssignment)
                .values(
                    experiment_id=experiment,
                    account_id=actor.user_id,
                    conversation_id=conversation_id,
                    variant=variant,
                    model=model,
                )
                .on_conflict_do_nothing()
            )
            assignment = db.get(ModelAssignment, key)
    with trace.step(
        "model_experiment",
        kind="span",
        metadata={
            "experiment_id": str(experiment),
            "variant": assignment.variant,
        },
    ):
        pass
    update = {"llm_model": assignment.model}
    if assignment.variant == "B":
        update.update(
            llm_input_usd_per_million=settings.llm_experiment_b_input_rate,
            llm_output_usd_per_million=settings.llm_experiment_b_output_rate,
        )
    return settings.model_copy(update=update)
