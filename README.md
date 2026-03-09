# Background Task Processor

`background-task-processor` is a Redis-backed task execution service for APIs that need lightweight asynchronous work without dragging in a full broker plus scheduler stack. It exposes task submission and inspection endpoints, runs workers in-process, and keeps a real retry scheduler plus dead-letter queue for failed jobs.

## Problem Statement
Small and mid-sized services often need background execution for webhooks, exports, notifications, or cache refreshes, but Celery-class infrastructure can be heavier than the workload justifies. The gap is usually retry orchestration and failure visibility: teams can enqueue work quickly, but they lack durable status tracking, exponential backoff, and a clean dead-letter story. This service addresses that gap with Redis primitives and an HTTP control plane.

## Architecture
See [docs/diagrams/architecture.mmd](/c:/Users/pc/Documents/new/background-task-processor/docs/diagrams/architecture.mmd).

## Key Design Decisions
- Redis hashes store task state so status reads stay cheap and independent from queue ordering.
- Pending work uses a list, scheduled retries use a sorted set, and dead-lettered tasks use a dedicated list for operator review.
- The worker, retry scheduler, and cleanup loop run independently so bursts in one path do not stall the others.
- Task handlers are registry-driven, which makes it easy to add new task types without rewriting queue plumbing.
- Failed tasks preserve their last error and attempt history instead of being silently re-enqueued.

## Tech Stack
- Python `3.12`
- FastAPI `0.116.1`
- Redis `7-alpine`
- redis-py `6.4.0`
- Pydantic `2.11.7`
- Uvicorn `0.35.0`
- pytest `8.4.1`

## How It Works
`POST /tasks` writes task metadata into Redis, pushes the task ID into the pending queue, and returns a `queued` task record. The worker loop claims IDs from the pending queue, updates attempts, and executes a registered handler. Failures are scheduled into a retry sorted set with exponential backoff until `max_attempts` is exhausted; after that, the task moves to `dead` and appears in the dead-letter endpoint. A cleanup loop periodically removes completed tasks older than the configured TTL.

## Scalability Model
Multiple API replicas can run the same worker loops because Redis queue operations are atomic and scheduled tasks are claimed by score windows. The main bottleneck is handler execution time per worker replica; once task CPU cost rises, dedicated worker processes should be split from the API deployment while keeping the Redis contract intact.

## Running Locally
```bash
docker compose up --build
```

In a second shell:

```bash
docker compose exec -T api python -m pytest tests -q
```

## Configuration
- `APP_PORT`: HTTP port exposed by the API container.
- `API_KEY`: Shared API key expected in `X-API-Key`.
- `REDIS_URL`: Redis connection string for task metadata and queues.
- `LOG_LEVEL`: Structured logging level.
- `WORKER_POLL_INTERVAL_MS`: Idle delay when the worker loop finds no pending work.
- `SCHEDULE_SCAN_INTERVAL_MS`: Cadence for moving due retry tasks back into the pending queue.
- `CLEANUP_INTERVAL_SECONDS`: Frequency of stale-completed-task cleanup.
- `COMPLETED_TTL_SECONDS`: Retention period for completed tasks before cleanup.
- `DEFAULT_PAGE_SIZE`: Default limit used by list endpoints.

## API Reference or CLI Usage
Queue a task:

```bash
curl -X POST http://localhost:8095/tasks \
  -H "Content-Type: application/json" \
  -H "X-API-Key: local-task-key" \
  -d '{"task_type":"email_report","payload":{"recipient":"ops@example.com","report_name":"weekly-activity"},"max_attempts":4}'
```

Retry a dead task:

```bash
curl -X POST http://localhost:8095/tasks/<task-id>/retry \
  -H "X-API-Key: local-task-key"
```

## Tests
The test suite exercises successful execution, retry to dead-letter behavior, and API-key enforcement against a real Redis instance.

## License
MIT
