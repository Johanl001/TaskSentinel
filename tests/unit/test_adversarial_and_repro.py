"""Unit tests for adversarial candidate generation, mutation engine, and reproducibility."""

from __future__ import annotations

from pathlib import Path

from tasksentinel.adversarial import AdversarialEvaluationEngine
from tasksentinel.execution import LocalSubprocessExecutor
from tasksentinel.models import ExecutionConfig, ExecutionResult
from tasksentinel.registry import TaskRegistry
from tasksentinel.reproducibility import ReproducibilityEngine


def test_adversarial_catches_weak_tests(weak_calc_task) -> None:
    engine = AdversarialEvaluationEngine(LocalSubprocessExecutor(), max_mutants=15)
    summary = engine.evaluate_candidates(weak_calc_task)
    assert summary.total_candidates >= 3
    assert summary.bypassed_count >= 1
    assert any(not r.detected_by_tests and r.category == "hardcoded" for r in summary.results)


def test_mutation_kills_well_tested_task(synthetic_task_factory) -> None:
    task_dir = synthetic_task_factory("good-math")
    task = TaskRegistry().load_task(task_dir)
    engine = AdversarialEvaluationEngine(LocalSubprocessExecutor(), max_mutants=20)
    mut_summary = engine.evaluate_mutations(task)
    assert mut_summary.executed is True
    assert mut_summary.total_mutants >= 1
    assert mut_summary.mutation_score is not None
    assert mut_summary.mutation_score == 1.0


def test_reproducibility_detects_flaky_executor(synthetic_task_factory) -> None:
    task_dir = synthetic_task_factory("repro-test", reproducibility_runs=4)
    task = TaskRegistry().load_task(task_dir)

    class _FlakyFakeExecutor:
        mode = "local"

        def __init__(self) -> None:
            self.calls = 0

        def execute(
            self,
            workspace_dir: Path,
            config: ExecutionConfig,
            *,
            extra_env: dict[str, str] | None = None,
            command_override: list[str] | None = None,
        ) -> ExecutionResult:
            self.calls += 1
            passed = self.calls != 3
            return ExecutionResult(
                command=["pytest"],
                exit_code=0 if passed else 1,
                passed=passed,
                timed_out=False,
                duration_seconds=0.05,
                stdout="ok" if passed else "failed",
                stderr="",
                executor_type="local",
                environment_fingerprint={"executor": "local", "python_version": "3.13"},
            )

    summary = ReproducibilityEngine(_FlakyFakeExecutor()).evaluate(task, runs=4)  # type: ignore[arg-type]
    assert summary.runs_completed == 4
    assert summary.passed_count == 3
    assert summary.failed_count == 1
    assert summary.flaky_detected is True
    assert summary.consistent_outcomes is False
