"""JSON cache on Redis for results from external services (Decision 015)."""

import json
import logging
from functools import lru_cache
from typing import Any

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings

logger = logging.getLogger(__name__)


class JsonCache:
    """Store JSON values with a TTL. A Redis failure is logged and acts like a cache miss."""

    def __init__(self, redis: Redis, key_prefix: str) -> None:
        self._redis = redis
        self._key_prefix = key_prefix

    def get(self, key: str) -> Any | None:
        """Return the stored value, or None if the key is missing or Redis fails."""
        full_key = self._key_prefix + key
        try:
            raw = self._redis.get(full_key)
            return json.loads(raw) if raw is not None else None
        except (RedisError, ValueError) as exc:
            logger.warning("Cache read failed for %s: %s", full_key, exc)
            return None

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        """Store `value` for `ttl_seconds`. Do nothing if Redis fails."""
        full_key = self._key_prefix + key
        try:
            self._redis.set(full_key, json.dumps(value), ex=ttl_seconds)
        except RedisError as exc:
            logger.warning("Cache write failed for %s: %s", full_key, exc)

    def is_reachable(self) -> bool:
        try:
            return bool(self._redis.ping())
        except RedisError:
            return False


# Factories run on each request. Share one connection pool for each URL.
@lru_cache
def _redis_client(url: str, socket_timeout: float) -> Redis:
    return Redis.from_url(url, socket_timeout=socket_timeout, socket_connect_timeout=socket_timeout)


def create_json_cache(settings: Settings) -> JsonCache | None:
    """Return a cache for the configured Redis, or None if `redis_url` is empty."""
    if not settings.redis_url:
        return None
    client = _redis_client(settings.redis_url, settings.cache_socket_timeout_seconds)
    return JsonCache(client, settings.cache_key_prefix)
