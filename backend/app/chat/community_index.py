"""Chunk Community posts and replies for embedding, and search the stored chunks."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.chat.embeddings import EmbeddingClient
from app.core.config import Settings
from app.models.community import CommunityPost, CommunityReply
from app.models.community_embedding import CommunityEmbedding

DELETED_PARENT = "(deleted reply)"


@dataclass(frozen=True)
class CommunityChunk:
    """Text the worker embeds for one post or reply. It never includes author data."""

    post_id: uuid.UUID
    reply_id: uuid.UUID | None
    chunk_index: int
    category: str
    content: str


@dataclass(frozen=True)
class CommunitySearchHit:
    post_id: uuid.UUID
    reply_id: uuid.UUID | None
    post_title: str
    category: str
    posted_at: datetime
    similarity: float
    excerpt: str


def split_words(text: str, max_words: int) -> list[str]:
    """Group paragraphs into pieces of at most max_words, splitting long paragraphs."""
    groups: list[str] = []
    current: list[str] = []
    count = 0
    for paragraph in re.split(r"\n\s*\n", text):
        words = paragraph.split()
        while words:
            room = max_words - count
            if room <= 0:
                groups.append("\n\n".join(current))
                current, count = [], 0
                room = max_words
            piece = words[:room]
            words = words[room:]
            current.append(" ".join(piece))
            count += len(piece)
    if current:
        groups.append("\n\n".join(current))
    return groups


def excerpt(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]) + " …"


def post_chunks(post: CommunityPost, settings: Settings) -> list[CommunityChunk]:
    return [
        CommunityChunk(post.id, None, index, post.category, f"Title: {post.title}\n\n{piece}")
        for index, piece in enumerate(split_words(post.body, settings.community_chunk_words))
    ]


def reply_chunks(
    post: CommunityPost,
    reply: CommunityReply,
    parent: CommunityReply | None,
    settings: Settings,
) -> list[CommunityChunk]:
    if reply.body is None:
        return []
    parent_text = post.body if parent is None else (parent.body or DELETED_PARENT)
    header = f"Post: {post.title}\nReplying to: {excerpt(parent_text, settings.community_parent_excerpt_words)}"
    return [
        CommunityChunk(post.id, reply.id, index, post.category, f"{header}\n\n{piece}")
        for index, piece in enumerate(split_words(reply.body, settings.community_chunk_words))
    ]


def source_hash(chunks: list[CommunityChunk]) -> str:
    digest = hashlib.sha256()
    for chunk in chunks:
        digest.update(chunk.category.encode())
        digest.update(b"\x1f")
        digest.update(chunk.content.encode())
        digest.update(b"\x1e")
    return digest.hexdigest()


class CommunitySearch:
    """Cosine nearest-neighbor lookup over community_embeddings."""

    def __init__(self, session: Session, embedder: EmbeddingClient, settings: Settings) -> None:
        self._session = session
        self._embedder = embedder
        self._min_similarity = settings.community_rag_min_similarity

    def search(self, query: str, *, category: str | None, limit: int) -> list[CommunitySearchHit]:
        distance = CommunityEmbedding.embedding.cosine_distance(self._embedder.embed(query)).label("distance")
        statement = (
            select(
                CommunityEmbedding,
                CommunityPost.title,
                CommunityPost.created_at,
                CommunityPost.edited_at,
                CommunityReply.created_at,
                CommunityReply.edited_at,
                distance,
            )
            .join(CommunityPost, CommunityPost.id == CommunityEmbedding.post_id)
            .outerjoin(
                CommunityReply,
                and_(CommunityReply.post_id == CommunityEmbedding.post_id, CommunityReply.id == CommunityEmbedding.reply_id),
            )
            .where(CommunityReply.deleted_at.is_(None), distance <= 1 - self._min_similarity)
            .order_by(distance)
            .limit(limit)
        )
        if category is not None:
            statement = statement.where(CommunityEmbedding.category == category)
        hits: list[CommunitySearchHit] = []
        for row, title, post_created, post_edited, reply_created, reply_edited, row_distance in self._session.execute(statement):
            if row.reply_id is None:
                posted_at = post_edited or post_created
            else:
                posted_at = reply_edited or reply_created
            hits.append(
                CommunitySearchHit(
                    post_id=row.post_id,
                    reply_id=row.reply_id,
                    post_title=title,
                    category=row.category,
                    posted_at=posted_at,
                    similarity=round(1 - float(row_distance), 3),
                    excerpt=row.content,
                )
            )
        return hits
