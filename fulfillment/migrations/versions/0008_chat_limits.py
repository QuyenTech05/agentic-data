"""Shared account quotas, analysis leases, sticky model assignment, and trace indexes."""

import sqlalchemy as sa
from alembic import op

revision = "0008_chat_limits"
down_revision = "0007_chat"
branch_labels = depends_on = None


def upgrade():
    op.create_index("ix_trace_outbox_created_at", "trace_outbox", ["created_at"])
    op.create_index(
        "ix_trace_outbox_pending",
        "trace_outbox",
        ["created_at", "id"],
        postgresql_where=sa.text("sent_at IS NULL"),
    )
    op.create_table(
        "chat_quotas",
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("action", sa.String(), primary_key=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "analysis_leases",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        "model_assignments",
        sa.Column("experiment_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("conversation_id", sa.Uuid(), primary_key=True),
        sa.Column("variant", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
    )


def downgrade():
    op.drop_table("model_assignments")
    op.drop_table("analysis_leases")
    op.drop_table("chat_quotas")
    op.drop_index("ix_trace_outbox_pending", table_name="trace_outbox")
    op.drop_index("ix_trace_outbox_created_at", table_name="trace_outbox")
