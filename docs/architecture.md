# Architecture

`background-task-processor` keeps task state and queue mechanics in Redis:

- Task metadata lives in per-task hashes.
- Pending work is pushed into `tasks:pending`.
- Scheduled retries are scored in `tasks:scheduled`.
- Dead-lettered task IDs accumulate in `tasks:dead`.
- Completed tasks are tracked in `tasks:completed` for TTL-based cleanup.

The FastAPI process hosts the HTTP API plus three internal loops: worker execution, retry release, and completed-task cleanup.
