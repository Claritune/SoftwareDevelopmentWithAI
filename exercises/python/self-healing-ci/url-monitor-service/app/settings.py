from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_path: str = "url_monitor.db"
    coordinator_tick_seconds: int = 5
    default_check_interval_seconds: int = 60
    default_timeout_seconds: int = 10
    default_failure_threshold: int = 3
    host: str = "127.0.0.1"
    port: int = 8000

    # Logging: every log record goes to stderr and, when log_file is set, to that file.
    log_level: str = "INFO"
    log_file: str | None = "logs/url-monitor.log"

    # Optional JSON file with monitors to load at startup (see data/monitors.seed.json).
    seed_file: str | None = None

    model_config = SettingsConfigDict(env_file=".env")


@lru_cache
def get_settings() -> Settings:
    return Settings()
