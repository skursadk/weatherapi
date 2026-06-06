import logging
from typing import Any, Optional

import asyncpg

from app.metrics import DB_LOG_EVENTS

logger = logging.getLogger(__name__)


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS weather_request_logs (
    id BIGSERIAL PRIMARY KEY,
    request_id TEXT NOT NULL,
    location TEXT NOT NULL,
    normalized_location TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    http_status INTEGER NOT NULL,
    remote_status INTEGER,
    cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
    duration_ms INTEGER NOT NULL,
    error_message TEXT,
    response_body JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""

INSERT_SQL = """
INSERT INTO weather_request_logs (
    request_id,
    location,
    normalized_location,
    source,
    status,
    http_status,
    remote_status,
    cache_hit,
    duration_ms,
    error_message,
    response_body
) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11::jsonb);
"""


class RequestLogRepository:
    def __init__(self, pool: Optional[asyncpg.Pool]):
        self.pool = pool

    async def setup(self) -> None:
        if self.pool is None:
            return
        async with self.pool.acquire() as conn:
            await conn.execute(CREATE_TABLE_SQL)

    async def insert(self, entry: dict[str, Any]) -> None:
        if self.pool is None:
            DB_LOG_EVENTS.labels(event="skipped").inc()
            return
        try:
            async with self.pool.acquire() as conn:
                await conn.execute(
                    INSERT_SQL,
                    entry["request_id"],
                    entry["location"],
                    entry["normalized_location"],
                    entry["source"],
                    entry["status"],
                    entry["http_status"],
                    entry.get("remote_status"),
                    entry["cache_hit"],
                    entry["duration_ms"],
                    entry.get("error_message"),
                    entry.get("response_body_json"),
                )
            DB_LOG_EVENTS.labels(event="success").inc()
        except Exception:
            DB_LOG_EVENTS.labels(event="failure").inc()
            logger.warning(
                "request_log_insert_failed",
                extra={"request_id": entry.get("request_id")},
                exc_info=True,
            )
