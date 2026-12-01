"""Community embeddings for Assistant search and the queue that refreshes them."""

import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import Settings
from app.core.db import Base

_EMBED_DIM = Settings.model_fields["chat_embedding_dimensions"].default


class CommunityEmbedding(Base):
    """One searchable chunk of a post (reply_id is null) or of a reply."""

    __tablename__ = "community_embeddings"
    __table_args__ = (
        ForeignKeyConstraint(["post_id"], ["community_posts.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["post_id", "reply_id"],
            ["community_replies.post_id", "community_replies.id"],
            ondelete="CASCADE",
            name="community_embeddings_reply_same_post",
        ),
        UniqueConstraint(
            "post_id", "reply_id", "chunk_index",
            name="community_embeddings_target_chunk",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint("chunk_index >= 0", name="community_embeddings_chunk_index"),
        Index("community_embeddings_reply", "reply_id"),
        Index(
            "community_embeddings_hnsw", "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reply_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    category: Mapped[str] = mapped_column(ForeignKey("community_categories.slug"), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source_hash: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(_EMBED_DIM), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CommunityEmbeddingJob(Base):
    """At most one pending refresh per post or reply."""

    __tablename__ = "community_embedding_jobs"
    __table_args__ = (
        ForeignKeyConstraint(["post_id"], ["community_posts.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(
            ["post_id", "reply_id"],
            ["community_replies.post_id", "community_replies.id"],
            ondelete="CASCADE",
            name="community_embedding_jobs_reply_same_post",
        ),
        UniqueConstraint(
            "post_id", "reply_id",
            name="community_embedding_jobs_target",
            postgresql_nulls_not_distinct=True,
        ),
        Index("community_embedding_jobs_due", "next_attempt_at"),
    )

    # Server-side defaults, because one INSERT ... SELECT can queue many rows.
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, server_default=func.gen_random_uuid())
    post_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    reply_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
