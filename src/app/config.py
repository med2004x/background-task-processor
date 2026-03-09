from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_port: int
    api_key: str
    redis_url: str
    log_level: str
    worker_poll_interval_ms: int
    schedule_scan_interval_ms: int
    cleanup_interval_seconds: int
    completed_ttl_seconds: int
    default_page_size: int


def load_settings() -> Settings:
    return Settings(
        app_port=int(os.getenv("APP_PORT", "8095")),
        api_key=os.getenv("API_KEY", "local-task-key"),
        redis_url=os.getenv("REDIS_URL", "redis://redis:6379/0"),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        worker_poll_interval_ms=int(os.getenv("WORKER_POLL_INTERVAL_MS", "200")),
        schedule_scan_interval_ms=int(os.getenv("SCHEDULE_SCAN_INTERVAL_MS", "250")),
        cleanup_interval_seconds=int(os.getenv("CLEANUP_INTERVAL_SECONDS", "15")),
        completed_ttl_seconds=int(os.getenv("COMPLETED_TTL_SECONDS", "300")),
        default_page_size=int(os.getenv("DEFAULT_PAGE_SIZE", "20")),
    )
