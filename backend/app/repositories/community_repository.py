"""Database reads and flushes for Community records."""

import uuid
from datetime import datetime

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.models.community import CommunityCategory, CommunityPost, CommunityReply
from app.models.community_embedding import CommunityEmbedding, CommunityEmbeddingJob
from app.models.user import User


class CommunityRepository:
    def __init__(self, db: Session):
        self._db = db

    def categories(self) -> list[CommunityCategory]:
        return list(self._db.scalars(select(CommunityCategory).order_by(CommunityCategory.slug)))

    def list_posts(self, category: str | None, after: tuple[datetime, uuid.UUID] | None, limit: int):
        query = select(CommunityPost).where(CommunityPost.category == category) if category else select(CommunityPost)
        if after:
            query = query.where(
                or_(CommunityPost.created_at < after[0], and_(CommunityPost.created_at == after[0], CommunityPost.id < after[1]))
            )
        return list(self._db.scalars(query.options(selectinload(CommunityPost.author)).order_by(CommunityPost.created_at.desc(), CommunityPost.id.desc()).limit(limit)))

    def post(self, post_id: uuid.UUID) -> CommunityPost | None:
        return self._db.get(CommunityPost, post_id)

    def locked_post(self, post_id: uuid.UUID, *, update: bool) -> CommunityPost | None:
        query = select(CommunityPost).where(CommunityPost.id == post_id)
        lock = query.with_for_update() if update else query.with_for_update(read=True, key_share=True)
        return self._db.scalar(lock)

    def lock_user(self, user_id: uuid.UUID) -> User | None:
        return self._db.scalar(select(User).where(User.id == user_id).with_for_update())

    def list_replies(self, post_id: uuid.UUID, parent_id: uuid.UUID | None, after, limit: int):
        query = select(CommunityReply).where(
            CommunityReply.post_id == post_id,
            CommunityReply.parent_reply_id == parent_id,
        )
        if after:
            query = query.where(
                or_(CommunityReply.created_at > after[0], and_(CommunityReply.created_at == after[0], CommunityReply.id > after[1]))
            )
        return list(self._db.scalars(query.options(selectinload(CommunityReply.author)).order_by(CommunityReply.created_at, CommunityReply.id).limit(limit)))

    def reply(self, post_id: uuid.UUID, reply_id: uuid.UUID, *, update: bool = False) -> CommunityReply | None:
        query = select(CommunityReply).where(CommunityReply.post_id == post_id, CommunityReply.id == reply_id)
        return self._db.scalar(query.with_for_update() if update else query)

    def save(self, row):
        self._db.add(row)
        self._db.flush()
        return row

    def delete(self, row) -> None:
        self._db.delete(row)
        self._db.flush()

    def flush(self) -> None:
        self._db.flush()

    def queue_post_embedding(self, post_id: uuid.UUID) -> None:
        self._queue(insert(CommunityEmbeddingJob).values(post_id=post_id, reply_id=None))

    def queue_reply_embeddings(self, post_id: uuid.UUID, *, reply_id: uuid.UUID | None = None, parent_id: uuid.UUID | None = None, all_replies: bool = False) -> None:
        """Queue one reply, the live children of parent_id, or every live reply of the post."""
        query = select(CommunityReply.post_id, CommunityReply.id).where(
            CommunityReply.post_id == post_id, CommunityReply.deleted_at.is_(None)
        )
        if reply_id is not None:
            query = query.where(CommunityReply.id == reply_id)
        elif not all_replies:
            query = query.where(CommunityReply.parent_reply_id == parent_id)
        self._queue(insert(CommunityEmbeddingJob).from_select(["post_id", "reply_id"], query))

    def remove_reply_embeddings(self, post_id: uuid.UUID, reply_id: uuid.UUID) -> None:
        """Drop a deleted reply's vectors and job, and requeue its children, whose vectors quote it.

        Jobs are changed before vectors are deleted: those row locks wait for any worker
        commit in progress, so the vector delete then sees and removes what it wrote.
        """
        self._db.execute(
            delete(CommunityEmbeddingJob).where(CommunityEmbeddingJob.post_id == post_id, CommunityEmbeddingJob.reply_id == reply_id)
        )
        self.queue_reply_embeddings(post_id, parent_id=reply_id)
        children = select(CommunityReply.id).where(CommunityReply.post_id == post_id, CommunityReply.parent_reply_id == reply_id)
        self._db.execute(
            delete(CommunityEmbedding).where(
                CommunityEmbedding.post_id == post_id,
                or_(CommunityEmbedding.reply_id == reply_id, CommunityEmbedding.reply_id.in_(children)),
            )
        )

    def _queue(self, statement) -> None:
        self._db.execute(
            statement.on_conflict_do_update(
                constraint="community_embedding_jobs_target",
                set_={
                    "version": CommunityEmbeddingJob.version + 1,
                    "attempts": 0,
                    "next_attempt_at": func.now(),
                    "last_error": None,
                },
            )
        )
