# Changelog

All notable changes to TaskSentinel are documented in this file.

## [0.1.0] - 2026-12-06

### Added
- Core Pydantic v2 domain models for tasks, validation, execution, adversarial evaluation, mutation testing, reproducibility, agent calibration, and reporting.
- `TaskRegistry` with deterministic SHA-256 task hashing and duplicate detection.
- `TaskValidator` verifying structure, YAML manifest, problem statement, AST syntax, test discovery, and reference-leakage checks.
- Cross-platform `LocalSubprocessExecutor` and hardened `DockerContainerExecutor`.
- `ReferenceSolutionValidator` with starter anomaly detection and `coverage.py` line/branch measurement.
- `AdversarialEvaluationEngine` with AST-synthesized `no_op`, `hardcoded`, `inverted`, and `boundary` candidates, custom candidate support, and cross-platform `BuiltinASTMutator` (plus POSIX `mutmut` adapter).
- `ReproducibilityEngine` for repeated clean execution sweeps and flakiness detection.
- Provider-independent `AgentEvaluator` with `MockAgentProvider`, `OpenAICompatProvider`, and `AnthropicCompatProvider`.
- `DifficultyAnalyzer` combining static metrics and empirical solve rates.
- SQLAlchemy 2.x + Alembic persistence layer supporting SQLite and PostgreSQL.
- JSON, Markdown, HTML, and Rich terminal report generators.
- Typer CLI (`list`, `validate`, `evaluate`, `sweep`, `history`, `show`, `init-db`, `version`).
- Three example tasks (`python-async-job-queue`, `weak-tests-calculator`, `flaky-rate-limiter`), Docker support, documentation, and GitHub Actions CI.
