"""Community embedding queue, worker, and Assistant search on PostgreSQL."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.chat import community_worker
from app.chat.community_index import CommunitySearch
from app.chat.tools import COMMUNITY_CATEGORIES, COMMUNITY_NOTICE, ToolExecutor, community_citations
from app.core.config import Settings
from app.core.current_user import CommunityPrincipal
from app.models.community_embedding import CommunityEmbedding, CommunityEmbeddingJob
from app.repositories.community_repository import CommunityRepository
from app.schemas.community import PostCreate, PostUpdate, ReplyCreate, ReplyUpdate
from app.services.community_service import CommunityService

VOCABULARY = ("maxweight", "volatility", "dividends", "bonds")
SETTINGS = Settings(community_rag_min_similarity=0.5, community_worker_backoff_base_seconds=30)


class KeywordEmbedder:
    """Deterministic vectors: one dimension per vocabulary word, plus a small constant."""

    def __init__(self):
        self.calls: list[str] = []
        self.before_return = None

    def embed(self, value: str) -> list[float]:
        vector = [0.0] * SETTINGS.chat_embedding_dimensions
        lowered = value.lower()
        for index, word in enumerate(VOCABULARY):
            vector[index] = float(lowered.count(word))
        vector[-1] = 0.01
        return vector

    def embed_many(self, values: list[str]) -> list[list[float]]:
        self.calls.extend(values)
        vectors = [self.embed(value) for value in values]
        if self.before_return is not None:
            hook, self.before_return = self.before_return, None
            hook()
        return vectors


class FailingEmbedder:
    def embed_many(self, values):
        raise RuntimeError("rate limited")


@pytest.fixture
def forum(community_test_engine):
    factory = sessionmaker(bind=community_test_engine)
    user_id = uuid.uuid4()
    with community_test_engine.begin() as connection:
        connection.execute(
            text("INSERT INTO users (id,email,oauth_provider,oauth_subject) VALUES (:id,:email,'clerk',:subject)"),
            {"id": user_id, "email": f"{user_id}@example.test", "subject": str(user_id)},
        )
    principal = CommunityPrincipal(user_id, "Taylor Secret", None)

    def act(action):
        with factory() as session:
            result = action(CommunityService(CommunityRepository(session)), principal)
            session.commit()
            return result

    yield factory, act
    with community_test_engine.begin() as connection:
        connection.execute(text("DELETE FROM community_posts WHERE author_id=:id"), {"id": user_id})
        connection.execute(text("DELETE FROM users WHERE id=:id"), {"id": user_id})


def jobs(factory, post_id):
    with factory() as session:
        return {
            (row.reply_id, row.version)
            for row in session.scalars(select(CommunityEmbeddingJob).where(CommunityEmbeddingJob.post_id == post_id))
        }


def chunks(factory, post_id):
    with factory() as session:
        return {
            row.reply_id: row.content
            for row in session.scalars(select(CommunityEmbedding).where(CommunityEmbedding.post_id == post_id))
        }


def drain(factory, embedder):
    while community_worker.run_once(factory, embedder, SETTINGS):
        pass


def test_writes_queue_jobs_and_reply_deletion_removes_quoted_text_at_once(forum):
    factory, act = forum
    embedder = KeywordEmbedder()
    post = act(lambda service, me: service.create_post(me, PostCreate(title="Maxweight question", body="How do you set maxweight?", category="question")))
    parent = act(lambda service, me: service.create_reply(post.id, me, ReplyCreate(body="Secret parent maxweight advice")))
    child = act(lambda service, me: service.create_reply(post.id, me, ReplyCreate(body="Agree on maxweight", parent_reply_id=parent.id)))
    assert jobs(factory, post.id) == {(None, 1), (parent.id, 1), (child.id, 1)}

    drain(factory, embedder)
    stored = chunks(factory, post.id)
    assert jobs(factory, post.id) == set()
    assert stored[None] == "Title: Maxweight question\n\nHow do you set maxweight?"
    assert stored[child.id].startswith("Post: Maxweight question\nReplying to: Secret parent maxweight advice")
    assert all("Taylor" not in content for content in stored.values())

    act(lambda service, me: service.update_post(post.id, me, PostUpdate(title="Renamed", category="discussion")))
    assert jobs(factory, post.id) == {(None, 1), (parent.id, 1), (child.id, 1)}
    drain(factory, embedder)
    assert chunks(factory, post.id)[child.id].startswith("Post: Renamed")
    with factory() as session:
        categories = set(session.scalars(select(CommunityEmbedding.category).where(CommunityEmbedding.post_id == post.id)))
    assert categories == {"discussion"}

    act(lambda service, me: service.update_reply(post.id, child.id, me, ReplyUpdate(body="Edited child")))
    act(lambda service, me: service.update_reply(post.id, child.id, me, ReplyUpdate(body="Edited child again")))
    assert jobs(factory, post.id) == {(child.id, 2)}
    drain(factory, embedder)

    act(lambda service, me: service.delete_reply(post.id, parent.id, me))
    stored = chunks(factory, post.id)
    assert parent.id not in stored and child.id not in stored
    assert jobs(factory, post.id) == {(child.id, 1)}
    drain(factory, embedder)
    assert "(deleted reply)" in chunks(factory, post.id)[child.id]
    assert "Secret parent" not in chunks(factory, post.id)[child.id]

    act(lambda service, me: service.delete_post(post.id, me))
    assert chunks(factory, post.id) == {} and jobs(factory, post.id) == set()


def test_worker_discards_vectors_for_text_edited_or_deleted_during_embedding(forum):
    factory, act = forum
    embedder = KeywordEmbedder()
    post = act(lambda service, me: service.create_post(me, PostCreate(title="Bonds", body="Old bonds text", category="discussion")))
    embedder.before_return = lambda: act(lambda service, me: service.update_post(post.id, me, PostUpdate(body="New bonds text")))
    with factory() as session:
        leases = [lease for lease in community_worker.lease_due_jobs(session, SETTINGS) if lease.post_id == post.id]
    with factory() as session:
        assert community_worker.process_job(session, embedder, leases[0], SETTINGS) is False
    assert chunks(factory, post.id) == {}
    assert jobs(factory, post.id) == {(None, 2)}
    drain(factory, embedder)
    assert chunks(factory, post.id)[None].endswith("New bonds text")

    reply = act(lambda service, me: service.create_reply(post.id, me, ReplyCreate(body="Short-lived bonds reply")))
    embedder.before_return = lambda: act(lambda service, me: service.delete_reply(post.id, reply.id, me))
    drain(factory, embedder)
    assert reply.id not in chunks(factory, post.id)
    assert jobs(factory, post.id) == set()


def test_worker_backs_off_after_failure_and_skips_unchanged_content(forum):
    factory, act = forum
    post = act(lambda service, me: service.create_post(me, PostCreate(title="Dividends", body="Dividends talk", category="discussion")))
    before = datetime.now(timezone.utc)
    community_worker.run_once(factory, FailingEmbedder(), SETTINGS)
    with factory() as session:
        job = session.scalar(select(CommunityEmbeddingJob).where(CommunityEmbeddingJob.post_id == post.id))
        assert job.attempts == 1 and job.leased_until is None
        assert "rate limited" in job.last_error
        assert job.next_attempt_at >= before + timedelta(seconds=29)
        leased = community_worker.lease_due_jobs(session, SETTINGS)
        assert post.id not in {lease.post_id for lease in leased}
        session.execute(text("UPDATE community_embedding_jobs SET leased_until=NULL, next_attempt_at=now() WHERE post_id=:id"), {"id": post.id})
        session.commit()

    embedder = KeywordEmbedder()
    drain(factory, embedder)
    assert chunks(factory, post.id)
    embedder.calls.clear()
    with factory() as session:
        CommunityRepository(session).queue_post_embedding(post.id)
        session.commit()
    drain(factory, embedder)
    assert embedder.calls == [] and jobs(factory, post.id) == set()


def test_search_community_filters_by_category_and_similarity_without_authors(forum):
    factory, act = forum
    embedder = KeywordEmbedder()
    with factory() as session:
        assert set(session.scalars(text("SELECT slug FROM community_categories"))) == set(COMMUNITY_CATEGORIES)
    question = act(lambda service, me: service.create_post(me, PostCreate(title="Volatility targets", body="What volatility do you target?", category="question")))
    act(lambda service, me: service.create_post(me, PostCreate(title="Volatility diary", body="My volatility this week", category="discussion")))
    act(lambda service, me: service.create_post(me, PostCreate(title="Dividends", body="Only dividends here", category="discussion")))
    drain(factory, embedder)

    with factory() as session:
        executor = ToolExecutor(session, uuid.uuid4(), CommunitySearch(session, embedder, SETTINGS))
        result = executor.execute_read("search_community", {"query": "volatility", "category": "question", "limit": 50})
        everything = executor.execute_read("search_community", {"query": "volatility"})
        with pytest.raises(ValueError):
            executor.execute_read("search_community", {"query": "volatility", "category": "moderation"})

    assert result["notice"] == COMMUNITY_NOTICE
    assert [hit["post_id"] for hit in result["results"]] == [str(question.id)]
    assert result["results"][0]["type"] == "post" and result["results"][0]["similarity"] > 0.9
    titles = {hit["post_title"] for hit in everything["results"]}
    assert {"Volatility targets", "Volatility diary"} <= titles and "Dividends" not in titles
    assert "Taylor" not in str(everything)
    assert community_citations(result) == [
        {"kind": "community", "slug": str(question.id), "heading": "Volatility targets", "url": f"/community/{question.id}"}
    ]
