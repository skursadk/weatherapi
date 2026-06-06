from dataclasses import dataclass
from typing import Optional

import asyncpg
import httpx
from redis.asyncio import Redis

from app.cache import WeatherCache
from app.config import Settings
from app.db import RequestLogRepository
from app.weather import CircuitBreaker, OpenWeatherClient


@dataclass
class AppState:
    settings: Settings
    http_client: Optional[httpx.AsyncClient] = None
    redis: Optional[Redis] = None
    db_pool: Optional[asyncpg.Pool] = None
    cache: Optional[WeatherCache] = None
    request_logs: Optional[RequestLogRepository] = None
    weather_client: Optional[OpenWeatherClient] = None
    circuit_breaker: Optional[CircuitBreaker] = None
