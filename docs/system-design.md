# System Design

## Execution Model
Task submission is synchronous only for metadata persistence. Actual task handlers execute asynchronously in the worker loop after the task ID reaches the pending queue.

## Retry Model
Failures are rescheduled with exponential backoff in a Redis sorted set. The next due score determines when the scheduler loop releases the task back into the pending queue.

## Dead-Letter Path
Once `attempts` reaches `max_attempts`, the task status changes to `dead`, the last error remains on the task record, and the task ID is pushed into the dead-letter list for operators to inspect or retry manually.

## Cleanup Model
Completed tasks stay queryable for a bounded TTL. A periodic cleanup loop removes expired task hashes and supporting indexes so Redis memory growth stays controlled.
