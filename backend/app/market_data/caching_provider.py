"""Cache-aside wrapper for a market data provider (Decision 015)."""

from dataclasses import asdict
from datetime import date

from app.core.cache import JsonCache, create_json_cache
from app.core.config import Settings
from app.core.errors import TickerNotFoundError
from app.market_data.base import MarketDataProvider, PriceBar, StockInfo
from app.market_data.yfinance_provider import create_yfinance_provider


class CachingMarketDataProvider(MarketDataProvider):
    """Read ticker data and search results from the cache first. On a miss, call `inner` and store the result.

    Provider errors other than `TickerNotFoundError` are not cached.
    """

    def __init__(
        self,
        inner: MarketDataProvider,
        cache: JsonCache,
        *,
        stock_ttl_seconds: int,
        search_ttl_seconds: int,
        not_found_ttl_seconds: int,
    ) -> None:
        self._inner = inner
        self._cache = cache
        self._stock_ttl_seconds = stock_ttl_seconds
        self._search_ttl_seconds = search_ttl_seconds
        self._not_found_ttl_seconds = not_found_ttl_seconds

    def get_stock(self, symbol: str) -> StockInfo:
        normalized = symbol.strip().upper()
        stock_key = f"stock:{normalized}"
        missing_key = f"stock-missing:{normalized}"
        cached = self._cache.get(stock_key)
        if cached is not None:
            return StockInfo(**cached)
        if self._cache.get(missing_key) is not None:
            raise TickerNotFoundError(normalized)

        try:
            stock = self._inner.get_stock(symbol)
        except TickerNotFoundError:
            self._cache.set(missing_key, {"not_found": True}, self._not_found_ttl_seconds)
            raise
        self._cache.set(stock_key, asdict(stock), self._stock_ttl_seconds)
        return stock

    def search_stocks(self, query: str) -> list[StockInfo]:
        key = f"search:{query.strip().lower()}"
        cached = self._cache.get(key)
        if cached is not None:
            return [StockInfo(**item) for item in cached]

        stocks = self._inner.search_stocks(query)
        self._cache.set(key, [asdict(stock) for stock in stocks], self._search_ttl_seconds)
        return stocks

    def get_price_history(self, symbol: str, start: date, end: date) -> list[PriceBar]:
        # PostgreSQL stores price history (Decision 006).
        return self._inner.get_price_history(symbol, start, end)


def create_market_data_provider(settings: Settings) -> MarketDataProvider:
    """Make the yfinance provider. Wrap it in the cache when Redis is configured."""
    provider = create_yfinance_provider(settings)
    cache = create_json_cache(settings)
    if cache is None:
        return provider
    return CachingMarketDataProvider(
        provider,
        cache,
        stock_ttl_seconds=settings.cache_stock_info_ttl_seconds,
        search_ttl_seconds=settings.cache_search_ttl_seconds,
        not_found_ttl_seconds=settings.cache_not_found_ttl_seconds,
    )
