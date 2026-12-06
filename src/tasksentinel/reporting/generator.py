"""JSON, Markdown, and HTML report generators for TaskSentinel."""

from __future__ import annotations

import html
from pathlib import Path

from tasksentinel.models import QualityReport


def render_markdown(report: QualityReport) -> str:
    """Render a `QualityReport` into a structured Markdown document."""
    ind = report.indicators
    mut = report.mutation
    adv = report.adversarial
    rep = report.reproducibility
    diff = report.difficulty
    cov = report.reference_check.coverage

    cov_str = (
        f"{cov.line_coverage_percent:.1f}% line / "
        f"{'N/A' if cov.branch_coverage_percent is None else cov.branch_coverage_percent}% branch"
        if cov and cov.available and cov.line_coverage_percent is not None
        else f"Unavailable ({cov.error if cov and cov.error else 'not collected'})"
    )
    mut_str = (
        f"{mut.mutation_score:.1%} ({mut.killed} killed, {mut.timeouts} timeout, "
        f"{mut.survived} survived / {mut.total_mutants} total)"
        if mut.executed and mut.mutation_score is not None
        else "Not executed / unavailable"
    )
    adv_str = (
        f"{adv.detection_rate:.1%} ({adv.detected_count}/{adv.total_candidates} rejected)"
        if adv.detection_rate is not None
        else "No candidates evaluated"
    )

    lines: list[str] = [
        f"# TaskSentinel Quality Report: `{report.task_id}` (`v{report.task_version}`)",
        "",
        f"- **Report ID:** `{report.report_id}`",
        f"- **Generated At:** `{report.generated_at.isoformat()}`",
        f"- **Task Content Hash:** `{report.task_hash}`",
        f"- **Executor Mode:** `{report.executor_mode}`",
        f"- **Final Decision:** **`{report.decision}`**",
        "",
        "## Decision Summary",
        "",
    ]
    for reason in report.decision_reasons:
        lines.append(f"- {reason}")

    lines.extend(
        [
            "",
            "## Quality Indicators",
            "",
            "| Indicator | Result |",
            "| --- | --- |",
            f"| Structural & Metadata Validation | {'PASS' if ind.structural_valid else 'FAIL'} |",
            f"| Starter Fails as Expected | "
            f"{'PASS' if ind.starter_fails_as_expected else 'FAIL'} |",
            f"| Reference Solution Passes | {'PASS' if ind.reference_passes else 'FAIL'} |",
            f"| Adversarial Detection Rate | {adv_str} |",
            f"| Mutation Score (`{mut.engine}`) | {mut_str} |",
            f"| Reference Coverage | {cov_str} |",
            f"| Reproducibility ({rep.passed_count}/{rep.runs_completed} passed) | "
            f"{'CONSISTENT' if ind.reproducible else 'INCONSISTENT / FLAKY'} |",
            f"| Heuristic Composite Index (informational only) | "
            f"{ind.heuristic_composite_index:.1f} / 100.0 |",
            "",
            "> **Note:** `heuristic_composite_index` is an informational summary indicator only "
            "and does not prove benchmark validity, completeness, or security.",
            "",
        ]
    )

    if report.validation.issues:
        lines.extend(["## Validation Issues", ""])
        for issue in report.validation.issues:
            loc = f" (`{issue.path}`)" if issue.path else ""
            lines.append(f"- **[{issue.severity.upper()}] `{issue.code}`**{loc}: {issue.message}")
        lines.append("")

    if adv.results:
        lines.extend(
            [
                "## Adversarial Candidate Results",
                "",
                "| Candidate | Category | Passed Tests? | Detected? | Duration (s) |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for item in adv.results:
            lines.append(
                f"| `{item.name}` | `{item.category}` | "
                f"{'YES (Bypassed!)' if item.passed_tests else 'NO'} | "
                f"{'YES' if item.detected_by_tests else 'NO'} | {item.duration_seconds:.3f} |"
            )
        lines.append("")

    if mut.mutants:
        survived = [m for m in mut.mutants if m.status == "survived"]
        lines.extend(["## Mutation Testing Details", ""])
        if survived:
            lines.append("Survived mutants (not killed by public tests):")
            lines.append("")
            for m in survived[:15]:
                lines.append(
                    f"- `{m.mutant_id}` `{m.file_path}:{m.line}` [{m.operator}] {m.description}"
                )
        else:
            lines.append("All evaluated mutants were killed or timed out.")
        lines.append("")

    solve_rate = (
        f"{diff.empirical_solve_rate:.1%}" if diff.empirical_solve_rate is not None else "N/A"
    )
    lines.extend(
        [
            "## Difficulty Calibration",
            "",
            f"- **Declared Tier:** `{diff.declared_tier}`",
            f"- **Estimated Tier:** `{diff.estimated_tier}`",
            f"- **Calibration Status:** `{diff.calibration_status}` "
            f"(confidence: `{diff.confidence}`)",
            f"- **Empirical Solve Rate:** {solve_rate}",
            f"- **Complexity Metrics:** {diff.complexity_metrics.reference_loc} ref LOC, "
            f"{diff.complexity_metrics.starter_to_reference_diff_lines} diff lines, "
            f"{diff.complexity_metrics.test_function_count} test functions, "
            f"{diff.complexity_metrics.problem_word_count} problem words",
            "",
        ]
    )
    for r in diff.rationale:
        lines.append(f"- {r}")
    lines.append("")

    if report.warnings:
        lines.extend(["## Warnings", ""])
        for w in report.warnings:
            lines.append(f"- {w}")
        lines.append("")

    if report.limitations:
        lines.extend(["## Limitations", ""])
        for lim in report.limitations:
            lines.append(f"- {lim}")
        lines.append("")

    if report.recommendations:
        lines.extend(["## Recommendations", ""])
        for rec in report.recommendations:
            lines.append(f"- {rec}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_html(report: QualityReport) -> str:
    """Render a standalone HTML report."""
    md_escaped = html.escape(render_markdown(report))
    badge_color = {
        "PASS": "#16a34a",
        "NEEDS_REVISION": "#d97706",
        "REJECT": "#dc2626",
    }[report.decision]

    adv_rows = "\n".join(
        f"<tr><td>{html.escape(r.name)}</td><td>{html.escape(r.category)}</td>"
        f"<td>{'YES' if r.detected_by_tests else 'BYPASSED'}</td>"
        f"<td>{r.duration_seconds:.3f}s</td></tr>"
        for r in report.adversarial.results
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>TaskSentinel Report - {html.escape(report.task_id)}</title>
  <style>
    body {{ font-family: system-ui, -apple-system, sans-serif; margin: 2rem auto; max-width: 960px;
    color: #0f172a; line-height: 1.5; }}
    .badge {{ display: inline-block; padding: 0.25rem 0.75rem; border-radius: 6px;
    color: #fff; font-weight: 700; background: {badge_color}; }}
    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
    th, td {{ border: 1px solid #cbd5e1; padding: 0.5rem 0.75rem; text-align: left; }}
    th {{ background: #f1f5f9; }}
    pre {{ background: #f8fafc; border: 1px solid #e2e8f0; padding: 1rem;
    overflow-x: auto; border-radius: 6px; }}
  </style>
</head>
<body>
  <h1>TaskSentinel Report: {html.escape(report.task_id)} (v{html.escape(report.task_version)})</h1>
  <p><span class="badge">{html.escape(report.decision)}</span>
    &nbsp; Report ID: <code>{html.escape(report.report_id)}</code></p>
  <h2>Adversarial Candidates</h2>
  <table>
    <thead><tr><th>Candidate</th><th>Category</th><th>Outcome</th><th>Duration</th></tr></thead>
    <tbody>{adv_rows}</tbody>
  </table>
  <h2>Full Markdown Summary</h2>
  <pre>{md_escaped}</pre>
</body>
</html>
"""


class ReportGenerator:
    """Exports `QualityReport` objects to JSON, Markdown, and HTML files."""

    def export(
        self,
        report: QualityReport,
        output_dir: Path,
        *,
        formats: tuple[str, ...] = ("json", "md"),
    ) -> dict[str, Path]:
        """Write requested report files inside `output_dir/<task_id>_<report_id>/`."""
        target_dir = output_dir / f"{report.task_id}_{report.report_id}"
        target_dir.mkdir(parents=True, exist_ok=True)
        written: dict[str, Path] = {}

        if "json" in formats:
            json_path = target_dir / "report.json"
            json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
            written["json"] = json_path

        if "md" in formats or "markdown" in formats:
            md_path = target_dir / "report.md"
            md_path.write_text(render_markdown(report), encoding="utf-8")
            written["md"] = md_path

        if "html" in formats:
            html_path = target_dir / "report.html"
            html_path.write_text(render_html(report), encoding="utf-8")
            written["html"] = html_path

        return written
