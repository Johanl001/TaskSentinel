"""Domain models exported by TaskSentinel."""

from tasksentinel.models.agent import AgentAttemptResult, AgentConfig, AgentEvaluationSummary
from tasksentinel.models.evaluation import (
    AdversarialCandidateResult,
    AdversarialSummary,
    CandidateOutcomeStatus,
    CoverageResult,
    Decision,
    DifficultyEstimate,
    ExecutionResult,
    MutantOutcome,
    MutationSummary,
    QualityIndicators,
    QualityReport,
    ReferenceValidationResult,
    ReproducibilityRun,
    ReproducibilitySummary,
    RequirementTraceItem,
    StarterCheckResult,
    TaskComplexityMetrics,
    TraceabilitySummary,
)
from tasksentinel.models.task import (
    ExecutionConfig,
    QualityThresholds,
    TaskDefinition,
    TaskManifest,
    TaskPaths,
    ValidationIssue,
    ValidationResult,
)

# Resolve forward reference to AgentEvaluationSummary in QualityReport
QualityReport.model_rebuild()

__all__ = [
    "AdversarialCandidateResult",
    "AdversarialSummary",
    "AgentAttemptResult",
    "AgentConfig",
    "AgentEvaluationSummary",
    "CandidateOutcomeStatus",
    "CoverageResult",
    "Decision",
    "DifficultyEstimate",
    "ExecutionConfig",
    "ExecutionResult",
    "MutantOutcome",
    "MutationSummary",
    "QualityIndicators",
    "QualityReport",
    "QualityThresholds",
    "ReferenceValidationResult",
    "ReproducibilityRun",
    "ReproducibilitySummary",
    "RequirementTraceItem",
    "StarterCheckResult",
    "TaskComplexityMetrics",
    "TaskDefinition",
    "TaskManifest",
    "TaskPaths",
    "TraceabilitySummary",
    "ValidationIssue",
    "ValidationResult",
]
