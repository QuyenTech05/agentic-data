import sqlalchemy as sa
from alembic import op

revision = "0004_overtime"
down_revision = "0003_hr_documents"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "overtime_results",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column(
            "employee_source",
            sa.Uuid(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("employee_version", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "attendance_source",
            sa.Uuid(),
            sa.ForeignKey("documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("attendance_version", sa.DateTime(timezone=True), nullable=False),
        sa.Column("warehouse_id", sa.String(32), nullable=False),
        sa.Column("min_hours", sa.Numeric(8, 2), nullable=False),
    )
    op.create_table(
        "exports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "result_id",
            sa.Uuid(),
            sa.ForeignKey("overtime_results.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("format", sa.String(4), nullable=False),
        sa.Column("fields", sa.JSON(), nullable=False),
    )
    op.create_index("ix_exports_result_id", "exports", ["result_id"])


def downgrade():
    op.drop_table("exports")
    op.drop_table("overtime_results")
