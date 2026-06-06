import os
from dataclasses import dataclass
from urllib.parse import quote_plus

from dotenv import load_dotenv


def _env(*names: str, default: str) -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


@dataclass(frozen=True)
class Settings:
    open_weather_api_key: str
    open_weather_base_url: str = "https://api.openweathermap.org/data/2.5/weather"
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    db_user: str = "weather"
    db_password: str = "weather"
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "weather"
    request_timeout_seconds: float = 2.0
    remote_retries: int = 2
    cache_ttl_seconds: int = 600
    stale_cache_ttl_seconds: int = 3600
    circuit_failure_threshold: int = 3
    circuit_reset_seconds: int = 60
    shutdown_drain_timeout_seconds: float = 10.0
    log_level: str = "INFO"

    @property
    def redis_url(self) -> str:
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"

    @property
    def database_url(self) -> str:
        user = quote_plus(self.db_user)
        password = quote_plus(self.db_password)
        return (
            f"postgresql://{user}:{password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        return cls(
            open_weather_api_key=os.getenv("OPEN_WEATHER_API_KEY", ""),
            open_weather_base_url=os.getenv(
                "OPEN_WEATHER_BASE_URL",
                cls.open_weather_base_url,
            ),
            redis_host=_env("REDIS_HOST", default=cls.redis_host),
            redis_port=int(_env("REDIS_PORT", default=str(cls.redis_port))),
            redis_db=int(_env("REDIS_DB", default=str(cls.redis_db))),
            db_user=_env("DB_USER", "DB_USERNAME", "POSTGRES_USER", default=cls.db_user),
            db_password=_env(
                "DB_PASSWORD",
                "POSTGRES_PASSWORD",
                default=cls.db_password,
            ),
            db_host=_env("DB_HOST", "POSTGRES_HOST", default=cls.db_host),
            db_port=int(_env("DB_PORT", "POSTGRES_PORT", default=str(cls.db_port))),
            db_name=_env("DB_NAME", "POSTGRES_DB", default=cls.db_name),
            request_timeout_seconds=float(os.getenv("REQUEST_TIMEOUT_SECONDS", "2.0")),
            remote_retries=int(os.getenv("REMOTE_RETRIES", "2")),
            cache_ttl_seconds=int(os.getenv("CACHE_TTL_SECONDS", "600")),
            stale_cache_ttl_seconds=int(os.getenv("STALE_CACHE_TTL_SECONDS", "3600")),
            circuit_failure_threshold=int(os.getenv("CIRCUIT_FAILURE_THRESHOLD", "3")),
            circuit_reset_seconds=int(os.getenv("CIRCUIT_RESET_SECONDS", "60")),
            shutdown_drain_timeout_seconds=float(
                os.getenv("SHUTDOWN_DRAIN_TIMEOUT_SECONDS", "10.0")
            ),
            log_level=os.getenv("LOG_LEVEL", "INFO"),
        )
