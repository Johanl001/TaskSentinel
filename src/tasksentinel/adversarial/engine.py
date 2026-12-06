"""Adversarial evaluation engine orchestrating candidate checks and mutation testing."""

from __future__ import annotations

from typing import Literal

from tasksentinel.adversarial.candidates import generate_adversarial_candidates
from tasksentinel.adversarial.mutation import MutationRunner
from tasksentinel.execution import ExecutorError, TaskExecutor, staged_workspace
from tasksentinel.logging import get_logger
from tasksentinel.models import (
    AdversarialCandidateResult,
    AdversarialSummary,
    CandidateOutcomeStatus,
    MutationSummary,
    TaskDefinition,
)

logger = get_logger("adversarial")

# Pytest exit codes: 0=all passed, 1=tests failed, 2=interrupted,
# 3=internal error, 4=CLI usage error, 5=no tests collected
_PYTEST_INFRA_EXIT_CODES = {3, 4, 5}


class AdversarialEvaluationEngine:
    """Tests whether public test suites reject superficial, hardcoded, and mutated code."""

    def __init__(self, executor: TaskExecutor, *, max_mutants: int = 40) -> None:
        self.executor = executor
        self.mutation_runner = MutationRunner(executor, max_mutants=max_mutants)

    def evaluate_candidates(self, task: TaskDefinition) -> AdversarialSummary:
        """Execute all built-in and custom adversarial candidates against public tests."""
        candidates = generate_adversarial_candidates(task)
        results: list[AdversarialCandidateResult] = []
        weaknesses: list[str] = []

        for candidate in candidates:
            try:
                with staged_workspace(
                    task,
                    source_variant=None if candidate.file_overrides else "reference",
                    candidate_dir=candidate.candidate_dir,
                    candidate_overrides=candidate.file_overrides,
                    include_tests=True,
                ) as workspace:
                    exec_res = self.executor.execute(workspace, task.manifest.execution)
            except ExecutorError as exc:
                results.append(
                    AdversarialCandidateResult(
                        name=candidate.name,
                        category=candidate.category,
                        description=candidate.description,
                        target_file=candidate.target_file,
                        status="infra_error",
                        passed_tests=False,
                        detected_by_tests=False,
                        timed_out=False,
                        exit_code=-1,
                        duration_seconds=0.0,
                        error_detail=str(exc),
                    )
                )
                weaknesses.append(
                    f"Infrastructure error evaluating candidate '{candidate.name}': {exc}"
                )
                continue

            is_pytest = bool(
                task.manifest.execution.test_command
                and task.manifest.execution.test_command[0] in {"pytest", "py.test"}
            )
            infra_exit = is_pytest and exec_res.exit_code in _PYTEST_INFRA_EXIT_CODES

            if infra_exit:
                status: CandidateOutcomeStatus = "infra_error"
                detected = False
                error_detail: str | None = (
                    f"Test runner exited with infrastructure code {exec_res.exit_code}."
                )
                weaknesses.append(
                    f"Candidate '{candidate.name}' encountered runner error "
                    f"(exit_code={exec_res.exit_code}); not counted as test rejection."
                )
            elif exec_res.passed:
                status = "accepted_incorrectly"
                detected = False
                error_detail = None
                weaknesses.append(
                    f"Adversarial candidate '{candidate.name}' ({candidate.category}) "
                    f"passed all public tests: {candidate.description}"
                )
            else:
                status = "rejected_correctly"
                detected = True
                error_detail = None

            excerpt = (exec_res.stdout or exec_res.stderr).strip().splitlines()[-3:]
            results.append(
                AdversarialCandidateResult(
                    name=candidate.name,
                    category=candidate.category,
                    description=candidate.description,
                    target_file=candidate.target_file,
                    status=status,
                    passed_tests=exec_res.passed,
                    detected_by_tests=detected,
                    timed_out=exec_res.timed_out,
                    exit_code=exec_res.exit_code,
                    duration_seconds=exec_res.duration_seconds,
                    stdout_excerpt="\n".join(excerpt),
                    error_detail=error_detail,
                )
            )

        infra_errors = sum(1 for r in results if r.status == "infra_error")
        valid_results = [r for r in results if r.status != "infra_error"]
        detected_count = sum(1 for r in valid_results if r.detected_by_tests)
        bypassed_count = sum(1 for r in valid_results if not r.detected_by_tests)
        rate = round(detected_count / len(valid_results), 4) if valid_results else None

        logger.info(
            "Adversarial evaluation for %s: detected=%d/%d (infra_errors=%d)",
            task.manifest.id,
            detected_count,
            len(valid_results),
            infra_errors,
        )
        return AdversarialSummary(
            total_candidates=len(results),
            detected_count=detected_count,
            bypassed_count=bypassed_count,
            infra_error_count=infra_errors,
            detection_rate=rate,
            results=results,
            weaknesses=weaknesses,
        )

    def evaluate_mutations(
        self,
        task: TaskDefinition,
        *,
        baseline_duration_seconds: float | None = None,
        engine_preference: Literal["auto", "builtin_ast", "mutmut"] = "auto",
    ) -> MutationSummary:
        """Run mutation analysis against reference code."""
        return self.mutation_runner.run(
            task,
            baseline_duration_seconds=baseline_duration_seconds,
            engine_preference=engine_preference,
        )
