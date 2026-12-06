# Architecture

TaskSentinel separates orchestration, evaluation engines, execution isolation, persistence, and CLI presentation into independent modules under `src/tasksentinel/`.

```mermaid
flowchart TD
    CLI[Typer CLI Layer] --> REG[TaskRegistry]
    CLI --> PIPE[TaskEvaluationPipeline]
    CLI --> REP[ReportGenerator & Rich Console]
    CLI --> DB[EvaluationRepository]

    PIPE --> VAL[TaskValidator]
    PIPE --> REF[ReferenceSolutionValidator]
    PIPE --> ADV[AdversarialEvaluationEngine]
    PIPE --> REPRO[ReproducibilityEngine]
    PIPE --> AGENT[AgentEvaluator]
    PIPE --> DIFF[DifficultyAnalyzer]

    REF --> EXEC[TaskExecutor Protocol]
    ADV --> EXEC
    REPRO --> EXEC
    AGENT --> EXEC

    EXEC --> LOCAL[LocalSubprocessExecutor]
    EXEC --> DOCKER[DockerContainerExecutor]

    DB --> SQLA[SQLAlchemy 2.x + Alembic]
```

## Component Responsibilities

| Component | Module | Responsibility |
| --- | --- | --- |
| CLI Layer | `tasksentinel.cli` | Command parsing, user output, report export, DB wiring. Contains no evaluation logic. |
| Task Registry | `tasksentinel.registry` | Recursive task discovery, YAML manifest loading, deterministic SHA-256 content hashing, duplicate detection. |
| Task Validator | `tasksentinel.validator` | Directory layout, metadata schema, problem statement checks, AST syntax checks, test discovery, reference-leakage detection. |
| Execution Engine | `tasksentinel.execution` | Temporary workspace staging, clean environment construction, timeouts, local subprocess & hardened Docker execution. |
| Reference Validator | `tasksentinel.reference` | Starter failure check, reference pass check, `coverage.py` line & branch measurement. |
| Adversarial Engine | `tasksentinel.adversarial` | AST-synthesized adversarial candidates (`no_op`, `hardcoded`, `inverted`, `boundary`), custom candidate execution, AST mutation runner. |
| Reproducibility Engine | `tasksentinel.reproducibility` | Repeated clean executions, output digest comparison, flakiness & environment-drift detection. |
| Agent Evaluator | `tasksentinel.agents` | Provider-independent solve harness (`mock`, `openai`, `anthropic`, `openrouter`, `local`). |
| Difficulty Analyzer | `tasksentinel.difficulty` | Static complexity metrics + empirical solve-rate tier calibration. |
| Persistence Layer | `tasksentinel.persistence` | Normalized SQLAlchemy 2.x ORM with Alembic migrations (SQLite default, PostgreSQL supported). |
| Reporting Layer | `tasksentinel.reporting` | JSON, Markdown, standalone HTML, and Rich terminal output. |
