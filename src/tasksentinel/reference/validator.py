"""Starter verification, reference solution validation, and coverage measurement."""

from __future__ import annotations

import json
from pathlib import Path

from tasksentinel.execution import TaskExecutor, staged_workspace
from tasksentinel.logging import get_logger
from tasksentinel.models import (
    CoverageResult,
    ReferenceValidationResult,
    StarterCheckResult,
    TaskDefinition,
)

logger = get_logger("reference")


class ReferenceSolutionValidator:
    """Runs public tests against starter and reference implementations and measures coverage."""

    def __init__(self, executor: TaskExecutor) -> None:
        self.executor = executor

    def check_starter(self, task: TaskDefinition) -> StarterCheckResult:
        """Verify that starter code fails public tests unless explicitly configured otherwise."""
        notes: list[str] = []
        expected_to_fail = task.manifest.thresholds.require_starter_fail

        with staged_workspace(task, source_variant="starter", include_tests=True) as workspace:
            execution = self.executor.execute(workspace, task.manifest.execution)

        tests_passed = execution.passed
        anomaly = expected_to_fail and tests_passed
        if anomaly:
            notes.append(
                "Starter implementation already passes all public tests; "
                "tests may be incomplete, trivially satisfied, or starter already has solution."
            )
        elif not tests_passed:
            notes.append("Starter implementation fails public tests as expected.")

        return StarterCheckResult(
            executed=True,
            tests_passed=tests_passed,
            expected_to_fail=expected_to_fail,
            anomaly_detected=anomaly,
            execution=execution,
            notes=notes,
        )

    def validate_reference(
        self, task: TaskDefinition, *, collect_coverage: bool = True
    ) -> ReferenceValidationResult:
        """Execute public tests against the reference solution and collect coverage."""
        notes: list[str] = []
        with staged_workspace(task, source_variant="reference", include_tests=True) as workspace:
            execution = self.executor.execute(workspace, task.manifest.execution)
            coverage: CoverageResult | None = None
            if collect_coverage and execution.passed:
                coverage = self._measure_coverage(task, workspace)
            elif collect_coverage and not execution.passed:
                coverage = CoverageResult(
                    available=False,
                    error="Coverage skipped because reference solution failed tests.",
                )

        if execution.passed:
            notes.append("Reference solution passes all public tests.")
        else:
            notes.append(
                f"Reference solution failed public tests (exit_code={execution.exit_code}, "
                f"timed_out={execution.timed_out})."
            )

        return ReferenceValidationResult(
            executed=True,
            passed=execution.passed,
            execution=execution,
            coverage=coverage,
            notes=notes,
        )

    def _measure_coverage(self, task: TaskDefinition, workspace: Path) -> CoverageResult:
        """Measure line and branch coverage for reference Python modules using coverage.py."""
        if self.executor.mode == "docker":
            return CoverageResult(
                available=False,
                error="Coverage JSON extraction is only enabled in local workspace execution.",
            )

        base_cmd = task.manifest.execution.test_command
        if not base_cmd or base_cmd[0] not in {"pytest", "py.test"}:
            return CoverageResult(
                available=False,
                error="Coverage measurement requires a pytest-based test_command.",
            )

        cov_file = workspace / ".coverage"
        cov_json = workspace / ".coverage_report.json"
        cov_run_cmd = [
            "python",
            "-m",
            "coverage",
            "run",
            "--branch",
            f"--data-file={cov_file}",
            "-m",
            "pytest",
            *base_cmd[1:],
        ]
        run_res = self.executor.execute(
            workspace,
            task.manifest.execution,
            command_override=cov_run_cmd,
        )
        if not run_res.passed or not cov_file.exists():
            return CoverageResult(
                available=False,
                error=f"coverage run failed (exit_code={run_res.exit_code}).",
            )

        json_cmd = [
            "python",
            "-m",
            "coverage",
            "json",
            f"--data-file={cov_file}",
            "-o",
            str(cov_json),
        ]
        json_res = self.executor.execute(
            workspace,
            task.manifest.execution,
            command_override=json_cmd,
        )
        if not json_res.passed or not cov_json.is_file():
            return CoverageResult(
                available=False,
                error="coverage json export failed.",
            )

        try:
            payload = json.loads(cov_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return CoverageResult(available=False, error=f"Failed to parse coverage JSON: {exc}")

        files_data = payload.get("files", {})
        reference_set = set(task.reference_files)
        breakdown: dict[str, float] = {}
        covered_lines = 0
        total_lines = 0
        covered_branches = 0
        total_branches = 0

        for file_key, file_info in files_data.items():
            norm_key = Path(file_key).as_posix()
            # Exclude test files; keep reference implementation files
            if norm_key.startswith("tests/") or "/tests/" in norm_key:
                continue
            if reference_set and not any(
                norm_key == ref or norm_key.endswith(f"/{ref}") for ref in reference_set
            ):
                continue
            summary = file_info.get("summary", {})
            num_stmts = int(summary.get("num_statements", 0))
            cov_lines = int(summary.get("covered_lines", 0))
            num_br = int(summary.get("num_branches", 0))
            cov_br = int(summary.get("covered_branches", 0))
            pct = float(summary.get("percent_covered", 0.0))
            breakdown[norm_key] = round(pct, 2)
            total_lines += num_stmts
            covered_lines += cov_lines
            total_branches += num_br
            covered_branches += cov_br

        if total_lines == 0:
            totals = payload.get("totals", {})
            total_lines = int(totals.get("num_statements", 0))
            covered_lines = int(totals.get("covered_lines", 0))
            total_branches = int(totals.get("num_branches", 0))
            covered_branches = int(totals.get("covered_branches", 0))

        line_pct = round((covered_lines / total_lines) * 100.0, 2) if total_lines > 0 else None
        branch_pct = (
            round((covered_branches / total_branches) * 100.0, 2) if total_branches > 0 else None
        )

        logger.info(
            "Measured coverage for %s: line=%s%% branch=%s%%",
            task.manifest.id,
            line_pct,
            branch_pct,
        )
        return CoverageResult(
            available=True,
            line_coverage_percent=line_pct,
            branch_coverage_percent=branch_pct,
            covered_lines=covered_lines,
            total_lines=total_lines,
            file_breakdown=breakdown,
        )
