# Installation

## Prerequisites

- **Python 3.11+** (tested on 3.11 and 3.13)
- **[`uv`](https://docs.astral.sh/uv/)** for dependency and virtual environment management
- **Docker Desktop** (optional; required only for `--mode docker` isolated container execution)

## Windows (PowerShell)

```powershell
git clone https://github.com/Johanl001/TaskSentinel.git
cd TaskSentinel

# Create .venv and install dependencies
uv sync

# If your network uses a custom TLS/enterprise root CA on Windows:
# uv sync --system-certs

# Verify CLI installation
uv run tasksentinel version
```

Copy `.env.example` to `.env` if you plan to customize database URLs or configure optional AI agent API keys:

```powershell
Copy-Item .env.example .env
```

## Linux / macOS

```bash
git clone https://github.com/Johanl001/TaskSentinel.git
cd TaskSentinel
uv sync
uv run tasksentinel version
```

## Building the Docker Runner Image

```powershell
docker build -t tasksentinel-runner:latest .
```

## Database Initialization

TaskSentinel uses SQLite (`.tasksentinel/tasksentinel.db`) by default and creates tables automatically when `--save-db` is enabled, or you can run migrations explicitly:

```powershell
uv run alembic upgrade head
```
