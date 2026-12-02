"""Unit tests for the JSON cache. fakeredis replaces the Redis server."""

import fakeredis

from app.core.cache import JsonCache, create_json_cache
from app.core.config import Settings


def make_cache(server=None):
    redis = fakeredis.FakeRedis(server=server or fakeredis.FakeServer())
    return JsonCache(redis, "test:"), redis


def stop(server):
    server.connected = False


def test_stored_value_is_returned():
    cache, _redis = make_cache()

    cache.set("stock:AAPL", {"symbol": "AAPL"}, ttl_seconds=60)

    assert cache.get("stock:AAPL") == {"symbol": "AAPL"}


def test_key_has_prefix_and_ttl():
    cache, redis = make_cache()

    cache.set("stock:AAPL", {"symbol": "AAPL"}, ttl_seconds=60)

    assert redis.exists("test:stock:AAPL")
    assert 0 < redis.ttl("test:stock:AAPL") <= 60


def test_missing_key_returns_none():
    cache, _redis = make_cache()

    assert cache.get("stock:MISSING") is None


def test_bad_json_acts_like_a_miss():
    cache, redis = make_cache()
    redis.set("test:stock:AAPL", "not json")

    assert cache.get("stock:AAPL") is None


def test_redis_failure_acts_like_a_miss_and_logs(caplog):
    server = fakeredis.FakeServer()
    cache, _redis = make_cache(server)
    stop(server)

    cache.set("stock:AAPL", {"symbol": "AAPL"}, ttl_seconds=60)

    assert cache.get("stock:AAPL") is None
    assert "Cache write failed" in caplog.text
    assert "Cache read failed" in caplog.text


def test_reachable_state():
    server = fakeredis.FakeServer()
    cache, _redis = make_cache(server)

    assert cache.is_reachable() is True
    stop(server)
    assert cache.is_reachable() is False


def test_empty_url_disables_the_cache():
    assert create_json_cache(Settings(redis_url="")) is None


def test_url_creates_a_cache():
    assert isinstance(create_json_cache(Settings(redis_url="redis://localhost:6379/0")), JsonCache)
