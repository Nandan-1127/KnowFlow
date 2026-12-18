"""knowledge_bases.embedding_target and embedding_error: state of the re-embedding job

Both nullable. embedding_target is the model being embedded right now (NULL = no job running);
embedding_error is the reason the last job failed (NULL = none).

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge_bases", sa.Column("embedding_target", sa.Text(), nullable=True))
    op.add_column("knowledge_bases", sa.Column("embedding_error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("knowledge_bases", "embedding_error")
    op.drop_column("knowledge_bases", "embedding_target")
