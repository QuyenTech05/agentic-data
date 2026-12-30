.PHONY: setup dev migrate seed-demo check eval-scorer sync-langfuse

setup:
	uv sync --locked --python 3.12
	npm --prefix web ci
	test -e .env || cp .env.example .env

dev:
	docker compose up -d --build --wait

migrate:
	docker compose run --rm migrate

seed-demo:
	docker compose exec -T api python -m api.seed
	uv run python -m api.seed_files

check:
	uv run ruff check src tests migrations
	uv run pytest
	npm --prefix web run typecheck
	$(MAKE) eval-scorer

eval-scorer:
	uv run python versions/eval-datasets/mvp-v1/evals/evaluate.py validate
	uv run python versions/eval-datasets/mvp-v1/evals/evaluate.py self-test

sync-langfuse:
	uv run python -m tools.version_sync

.PHONY: eval-offline eval-live
eval-offline eval-live:
	uv run python evals/run.py $(@:eval-%=%)
