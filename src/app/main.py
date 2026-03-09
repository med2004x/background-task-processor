from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from redis.asyncio import Redis

from src.app.config import Settings, load_settings
from src.app.middleware import APIKeyMiddleware, RequestLoggingMiddleware
from src.app.models import HealthResponse, TaskCreateRequest, TaskListResponse, TaskResponse
from src.app.service import TaskService, map_domain_error
from src.app.store import TaskStore


def create_app(settings: Settings | None = None) -> FastAPI:
    loaded_settings = settings or load_settings()
    logger = logging.getLogger("background-task-processor")
    logger.handlers.clear()
    logger.addHandler(logging.StreamHandler())
    logger.setLevel(loaded_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        redis = Redis.from_url(loaded_settings.redis_url, decode_responses=True)
        store = TaskStore(redis)
        service = TaskService(
            store=store,
            logger=logger,
            worker_poll_interval_ms=loaded_settings.worker_poll_interval_ms,
            schedule_scan_interval_ms=loaded_settings.schedule_scan_interval_ms,
            cleanup_interval_seconds=loaded_settings.cleanup_interval_seconds,
            completed_ttl_seconds=loaded_settings.completed_ttl_seconds,
        )
        app.state.redis = redis
        app.state.service = service
        await service.start()
        try:
            yield
        finally:
            await service.stop()
            await redis.aclose()

    app = FastAPI(title="background-task-processor", version="1.0.0", lifespan=lifespan)
    app.state.settings = loaded_settings

    app.add_middleware(RequestLoggingMiddleware, logger=logger)
    app.add_middleware(APIKeyMiddleware, api_key=loaded_settings.api_key)

    @app.exception_handler(Exception)
    async def handle_exception(_: Request, exc: Exception) -> JSONResponse:
        status_code, message = map_domain_error(exc)
        if status_code == 500:
            logger.exception("unhandled application error", exc_info=exc)
        return JSONResponse(status_code=status_code, content={"detail": message})

    @app.get("/healthz", response_model=HealthResponse)
    async def healthz() -> HealthResponse:
        counts = await app.state.service.queue_counts()
        return HealthResponse(service="background-task-processor", status="ok", **counts)

    @app.post("/tasks", response_model=TaskResponse, status_code=202)
    async def create_task(payload: TaskCreateRequest) -> TaskResponse:
        return await app.state.service.enqueue(payload)

    @app.get("/tasks", response_model=TaskListResponse)
    async def list_tasks(status: str | None = None, limit: int = 20) -> TaskListResponse:
        effective_limit = max(1, min(limit, app.state.settings.default_page_size * 5))
        return await app.state.service.list_tasks(status, effective_limit)

    @app.get("/tasks/{task_id}", response_model=TaskResponse)
    async def get_task(task_id: str) -> TaskResponse:
        return await app.state.service.get_task(task_id)

    @app.post("/tasks/{task_id}/retry", response_model=TaskResponse)
    async def retry_task(task_id: str) -> TaskResponse:
        return await app.state.service.retry_dead_task(task_id)

    @app.get("/dead-letter", response_model=TaskListResponse)
    async def dead_letter(limit: int = 20) -> TaskListResponse:
        effective_limit = max(1, min(limit, app.state.settings.default_page_size * 5))
        return await app.state.service.list_dead_tasks(effective_limit)

    return app


app = create_app()
