import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.dependencies import AppState
from app.main import app
from app.weather import (
    CircuitBreaker,
    OpenWeatherClient,
    WeatherApiClientError,
    WeatherApiError,
)


def test_settings_build_connection_urls_from_components():
    settings = Settings(
        open_weather_api_key="test-key",
        redis_host="redis",
        redis_port=6379,
        redis_db=2,
        db_user="weather user",
        db_password="p@ss word",
        db_host="postgres",
        db_port=5432,
        db_name="weather",
    )

    assert settings.redis_url == "redis://redis:6379/2"
    assert (
        settings.database_url
        == "postgresql://weather+user:p%40ss+word@postgres:5432/weather"
    )


class FakeCache:
    def __init__(self):
        self.fresh = None
        self.stale = None
        self.saved = None

    async def get_fresh(self, location):
        return self.fresh

    async def get_stale(self, location):
        return self.stale

    async def set(self, location, payload):
        self.saved = (location, payload)


class FakeLogs:
    def __init__(self):
        self.entries = []

    async def insert(self, entry):
        self.entries.append(entry)


class FakeWeatherClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload or {"name": "Istanbul", "main": {"temp": 21.0}}
        self.error = error

    async def fetch(self, location):
        if self.error:
            raise self.error
        return type("WeatherResult", (), {"payload": self.payload, "remote_status": 200})


class FakeRedis:
    def __init__(self, error=False):
        self.error = error

    async def ping(self):
        if self.error:
            raise RuntimeError("redis down")
        return True


class FakePool:
    def __init__(self, error=False):
        self.error = error

    def acquire(self):
        if self.error:
            raise RuntimeError("postgres down")
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def fetchval(self, query):
        return 1


@pytest.fixture
def test_state():
    return AppState(
        settings=Settings(open_weather_api_key="test-key"),
        cache=FakeCache(),
        request_logs=FakeLogs(),
        weather_client=FakeWeatherClient(),
        circuit_breaker=CircuitBreaker(3, 60),
    )


@pytest.fixture(autouse=True)
def override_state(test_state):
    app.state.app_state = test_state
    app.state.active_requests = 0
    app.state.active_condition = asyncio.Condition()
    yield
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_weather_fetches_remote_and_caches(test_state):
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/weather/Istanbul")

    assert response.status_code == 200
    assert response.json()["source"] == "remote"
    assert test_state.cache.saved[0] == "Istanbul"
    assert test_state.request_logs.entries[0]["source"] == "remote"


@pytest.mark.asyncio
async def test_weather_uses_fresh_cache(test_state):
    test_state.cache.fresh = {"name": "Istanbul", "main": {"temp": 20.0}}

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/weather/Istanbul")

    assert response.status_code == 200
    assert response.json()["source"] == "cache"


@pytest.mark.asyncio
async def test_weather_returns_stale_cache_when_remote_fails(test_state):
    test_state.weather_client = FakeWeatherClient(error=WeatherApiError("boom", 503))
    test_state.cache.stale = {"name": "Istanbul", "main": {"temp": 19.0}}

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/weather/Istanbul")

    assert response.status_code == 200
    assert response.json()["source"] == "stale_cache"


@pytest.mark.asyncio
async def test_weather_returns_503_without_cache(test_state):
    test_state.weather_client = FakeWeatherClient(error=WeatherApiError("boom", 503))

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/weather/Istanbul")

    assert response.status_code == 503


@pytest.mark.asyncio
async def test_weather_preserves_remote_client_error(test_state):
    test_state.weather_client = FakeWeatherClient(
        error=WeatherApiClientError("not found", 404)
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/weather/NoSuchCityOpenWeatherXYZ")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_weather_rejects_invalid_location():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/weather/%3Cscript%3E")

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_ready_is_degraded_but_200_when_optional_dependencies_fail(test_state):
    test_state.redis = FakeRedis(error=True)
    test_state.db_pool = FakePool(error=True)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["degraded"] is True
    assert body["checks"]["redis"] is False
    assert body["checks"]["postgres"] is False


@pytest.mark.asyncio
async def test_ready_fails_when_open_weather_key_is_missing(test_state):
    test_state.settings = Settings(open_weather_api_key="")
    test_state.redis = FakeRedis()
    test_state.db_pool = FakePool()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/ready")

    assert response.status_code == 503
