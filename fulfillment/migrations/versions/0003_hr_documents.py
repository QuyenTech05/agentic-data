import sqlalchemy as sa
from alembic import op

revision = "0003_hr_documents"
down_revision = "0002_trace_outbox"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("audit_events", sa.Column("field", sa.String(64)))
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("department", sa.String(20), nullable=False),
        sa.Column("dataset_type", sa.String(4), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=False),
        sa.Column(
            "uploaded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("data_from", sa.Date(), nullable=False),
        sa.Column("data_to", sa.Date(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("reason", sa.String(64)),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("approved", sa.JSON(), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.UniqueConstraint("uploaded_by", "idempotency_key", name="uq_document_upload_key"),
    )
    op.create_index(
        "uq_published_document",
        "documents",
        ["department", "dataset_type", "data_from", "data_to", "sha256"],
        unique=True,
        postgresql_where=sa.text("status = 'PUBLISHED'"),
    )


def downgrade():
    op.drop_table("documents")
    op.drop_column("audit_events", "field")
