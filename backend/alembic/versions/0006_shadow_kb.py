"""knowledge_bases.is_shadow and parent_kb_id: hidden variant copies of a KB

is_shadow is false for every existing row. parent_kb_id is NULL for normal KBs and points at the parent for a shadow;
deleting the parent deletes its shadows (documents and chunks follow through their own cascades).
documents.storage_key is untouched: each shadow document gets its OWN stored copy of the file, so the unique index
on documents.storage_key still holds.

Revision ID: 0006
Revises: 0005
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("knowledge_bases", sa.Column("is_shadow", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("knowledge_bases", sa.Column("parent_kb_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key("knowledge_bases_parent_kb_id_fkey", "knowledge_bases", "knowledge_bases", ["parent_kb_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_knowledge_bases_parent", "knowledge_bases", ["parent_kb_id"], postgresql_where=sa.text("parent_kb_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_knowledge_bases_parent", table_name="knowledge_bases")
    op.drop_constraint("knowledge_bases_parent_kb_id_fkey", "knowledge_bases", type_="foreignkey")
    op.drop_column("knowledge_bases", "parent_kb_id")
    op.drop_column("knowledge_bases", "is_shadow")
