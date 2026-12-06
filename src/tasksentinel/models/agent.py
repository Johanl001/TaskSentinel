"""Pydantic models for optional AI agent evaluation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from tasksentinel.models.evaluation import ExecutionResult


class AgentConfig(BaseModel):
    """Configuration for evaluating an AI coding agent on a task."""

    provider: Literal["mock", "openai", "anthropic", "openrouter", "local"] = "mock"
    model: str = "mock-solver-v1"
    attempts: int = Field(default=3, ge=1, le=20)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, ge=128, le=32768)
    base_url: str | None = None
    api_key: str | None = None


class AgentAttemptResult(BaseModel):
    """Outcome of a single AI agent solve attempt."""

    attempt_index: int
    provider: str
    model: str
    succeeded: bool
    patch_applied: bool
    duration_seconds: float
    tokens_used: int | None = None
    generated_files: list[str] = Field(default_factory=list)
    error: str | None = None
    execution: ExecutionResult | None = None


class AgentEvaluationSummary(BaseModel):
    """Aggregated empirical results from AI agent solve attempts."""

    configured: bool
    provider: str | None = None
    model: str | None = None
    attempts_total: int = 0
    attempts_passed: int = 0
    solve_rate: float | None = None
    attempts: list[AgentAttemptResult] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
