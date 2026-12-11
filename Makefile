.PHONY: up ingest review ask check eval
up:
	docker compose up -d --wait
ingest:
	python -m app.cli ingest "$(FILE)"
review:
	python -m app.cli review
ask:
	python -m app.cli ask "$(Q)"
check:
	ruff check app tests eval
	python -m pytest -q
eval:
	python -m eval.run_eval
