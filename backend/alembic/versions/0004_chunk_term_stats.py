"""chunks.term_freqs and chunks.term_count: per-chunk BM25 statistics

Both columns are nullable: NULL means "not computed yet". Existing chunks are filled by
`python -m app.scripts.backfill_term_stats`; new chunks are filled at ingestion.

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("chunks", sa.Column("term_freqs", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("chunks", sa.Column("term_count", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("chunks", "term_count")
    op.drop_column("chunks", "term_freqs")
