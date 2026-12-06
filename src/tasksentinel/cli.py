"""Typer CLI layer for TaskSentinel."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import typer
from rich.console import Console
from rich.table import Table

from tasksentinel import __version__
from tasksentinel.adversarial import AdversarialEvaluationEngine
from tasksentinel.agents import AgentEvaluator
from tasksentinel.config import get_settings
from tasksentinel.difficulty import DifficultyAnalyzer
from tasksentinel.execution import (
    DockerContainerExecutor,
    LocalSubprocessExecutor,
    TaskExecutor,
    staged_workspace,
)
from tasksentinel.logging import configure_logging
from tasksentinel.models import (
    AdversarialSummary,
    AgentConfig,
    Decision,
    ExecutionResult,
    MutationSummary,
    ReproducibilitySummary,
)
from tasksentinel.persistence import (
    EvaluationRepository,
    create_db_engine,
    create_session_factory,
    init_schema,
)
from tasksentinel.pipeline import TaskEvaluationPipeline
from tasksentinel.reference import ReferenceSolutionValidator
from tasksentinel.registry import TaskLoadError, TaskRegistry
from tasksentinel.reporting import (
    ReportGenerator,
    render_history_table,
    render_report_summary,
    render_task_table,
    render_validation_result,
)
from tasksentinel.reproducibility import ReproducibilityEngine
from tasksentinel.validator import TaskValidator

app = typer.Typer(
    name="tasksentinel",
    help="Adversarial Quality Assurance and Difficulty Calibration Platform for AI Coding Agents.",
    no_args_is_help=True,
)
console = Console()


def _build_executor(mode: Literal["local", "docker"], docker_image: str) -> TaskExecutor:
    if mode == "docker":
        executor = DockerContainerExecutor(image=docker_image)
        available, detail = executor.is_available()
        if not available:
            console.print(
                f"[yellow]Docker unavailable ({detail}); falling back to local execution.[/]"
            )
            return LocalSubprocessExecutor()
        return executor
    return LocalSubprocessExecutor()


def _decision_exit_code(decision: Decision) -> int:
    return 0 if decision == "PASS" else 2 if decision == "NEEDS_REVISION" else 1


@app.callback()
def _root_callback(
    log_level: Annotated[str | None, typer.Option("--log-level", help="Logging verbosity.")] = None,
    json_logs: Annotated[bool, typer.Option("--json-logs", help="Emit JSON log lines.")] = False,
) -> None:
    settings = get_settings()
    configure_logging(
        level=log_level or settings.log_level, json_logs=json_logs or settings.log_json
    )


@app.command("version")
def cmd_version() -> None:
    """Show the installed TaskSentinel version."""
    console.print(f"TaskSentinel v{__version__}")


@app.command("init-db")
def cmd_init_db(
    database_url: Annotated[str | None, typer.Option("--db-url", help="SQLAlchemy DB URL.")] = None,
) -> None:
    """Initialize database tables for TaskSentinel persistence."""
    settings = get_settings()
    url = database_url or settings.database_url
    engine = create_db_engine(url)
    init_schema(engine)
    console.print(f"[green]Initialized database schema at:[/] {url}")


@app.command("list")
def cmd_list(
    root: Annotated[Path, typer.Argument(help="Root directory to scan for tasks.")] = Path(
        "examples"
    ),
) -> None:
    """Discover and list tasks under a directory."""
    registry = TaskRegistry()
    discovery = registry.discover(root)
    if discovery.tasks:
        render_task_table(discovery.tasks, console)
    else:
        console.print(f"[yellow]No valid tasks discovered under {root}.[/]")

    for path, err in discovery.errors.items():
        console.print(f"[red]Load error[/] ({path}): {err}")
    for dup in discovery.duplicates:
        console.print(f"[yellow]Duplicate[/]: {dup}")


@app.command("validate")
def cmd_validate(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
) -> None:
    """Validate structure, metadata, syntax, and tests for a single task."""
    registry = TaskRegistry()
    validator = TaskValidator()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    result = validator.validate(task)
    render_validation_result(task, result, console)
    if not result.valid:
        raise typer.Exit(code=1)


@app.command("evaluate")
def cmd_evaluate(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
    mode: Annotated[
        Literal["local", "docker"] | None,
        typer.Option("--mode", "-m", help="Execution backend (local or docker)."),
    ] = None,
    docker_image: Annotated[
        str | None,
        typer.Option("--docker-image", help="Docker image name when --mode docker."),
    ] = None,
    runs: Annotated[
        int | None,
        typer.Option("--runs", "-r", min=1, max=20, help="Number of reproducibility runs."),
    ] = None,
    max_mutants: Annotated[
        int | None,
        typer.Option("--max-mutants", min=1, max=500, help="Maximum AST mutants to evaluate."),
    ] = None,
    no_mutation: Annotated[
        bool, typer.Option("--no-mutation", help="Skip mutation testing.")
    ] = False,
    no_coverage: Annotated[
        bool, typer.Option("--no-coverage", help="Skip coverage collection.")
    ] = False,
    agent_provider: Annotated[
        Literal["none", "mock", "openai", "anthropic", "openrouter", "local"] | None,
        typer.Option("--agent-provider", help="Optional AI agent provider."),
    ] = None,
    agent_model: Annotated[
        str | None,
        typer.Option("--agent-model", help="AI agent model identifier."),
    ] = None,
    agent_attempts: Annotated[
        int | None,
        typer.Option("--agent-attempts", min=1, max=20, help="Number of agent attempts."),
    ] = None,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Directory for exported JSON/MD/HTML reports."),
    ] = None,
    formats: Annotated[
        str,
        typer.Option("--formats", help="Comma-separated report formats: json,md,html."),
    ] = "json,md",
    save_db: Annotated[
        bool,
        typer.Option("--save-db/--no-save-db", help="Persist evaluation results to database."),
    ] = True,
    database_url: Annotated[str | None, typer.Option("--db-url", help="Override DB URL.")] = None,
    strict_exit: Annotated[
        bool,
        typer.Option(
            "--strict-exit", help="Exit non-zero if decision is NEEDS_REVISION or REJECT."
        ),
    ] = False,
) -> None:
    """Run full QA, adversarial, mutation, and reproducibility evaluation on a task."""
    settings = get_settings()
    registry = TaskRegistry()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    exec_mode = mode or settings.execution_mode
    executor = _build_executor(exec_mode, docker_image or settings.docker_image)

    chosen_provider = agent_provider or settings.agent_provider
    agent_cfg: AgentConfig | None = None
    if chosen_provider != "none":
        agent_cfg = AgentConfig(
            provider=chosen_provider,
            model=agent_model or settings.agent_model or "mock-solver-v1",
            attempts=agent_attempts or settings.agent_attempts,
        )

    pipeline = TaskEvaluationPipeline(
        executor,
        max_mutants=max_mutants or settings.max_mutants,
    )
    report = pipeline.evaluate(
        task,
        agent_config=agent_cfg,
        reproducibility_runs=runs,
        run_mutation=not no_mutation,
        collect_coverage=not no_coverage,
    )
    render_report_summary(report, console)

    out_root = output_dir or settings.reports_dir
    fmt_tuple = tuple(part.strip().lower() for part in formats.split(",") if part.strip())
    written = ReportGenerator().export(report, out_root, formats=fmt_tuple)
    for fmt, path in written.items():
        console.print(f"[dim]Wrote {fmt.upper()} report:[/] {path}")

    if save_db:
        engine = create_db_engine(database_url or settings.database_url)
        init_schema(engine)
        repo = EvaluationRepository(create_session_factory(engine))
        repo.save_report(task, report)
        console.print(f"[dim]Persisted run {report.report_id} to database.[/]")

    if strict_exit:
        raise typer.Exit(code=_decision_exit_code(report.decision))


@app.command("sweep")
def cmd_sweep(
    root: Annotated[Path, typer.Argument(help="Directory containing multiple tasks.")] = Path(
        "examples"
    ),
    output_dir: Annotated[Path | None, typer.Option("--output-dir", "-o")] = None,
    no_mutation: Annotated[bool, typer.Option("--no-mutation")] = False,
    save_db: Annotated[bool, typer.Option("--save-db/--no-save-db")] = True,
) -> None:
    """Evaluate all tasks discovered beneath `root`."""
    settings = get_settings()
    registry = TaskRegistry()
    discovery = registry.discover(root)
    if not discovery.tasks:
        console.print(f"[yellow]No tasks found under {root}.[/]")
        raise typer.Exit(code=1)

    executor = _build_executor(settings.execution_mode, settings.docker_image)
    pipeline = TaskEvaluationPipeline(executor, max_mutants=settings.max_mutants)
    generator = ReportGenerator()
    repo: EvaluationRepository | None = None
    if save_db:
        engine = create_db_engine(settings.database_url)
        init_schema(engine)
        repo = EvaluationRepository(create_session_factory(engine))

    for task in discovery.tasks:
        report = pipeline.evaluate(task, run_mutation=not no_mutation)
        render_report_summary(report, console)
        generator.export(report, output_dir or settings.reports_dir, formats=("json", "md"))
        if repo is not None:
            repo.save_report(task, report)


@app.command("history")
def cmd_history(
    task_id: Annotated[str | None, typer.Option("--task-id", help="Filter by task ID.")] = None,
    limit: Annotated[int, typer.Option("--limit", "-n", min=1, max=200)] = 20,
    database_url: Annotated[str | None, typer.Option("--db-url")] = None,
) -> None:
    """List persisted evaluation runs from the database."""
    settings = get_settings()
    engine = create_db_engine(database_url or settings.database_url)
    init_schema(engine)
    repo = EvaluationRepository(create_session_factory(engine))
    rows = repo.list_runs(task_slug=task_id, limit=limit)
    if not rows:
        console.print("[yellow]No persisted evaluation runs found.[/]")
        return
    render_history_table(rows, console)


@app.command("show")
def cmd_show(
    report_id: Annotated[str, typer.Argument(help="Persisted report ID to display.")],
    database_url: Annotated[str | None, typer.Option("--db-url")] = None,
) -> None:
    """Display a previously persisted QualityReport by report ID."""
    settings = get_settings()
    engine = create_db_engine(database_url or settings.database_url)
    init_schema(engine)
    repo = EvaluationRepository(create_session_factory(engine))
    report = repo.get_report(report_id)
    if report is None:
        console.print(f"[red]No report found with ID:[/] {report_id}")
        raise typer.Exit(code=1)
    render_report_summary(report, console)


def _render_execution_result(result: ExecutionResult, console: Console) -> None:
    """Render a single execution result to the terminal."""
    status = "[green]PASSED[/]" if result.passed else "[red]FAILED[/]"
    console.print(
        f"Command: [{' '.join(result.command)}]\n"
        f"Status: {status}\n"
        f"Exit code: {result.exit_code} | Duration: {result.duration_seconds}s | "
        f"Timed out: {result.timed_out} | Executor: {result.executor_type}"
    )
    if result.stdout:
        console.print("[bold]stdout:[/]")
        console.print(result.stdout[:2000])
    if result.stderr:
        console.print("[bold]stderr:[/]")
        console.print(result.stderr[:2000])


def _render_adversarial_summary(summary: AdversarialSummary, console: Console) -> None:
    console.print(
        f"Adversarial candidates: {summary.total_candidates} total, "
        f"{summary.detected_count} rejected, {summary.bypassed_count} bypassed, "
        f"{summary.infra_error_count} infrastructure errors."
    )
    if summary.detection_rate is not None:
        console.print(f"Detection rate: {summary.detection_rate:.1%}")
    for result in summary.results:
        outcome = "REJECTED" if result.detected_by_tests else "BYPASSED"
        console.print(
            f"  [{result.category}] {result.name}: {outcome} "
            f"(exit={result.exit_code}, duration={result.duration_seconds:.3f}s)"
        )
        if result.error_detail:
            console.print(f"    detail: {result.error_detail}")
    if summary.weaknesses:
        console.print("[bold yellow]Weaknesses:[/]")
        for w in summary.weaknesses:
            console.print(f"  ! {w}")


def _render_mutation_summary(summary: MutationSummary, console: Console) -> None:
    score = f"{summary.mutation_score:.1%}" if summary.mutation_score is not None else "N/A"
    console.print(
        f"Mutation testing ({summary.engine}): executed={summary.executed}, "
        f"total={summary.total_mutants}, killed={summary.killed}, "
        f"survived={summary.survived}, timeouts={summary.timeouts}, errors={summary.errors}\n"
        f"Mutation score: {score}"
    )
    for note in summary.notes:
        console.print(f"  - {note}")
    survived = [m for m in summary.mutants if m.status == "survived"]
    if survived:
        console.print("[bold yellow]Survived mutants:[/]")
        for m in survived[:15]:
            console.print(f"  {m.mutant_id} {m.file_path}:{m.line} [{m.operator}] {m.description}")


def _render_reproducibility_summary(summary: ReproducibilitySummary, console: Console) -> None:
    console.print(
        f"Reproducibility: runs={summary.runs_completed}/{summary.runs_requested}, "
        f"passed={summary.passed_count}, failed={summary.failed_count}\n"
        f"Consistent: {summary.consistent_outcomes} | Flaky: {summary.flaky_detected}\n"
        f"Mean duration: {summary.mean_duration_seconds}s | "
        f"Stddev: {summary.stddev_duration_seconds}s"
    )
    if summary.environment_diffs:
        console.print("[bold yellow]Environment differences:[/]")
        for d in summary.environment_diffs:
            console.print(f"  - {d}")


@app.command("init")
def cmd_init(
    path: Annotated[Path, typer.Argument(help="Workspace directory to initialize.")] = Path("."),
) -> None:
    """Initialize a new TaskSentinel workspace with default configuration."""
    target = path.resolve()
    target.mkdir(parents=True, exist_ok=True)
    env_file = target / ".env"
    created = []
    if not env_file.exists():
        env_file.write_text(
            "# TaskSentinel workspace configuration\n"
            "TASKSENTINEL_DATABASE_URL=sqlite:///./.tasksentinel/tasksentinel.db\n"
            "TASKSENTINEL_EXECUTION_MODE=local\n"
            "TASKSENTINEL_DOCKER_IMAGE=tasksentinel-runner:latest\n"
            "TASKSENTINEL_LOG_LEVEL=INFO\n"
            "TASKSENTINEL_REPORTS_DIR=./reports\n"
            "TASKSENTINEL_AGENT_PROVIDER=mock\n"
            "TASKSENTINEL_AGENT_MODEL=mock-solver-v1\n"
            "TASKSENTINEL_AGENT_ATTEMPTS=3\n",
            encoding="utf-8",
        )
        created.append(str(env_file))
    for directory in ("reports", ".tasksentinel"):
        (target / directory).mkdir(parents=True, exist_ok=True)
        created.append(directory)
    console.print(f"[green]TaskSentinel workspace initialized at:[/] {target}")
    for item in created:
        console.print(f"  + {item}")
    console.print("Next: add a task under examples/ and run `tasksentinel evaluate <task>`.")


@app.command("run")
def cmd_run(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
    variant: Annotated[
        Literal["starter", "reference"],
        typer.Option("--variant", "-v", help="Source variant to execute tests against."),
    ] = "starter",
    mode: Annotated[
        Literal["local", "docker"] | None,
        typer.Option("--mode", "-m", help="Execution backend (local or docker)."),
    ] = None,
    docker_image: Annotated[
        str | None, typer.Option("--docker-image", help="Docker image name when --mode docker.")
    ] = None,
) -> None:
    """Execute the configured test suite against the starter or reference code."""
    settings = get_settings()
    registry = TaskRegistry()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    exec_mode = mode or settings.execution_mode
    executor = _build_executor(exec_mode, docker_image or settings.docker_image)

    with staged_workspace(task, source_variant=variant, include_tests=True) as workspace:
        result = executor.execute(workspace, task.manifest.execution)

    _render_execution_result(result, console)
    if not result.passed:
        raise typer.Exit(code=1)


@app.command("reference")
def cmd_reference(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
    mode: Annotated[
        Literal["local", "docker"] | None,
        typer.Option("--mode", "-m", help="Execution backend (local or docker)."),
    ] = None,
    docker_image: Annotated[
        str | None, typer.Option("--docker-image", help="Docker image name when --mode docker.")
    ] = None,
    no_coverage: Annotated[
        bool, typer.Option("--no-coverage", help="Skip coverage measurement.")
    ] = False,
) -> None:
    """Validate the reference solution against the public tests."""
    settings = get_settings()
    registry = TaskRegistry()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    exec_mode = mode or settings.execution_mode
    executor = _build_executor(exec_mode, docker_image or settings.docker_image)
    validator = ReferenceSolutionValidator(executor)
    result = validator.validate_reference(task, collect_coverage=not no_coverage)

    console.print(f"Reference solution: {'PASS' if result.passed else 'FAIL'}")
    if result.execution:
        _render_execution_result(result.execution, console)
    if result.coverage:
        cov = result.coverage
        if cov.available:
            branch = (
                cov.branch_coverage_percent if cov.branch_coverage_percent is not None else "N/A"
            )
            console.print(f"Coverage: {cov.line_coverage_percent:.1f}% line / {branch}% branch")
        else:
            console.print(f"Coverage unavailable: {cov.error}")
    for note in result.notes:
        console.print(f"  - {note}")
    if not result.passed:
        raise typer.Exit(code=1)


@app.command("adversarial")
def cmd_adversarial(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
    mode: Annotated[
        Literal["local", "docker"] | None,
        typer.Option("--mode", "-m", help="Execution backend (local or docker)."),
    ] = None,
    docker_image: Annotated[
        str | None, typer.Option("--docker-image", help="Docker image name when --mode docker.")
    ] = None,
    max_mutants: Annotated[
        int | None,
        typer.Option("--max-mutants", min=1, max=500, help="Maximum AST mutants to evaluate."),
    ] = None,
) -> None:
    """Run adversarial candidates and mutation testing against the task."""
    settings = get_settings()
    registry = TaskRegistry()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    exec_mode = mode or settings.execution_mode
    executor = _build_executor(exec_mode, docker_image or settings.docker_image)
    engine = AdversarialEvaluationEngine(executor, max_mutants=max_mutants or settings.max_mutants)

    summary = engine.evaluate_candidates(task)
    _render_adversarial_summary(summary, console)

    if summary.infra_error_count > 0 or summary.bypassed_count > 0:
        raise typer.Exit(code=1)


@app.command("mutation")
def cmd_mutation(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
    mode: Annotated[
        Literal["local", "docker"] | None,
        typer.Option("--mode", "-m", help="Execution backend (local or docker)."),
    ] = None,
    docker_image: Annotated[
        str | None, typer.Option("--docker-image", help="Docker image name when --mode docker.")
    ] = None,
    max_mutants: Annotated[
        int | None,
        typer.Option("--max-mutants", min=1, max=500, help="Maximum AST mutants to evaluate."),
    ] = None,
) -> None:
    """Run mutation testing against the reference implementation."""
    settings = get_settings()
    registry = TaskRegistry()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    exec_mode = mode or settings.execution_mode
    executor = _build_executor(exec_mode, docker_image or settings.docker_image)
    engine = AdversarialEvaluationEngine(executor, max_mutants=max_mutants or settings.max_mutants)

    summary = engine.evaluate_mutations(task)
    _render_mutation_summary(summary, console)

    if (
        summary.executed
        and summary.mutation_score is not None
        and summary.mutation_score < task.manifest.thresholds.min_mutation_score
    ):
        raise typer.Exit(code=1)


@app.command("reproduce")
def cmd_reproduce(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
    mode: Annotated[
        Literal["local", "docker"] | None,
        typer.Option("--mode", "-m", help="Execution backend (local or docker)."),
    ] = None,
    docker_image: Annotated[
        str | None, typer.Option("--docker-image", help="Docker image name when --mode docker.")
    ] = None,
    runs: Annotated[
        int | None,
        typer.Option("--runs", "-r", min=1, max=20, help="Number of clean reproducibility runs."),
    ] = None,
) -> None:
    """Run repeated clean executions and report inconsistent outcomes."""
    settings = get_settings()
    registry = TaskRegistry()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    exec_mode = mode or settings.execution_mode
    executor = _build_executor(exec_mode, docker_image or settings.docker_image)
    repro = ReproducibilityEngine(executor)
    summary = repro.evaluate(task, runs=runs)

    _render_reproducibility_summary(summary, console)
    if summary.flaky_detected or summary.failed_count > 0:
        raise typer.Exit(code=1)


@app.command("agent-evaluate")
def cmd_agent_evaluate(
    task_path: Annotated[Path, typer.Argument(help="Path to a task directory.")],
    provider: Annotated[
        Literal["mock", "openai", "anthropic", "openrouter", "local"],
        typer.Option("--provider", help="AI agent provider to use."),
    ] = "mock",
    model: Annotated[str | None, typer.Option("--model", help="AI agent model identifier.")] = None,
    attempts: Annotated[
        int, typer.Option("--attempts", "-a", min=1, max=20, help="Number of agent attempts.")
    ] = 3,
    mode: Annotated[
        Literal["local", "docker"] | None,
        typer.Option("--mode", "-m", help="Execution backend (local or docker)."),
    ] = None,
    docker_image: Annotated[
        str | None, typer.Option("--docker-image", help="Docker image name when --mode docker.")
    ] = None,
) -> None:
    """Run AI coding agent evaluation using the selected provider."""
    settings = get_settings()
    registry = TaskRegistry()
    try:
        task = registry.load_task(task_path)
    except TaskLoadError as exc:
        console.print(f"[red]Failed to load task:[/] {exc}")
        raise typer.Exit(code=1) from exc

    exec_mode = mode or settings.execution_mode
    executor = _build_executor(exec_mode, docker_image or settings.docker_image)
    cfg = AgentConfig(
        provider=provider,
        model=model or settings.agent_model or "mock-solver-v1",
        attempts=attempts,
    )
    evaluator = AgentEvaluator(executor)
    summary = evaluator.evaluate(task, cfg)

    console.print(
        f"Agent evaluation: provider={summary.provider} model={summary.model} "
        f"attempts={summary.attempts_passed}/{summary.attempts_total}"
    )
    if summary.solve_rate is not None:
        console.print(f"Solve rate: {summary.solve_rate:.1%}")
    for note in summary.notes:
        console.print(f"  - {note}")
    for attempt in summary.attempts:
        console.print(
            f"  attempt {attempt.attempt_index}: "
            f"{'solved' if attempt.succeeded else 'failed'} "
            f"({attempt.duration_seconds}s)"
        )

    difficulty = DifficultyAnalyzer().analyze(task, summary)
    console.print(
        f"Difficulty: estimated={difficulty.estimated_tier} declared={difficulty.declared_tier} "
        f"status={difficulty.calibration_status}"
    )
    if provider == "mock":
        console.print(
            "[yellow]Note:[/] Mock provider results are simulated "
            "and not representative of real LLM performance.",
        )


@app.command("report")
def cmd_report(
    report_id: Annotated[str, typer.Argument(help="Persisted report ID to export.")],
    database_url: Annotated[str | None, typer.Option("--db-url")] = None,
    output_dir: Annotated[
        Path | None, typer.Option("--output-dir", "-o", help="Directory for exported reports.")
    ] = None,
    formats: Annotated[
        str, typer.Option("--formats", help="Comma-separated formats: json,md,html.")
    ] = "json,md",
) -> None:
    """Export a previously persisted evaluation report."""
    settings = get_settings()
    engine = create_db_engine(database_url or settings.database_url)
    init_schema(engine)
    repo = EvaluationRepository(create_session_factory(engine))
    report = repo.get_report(report_id)
    if report is None:
        console.print(f"[red]No report found with ID:[/] {report_id}")
        raise typer.Exit(code=1)

    out_root = output_dir or settings.reports_dir
    fmt_tuple = tuple(part.strip().lower() for part in formats.split(",") if part.strip())
    written = ReportGenerator().export(report, out_root, formats=fmt_tuple)
    for fmt, path in written.items():
        console.print(f"[dim]Wrote {fmt.upper()} report:[/] {path}")


@app.command("results")
def cmd_results(
    report_id: Annotated[str, typer.Argument(help="Persisted report ID to display.")],
    database_url: Annotated[str | None, typer.Option("--db-url")] = None,
) -> None:
    """Display a previously persisted evaluation report (alias for `show`)."""
    cmd_show(report_id, database_url)


@app.command("doctor")
def cmd_doctor() -> None:
    """Run environment diagnostics (Python, uv, Docker, config, storage)."""
    import importlib

    from tasksentinel.execution import DockerContainerExecutor

    settings = get_settings()
    checks: list[tuple[str, str, str]] = []

    sys_version = __import__("sys").version_info
    python_version = f"{sys_version.major}.{sys_version.minor}"
    checks.append(("Python version", "OK" if sys_version >= (3, 11) else "FAIL", python_version))

    uv_path = __import__("shutil").which("uv")
    checks.append(("uv availability", "OK" if uv_path else "MISSING", uv_path or "not found"))

    required = [
        "tasksentinel",
        "pydantic",
        "typer",
        "yaml",
        "sqlalchemy",
        "pytest",
        "rich",
        "coverage",
    ]
    for module_name in required:
        try:
            importlib.import_module(module_name)
            checks.append((f"Package: {module_name}", "OK", "imported"))
        except ImportError as exc:
            checks.append((f"Package: {module_name}", "FAIL", str(exc)))

    docker_exec = DockerContainerExecutor(image=settings.docker_image)
    docker_ok, docker_detail = docker_exec.is_available()
    checks.append(("Docker daemon", "OK" if docker_ok else "UNAVAILABLE", docker_detail))

    try:
        test_engine = create_db_engine(settings.database_url)
        init_schema(test_engine)
        checks.append(("Storage connectivity", "OK", settings.database_url))
    except Exception as exc:
        checks.append(("Storage connectivity", "FAIL", str(exc)))

    checks.append(
        ("Configuration", "OK", f"mode={settings.execution_mode}, db={settings.database_url}")
    )

    table = Table(title="TaskSentinel Doctor", show_header=True, header_style="bold")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Detail")
    for name, status, detail in checks:
        style = "green" if status == "OK" else "red"
        table.add_row(name, f"[{style}]{status}[/]", detail)
    console.print(table)

    if any(status != "OK" for _, status, _ in checks):
        console.print("[red]Some diagnostics failed. See details above.[/]")
        raise typer.Exit(code=1)


def main() -> None:
    """CLI entry point."""
    app()
