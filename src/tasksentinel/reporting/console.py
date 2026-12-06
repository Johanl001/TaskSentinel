"""Rich terminal formatting for TaskSentinel CLI commands."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from tasksentinel.models import QualityReport, TaskDefinition, ValidationResult
from tasksentinel.persistence import RunSummaryRow

_DECISION_STYLE = {
    "PASS": "bold green",
    "NEEDS_REVISION": "bold yellow",
    "REJECT": "bold red",
}


def render_task_table(tasks: list[TaskDefinition], console: Console) -> None:
    """Display discovered tasks in a Rich table."""
    table = Table(title="Discovered Tasks")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Version")
    table.add_column("Difficulty")
    table.add_column("Title")
    table.add_column("Tests", justify="right")
    table.add_column("Hash", style="dim")

    for task in tasks:
        table.add_row(
            task.manifest.id,
            task.manifest.version,
            task.manifest.difficulty_declared,
            task.manifest.title,
            str(len(task.test_files)),
            task.content_hash[:10],
        )
    console.print(table)


def render_validation_result(
    task: TaskDefinition, result: ValidationResult, console: Console
) -> None:
    """Display task validation findings."""
    status = "[bold green]VALID[/]" if result.valid else "[bold red]INVALID[/]"
    console.print(
        Panel(
            f"Task: [cyan]{task.manifest.id}@{task.manifest.version}[/]\n"
            f"Status: {status}\n"
            f"Starter files: {len(result.discovered_starter_files)} | "
            f"Reference files: {len(result.discovered_reference_files)} | "
            f"Test files: {len(result.discovered_tests)}",
            title="Task Validation",
        )
    )
    if result.issues:
        table = Table(title="Validation Findings")
        table.add_column("Severity")
        table.add_column("Code")
        table.add_column("Path")
        table.add_column("Message")
        for issue in result.issues:
            sev = (
                f"[red]{issue.severity}[/]"
                if issue.severity == "error"
                else f"[yellow]{issue.severity}[/]"
            )
            table.add_row(sev, issue.code, issue.path or "-", issue.message)
        console.print(table)


def render_report_summary(report: QualityReport, console: Console) -> None:
    """Render a concise, evidence-backed summary of a `QualityReport`."""
    style = _DECISION_STYLE[report.decision]
    ind = report.indicators
    mut = report.mutation
    adv = report.adversarial

    cov_str = (
        f"{ind.line_coverage_percent:.1f}%" if ind.line_coverage_percent is not None else "N/A"
    )
    mut_str = (
        f"{mut.mutation_score:.1%} ({mut.killed}+{mut.timeouts}t/{mut.total_mutants})"
        if mut.executed and mut.mutation_score is not None
        else "N/A"
    )
    adv_str = (
        f"{adv.detection_rate:.1%} ({adv.detected_count}/{adv.total_candidates})"
        if adv.detection_rate is not None
        else "N/A"
    )

    console.print(
        Panel(
            f"[{style}]Decision: {report.decision}[/]\n"
            f"Task: [cyan]{report.task_id}@{report.task_version}[/] | "
            f"Hash: [dim]{report.task_hash[:12]}[/] | Mode: {report.executor_mode}\n"
            f"Report ID: [dim]{report.report_id}[/]",
            title="TaskSentinel Evaluation",
        )
    )

    table = Table(show_header=True, header_style="bold")
    table.add_column("Check")
    table.add_column("Outcome")
    table.add_row("Structural Validation", "PASS" if ind.structural_valid else "[red]FAIL[/]")
    table.add_row("Starter Fails", "PASS" if ind.starter_fails_as_expected else "[red]FAIL[/]")
    table.add_row("Reference Passes", "PASS" if ind.reference_passes else "[red]FAIL[/]")
    table.add_row("Adversarial Rejection", adv_str)
    table.add_row(f"Mutation Score ({mut.engine})", mut_str)
    table.add_row("Reference Line Coverage", cov_str)
    table.add_row(
        "Reproducibility",
        f"{'PASS' if ind.reproducible else '[red]FLAKY[/]'} "
        f"({report.reproducibility.passed_count}/{report.reproducibility.runs_completed})",
    )
    table.add_row(
        "Difficulty Calibration",
        f"{report.difficulty.calibration_status} "
        f"(declared={report.difficulty.declared_tier}, "
        f"estimated={report.difficulty.estimated_tier})",
    )
    table.add_row("Heuristic Index (info)", f"{ind.heuristic_composite_index:.1f}/100")
    console.print(table)

    if report.decision_reasons:
        console.print("[bold]Reasons:[/]")
        for r in report.decision_reasons:
            console.print(f"  • {r}")
    if report.warnings:
        console.print("[bold yellow]Warnings:[/]")
        for w in report.warnings:
            console.print(f"  ! {w}")


def render_history_table(rows: list[RunSummaryRow], console: Console) -> None:
    """Display persisted run history rows.

    The column set is intentionally compact so the task slug renders contiguously
    even in narrow (80-column) terminals where Rich would otherwise truncate it.
    """
    table = Table(title="Persisted Evaluation Runs")
    table.add_column("Report ID", style="dim")
    table.add_column("Task", style="cyan")
    table.add_column("Ver")
    table.add_column("Decision")
    table.add_column("Mode")
    table.add_column("Repro")

    for row in rows:
        style = _DECISION_STYLE.get(row.decision, "white")
        table.add_row(
            row.report_id,
            row.task_slug,
            row.version,
            f"[{style}]{row.decision}[/]",
            row.executor_mode,
            "YES" if row.reproducible else "NO",
        )
    console.print(table)
