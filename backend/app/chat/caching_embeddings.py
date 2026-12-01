"""Cache-aside wrapper for question embeddings (Decision 015)."""

import hashlib

from app.chat.embeddings import EmbeddingClient, TextEmbedder
from app.core.cache import JsonCache, create_json_cache
from app.core.config import Settings


class CachingEmbeddingClient:
    """Read the vector for a text from the cache first. On a miss, call `inner` and store the vector.

    The key includes the model and the dimensions, so a settings change does not reuse old vectors.
    """

    def __init__(
        self,
        inner: TextEmbedder,
        cache: JsonCache,
        *,
        model: str,
        dimensions: int,
        ttl_seconds: int,
    ) -> None:
        self._inner = inner
        self._cache = cache
        self._key_start = f"embed:{model}:{dimensions}:"
        self._ttl_seconds = ttl_seconds

    def embed(self, text: str) -> list[float]:
        key = self._key_start + hashlib.sha256(text.encode("utf-8")).hexdigest()
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        vector = self._inner.embed(text)
        self._cache.set(key, vector, self._ttl_seconds)
        return vector


def create_embedding_client(settings: Settings) -> TextEmbedder:
    """Make the embedder for user questions. Wrap it in the cache when Redis is configured."""
    client = EmbeddingClient(settings)
    cache = create_json_cache(settings)
    if cache is None:
        return client
    return CachingEmbeddingClient(
        client,
        cache,
        model=settings.gemini_embed_model,
        dimensions=settings.chat_embedding_dimensions,
        ttl_seconds=settings.cache_embedding_ttl_seconds,
    )
