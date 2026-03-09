curl -X POST http://localhost:8095/tasks \
  -H "Content-Type: application/json" \
  -H "X-API-Key: local-task-key" \
  -d '{"task_type":"email_report","payload":{"recipient":"ops@example.com","report_name":"weekly-activity"},"max_attempts":4}'

curl http://localhost:8095/tasks \
  -H "X-API-Key: local-task-key"

curl http://localhost:8095/dead-letter \
  -H "X-API-Key: local-task-key"
