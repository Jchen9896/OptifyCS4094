"""API tests for the health check. Fakes replace PostgreSQL, and fakeredis replaces Redis."""

import fakeredis
import pytest
from fastapi.testclient import TestClient

from app.api.routes.health import get_cache
from app.core.cache import JsonCache
from app.core.db import get_db
from app.main import create_app


class FakeSession:
    def __init__(self, error=None):
        self.error = error

    def execute(self, _statement):
        if self.error:
            raise self.error


def check(cache, session=None):
    app = create_app()
    app.dependency_overrides[get_db] = lambda: session or FakeSession()
    app.dependency_overrides[get_cache] = lambda: cache
    return TestClient(app).get("/api/health")


def make_cache(connected):
    server = fakeredis.FakeServer()
    server.connected = connected
    return JsonCache(fakeredis.FakeRedis(server=server), "test:")


@pytest.mark.parametrize(
    ("cache", "state"),
    [(None, "disabled"), (make_cache(True), "reachable"), (make_cache(False), "unreachable")],
)
def test_health_shows_the_cache_state_and_stays_ok(cache, state):
    response = check(cache)

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["cache"] == state


def test_database_failure_still_fails_the_check():
    response = check(None, FakeSession(error=RuntimeError("down")))

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "database_unreachable"
