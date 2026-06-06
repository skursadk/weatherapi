import json
import logging
from typing import Any, Optional

from redis.asyncio import Redis

from app.metrics import CACHE_EVENTS

logger = logging.getLogger(__name__)


class WeatherCache:
    def __init__(self, redis: Redis, ttl_seconds: int, stale_ttl_seconds: int):
        self.redis = redis
        self.ttl_seconds = ttl_seconds
        self.stale_ttl_seconds = stale_ttl_seconds

    @staticmethod
    def _fresh_key(location: str) -> str:
        return f"weather:fresh:{location.lower()}"

    @staticmethod
    def _stale_key(location: str) -> str:
        return f"weather:stale:{location.lower()}"

    async def get_fresh(self, location: str) -> Optional[dict[str, Any]]:
        return await self._get(self._fresh_key(location), "hit", "miss")

    async def get_stale(self, location: str) -> Optional[dict[str, Any]]:
        return await self._get(self._stale_key(location), "stale_hit", "stale_miss")

    async def set(self, location: str, payload: dict[str, Any]) -> None:
        try:
            encoded = json.dumps(payload)
            await self.redis.set(self._fresh_key(location), encoded, ex=self.ttl_seconds)
            await self.redis.set(
                self._stale_key(location),
                encoded,
                ex=self.stale_ttl_seconds,
            )
            CACHE_EVENTS.labels(event="set").inc()
        except Exception:
            CACHE_EVENTS.labels(event="error").inc()
            logger.warning("cache_set_failed", exc_info=True)

    async def _get(
        self,
        key: str,
        hit_event: str,
        miss_event: str,
    ) -> Optional[dict[str, Any]]:
        try:
            raw = await self.redis.get(key)
            if raw is None:
                CACHE_EVENTS.labels(event=miss_event).inc()
                return None
            CACHE_EVENTS.labels(event=hit_event).inc()
            return json.loads(raw)
        except Exception:
            CACHE_EVENTS.labels(event="error").inc()
            logger.warning("cache_get_failed", extra={"cache_key": key}, exc_info=True)
            return None
