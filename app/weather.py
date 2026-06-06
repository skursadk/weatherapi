import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings
from app.metrics import REMOTE_EVENTS

logger = logging.getLogger(__name__)


class WeatherApiError(Exception):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class WeatherApiClientError(WeatherApiError):
    pass


class CircuitBreaker:
    def __init__(self, failure_threshold: int, reset_seconds: int):
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.reset_seconds:
            self.opened_at = None
            self.failures = 0
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = time.monotonic()


@dataclass
class WeatherResult:
    payload: dict[str, Any]
    remote_status: int


class OpenWeatherClient:
    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self.client = client
        self.settings = settings

    async def fetch(self, location: str) -> WeatherResult:
        last_error: Exception | None = None
        attempts = max(1, self.settings.remote_retries + 1)

        for attempt in range(attempts):
            try:
                response = await self.client.get(
                    self.settings.open_weather_base_url,
                    params={
                        "q": location,
                        "appid": self.settings.open_weather_api_key,
                        "units": "metric",
                    },
                    timeout=self.settings.request_timeout_seconds,
                )
                if response.status_code >= 500:
                    raise WeatherApiError(
                        "remote_weather_server_error",
                        status_code=response.status_code,
                    )
                if response.status_code >= 400:
                    REMOTE_EVENTS.labels(event="failure").inc()
                    raise WeatherApiClientError(
                        "remote_weather_rejected_request",
                        status_code=response.status_code,
                    )

                REMOTE_EVENTS.labels(event="success").inc()
                return WeatherResult(
                    payload=response.json(),
                    remote_status=response.status_code,
                )
            except (httpx.TimeoutException, httpx.TransportError, WeatherApiError) as exc:
                last_error = exc
                retryable = not isinstance(exc, WeatherApiError) or (
                    exc.status_code is not None and exc.status_code >= 500
                )
                if not retryable or attempt == attempts - 1:
                    break
                await asyncio.sleep(0.1 * (attempt + 1))

        if isinstance(last_error, WeatherApiClientError):
            logger.info(
                "remote_weather_request_rejected",
                extra={"location": location, "remote_status": last_error.status_code},
            )
            raise last_error

        REMOTE_EVENTS.labels(event="failure").inc()
        status_code = getattr(last_error, "status_code", None)
        logger.warning(
            "remote_weather_request_failed",
            extra={"location": location, "remote_status": status_code},
            exc_info=last_error,
        )
        raise WeatherApiError("remote_weather_unavailable", status_code=status_code)
