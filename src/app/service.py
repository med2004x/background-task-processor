from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from typing import Any, Awaitable, Callable

from src.app.handlers import HANDLERS
from src.app.models import TaskCreateRequest, TaskListResponse, TaskResponse
from src.app.store import ConflictError, NotFoundError, TaskStore


class TaskService:
    def __init__(
        self,
        store: TaskStore,
        logger: logging.Logger,
        worker_poll_interval_ms: int,
        schedule_scan_interval_ms: int,
        cleanup_interval_seconds: int,
        completed_ttl_seconds: int,
    ) -> None:
        self._store = store
        self._logger = logger
        self._worker_poll_interval = worker_poll_interval_ms / 1000
        self._schedule_scan_interval = schedule_scan_interval_ms / 1000
        self._cleanup_interval_seconds = cleanup_interval_seconds
        self._completed_ttl_seconds = completed_ttl_seconds
        self._tasks: list[asyncio.Task[None]] = []

    async def enqueue(self, payload: TaskCreateRequest) -> TaskResponse:
        if payload.task_type not in HANDLERS:
            raise ConflictError(f"unsupported task_type '{payload.task_type}'")
        return await self._store.enqueue_task(payload)

    async def get_task(self, task_id: str) -> TaskResponse:
        return await self._store.get_task(task_id)

    async def list_tasks(self, status: str | None, limit: int) -> TaskListResponse:
        return TaskListResponse(tasks=await self._store.list_tasks(status, limit))

    async def list_dead_tasks(self, limit: int) -> TaskListResponse:
        return TaskListResponse(tasks=await self._store.list_dead_tasks(limit))

    async def retry_dead_task(self, task_id: str) -> TaskResponse:
        return await self._store.retry_dead_task(task_id)

    async def start(self) -> None:
        if self._tasks:
            return
        self._tasks = [
            asyncio.create_task(self._worker_loop(), name="task-worker"),
            asyncio.create_task(self._scheduler_loop(), name="task-scheduler"),
            asyncio.create_task(self._cleanup_loop(), name="task-cleanup"),
        ]

    async def stop(self) -> None:
        if not self._tasks:
            return
        for task in self._tasks:
            task.cancel()
        for task in self._tasks:
            with suppress(asyncio.CancelledError):
                await task
        self._tasks = []

    async def queue_counts(self) -> dict[str, int]:
        return await self._store.queue_counts()

    async def _worker_loop(self) -> None:
        while True:
            task = await self._store.claim_pending_task()
            if task is None:
                await asyncio.sleep(self._worker_poll_interval)
                continue
            handler = HANDLERS[task.task_type]
            try:
                result = await handler(task.payload, task.attempts)
                await self._store.complete_task(str(task.id), result)
                self._logger.info("task completed", extra={"task_id": str(task.id), "task_type": task.task_type})
            except Exception as exc:  # pragma: no cover
                updated = await self._store.schedule_retry(task, str(exc))
                self._logger.warning(
                    "task failed",
                    extra={
                        "task_id": str(task.id),
                        "task_type": task.task_type,
                        "status": updated.status,
                        "error": str(exc),
                    },
                )

    async def _scheduler_loop(self) -> None:
        while True:
            released = await self._store.release_due_tasks()
            if released:
                self._logger.info("released scheduled tasks", extra={"released": released})
            await asyncio.sleep(self._schedule_scan_interval)

    async def _cleanup_loop(self) -> None:
        while True:
            removed = await self._store.cleanup_completed(self._completed_ttl_seconds)
            if removed:
                self._logger.info("cleaned completed tasks", extra={"removed": removed})
            await asyncio.sleep(self._cleanup_interval_seconds)


def map_domain_error(exc: Exception) -> tuple[int, str]:
    if isinstance(exc, ConflictError):
        return 409, str(exc)
    if isinstance(exc, NotFoundError):
        return 404, str(exc)
    return 500, "internal server error"
