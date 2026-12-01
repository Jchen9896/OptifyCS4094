"""Embed queued Community posts and replies. Run: python -m app.chat.community_worker"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.chat.community_index import CommunityChunk, post_chunks, reply_chunks, source_hash
from app.chat.embeddings import EmbeddingClient
from app.core.config import Settings, get_settings
from app.models.community import CommunityPost, CommunityReply
from app.models.community_embedding import CommunityEmbedding, CommunityEmbeddingJob

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class JobLease:
    id: uuid.UUID
    post_id: uuid.UUID
    reply_id: uuid.UUID | None
    version: int
    attempts: int


def lease_due_jobs(session: Session, settings: Settings) -> list[JobLease]:
    """Claim due jobs in a short transaction so user writes never wait on Gemini."""
    now = datetime.now(timezone.utc)
    jobs = session.scalars(
        select(CommunityEmbeddingJob)
        .where(
            CommunityEmbeddingJob.next_attempt_at <= func.now(),
            CommunityEmbeddingJob.attempts < settings.community_worker_max_attempts,
            or_(CommunityEmbeddingJob.leased_until.is_(None), CommunityEmbeddingJob.leased_until < func.now()),
        )
        .order_by(CommunityEmbeddingJob.next_attempt_at)
        .limit(settings.community_worker_batch_size)
        .with_for_update(skip_locked=True)
    ).all()
    leases = [JobLease(job.id, job.post_id, job.reply_id, job.version, job.attempts) for job in jobs]
    for job in jobs:
        job.leased_until = now + timedelta(seconds=settings.community_worker_lease_seconds)
    session.commit()
    return leases


def target_chunks(session: Session, lease: JobLease, settings: Settings) -> list[CommunityChunk]:
    """Chunks for the job's post or reply, or none if it was deleted."""
    post = session.get(CommunityPost, lease.post_id)
    if post is None:
        return []
    if lease.reply_id is None:
        return post_chunks(post, settings)
    reply = session.scalar(
        select(CommunityReply).where(CommunityReply.post_id == lease.post_id, CommunityReply.id == lease.reply_id)
    )
    if reply is None or reply.deleted_at is not None:
        return []
    parent = None
    if reply.parent_reply_id is not None:
        parent = session.scalar(
            select(CommunityReply).where(CommunityReply.post_id == lease.post_id, CommunityReply.id == reply.parent_reply_id)
        )
    return reply_chunks(post, reply, parent, settings)


def _target_filter(model, lease: JobLease):
    reply_match = model.reply_id.is_(None) if lease.reply_id is None else model.reply_id == lease.reply_id
    return (model.post_id == lease.post_id, reply_match)


def _stored_hash(session: Session, lease: JobLease) -> str | None:
    return session.scalar(select(CommunityEmbedding.source_hash).where(*_target_filter(CommunityEmbedding, lease)).limit(1))


def finish(
    session: Session,
    lease: JobLease,
    chunks: list[CommunityChunk] | None,
    vectors: list[list[float]] | None,
    digest: str | None,
) -> bool:
    """Commit new vectors only if the job still exists at the leased version.

    chunks=None keeps the stored vectors (content unchanged). An empty list removes them.
    Returns True when the job was completed.
    """
    job = session.scalar(select(CommunityEmbeddingJob).where(CommunityEmbeddingJob.id == lease.id).with_for_update())
    if job is None:
        session.rollback()
        return False
    if job.version != lease.version:
        job.leased_until = None
        session.commit()
        return False
    if chunks is not None:
        session.execute(delete(CommunityEmbedding).where(*_target_filter(CommunityEmbedding, lease)))
        for chunk, vector in zip(chunks, vectors or []):
            session.add(
                CommunityEmbedding(
                    post_id=chunk.post_id,
                    reply_id=chunk.reply_id,
                    chunk_index=chunk.chunk_index,
                    category=chunk.category,
                    content=chunk.content,
                    source_hash=digest,
                    embedding=vector,
                )
            )
    session.delete(job)
    session.commit()
    return True


def fail(session: Session, lease: JobLease, error: Exception, settings: Settings) -> None:
    """Back off and release the lease. A newer edit already reset the job, so leave its attempts alone."""
    job = session.scalar(select(CommunityEmbeddingJob).where(CommunityEmbeddingJob.id == lease.id).with_for_update())
    if job is not None:
        job.leased_until = None
        if job.version == lease.version:
            delay = settings.community_worker_backoff_base_seconds * 2**lease.attempts
            job.attempts = lease.attempts + 1
            job.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
            job.last_error = f"{type(error).__name__}: {error}"[:2000]
    session.commit()


def process_job(session: Session, embedder: EmbeddingClient, lease: JobLease, settings: Settings) -> bool:
    chunks = target_chunks(session, lease, settings)
    digest = source_hash(chunks) if chunks else None
    unchanged = digest is not None and digest == _stored_hash(session, lease)
    session.rollback()
    if unchanged:
        return finish(session, lease, None, None, None)
    if not chunks:
        return finish(session, lease, [], [], None)
    try:
        vectors = embedder.embed_many([chunk.content for chunk in chunks])
    except Exception as error:  # noqa: BLE001 - any embedding failure is retried with backoff
        logger.warning("Embedding failed for Community job %s: %s", lease.id, error)
        fail(session, lease, error, settings)
        return False
    return finish(session, lease, chunks, vectors, digest)


def run_once(session_factory: Callable[[], Session], embedder: EmbeddingClient, settings: Settings) -> int:
    """Process one batch of due jobs. Returns how many leases were taken."""
    with session_factory() as session:
        leases = lease_due_jobs(session, settings)
    for lease in leases:
        with session_factory() as session:
            try:
                process_job(session, embedder, lease, settings)
            except Exception:
                session.rollback()
                logger.exception("Community job %s failed; its lease will expire and retry.", lease.id)
    return len(leases)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    if not settings.gemini_api_key:
        logger.warning("GEMINI_API_KEY is not set. Community jobs will wait until the worker restarts with a key.")
        while True:
            time.sleep(3600)
    from app.core.db import SessionLocal

    embedder = EmbeddingClient(settings)
    logger.info("Community embedding worker started.")
    while True:
        if run_once(SessionLocal, embedder, settings) == 0:
            time.sleep(settings.community_worker_poll_seconds)


if __name__ == "__main__":
    main()
