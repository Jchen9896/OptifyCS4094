"""Add Community embeddings and their refresh queue.

Revision ID: 20261130_0009
Revises: 20261112_0008
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "20261130_0009"
down_revision = "20261112_0008"
branch_labels = None
depends_on = None

EMBED_DIM = 768


def _target_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), primary_key=True),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("reply_id", sa.Uuid(), nullable=True),
    ]


def _target_constraints(prefix: str) -> list[sa.ForeignKeyConstraint]:
    return [
        sa.ForeignKeyConstraint(["post_id"], ["community_posts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["post_id", "reply_id"], ["community_replies.post_id", "community_replies.id"],
            ondelete="CASCADE", name=f"{prefix}_reply_same_post",
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "community_embeddings",
        *_target_columns(),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("source_hash", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(EMBED_DIM), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        *_target_constraints("community_embeddings"),
        sa.ForeignKeyConstraint(["category"], ["community_categories.slug"]),
        sa.UniqueConstraint(
            "post_id", "reply_id", "chunk_index",
            name="community_embeddings_target_chunk", postgresql_nulls_not_distinct=True,
        ),
        sa.CheckConstraint("chunk_index >= 0", name="community_embeddings_chunk_index"),
    )
    op.create_index("community_embeddings_reply", "community_embeddings", ["reply_id"])
    op.create_index(
        "community_embeddings_hnsw", "community_embeddings", ["embedding"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_table(
        "community_embedding_jobs",
        *_target_columns(),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("leased_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        *_target_constraints("community_embedding_jobs"),
        sa.UniqueConstraint(
            "post_id", "reply_id",
            name="community_embedding_jobs_target", postgresql_nulls_not_distinct=True,
        ),
    )
    op.create_index("community_embedding_jobs_due", "community_embedding_jobs", ["next_attempt_at"])
    op.execute("INSERT INTO community_embedding_jobs (post_id) SELECT id FROM community_posts")
    op.execute(
        "INSERT INTO community_embedding_jobs (post_id, reply_id) "
        "SELECT post_id, id FROM community_replies WHERE deleted_at IS NULL"
    )


def downgrade() -> None:
    op.drop_index("community_embedding_jobs_due", table_name="community_embedding_jobs")
    op.drop_table("community_embedding_jobs")
    op.drop_index("community_embeddings_hnsw", table_name="community_embeddings")
    op.drop_index("community_embeddings_reply", table_name="community_embeddings")
    op.drop_table("community_embeddings")
