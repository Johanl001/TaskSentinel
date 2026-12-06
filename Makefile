.PHONY: sync lint format typecheck test coverage evaluate docker-build clean

sync:
	uv sync

lint:
	uv run ruff check src tests

format:
	uv run ruff format src tests

typecheck:
	uv run mypy src

test:
	uv run pytest

coverage:
	uv run pytest --cov=tasksentinel --cov-report=term-missing

evaluate:
	uv run tasksentinel evaluate examples/python-async-job-queue --formats json,md,html

docker-build:
	docker build -t tasksentinel-runner:latest .

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage reports
