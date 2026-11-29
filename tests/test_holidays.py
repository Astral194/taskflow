import os

import httpx
import pytest
from fastapi.testclient import TestClient
from redis import Redis
from redis.exceptions import ConnectionError

from app.config import settings
from app.main import app
from app.routes.holidays import get_cache, get_http_get

HOLIDAYS = [
    {
        "date": "2026-07-04",
        "name": "Independence Day",
        "countryCode": "US",
        "nationalHoliday": True,
        "subdivisionCodes": None,
        "holidayTypes": ["Public"],
    }
]
URL = "/api/v1/holidays/2026/US"
KEY = "taskflow:holidays:v4:2026:US"


class Cache:
    def __init__(self):
        self.values = {}
        self.expirations = {}
        self.offline = False

    def get(self, key):
        if self.offline:
            raise ConnectionError("Redis offline")
        return self.values.get(key)

    def setex(self, key, ttl, value):
        if self.offline:
            raise ConnectionError("Redis offline")
        self.values[key] = value
        self.expirations[key] = ttl


@pytest.fixture
def holidays():
    cache = Cache()
    calls = []
    state = {"status": 200, "payload": HOLIDAYS}

    def fetch(url, *, timeout):
        calls.append((url, timeout))
        return httpx.Response(
            state["status"], json=state["payload"], request=httpx.Request("GET", url)
        )

    app.dependency_overrides[get_cache] = lambda: cache
    app.dependency_overrides[get_http_get] = lambda: fetch
    try:
        with TestClient(app) as client:
            yield client, cache, calls, state
    finally:
        app.dependency_overrides.clear()


def test_cache_normalizes_country_and_sets_ttl(holidays):
    client, cache, calls, _ = holidays
    assert client.get(URL.lower()).json() == HOLIDAYS
    assert client.get(URL).json() == HOLIDAYS
    assert calls == [("https://nagerholidays.com/api/v4/Holidays/US/2026", 4)]
    assert cache.expirations == {KEY: settings.holiday_cache_seconds}


def test_cache_failure_falls_back_to_provider(holidays):
    client, cache, calls, _ = holidays
    cache.offline = True
    assert client.get(URL).json() == HOLIDAYS
    assert len(calls) == 1


def test_invalid_cache_is_replaced(holidays):
    client, cache, calls, _ = holidays
    cache.values[KEY] = b"invalid"
    assert client.get(URL).json() == HOLIDAYS
    assert cache.values[KEY] != b"invalid"
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("upstream", "payload", "expected"), [(404, [], 404), (503, [], 502), (200, [{}], 502)]
)
def test_provider_failure_is_not_cached(holidays, upstream, payload, expected):
    client, cache, _, state = holidays
    state.update(status=upstream, payload=payload)
    assert client.get(URL).status_code == expected
    assert cache.values == {}


def test_invalid_path_does_not_call_provider(holidays):
    client, _, calls, _ = holidays
    assert client.get("/api/v1/holidays/2026/USA").status_code == 422
    assert calls == []


def test_real_redis_cache(holidays):
    url = os.getenv("TEST_REDIS_URL")
    if not url:
        pytest.skip("TEST_REDIS_URL is required for the Redis integration test")
    client, _, calls, _ = holidays
    with Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2) as cache:
        cache.delete(KEY)
        app.dependency_overrides[get_cache] = lambda: cache
        try:
            assert client.get(URL).json() == HOLIDAYS
            assert 0 < cache.ttl(KEY) <= settings.holiday_cache_seconds
            assert client.get(URL).json() == HOLIDAYS
            assert len(calls) == 1
        finally:
            cache.delete(KEY)
