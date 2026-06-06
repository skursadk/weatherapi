import asyncio
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Any

import asyncpg
import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_fastapi_instrumentator import Instrumentator
from redis.asyncio import Redis
from starlette.middleware.base import BaseHTTPMiddleware

from app.cache import WeatherCache
from app.config import Settings
from app.db import RequestLogRepository
from app.dependencies import AppState
from app.logging import configure_logging
from app.weather import (
    CircuitBreaker,
    OpenWeatherClient,
    WeatherApiClientError,
    WeatherApiError,
)

logger = logging.getLogger(__name__)
LOCATION_RE = re.compile(r"^[A-Za-z][A-Za-z .,'-]{0,79}(,[A-Za-z]{2})?$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not hasattr(request.app.state, "active_condition"):
            request.app.state.active_requests = 0
            request.app.state.active_condition = asyncio.Condition()

        request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = request_id

        async with request.app.state.active_condition:
            request.app.state.active_requests += 1

        started = time.perf_counter()
        response: Response | None = None
        try:
            response = await call_next(request)
            return response
        finally:
            duration = time.perf_counter() - started
            status = getattr(response, "status_code", 500)
            logger.info(
                "request_completed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": status,
                    "duration_ms": int(duration * 1000),
                },
            )
            if response is not None:
                response.headers["x-request-id"] = request_id
            async with request.app.state.active_condition:
                request.app.state.active_requests -= 1
                request.app.state.active_condition.notify_all()


def normalize_location(location: str) -> str:
    normalized = " ".join(location.strip().split())
    if not LOCATION_RE.fullmatch(normalized):
        raise HTTPException(
            status_code=400,
            detail="location must be a city name, optionally followed by a two-letter country code",
        )
    return normalized


async def get_state(request: Request) -> AppState:
    return request.app.state.app_state


def log_entry(
    *,
    request_id: str,
    location: str,
    normalized_location: str,
    source: str,
    status: str,
    http_status: int,
    remote_status: int | None,
    cache_hit: bool,
    duration_ms: int,
    response_body: dict[str, Any] | None,
    error_message: str | None = None,
) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "location": location,
        "normalized_location": normalized_location,
        "source": source,
        "status": status,
        "http_status": http_status,
        "remote_status": remote_status,
        "cache_hit": cache_hit,
        "duration_ms": duration_ms,
        "error_message": error_message,
        "response_body_json": json.dumps(response_body) if response_body is not None else None,
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    configure_logging(settings.log_level)
    state = AppState(settings=settings)
    app.state.app_state = state
    app.state.active_requests = 0
    app.state.active_condition = asyncio.Condition()

    state.http_client = httpx.AsyncClient()
    state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    state.cache = WeatherCache(
        state.redis,
        ttl_seconds=settings.cache_ttl_seconds,
        stale_ttl_seconds=settings.stale_cache_ttl_seconds,
    )
    state.circuit_breaker = CircuitBreaker(
        settings.circuit_failure_threshold,
        settings.circuit_reset_seconds,
    )
    state.weather_client = OpenWeatherClient(state.http_client, settings)

    try:
        state.db_pool = await asyncpg.create_pool(settings.database_url, min_size=1, max_size=5)
        state.request_logs = RequestLogRepository(state.db_pool)
        await state.request_logs.setup()
    except Exception:
        state.request_logs = RequestLogRepository(None)
        logger.error("database_startup_failed", exc_info=True)

    try:
        yield
    finally:
        deadline = time.monotonic() + settings.shutdown_drain_timeout_seconds
        async with app.state.active_condition:
            while app.state.active_requests > 0 and time.monotonic() < deadline:
                await app.state.active_condition.wait()

        if state.http_client:
            await state.http_client.aclose()
        if state.redis:
            await state.redis.aclose()
        if state.db_pool:
            await state.db_pool.close()


app = FastAPI(title="Weather API Proxy Service", lifespan=lifespan)
app.add_middleware(RequestContextMiddleware)
Instrumentator().instrument(app).expose(app, include_in_schema=False)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready(state: Annotated[AppState, Depends(get_state)]) -> dict[str, Any]:
    checks: dict[str, bool] = {
        "open_weather_api_key": bool(state.settings.open_weather_api_key),
        "redis": False,
        "postgres": False,
    }

    try:
        if state.redis:
            checks["redis"] = bool(await state.redis.ping())
    except Exception:
        logger.error("redis_readiness_failed", exc_info=True)

    try:
        if state.db_pool:
            async with state.db_pool.acquire() as conn:
                checks["postgres"] = bool(await conn.fetchval("SELECT 1"))
    except Exception:
        logger.error("postgres_readiness_failed", exc_info=True)

    if not checks["open_weather_api_key"]:
        raise HTTPException(status_code=503, detail={"status": "not_ready", "checks": checks})

    degraded = not checks["redis"] or not checks["postgres"]
    return {"status": "ready", "degraded": degraded, "checks": checks}


@app.get("/weather/{location}")
async def weather(
    location: str,
    background_tasks: BackgroundTasks,
    request: Request,
    state: Annotated[AppState, Depends(get_state)],
) -> JSONResponse:
    started = time.perf_counter()
    normalized_location = normalize_location(location)
    request_id = request.state.request_id

    if not state.settings.open_weather_api_key:
        raise HTTPException(status_code=503, detail="weather provider is not configured")

    fresh = await state.cache.get_fresh(normalized_location) if state.cache else None
    if fresh is not None:
        duration_ms = int((time.perf_counter() - started) * 1000)
        background_tasks.add_task(
            state.request_logs.insert,
            log_entry(
                request_id=request_id,
                location=location,
                normalized_location=normalized_location,
                source="cache",
                status="success",
                http_status=200,
                remote_status=None,
                cache_hit=True,
                duration_ms=duration_ms,
                response_body=fresh,
            ),
        )
        return JSONResponse(
            {
                "source": "cache",
                "location": normalized_location,
                "data": fresh,
            },
            background=background_tasks,
        )

    if state.circuit_breaker and state.circuit_breaker.is_open:
        return await stale_or_unavailable(
            location=location,
            normalized_location=normalized_location,
            request_id=request_id,
            started=started,
            background_tasks=background_tasks,
            state=state,
            error_message="weather provider circuit is open",
        )

    try:
        result = await state.weather_client.fetch(normalized_location)
        if state.circuit_breaker:
            state.circuit_breaker.record_success()
        if state.cache:
            await state.cache.set(normalized_location, result.payload)

        duration_ms = int((time.perf_counter() - started) * 1000)
        background_tasks.add_task(
            state.request_logs.insert,
            log_entry(
                request_id=request_id,
                location=location,
                normalized_location=normalized_location,
                source="remote",
                status="success",
                http_status=200,
                remote_status=result.remote_status,
                cache_hit=False,
                duration_ms=duration_ms,
                response_body=result.payload,
            ),
        )
        return JSONResponse(
            {
                "source": "remote",
                "location": normalized_location,
                "data": result.payload,
            },
            background=background_tasks,
        )
    except WeatherApiClientError as exc:
        duration_ms = int((time.perf_counter() - started) * 1000)
        background_tasks.add_task(
            state.request_logs.insert,
            log_entry(
                request_id=request_id,
                location=location,
                normalized_location=normalized_location,
                source="remote",
                status="failure",
                http_status=exc.status_code or 400,
                remote_status=exc.status_code,
                cache_hit=False,
                duration_ms=duration_ms,
                response_body=None,
                error_message=str(exc),
            ),
        )
        return JSONResponse(
            {"detail": "weather provider rejected the location or API key"},
            status_code=exc.status_code or 400,
            background=background_tasks,
        )
    except WeatherApiError as exc:
        if state.circuit_breaker:
            state.circuit_breaker.record_failure()
        return await stale_or_unavailable(
            location=location,
            normalized_location=normalized_location,
            request_id=request_id,
            started=started,
            background_tasks=background_tasks,
            state=state,
            error_message=str(exc),
            remote_status=exc.status_code,
        )


async def stale_or_unavailable(
    *,
    location: str,
    normalized_location: str,
    request_id: str,
    started: float,
    background_tasks: BackgroundTasks,
    state: AppState,
    error_message: str,
    remote_status: int | None = None,
) -> JSONResponse:
    stale = await state.cache.get_stale(normalized_location) if state.cache else None
    duration_ms = int((time.perf_counter() - started) * 1000)
    if stale is not None:
        background_tasks.add_task(
            state.request_logs.insert,
            log_entry(
                request_id=request_id,
                location=location,
                normalized_location=normalized_location,
                source="stale_cache",
                status="success",
                http_status=200,
                remote_status=remote_status,
                cache_hit=True,
                duration_ms=duration_ms,
                response_body=stale,
                error_message=error_message,
            ),
        )
        return JSONResponse(
            {
                "source": "stale_cache",
                "location": normalized_location,
                "warning": "weather provider unavailable; returned cached data",
                "data": stale,
            },
            background=background_tasks,
        )

    background_tasks.add_task(
        state.request_logs.insert,
        log_entry(
            request_id=request_id,
            location=location,
            normalized_location=normalized_location,
            source="remote",
            status="failure",
            http_status=503,
            remote_status=remote_status,
            cache_hit=False,
            duration_ms=duration_ms,
            response_body=None,
            error_message=error_message,
        ),
    )
    return JSONResponse(
        {"detail": "weather provider unavailable and no cached data exists"},
        status_code=503,
        background=background_tasks,
    )
