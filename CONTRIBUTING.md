# Contributing to TaskSentinel

Thank you for contributing to TaskSentinel.

## Development Setup

1. Install Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).
2. Clone the repository and sync dependencies:
   ```powershell
   uv sync
   ```
3. Run quality checks before opening a pull request:
   ```powershell
   uv run ruff check src tests
   uv run ruff format --check src tests
   uv run mypy src
   uv run pytest
   ```

## Standards

- Keep domain logic decoupled from the Typer CLI layer.
- Add strict type annotations to all public functions and classes.
- Never fabricate metrics, test results, or benchmark conclusions; every reported score must originate from real execution or be marked unavailable.
- Include unit and/or integration tests for every behavioral change.
