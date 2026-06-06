from prometheus_client import Counter


CACHE_EVENTS = Counter(
    "weather_proxy_cache_events_total",
    "Cache events",
    ["event"],
)
REMOTE_EVENTS = Counter(
    "weather_proxy_remote_api_events_total",
    "Remote weather API events",
    ["event"],
)
DB_LOG_EVENTS = Counter(
    "weather_proxy_db_log_events_total",
    "Best-effort request log writes to Postgres",
    ["event"],
)
