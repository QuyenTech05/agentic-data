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
	ruff check app tests
	python -m pytest -q
eval:
	@echo 'Chưa có golden set và LLM thật; xem docs/EVAL.md.'; exit 1
