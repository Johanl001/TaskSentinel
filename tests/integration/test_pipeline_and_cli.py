"""End-to-end integration tests for the full evaluation pipeline and Typer CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from tasksentinel.cli import app
from tasksentinel.execution import LocalSubprocessExecutor
from tasksentinel.pipeline import TaskEvaluationPipeline
from tasksentinel.registry import TaskRegistry

runner = CliRunner()


@pytest.mark.integration
def test_pipeline_passes_async_job_queue(async_queue_task) -> None:
    pipeline = TaskEvaluationPipeline(LocalSubprocessExecutor(), max_mutants=25)
    report = pipeline.evaluate(async_queue_task, reproducibility_runs=2)

    assert report.validation.valid is True
    assert report.starter_check.anomaly_detected is False
    assert report.reference_check.passed is True
    assert report.adversarial.detection_rate == 1.0
    assert report.reproducibility.flaky_detected is False
    assert report.mutation.executed is True
    assert report.mutation.mutation_score is not None
    assert report.mutation.mutation_score >= 0.70
    assert report.decision == "PASS"


@pytest.mark.integration
def test_pipeline_rejects_weak_tests_example(weak_calc_task) -> None:
    pipeline = TaskEvaluationPipeline(LocalSubprocessExecutor(), max_mutants=15)
    report = pipeline.evaluate(weak_calc_task, reproducibility_runs=2)

    assert report.reference_check.passed is True
    assert report.adversarial.bypassed_count >= 1
    assert report.decision == "REJECT"


@pytest.mark.integration
def test_pipeline_rejects_starter_already_passing(synthetic_task_factory) -> None:
    code = "def add(a: int, b: int) -> int:\n    return a + b\n"
    task_dir = synthetic_task_factory("starter-passes", starter_code=code, reference_code=code)
    task = TaskRegistry().load_task(task_dir)
    report = TaskEvaluationPipeline(LocalSubprocessExecutor(), max_mutants=10).evaluate(task)
    assert report.starter_check.anomaly_detected is True
    assert report.decision == "REJECT"


@pytest.mark.integration
def test_cli_validate_evaluate_history_show(tmp_path: Path, examples_dir: Path) -> None:
    task_path = examples_dir / "python-async-job-queue"
    db_url = f"sqlite:///{tmp_path / 'cli.db'}"
    out_dir = tmp_path / "cli_reports"

    val_res = runner.invoke(app, ["validate", str(task_path)])
    assert val_res.exit_code == 0
    assert "VALID" in val_res.stdout

    eval_res = runner.invoke(
        app,
        [
            "evaluate",
            str(task_path),
            "--runs",
            "2",
            "--max-mutants",
            "10",
            "--output-dir",
            str(out_dir),
            "--formats",
            "json,md",
            "--db-url",
            db_url,
            "--strict-exit",
        ],
    )
    assert eval_res.exit_code == 0
    assert "PASS" in eval_res.stdout

    hist_res = runner.invoke(app, ["history", "--db-url", db_url])
    assert hist_res.exit_code == 0
    assert "python-async-job-queue" in hist_res.stdout
