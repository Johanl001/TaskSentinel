"""Unit tests for adversarial candidate generation, mutation engine, and reproducibility."""

from __future__ import annotations

from pathlib import Path

from tasksentinel.adversarial import AdversarialEvaluationEngine
from tasksentinel.execution import LocalSubprocessExecutor
from tasksentinel.models import (
    AdversarialSummary,
    ExecutionConfig,
    ExecutionResult,
    MutationSummary,
    ReferenceValidationResult,
    ReproducibilitySummary,
    StarterCheckResult,
)
from tasksentinel.pipeline import TaskEvaluationPipeline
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


def test_mutation_timeout_not_counted_as_killed(synthetic_task_factory) -> None:
    """Timeout mutants must not inflate the kill count / mutation score."""
    task_dir = synthetic_task_factory("timeout-mutants")
    task = TaskRegistry().load_task(task_dir)

    class _TimeoutExecutor:
        mode = "local"

        def execute(
            self,
            workspace_dir: Path,
            config: ExecutionConfig,
            *,
            extra_env: dict[str, str] | None = None,
            command_override: list[str] | None = None,
        ) -> ExecutionResult:
            return ExecutionResult(
                command=["pytest"],
                exit_code=-1,
                passed=False,
                timed_out=True,
                duration_seconds=0.05,
                stdout="",
                stderr="timed out",
                executor_type="local",
                environment_fingerprint={"executor": "local", "python_version": "3.13"},
            )

    engine = AdversarialEvaluationEngine(_TimeoutExecutor(), max_mutants=8)
    mut_summary = engine.evaluate_mutations(task)
    assert mut_summary.executed is True
    assert mut_summary.timeouts >= 1
    assert mut_summary.killed == 0
    assert mut_summary.mutation_score is None


def test_exit_code_5_is_treated_as_infrastructure_error() -> None:
    """Pytest exit code 5 (no tests collected) is an infra error, not a rejection."""
    from tasksentinel.adversarial.engine import _PYTEST_INFRA_EXIT_CODES

    assert 5 in _PYTEST_INFRA_EXIT_CODES


def test_redact_command_scrubs_api_keys() -> None:
    """Command arguments containing API keys are redacted before storage in reports."""
    from tasksentinel.security import redact_command

    redacted = redact_command(["python", "-m", "pytest", "sk-ant-abcdef1234567890"])
    assert all("sk-ant-" not in arg for arg in redacted)
    assert any("[REDACTED_API_KEY]" in arg for arg in redacted)


def test_adversarial_detection_rate_below_threshold_causes_revision(
    synthetic_task_factory,
) -> None:
    """A detection rate below min_adversarial_detection_rate triggers NEEDS_REVISION."""
    task_dir = synthetic_task_factory("adv-threshold")
    task = TaskRegistry().load_task(task_dir)
    task.manifest.thresholds.min_adversarial_detection_rate = 0.9

    pipeline = TaskEvaluationPipeline(LocalSubprocessExecutor())

    adversarial = AdversarialSummary(
        total_candidates=10,
        detected_count=5,
        bypassed_count=5,
        infra_error_count=0,
        detection_rate=0.5,
        results=[],
        weaknesses=[],
    )
    starter = StarterCheckResult(
        executed=True,
        tests_passed=False,
        expected_to_fail=True,
        anomaly_detected=False,
        execution=None,
        notes=[],
    )
    reference = ReferenceValidationResult(
        executed=True, passed=True, execution=None, coverage=None, notes=[]
    )
    reproducibility = ReproducibilitySummary(
        runs_requested=3,
        runs_completed=3,
        passed_count=3,
        failed_count=0,
        consistent_outcomes=True,
        flaky_detected=False,
        mean_duration_seconds=0.1,
        stddev_duration_seconds=0.0,
        environment_diffs=[],
        runs=[],
    )
    mutation = MutationSummary(
        engine="builtin_ast",
        executed=True,
        total_mutants=10,
        killed=8,
        survived=2,
        timeouts=0,
        errors=0,
        mutation_score=0.8,
        mutants=[],
        notes=[],
    )

    decision, reasons, _warnings, _recs = pipeline._decide(
        task=task,
        starter_check=starter,
        reference_check=reference,
        adversarial=adversarial,
        mutation=mutation,
        reproducibility=reproducibility,
        warnings=[],
    )
    assert decision == "NEEDS_REVISION"
    assert any("Adversarial detection rate" in r for r in reasons)
