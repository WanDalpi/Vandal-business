"""Allow knowledge chunks to be stored without external embeddings.

Revision ID: 0019_knowledge_optional_embeddings
Revises: 0018_assistant_chat_history
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision: str = "0019_knowledge_optional_embeddings"
down_revision: Union[str, None] = "0018_assistant_chat_history"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "knowledge_chunks",
        "embedding",
        existing_type=Vector(1536),
        existing_nullable=False,
        nullable=True,
    )


def downgrade() -> None:
    has_keyword_only_chunks = op.get_bind().execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM public.knowledge_chunks WHERE embedding IS NULL)")
    ).scalar()
    if has_keyword_only_chunks:
        raise RuntimeError(
            "Cannot require embeddings while keyword-only knowledge chunks exist; "
            "re-embed or remove those chunks before downgrading."
        )
    op.alter_column(
        "knowledge_chunks",
        "embedding",
        existing_type=Vector(1536),
        existing_nullable=True,
        nullable=False,
    )
