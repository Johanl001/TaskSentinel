"""Pydantic models for execution, adversarial evaluation, difficulty, and reporting."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from tasksentinel.models.task import ValidationResult

if TYPE_CHECKING:
    from tasksentinel.models.agent import AgentEvaluationSummary

Decision = Literal["PASS", "NEEDS_REVISION", "REJECT"]


class ExecutionResult(BaseModel):
    """Result of executing a test command against a staged workspace."""

    command: list[str]
    exit_code: int
    passed: bool
    timed_out: bool
    duration_seconds: float
    stdout: str
    stderr: str
    executor_type: Literal["local", "docker"]
    environment_fingerprint: dict[str, str] = Field(default_factory=dict)


class CoverageResult(BaseModel):
    """Line and branch coverage measured from reference solution execution."""

    available: bool
    line_coverage_percent: float | None = None
    branch_coverage_percent: float | None = None
    covered_lines: int = 0
    total_lines: int = 0
    file_breakdown: dict[str, float] = Field(default_factory=dict)
    error: str | None = None


class StarterCheckResult(BaseModel):
    """Verification of the starter implementation against the public tests."""

    executed: bool
    tests_passed: bool
    expected_to_fail: bool = True
    anomaly_detected: bool = False
    execution: ExecutionResult | None = None
    notes: list[str] = Field(default_factory=list)


class ReferenceValidationResult(BaseModel):
    """Verification of the reference solution against the public tests."""

    executed: bool
    passed: bool
    execution: ExecutionResult | None = None
    coverage: CoverageResult | None = None
    notes: list[str] = Field(default_factory=list)


CandidateOutcomeStatus = Literal[
    "rejected_correctly",
    "accepted_incorrectly",
    "infra_error",
    "inconclusive",
]


class AdversarialCandidateResult(BaseModel):
    """Outcome of running public tests against an adversarial candidate implementation."""

    name: str
    category: Literal["no_op", "hardcoded", "inverted", "boundary", "custom"]
    description: str
    target_file: str
    status: CandidateOutcomeStatus = "rejected_correctly"
    passed_tests: bool
    detected_by_tests: bool
    timed_out: bool
    exit_code: int
    duration_seconds: float
    stdout_excerpt: str = ""
    error_detail: str | None = None


class AdversarialSummary(BaseModel):
    """Aggregated adversarial candidate evaluation results."""

    total_candidates: int = 0
    detected_count: int = 0
    bypassed_count: int = 0
    infra_error_count: int = 0
    detection_rate: float | None = None
    results: list[AdversarialCandidateResult] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)


class RequirementTraceItem(BaseModel):
    """Mapping of a single documented requirement to tests."""

    requirement_id: str
    description: str
    covered: bool
    match_method: Literal["explicit_tag", "keyword_match", "unmapped"]
    matched_tests: list[str] = Field(default_factory=list)


class TraceabilitySummary(BaseModel):
    """Requirement-to-test traceability report."""

    total_requirements: int = 0
    covered_requirements: int = 0
    uncovered_requirements: int = 0
    coverage_ratio: float | None = None
    items: list[RequirementTraceItem] = Field(default_factory=list)


class MutantOutcome(BaseModel):
    """Outcome of testing a single source mutant."""

    mutant_id: str
    file_path: str
    line: int
    operator: str
    description: str
    status: Literal["killed", "survived", "timeout", "error"]
    duration_seconds: float


class MutationSummary(BaseModel):
    """Aggregated mutation testing results."""

    engine: Literal["builtin_ast", "mutmut", "unavailable"]
    executed: bool
    total_mutants: int = 0
    killed: int = 0
    survived: int = 0
    timeouts: int = 0
    errors: int = 0
    mutation_score: float | None = None
    mutants: list[MutantOutcome] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ReproducibilityRun(BaseModel):
    """Single clean-environment execution inside a reproducibility sweep."""

    run_index: int
    exit_code: int
    passed: bool
    timed_out: bool
    duration_seconds: float
    output_digest: str
    fingerprint: dict[str, str] = Field(default_factory=dict)


class ReproducibilitySummary(BaseModel):
    """Repeated-execution consistency and flakiness analysis."""

    runs_requested: int = 0
    runs_completed: int = 0
    passed_count: int = 0
    failed_count: int = 0
    consistent_outcomes: bool = False
    flaky_detected: bool = False
    mean_duration_seconds: float = 0.0
    stddev_duration_seconds: float = 0.0
    environment_diffs: list[str] = Field(default_factory=list)
    runs: list[ReproducibilityRun] = Field(default_factory=list)


class TaskComplexityMetrics(BaseModel):
    """Static complexity measurements of task artifacts."""

    problem_word_count: int = 0
    starter_loc: int = 0
    reference_loc: int = 0
    test_loc: int = 0
    test_function_count: int = 0
    starter_to_reference_diff_lines: int = 0


class DifficultyEstimate(BaseModel):
    """Difficulty calibration output combining empirical solve rates and task metrics."""

    estimated_tier: Literal["easy", "medium", "hard", "expert", "insufficient_data"]
    declared_tier: str
    calibration_status: Literal["aligned", "overestimated", "underestimated", "unverified"]
    confidence: Literal["low", "medium", "high"]
    empirical_solve_rate: float | None = None
    complexity_metrics: TaskComplexityMetrics
    rationale: list[str] = Field(default_factory=list)


class QualityIndicators(BaseModel):
    """Evidence-backed quality summary.

    Note: `heuristic_composite_index` is an informational summary metric only and
    never proves benchmark validity or security on its own.
    """

    structural_valid: bool
    solvable: bool
    starter_fails_as_expected: bool
    reference_passes: bool
    adversarial_detection_rate: float | None = None
    mutation_score: float | None = None
    line_coverage_percent: float | None = None
    reproducible: bool
    heuristic_composite_index: float = Field(ge=0.0, le=100.0)


class QualityReport(BaseModel):
    """Complete structured evaluation output for a single coding task."""

    report_id: str
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    task_id: str
    task_version: str
    task_hash: str
    executor_mode: Literal["local", "docker"]
    validation: ValidationResult
    starter_check: StarterCheckResult
    reference_check: ReferenceValidationResult
    adversarial: AdversarialSummary
    mutation: MutationSummary
    traceability: TraceabilitySummary = Field(default_factory=TraceabilitySummary)
    reproducibility: ReproducibilitySummary
    agent_evaluation: AgentEvaluationSummary
    difficulty: DifficultyEstimate
    indicators: QualityIndicators
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    decision: Decision
    decision_reasons: list[str] = Field(default_factory=list)
