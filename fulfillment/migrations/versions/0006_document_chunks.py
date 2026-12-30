"""Keep the DOCX index in the same transaction as the publication."""

from alembic import op

revision = "0006_document_chunks"
down_revision = "0005_overtime_period"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE document_chunks (
            document_id uuid REFERENCES documents(id) ON DELETE CASCADE,
            ordinal integer NOT NULL,
            published_at timestamptz NOT NULL,
            embedding vector(512) NOT NULL,
            PRIMARY KEY (document_id, ordinal)
        )
    """)


def downgrade():
    op.drop_table("document_chunks")
