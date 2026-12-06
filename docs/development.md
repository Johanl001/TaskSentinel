# Development Guide

## Running Quality Checks

```powershell
# Lint & formatting
uv run ruff check src tests
uv run ruff format --check src tests

# Strict type checking
uv run mypy src

# Test suite with coverage
uv run pytest --cov=tasksentinel --cov-report=term-missing
```

## Database Migrations

When modifying ORM models in `src/tasksentinel/persistence/orm.py`:

```powershell
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
```

## Architecture Decision Records (ADRs)

Design rationale is documented in [`docs/adr/`](adr/001-evaluation-decision-model.md):
- [ADR 001: Evaluation Decision Model](adr/001-evaluation-decision-model.md)
- [ADR 002: Cross-Platform and Container Execution](adr/002-cross-platform-and-container-execution.md)
- [ADR 003: Mutation and Adversarial Testing](adr/003-mutation-and-adversarial-testing.md)
- [ADR 004: Persistence and Agent Abstraction](adr/004-persistence-and-agent-abstraction.md)
