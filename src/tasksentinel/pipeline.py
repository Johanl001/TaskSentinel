"""End-to-end task evaluation pipeline orchestrating all QA and calibration engines."""

from __future__ import annotations

import uuid

from tasksentinel.adversarial import AdversarialEvaluationEngine
from tasksentinel.agents import AgentEvaluator
from tasksentinel.difficulty import DifficultyAnalyzer
from tasksentinel.execution import TaskExecutor
from tasksentinel.logging import get_logger
from tasksentinel.models import (
    AdversarialSummary,
    AgentConfig,
    Decision,
    MutationSummary,
    QualityIndicators,
    QualityReport,
    ReferenceValidationResult,
    ReproducibilitySummary,
    StarterCheckResult,
    TaskDefinition,
)
from tasksentinel.reference import ReferenceSolutionValidator
from tasksentinel.reproducibility import ReproducibilityEngine
from tasksentinel.validator import TaskValidator

logger = get_logger("pipeline")


class TaskEvaluationPipeline:
    """Coordinates structural, functional, adversarial, mutation, and reproducibility checks."""

    def __init__(
        self,
        executor: TaskExecutor,
        *,
        validator: TaskValidator | None = None,
        reference_validator: ReferenceSolutionValidator | None = None,
        adversarial_engine: AdversarialEvaluationEngine | None = None,
        reproducibility_engine: ReproducibilityEngine | None = None,
        agent_evaluator: AgentEvaluator | None = None,
        difficulty_analyzer: DifficultyAnalyzer | None = None,
        max_mutants: int = 40,
    ) -> None:
        self.executor = executor
        self.validator = validator or TaskValidator()
        self.reference_validator = reference_validator or ReferenceSolutionValidator(executor)
        self.adversarial_engine = adversarial_engine or AdversarialEvaluationEngine(
            executor, max_mutants=max_mutants
        )
        self.reproducibility_engine = reproducibility_engine or ReproducibilityEngine(executor)
        self.agent_evaluator = agent_evaluator or AgentEvaluator(executor)
        self.difficulty_analyzer = difficulty_analyzer or DifficultyAnalyzer()

    def evaluate(
        self,
        task: TaskDefinition,
        *,
        agent_config: AgentConfig | None = None,
        reproducibility_runs: int | None = None,
        run_mutation: bool = True,
        collect_coverage: bool = True,
    ) -> QualityReport:
        """Execute the full TaskSentinel evaluation workflow on `task`."""
        report_id = uuid.uuid4().hex[:12]
        logger.info(
            "Starting evaluation %s for %s@%s (mode=%s)",
            report_id,
            task.manifest.id,
            task.manifest.version,
            self.executor.mode,
        )

        validation = self.validator.validate(task)
        warnings: list[str] = [
            f"[{issue.code}] {issue.message}"
            for issue in validation.issues
            if issue.severity == "warning"
        ]
        limitations: list[str] = []
        recommendations: list[str] = []

        if not validation.valid:
            # Structural errors prevent safe execution of tests; fail fast with full report.
            agent_eval = self.agent_evaluator.evaluate(task, None)
            difficulty = self.difficulty_analyzer.analyze(task, agent_eval)
            reasons = [
                f"Structural validation failed: {issue.message}"
                for issue in validation.issues
                if issue.severity == "error"
            ]
            return QualityReport(
                report_id=report_id,
                task_id=task.manifest.id,
                task_version=task.manifest.version,
                task_hash=task.content_hash,
                executor_mode=self.executor.mode,
                validation=validation,
                starter_check=StarterCheckResult(
                    executed=False,
                    tests_passed=False,
                    notes=["Skipped due to structural validation errors."],
                ),
                reference_check=ReferenceValidationResult(
                    executed=False,
                    passed=False,
                    notes=["Skipped due to structural validation errors."],
                ),
                adversarial=AdversarialSummary(),
                mutation=MutationSummary(
                    engine="unavailable",
                    executed=False,
                    notes=["Skipped due to structural validation errors."],
                ),
                reproducibility=ReproducibilitySummary(),
                agent_evaluation=agent_eval,
                difficulty=difficulty,
                indicators=QualityIndicators(
                    structural_valid=False,
                    solvable=False,
                    starter_fails_as_expected=False,
                    reference_passes=False,
                    reproducible=False,
                    heuristic_composite_index=0.0,
                ),
                warnings=warnings,
                limitations=["Execution phases did not run because structural validation failed."],
                recommendations=["Resolve all structural validation errors before re-evaluating."],
                decision="REJECT",
                decision_reasons=reasons,
            )

        starter_check = self.reference_validator.check_starter(task)
        reference_check = self.reference_validator.validate_reference(
            task, collect_coverage=collect_coverage
        )
        adversarial = self.adversarial_engine.evaluate_candidates(task)

        if not run_mutation:
            mutation = MutationSummary(
                engine="unavailable",
                executed=False,
                notes=["Mutation testing disabled via configuration."],
            )
        elif not reference_check.passed:
            mutation = MutationSummary(
                engine="unavailable",
                executed=False,
                notes=[
                    "Mutation testing skipped because reference solution failed baseline tests."
                ],
            )
        else:
            baseline_dur = (
                reference_check.execution.duration_seconds
                if reference_check.execution is not None
                else None
            )
            mutation = self.adversarial_engine.evaluate_mutations(
                task, baseline_duration_seconds=baseline_dur
            )

        reproducibility = self.reproducibility_engine.evaluate(task, runs=reproducibility_runs)
        agent_eval = self.agent_evaluator.evaluate(task, agent_config)
        difficulty = self.difficulty_analyzer.analyze(task, agent_eval)

        if self.executor.mode == "local":
            limitations.append(
                "Evaluated using LocalSubprocessExecutor rather than isolated Docker containers."
            )
        if difficulty.calibration_status == "unverified":
            limitations.append(
                "Empirical difficulty calibration is unverified "
                "(requires >= 3 non-mock AI agent samples)."
            )
        limitations.append(
            "Automated test, mutation, and adversarial checks do not prove full specification "
            "soundness or production security."
        )

        decision, decision_reasons, extra_warnings, extra_recs = self._decide(
            task=task,
            starter_check=starter_check,
            reference_check=reference_check,
            adversarial=adversarial,
            mutation=mutation,
            reproducibility=reproducibility,
            warnings=warnings,
        )
        warnings.extend(extra_warnings)
        recommendations.extend(extra_recs)

        indicators = self._compute_indicators(
            validation_ok=validation.valid,
            starter_check=starter_check,
            reference_check=reference_check,
            adversarial=adversarial,
            mutation=mutation,
            reproducibility=reproducibility,
        )

        return QualityReport(
            report_id=report_id,
            task_id=task.manifest.id,
            task_version=task.manifest.version,
            task_hash=task.content_hash,
            executor_mode=self.executor.mode,
            validation=validation,
            starter_check=starter_check,
            reference_check=reference_check,
            adversarial=adversarial,
            mutation=mutation,
            reproducibility=reproducibility,
            agent_evaluation=agent_eval,
            difficulty=difficulty,
            indicators=indicators,
            warnings=warnings,
            limitations=limitations,
            recommendations=recommendations,
            decision=decision,
            decision_reasons=decision_reasons,
        )

    def _decide(
        self,
        *,
        task: TaskDefinition,
        starter_check: StarterCheckResult,
        reference_check: ReferenceValidationResult,
        adversarial: AdversarialSummary,
        mutation: MutationSummary,
        reproducibility: ReproducibilitySummary,
        warnings: list[str],
    ) -> tuple[Decision, list[str], list[str], list[str]]:
        thresholds = task.manifest.thresholds
        reject_reasons: list[str] = []
        revision_reasons: list[str] = []
        extra_warnings: list[str] = []
        recommendations: list[str] = []

        if thresholds.require_reference_pass and not reference_check.passed:
            reject_reasons.append("Reference solution failed the public test suite.")
            recommendations.append(
                "Fix the reference solution or test expectations so reference passes."
            )

        if thresholds.require_starter_fail and starter_check.anomaly_detected:
            reject_reasons.append("Starter implementation already passes all public tests.")
            recommendations.append("Add tests covering unimplemented requirements in starter code.")

        critical_bypasses = [
            r
            for r in adversarial.results
            if not r.detected_by_tests and r.category in {"no_op", "hardcoded"}
        ]
        if critical_bypasses:
            names = ", ".join(r.name for r in critical_bypasses)
            reject_reasons.append(
                f"Superficial adversarial candidate(s) passed all public tests: {names}."
            )
            recommendations.append(
                "Strengthen assertions to verify real input-output behavior "
                "and reject constant/no-op stubs."
            )

        noncritical_bypasses = [
            r
            for r in adversarial.results
            if not r.detected_by_tests and r.category not in {"no_op", "hardcoded"}
        ]
        if noncritical_bypasses:
            names = ", ".join(r.name for r in noncritical_bypasses)
            revision_reasons.append(
                f"Adversarial logic/boundary candidate(s) bypassed tests: {names}."
            )
            recommendations.append(
                "Add edge-case, boundary-condition, and negative tests to catch subtle logic bugs."
            )

        if thresholds.require_reproducible and reproducibility.flaky_detected:
            revision_reasons.append(
                f"Nondeterministic / flaky test behavior detected across "
                f"{reproducibility.runs_completed} clean runs "
                f"({reproducibility.passed_count} passed, {reproducibility.failed_count} failed)."
            )
            recommendations.append(
                "Eliminate timing races, unsorted iteration, or random seeds in code and tests."
            )

        if (
            mutation.executed
            and mutation.mutation_score is not None
            and mutation.mutation_score < thresholds.min_mutation_score
        ):
            revision_reasons.append(
                f"Mutation score {mutation.mutation_score:.1%} is below threshold "
                f"{thresholds.min_mutation_score:.1%}."
            )
            recommendations.append("Inspect survived mutants and add targeted unit tests.")

        if (
            thresholds.min_adversarial_detection_rate is not None
            and adversarial.detection_rate is not None
            and adversarial.detection_rate < thresholds.min_adversarial_detection_rate
        ):
            revision_reasons.append(
                f"Adversarial detection rate {adversarial.detection_rate:.1%} is below threshold "
                f"{thresholds.min_adversarial_detection_rate:.1%}."
            )
            recommendations.append(
                "Add tests that detect superficial and hardcoded implementations."
            )

        cov = reference_check.coverage
        if (
            cov is not None
            and cov.available
            and cov.line_coverage_percent is not None
            and cov.line_coverage_percent < thresholds.min_coverage_percent
        ):
            revision_reasons.append(
                f"Line coverage {cov.line_coverage_percent:.1f}% is below threshold "
                f"{thresholds.min_coverage_percent:.1f}%."
            )
            recommendations.append("Add tests exercising uncovered branches and error paths.")

        if warnings:
            extra_warnings.append(
                "Structural or configuration warnings were emitted during validation."
            )

        if reject_reasons:
            return "REJECT", reject_reasons + revision_reasons, extra_warnings, recommendations
        if revision_reasons:
            return "NEEDS_REVISION", revision_reasons, extra_warnings, recommendations
        return (
            "PASS",
            [
                "All structural, reference, starter, adversarial, mutation, "
                "and reproducibility checks passed."
            ],
            extra_warnings,
            recommendations,
        )

    @staticmethod
    def _compute_indicators(
        *,
        validation_ok: bool,
        starter_check: StarterCheckResult,
        reference_check: ReferenceValidationResult,
        adversarial: AdversarialSummary,
        mutation: MutationSummary,
        reproducibility: ReproducibilitySummary,
    ) -> QualityIndicators:
        starter_ok = starter_check.executed and not starter_check.anomaly_detected
        repro_ok = (
            reproducibility.runs_completed > 0
            and not reproducibility.flaky_detected
            and reproducibility.failed_count == 0
        )
        cov_pct = (
            reference_check.coverage.line_coverage_percent
            if reference_check.coverage and reference_check.coverage.available
            else None
        )

        # Informational composite indicator (0..100). Explicitly never proof of validity.
        score = 0.0
        if validation_ok:
            score += 15.0
        if starter_ok:
            score += 10.0
        if reference_check.passed:
            score += 20.0
        if adversarial.detection_rate is not None:
            score += 25.0 * adversarial.detection_rate
        if mutation.mutation_score is not None:
            score += 15.0 * mutation.mutation_score
        if repro_ok:
            score += 15.0

        return QualityIndicators(
            structural_valid=validation_ok,
            solvable=validation_ok and reference_check.passed,
            starter_fails_as_expected=starter_ok,
            reference_passes=reference_check.passed,
            adversarial_detection_rate=adversarial.detection_rate,
            mutation_score=mutation.mutation_score,
            line_coverage_percent=cov_pct,
            reproducible=repro_ok,
            heuristic_composite_index=round(min(100.0, score), 2),
        )
