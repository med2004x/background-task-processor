from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis

from src.app.main import create_app


API_KEY = "test-task-key"
REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://redis:6379/0")


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    os.environ["API_KEY"] = API_KEY
    os.environ["REDIS_URL"] = REDIS_URL
    os.environ["WORKER_POLL_INTERVAL_MS"] = "50"
    os.environ["SCHEDULE_SCAN_INTERVAL_MS"] = "50"
    os.environ["CLEANUP_INTERVAL_SECONDS"] = "2"
    os.environ["COMPLETED_TTL_SECONDS"] = "2"

    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    await redis.flushdb()
    await redis.aclose()

    app = create_app()
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as test_client:
            yield test_client


async def wait_for_status(client: AsyncClient, task_id: str, expected_status: str) -> dict:
    for _ in range(60):
        response = await client.get(f"/tasks/{task_id}", headers={"X-API-Key": API_KEY})
        payload = response.json()
        if payload["status"] == expected_status:
            return payload
        await asyncio.sleep(0.1)
    raise AssertionError(f"task '{task_id}' did not reach status '{expected_status}'")


@pytest.mark.asyncio
async def test_successful_task_reaches_completed_state(client: AsyncClient) -> None:
    response = await client.post(
        "/tasks",
        headers={"X-API-Key": API_KEY},
        json={
            "task_type": "email_report",
            "payload": {"recipient": "ops@example.com", "report_name": "weekly-activity"},
            "max_attempts": 3,
        },
    )
    assert response.status_code == 202
    task_id = response.json()["id"]

    completed = await wait_for_status(client, task_id, "completed")
    assert completed["result"]["delivery"] == "queued"


@pytest.mark.asyncio
async def test_failed_task_moves_to_dead_letter(client: AsyncClient) -> None:
    response = await client.post(
        "/tasks",
        headers={"X-API-Key": API_KEY},
        json={
            "task_type": "webhook_fanout",
            "payload": {"target_url": "https://hooks.example.com/jobs", "fail_until_attempt": 5},
            "max_attempts": 3,
        },
    )
    assert response.status_code == 202
    task_id = response.json()["id"]

    dead = await wait_for_status(client, task_id, "dead")
    assert "simulated webhook failure" in dead["last_error"]

    dead_letter = await client.get("/dead-letter", headers={"X-API-Key": API_KEY})
    assert dead_letter.status_code == 200
    assert dead_letter.json()["tasks"][0]["id"] == task_id


@pytest.mark.asyncio
async def test_api_key_is_required(client: AsyncClient) -> None:
    response = await client.get("/tasks")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_healthz_reports_queue_counts(client: AsyncClient) -> None:
    response = await client.get("/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "background-task-processor"
    assert payload["status"] == "ok"
    assert {"pending_count", "scheduled_count", "dead_count"} <= payload.keys()
