from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from redis.asyncio import Redis

from src.app.models import TaskCreateRequest, TaskResponse


class ConflictError(Exception):
    """Raised when a task cannot transition state."""


class NotFoundError(Exception):
    """Raised when a task does not exist."""


class TaskStore:
    pending_queue = "tasks:pending"
    scheduled_queue = "tasks:scheduled"
    dead_queue = "tasks:dead"
    completed_set = "tasks:completed"
    index = "tasks:index"

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def enqueue_task(self, payload: TaskCreateRequest) -> TaskResponse:
        task_id = str(uuid4())
        now = self._timestamp()
        task = {
            "id": task_id,
            "task_type": payload.task_type,
            "status": "queued",
            "attempts": 0,
            "max_attempts": payload.max_attempts,
            "payload": json.dumps(payload.payload),
            "result": "",
            "last_error": "",
            "queued_at": now,
            "updated_at": now,
        }
        await self._redis.hset(f"task:{task_id}", mapping=task)
        await self._redis.rpush(self.pending_queue, task_id)
        await self._redis.zadd(self.index, {task_id: datetime.now(tz=UTC).timestamp()})
        return await self.get_task(task_id)

    async def get_task(self, task_id: str) -> TaskResponse:
        raw = await self._redis.hgetall(f"task:{task_id}")
        if not raw:
            raise NotFoundError(f"task '{task_id}' was not found")
        return self._deserialize_task(raw)

    async def list_tasks(self, status: str | None, limit: int) -> list[TaskResponse]:
        task_ids = await self._redis.zrevrange(self.index, 0, max(limit * 3, limit) - 1)
        tasks: list[TaskResponse] = []
        for task_id in task_ids:
            try:
                task = await self.get_task(task_id)
            except NotFoundError:
                continue
            if status and task.status != status:
                continue
            tasks.append(task)
            if len(tasks) >= limit:
                break
        return tasks

    async def list_dead_tasks(self, limit: int) -> list[TaskResponse]:
        task_ids = await self._redis.lrange(self.dead_queue, 0, limit - 1)
        return [await self.get_task(task_id) for task_id in task_ids]

    async def claim_pending_task(self) -> TaskResponse | None:
        task_id = await self._redis.lpop(self.pending_queue)
        if task_id is None:
            return None
        task = await self.get_task(task_id)
        await self._redis.hset(
            f"task:{task_id}",
            mapping={
                "status": "running",
                "attempts": task.attempts + 1,
                "updated_at": self._timestamp(),
            },
        )
        return await self.get_task(task_id)

    async def complete_task(self, task_id: str, result: dict[str, object]) -> TaskResponse:
        now = self._timestamp()
        await self._redis.hset(
            f"task:{task_id}",
            mapping={
                "status": "completed",
                "result": json.dumps(result),
                "last_error": "",
                "updated_at": now,
            },
        )
        await self._redis.zadd(self.completed_set, {task_id: datetime.now(tz=UTC).timestamp()})
        return await self.get_task(task_id)

    async def schedule_retry(self, task: TaskResponse, error_message: str) -> TaskResponse:
        now = datetime.now(tz=UTC)
        delay_seconds = 2 ** max(task.attempts - 1, 0)
        due_at = now + timedelta(seconds=delay_seconds)
        status = "scheduled" if task.attempts < task.max_attempts else "dead"
        await self._redis.hset(
            f"task:{task.id}",
            mapping={
                "status": status,
                "last_error": error_message,
                "updated_at": self._timestamp(),
            },
        )
        if status == "scheduled":
            await self._redis.zadd(self.scheduled_queue, {str(task.id): due_at.timestamp()})
        else:
            await self._redis.lpush(self.dead_queue, str(task.id))
        return await self.get_task(str(task.id))

    async def release_due_tasks(self) -> int:
        now = datetime.now(tz=UTC).timestamp()
        task_ids = await self._redis.zrangebyscore(self.scheduled_queue, 0, now)
        if not task_ids:
            return 0
        async with self._redis.pipeline(transaction=True) as pipe:
            for task_id in task_ids:
                pipe.zrem(self.scheduled_queue, task_id)
                pipe.rpush(self.pending_queue, task_id)
                pipe.hset(f"task:{task_id}", mapping={"status": "queued", "updated_at": self._timestamp()})
            await pipe.execute()
        return len(task_ids)

    async def retry_dead_task(self, task_id: str) -> TaskResponse:
        task = await self.get_task(task_id)
        if task.status != "dead":
            raise ConflictError(f"task '{task_id}' is not in dead-letter state")
        await self._redis.lrem(self.dead_queue, 0, task_id)
        await self._redis.hset(
            f"task:{task_id}",
            mapping={
                "status": "scheduled",
                "last_error": "",
                "updated_at": self._timestamp(),
            },
        )
        await self._redis.zadd(self.scheduled_queue, {task_id: datetime.now(tz=UTC).timestamp()})
        return await self.get_task(task_id)

    async def cleanup_completed(self, completed_ttl_seconds: int) -> int:
        threshold = datetime.now(tz=UTC).timestamp() - completed_ttl_seconds
        task_ids = await self._redis.zrangebyscore(self.completed_set, 0, threshold)
        if not task_ids:
            return 0
        async with self._redis.pipeline(transaction=True) as pipe:
            for task_id in task_ids:
                pipe.delete(f"task:{task_id}")
                pipe.zrem(self.index, task_id)
                pipe.zrem(self.completed_set, task_id)
            await pipe.execute()
        return len(task_ids)

    async def queue_counts(self) -> dict[str, int]:
        return {
            "pending_count": await self._redis.llen(self.pending_queue),
            "scheduled_count": await self._redis.zcard(self.scheduled_queue),
            "dead_count": await self._redis.llen(self.dead_queue),
        }

    async def flush(self) -> None:
        await self._redis.flushdb()

    def _deserialize_task(self, raw: dict[str, str]) -> TaskResponse:
        payload = json.loads(raw.get("payload", "{}"))
        result = json.loads(raw["result"]) if raw.get("result") else None
        last_error = raw.get("last_error") or None
        return TaskResponse(
            id=raw["id"],
            task_type=raw["task_type"],
            status=raw["status"],
            attempts=int(raw["attempts"]),
            max_attempts=int(raw["max_attempts"]),
            payload=payload,
            result=result,
            last_error=last_error,
            queued_at=datetime.fromisoformat(raw["queued_at"]),
            updated_at=datetime.fromisoformat(raw["updated_at"]),
        )

    def _timestamp(self) -> str:
        return datetime.now(tz=UTC).isoformat()
