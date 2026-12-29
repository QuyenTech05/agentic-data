"""Persist the requested month independently of each document's coverage."""

import sqlalchemy as sa
from alembic import op

revision = "0005_overtime_period"
down_revision = "0004_overtime"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("overtime_results", sa.Column("period", sa.String(7)))
    # Before this revision both sources were required to match the month exactly.
    op.execute(
        """UPDATE overtime_results AS r SET period = to_char(d.data_from, 'YYYY-MM')
           FROM documents AS d WHERE d.id = r.attendance_source"""
    )
    op.alter_column("overtime_results", "period", nullable=False)


def downgrade():
    op.drop_column("overtime_results", "period")
