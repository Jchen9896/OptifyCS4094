"""Unit tests for the question embedding cache. fakeredis replaces Redis."""

import hashlib

import fakeredis

from app.chat.caching_embeddings import CachingEmbeddingClient, create_embedding_client
from app.chat.embeddings import EmbeddingClient
from app.core.cache import JsonCache
from app.core.config import Settings

VECTOR = [0.25, -0.5, 0.75]


class FakeEmbedder:
    """Acts like an `EmbeddingClient`. It records each text and returns a set vector."""

    def __init__(self):
        self.texts = []

    def embed(self, text):
        self.texts.append(text)
        return VECTOR


def make_client(inner, server=None, model="model-a", dimensions=3):
    redis = fakeredis.FakeRedis(server=server or fakeredis.FakeServer())
    cache = JsonCache(redis, "test:")
    client = CachingEmbeddingClient(inner, cache, model=model, dimensions=dimensions, ttl_seconds=86_400)
    return client, redis


def test_second_embed_uses_the_cache():
    inner = FakeEmbedder()
    client, _redis = make_client(inner)

    assert client.embed("What is diversification?") == VECTOR
    assert client.embed("What is diversification?") == VECTOR
    assert inner.texts == ["What is diversification?"]


def test_key_has_model_dimensions_hash_and_ttl():
    inner = FakeEmbedder()
    client, redis = make_client(inner)

    client.embed("hello")

    key = f"test:embed:model-a:3:{hashlib.sha256(b'hello').hexdigest()}"
    assert redis.exists(key)
    assert 0 < redis.ttl(key) <= 86_400


def test_other_model_does_not_reuse_vectors():
    inner = FakeEmbedder()
    server = fakeredis.FakeServer()
    first, _redis = make_client(inner, server, model="model-a")
    second, _redis = make_client(inner, server, model="model-b")

    first.embed("hello")
    second.embed("hello")

    assert inner.texts == ["hello", "hello"]


def test_redis_failure_calls_gemini():
    server = fakeredis.FakeServer()
    inner = FakeEmbedder()
    client, _redis = make_client(inner, server)
    server.connected = False

    assert client.embed("hello") == VECTOR
    assert inner.texts == ["hello"]


def test_factory_without_redis_returns_the_plain_client():
    settings = Settings(gemini_api_key="test-key", redis_url="")

    assert isinstance(create_embedding_client(settings), EmbeddingClient)


def test_factory_with_redis_wraps_the_client():
    settings = Settings(gemini_api_key="test-key", redis_url="redis://localhost:6379/0")

    assert isinstance(create_embedding_client(settings), CachingEmbeddingClient)
