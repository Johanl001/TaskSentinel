"""Unit tests for AI agent evaluation, difficulty analyzer, reporting, and persistence."""

from __future__ import annotations

from pathlib import Path

from tasksentinel.agents import AgentEvaluator, MockAgentProvider, parse_agent_response
from tasksentinel.difficulty import DifficultyAnalyzer
from tasksentinel.execution import LocalSubprocessExecutor
from tasksentinel.models import AgentConfig
from tasksentinel.persistence import (
    EvaluationRepository,
    create_db_engine,
    create_session_factory,
    init_schema,
)
from tasksentinel.pipeline import TaskEvaluationPipeline
from tasksentinel.registry import TaskRegistry
from tasksentinel.reporting import ReportGenerator, render_html, render_markdown


def test_parse_agent_response_variants() -> None:
    raw = '```json\n{"files": {"solution.py": "def add(a, b): return a + b"}}\n```'
    parsed = parse_agent_response(raw, ["solution.py"])
    assert parsed == {"solution.py": "def add(a, b): return a + b"}


def test_mock_agent_evaluator_alternating(synthetic_task_factory) -> None:
    task = TaskRegistry().load_task(synthetic_task_factory("agent-task"))
    evaluator = AgentEvaluator(LocalSubprocessExecutor(), provider=MockAgentProvider("alternating"))
    cfg = AgentConfig(provider="mock", model="mock-v1", attempts=3)
    summary = evaluator.evaluate(task, cfg)
    assert summary.configured is True
    assert summary.attempts_total == 3
    # Attempt 1 & 3 pass, attempt 2 fails
    assert summary.attempts_passed == 2
    assert summary.solve_rate == round(2 / 3, 4)

    # Difficulty analyzer refuses to mark mock results as calibrated
    diff = DifficultyAnalyzer().analyze(task, summary)
    assert diff.calibration_status == "unverified"
    assert diff.estimated_tier == "insufficient_data"


def test_persistence_and_reporting_roundtrip(tmp_path: Path, synthetic_task_factory) -> None:
    task = TaskRegistry().load_task(synthetic_task_factory("persist-task"))
    pipeline = TaskEvaluationPipeline(LocalSubprocessExecutor(), max_mutants=10)
    report = pipeline.evaluate(task, reproducibility_runs=2)

    db_url = f"sqlite:///{tmp_path / 'test.db'}"
    engine = create_db_engine(db_url)
    init_schema(engine)
    repo = EvaluationRepository(create_session_factory(engine))

    # Save twice for same task version to confirm no duplicate task/version constraint failures
    repo.save_report(task, report)
    rows = repo.list_runs(task_slug="persist-task")
    assert len(rows) == 1
    assert rows[0].report_id == report.report_id

    loaded = repo.get_report(report.report_id)
    assert loaded is not None
    assert loaded.task_id == "persist-task"
    assert loaded.decision == report.decision

    written = ReportGenerator().export(report, tmp_path / "reports", formats=("json", "md", "html"))
    assert set(written.keys()) == {"json", "md", "html"}
    assert "TaskSentinel Quality Report" in render_markdown(report)
    assert "<!DOCTYPE html>" in render_html(report)
