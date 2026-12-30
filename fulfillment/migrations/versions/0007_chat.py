"""Account preferences and revocable conversation results."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007_chat"
down_revision = "0006_document_chunks"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "chat_preferences",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("file_format", sa.String(4), nullable=False),
    )
    op.create_table(
        "chat_turns",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=False, index=True),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("policy", sa.String(), nullable=False),
        sa.Column("versions", JSONB, nullable=False),
        sa.Column("payload", JSONB, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )


def downgrade():
    op.drop_table("chat_turns")
    op.drop_table("chat_preferences")
