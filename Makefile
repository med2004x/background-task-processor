APP_PORT ?= 8095

.PHONY: run test compose-up compose-down

run:
	uvicorn src.app.main:app --host 0.0.0.0 --port $(APP_PORT)

test:
	python -m pytest tests -q

compose-up:
	docker compose up --build

compose-down:
	docker compose down -v
