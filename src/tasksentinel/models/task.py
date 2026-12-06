"""Pydantic models for task manifests, definitions, and structural validation."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TaskPaths(BaseModel):
    """Relative paths inside a task directory."""

    starter: str = Field(default="starter", description="Directory containing starter code.")
    reference: str = Field(default="reference", description="Directory containing reference code.")
    tests: str = Field(default="tests", description="Directory containing public tests.")
    problem: str = Field(default="problem.md", description="Markdown problem specification.")
    adversarial: str | None = Field(
        default="adversarial",
        description="Optional directory containing custom adversarial candidate implementations.",
    )


class ExecutionConfig(BaseModel):
    """Execution parameters and resource limits for running a task."""

    test_command: list[str] = Field(
        default_factory=lambda: ["pytest", "-q"],
        description="Command executed inside the staged task workspace.",
    )
    timeout_seconds: int = Field(default=30, ge=1, le=600)
    memory_limit_mb: int = Field(default=512, ge=64, le=16384)
    cpu_limit: float = Field(default=1.0, gt=0.0, le=16.0)
    network_disabled: bool = Field(default=True)
    python_version: str = Field(default="3.11")
    env: dict[str, str] = Field(default_factory=dict)
    reproducibility_runs: int = Field(default=3, ge=1, le=20)

    @field_validator("test_command")
    @classmethod
    def _validate_test_command(cls, value: list[str]) -> list[str]:
        if not value or any(not part.strip() for part in value):
            raise ValueError("test_command must be a non-empty list of command arguments")
        return value


class QualityThresholds(BaseModel):
    """Configurable thresholds used in task acceptance decisions."""

    min_mutation_score: float = Field(default=0.70, ge=0.0, le=1.0)
    min_coverage_percent: float = Field(default=80.0, ge=0.0, le=100.0)
    min_adversarial_detection_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    require_starter_fail: bool = Field(default=True)
    require_reference_pass: bool = Field(default=True)
    require_reproducible: bool = Field(default=True)


class TaskManifest(BaseModel):
    """Schema for `task.yaml` metadata files."""

    id: str = Field(min_length=2, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    schema_version: str = Field(default="1.0", min_length=1, max_length=32)
    version: str = Field(default="1.0.0", min_length=1, max_length=64)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=2000)
    category: str = Field(default="general", min_length=1, max_length=64)
    language: Literal["python"] = Field(default="python")
    difficulty_declared: Literal["easy", "medium", "hard", "expert"] = Field(default="medium")
    tags: list[str] = Field(default_factory=list)
    author: str = Field(default="unknown", min_length=1, max_length=128)
    paths: TaskPaths = Field(default_factory=TaskPaths)
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    thresholds: QualityThresholds = Field(default_factory=QualityThresholds)
    requirements: list[str] = Field(default_factory=list)


class TaskDefinition(BaseModel):
    """Fully loaded task representation with resolved workspace paths and content hash."""

    root_dir: Path
    manifest: TaskManifest
    problem_statement: str
    content_hash: str
    starter_files: list[str] = Field(default_factory=list)
    reference_files: list[str] = Field(default_factory=list)
    test_files: list[str] = Field(default_factory=list)
    custom_adversarial_files: list[str] = Field(default_factory=list)


class ValidationIssue(BaseModel):
    """Single structural or metadata validation finding."""

    severity: Literal["error", "warning"]
    code: str
    message: str
    path: str | None = None


class ValidationResult(BaseModel):
    """Aggregate result of task structural and metadata validation."""

    valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)
    discovered_tests: list[str] = Field(default_factory=list)
    discovered_starter_files: list[str] = Field(default_factory=list)
    discovered_reference_files: list[str] = Field(default_factory=list)
