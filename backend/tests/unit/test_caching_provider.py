"""Unit tests for the cache-aside market data provider. fakeredis replaces Redis."""

from datetime import date

import fakeredis
import pytest

from app.core.cache import JsonCache
from app.core.config import Settings
from app.core.errors import MarketDataUnavailableError, TickerNotFoundError
from app.market_data.base import PriceBar, StockInfo
from app.market_data.caching_provider import CachingMarketDataProvider, create_market_data_provider
from app.market_data.yfinance_provider import YFinanceProvider

APPLE = StockInfo(symbol="AAPL", name="Apple Inc.", currency="USD", exchange="NMS", quote_type="EQUITY")
BAR = PriceBar(date=date(2026, 1, 2), open=1.0, high=2.0, low=0.5, close=1.5, volume=100)


class FakeProvider:
    """Acts like a `MarketDataProvider`. It counts calls and returns set data or raises a set error."""

    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def get_stock(self, symbol):
        self.calls.append(("stock", symbol))
        if self.error:
            raise self.error
        return APPLE

    def search_stocks(self, query):
        self.calls.append(("search", query))
        return [APPLE]

    def get_price_history(self, symbol, start, end):
        self.calls.append(("history", symbol))
        return [BAR]


def make_provider(inner, server=None):
    redis = fakeredis.FakeRedis(server=server or fakeredis.FakeServer())
    cache = JsonCache(redis, "test:")
    provider = CachingMarketDataProvider(
        inner, cache, stock_ttl_seconds=3600, search_ttl_seconds=600, not_found_ttl_seconds=60,
    )
    return provider, redis


def test_second_get_stock_uses_the_cache():
    inner = FakeProvider()
    provider, redis = make_provider(inner)

    assert provider.get_stock("AAPL") == APPLE
    assert provider.get_stock(" aapl ") == APPLE
    assert inner.calls == [("stock", "AAPL")]
    assert 0 < redis.ttl("test:stock:AAPL") <= 3600


def test_second_search_uses_the_cache():
    inner = FakeProvider()
    provider, redis = make_provider(inner)

    assert provider.search_stocks("Apple") == [APPLE]
    assert provider.search_stocks(" apple ") == [APPLE]
    assert inner.calls == [("search", "Apple")]
    assert 0 < redis.ttl("test:search:apple") <= 600


def test_ticker_not_found_is_cached_for_a_short_time():
    inner = FakeProvider(error=TickerNotFoundError("NOPE"))
    provider, redis = make_provider(inner)

    for _ in range(2):
        with pytest.raises(TickerNotFoundError):
            provider.get_stock("NOPE")
    assert inner.calls == [("stock", "NOPE")]
    assert 0 < redis.ttl("test:stock-missing:NOPE") <= 60


def test_provider_outage_is_not_cached():
    inner = FakeProvider(error=MarketDataUnavailableError())
    provider, _redis = make_provider(inner)

    for _ in range(2):
        with pytest.raises(MarketDataUnavailableError):
            provider.get_stock("AAPL")
    assert len(inner.calls) == 2


def test_redis_failure_calls_the_provider():
    server = fakeredis.FakeServer()
    inner = FakeProvider()
    provider, _redis = make_provider(inner, server)
    server.connected = False

    assert provider.get_stock("AAPL") == APPLE
    assert provider.search_stocks("apple") == [APPLE]
    assert len(inner.calls) == 2


def test_price_history_is_not_cached():
    inner = FakeProvider()
    provider, redis = make_provider(inner)

    for _ in range(2):
        assert provider.get_price_history("AAPL", date(2026, 1, 1), date(2026, 1, 31)) == [BAR]
    assert len(inner.calls) == 2
    assert redis.keys() == []


def test_factory_without_redis_returns_the_plain_provider():
    assert isinstance(create_market_data_provider(Settings(redis_url="")), YFinanceProvider)


def test_factory_with_redis_wraps_the_provider():
    provider = create_market_data_provider(Settings(redis_url="redis://localhost:6379/0"))

    assert isinstance(provider, CachingMarketDataProvider)
