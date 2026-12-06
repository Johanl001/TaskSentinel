"""SQLAlchemy 2.x ORM models for TaskSentinel persistence."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class TaskRecord(Base):
    """Logical task entity keyed by unique task slug."""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    language: Mapped[str] = mapped_column(String(32), nullable=False, default="python")
    author: Mapped[str] = mapped_column(String(128), nullable=False, default="unknown")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    versions: Mapped[list[TaskVersionRecord]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )


class TaskVersionRecord(Base):
    """Immutable snapshot of a task version and content hash."""

    __tablename__ = "task_versions"
    __table_args__ = (
        UniqueConstraint("task_id", "version", "content_hash", name="uq_task_version_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    difficulty_declared: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    task: Mapped[TaskRecord] = relationship(back_populates="versions")
    runs: Mapped[list[EvaluationRunRecord]] = relationship(
        back_populates="task_version", cascade="all, delete-orphan"
    )


class EvaluationRunRecord(Base):
    """Top-level evaluation execution record."""

    __tablename__ = "evaluation_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    task_version_id: Mapped[int] = mapped_column(
        ForeignKey("task_versions.id", ondelete="CASCADE"), nullable=False
    )
    executor_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    structural_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    starter_anomaly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reference_passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reproducible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    adversarial_detection_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    mutation_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    line_coverage_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_difficulty: Mapped[str] = mapped_column(String(32), nullable=False)
    heuristic_composite_index: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    task_version: Mapped[TaskVersionRecord] = relationship(back_populates="runs")
    test_executions: Mapped[list[TestExecutionRecord]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    mutation_results: Mapped[list[MutationResultRecord]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    agent_attempts: Mapped[list[AgentAttemptRecord]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    report_blob: Mapped[ReportRecord | None] = relationship(
        back_populates="run", uselist=False, cascade="all, delete-orphan"
    )


class TestExecutionRecord(Base):
    """Individual test run metadata (starter, reference, adversarial, reproducibility)."""

    __tablename__ = "test_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False
    )
    phase: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    timed_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    exit_code: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)

    run: Mapped[EvaluationRunRecord] = relationship(back_populates="test_executions")


class MutationResultRecord(Base):
    """Persisted outcome for an individual source mutant."""

    __tablename__ = "mutation_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False
    )
    mutant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    file_path: Mapped[str] = mapped_column(String(256), nullable=False)
    line: Mapped[int] = mapped_column(Integer, nullable=False)
    operator: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)

    run: Mapped[EvaluationRunRecord] = relationship(back_populates="mutation_results")


class AgentAttemptRecord(Base):
    """Persisted outcome for a single AI coding agent attempt."""

    __tablename__ = "agent_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False
    )
    attempt_index: Mapped[int] = mapped_column(Integer, nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    patch_applied: Mapped[bool] = mapped_column(Boolean, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    tokens_used: Mapped[int | None] = mapped_column(Integer, nullable=True)

    run: Mapped[EvaluationRunRecord] = relationship(back_populates="agent_attempts")


class ReportRecord(Base):
    """Serialized JSON report stored alongside the run."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    report_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    run: Mapped[EvaluationRunRecord] = relationship(back_populates="report_blob")
