# Decision 015 - Redis cache

Use Redis as a shared cache for calls to external services that do not store their results in PostgreSQL. The cache makes repeated stock searches, ticker checks, and assistant questions faster, and it sends fewer calls to Yahoo Finance and Gemini.

## Decision

- Use the cache-aside pattern. The application reads the cache first. If the key is not in the cache, the application calls the external service, writes the result to the cache with a time to live (TTL), and returns the result. Redis does not call external services.
- Cache only these results:
  - `MarketDataProvider.get_stock` (ticker data).
  - `MarketDataProvider.search_stocks` (search results).
  - `TickerNotFoundError` from `get_stock`, so that repeated bad tickers do not call Yahoo again.
  - Gemini embeddings of assistant questions in the retriever.
- Do not cache price history in Redis. PostgreSQL stores price history (Decision 006).
- Do not cache embeddings during knowledge ingest. Ingest runs rarely, and a cache does not make it faster.
- Keep TTLs short, because correct data is more important than speed. Defaults:

| Data | TTL |
| --- | --- |
| Ticker data | 1 hour |
| Search results | 10 minutes |
| Ticker not found | 1 minute |
| Question embeddings | 24 hours |

- An embedding does not change for the same text, model, and dimensions. The embedding key includes the model and the dimensions, so a change to these settings does not use old vectors. The 24-hour TTL only keeps Redis small.
- Keep the key prefix and all TTLs in Settings. Do not put them in code.
- Store values as JSON. Store stock data with the same fields as `StockInfo`.
- Wrap the existing classes. `CachingMarketDataProvider` implements `MarketDataProvider`, and `CachingEmbeddingClient` has the same methods as `EmbeddingClient`. Factories select the cached class when Redis is configured. Services do not know about the cache.
- Redis is optional. If `REDIS_URL` is empty, the application does not use a cache.
- If Redis fails while the application runs, log a warning and call the external service. Do not show an error to the user.
- `/api/health` shows the cache state: `reachable`, `unreachable`, or `disabled`. An unreachable cache does not make the health check fail.
- Limit Redis memory in Compose. When Redis is full, it removes the least recently used keys.

## Why

- Yahoo Finance limits the number of requests from unofficial clients. Stock search sends one request for each search.
- Users often search for and add the same tickers within a few minutes.
- A cache in the API process is lost on each reload and is not shared between API workers. Redis keeps the cache when the API restarts and shares it between workers.
- Short TTLs limit old data after a ticker changes its name or is removed from an exchange.
- The application must work without Redis, so a cache failure must not stop the application.

## Deferred

- Rate limits for the assistant routes.
- Showing the cache state on the frontend setup page.
