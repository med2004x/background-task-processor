from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class TaskCreateRequest(BaseModel):
    task_type: str = Field(min_length=3, max_length=64)
    payload: dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=10)

    @field_validator("task_type")
    @classmethod
    def normalize_task_type(cls, value: str) -> str:
        return value.strip().lower()


class TaskResponse(BaseModel):
    id: UUID
    task_type: str
    status: str
    attempts: int
    max_attempts: int
    payload: dict[str, Any]
    result: dict[str, Any] | None
    last_error: str | None
    queued_at: datetime
    updated_at: datetime


class TaskListResponse(BaseModel):
    tasks: list[TaskResponse]


class HealthResponse(BaseModel):
    service: str
    status: str
    pending_count: int
    scheduled_count: int
    dead_count: int
