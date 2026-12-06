"""Application configuration loaded from environment variables or .env files."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for TaskSentinel."""

    model_config = SettingsConfigDict(
        env_prefix="TASKSENTINEL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = Field(
        default="sqlite:///./.tasksentinel/tasksentinel.db",
        description="SQLAlchemy database URL (SQLite default; PostgreSQL supported).",
    )
    execution_mode: Literal["local", "docker"] = Field(
        default="local",
        description=(
            "Execution backend for running task tests. Use 'docker' for "
            "sandboxed isolation of untrusted code in production deployments."
        ),
    )
    docker_image: str = Field(
        default="tasksentinel-runner:latest",
        description="Container image used by DockerExecutor.",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = Field(
        default="INFO",
        description="Structured logging verbosity.",
    )
    log_json: bool = Field(
        default=False,
        description="Emit structured JSON log lines instead of human-readable logs.",
    )
    reports_dir: Path = Field(
        default=Path("./reports"),
        description="Default output directory for generated reports.",
    )
    default_timeout_seconds: int = Field(
        default=30,
        ge=1,
        le=600,
        description="Fallback timeout in seconds for task test commands.",
    )
    default_reproducibility_runs: int = Field(
        default=3,
        ge=1,
        le=20,
        description="Default number of repeated clean executions for reproducibility analysis.",
    )
    max_mutants: int = Field(
        default=40,
        ge=1,
        le=500,
        description="Maximum mutants evaluated per task during mutation analysis.",
    )

    # Optional AI Agent evaluation configuration
    agent_provider: Literal["none", "mock", "openai", "anthropic", "openrouter", "local"] = Field(
        default="none",
        description="Optional AI agent provider for empirical difficulty calibration.",
    )
    agent_model: str | None = Field(
        default=None,
        description="Model identifier passed to the configured agent provider.",
    )
    agent_attempts: int = Field(
        default=3,
        ge=1,
        le=20,
        description="Number of agent attempts per task when agent evaluation is enabled.",
    )
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    openai_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias="OPENAI_BASE_URL",
    )
    openrouter_api_key: str | None = Field(default=None, validation_alias="OPENROUTER_API_KEY")
    anthropic_api_key: str | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    anthropic_base_url: str = Field(
        default="https://api.anthropic.com",
        validation_alias="ANTHROPIC_BASE_URL",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
