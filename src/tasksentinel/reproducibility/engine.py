"""Reproducibility and flakiness detection across repeated clean executions."""

from __future__ import annotations

import hashlib
import statistics

from tasksentinel.execution import TaskExecutor, staged_workspace
from tasksentinel.logging import get_logger
from tasksentinel.models import ReproducibilityRun, ReproducibilitySummary, TaskDefinition

logger = get_logger("reproducibility")


def _digest_output(stdout: str, stderr: str) -> str:
    """Compute a SHA-256 digest of normalized test output."""
    normalized = f"{stdout.strip()}\n---\n{stderr.strip()}".encode()
    return hashlib.sha256(normalized).hexdigest()


class ReproducibilityEngine:
    """Executes the reference solution repeatedly in clean workspaces to detect flakiness."""

    def __init__(self, executor: TaskExecutor) -> None:
        self.executor = executor

    def evaluate(self, task: TaskDefinition, *, runs: int | None = None) -> ReproducibilitySummary:
        """Run clean-environment executions and inspect outcome and environment consistency."""
        total_runs = runs if runs is not None else task.manifest.execution.reproducibility_runs
        total_runs = max(1, total_runs)

        run_records: list[ReproducibilityRun] = []
        durations: list[float] = []
        baseline_fp: dict[str, str] | None = None
        env_diffs: list[str] = []

        for idx in range(1, total_runs + 1):
            with staged_workspace(task, source_variant="reference", include_tests=True) as ws:
                res = self.executor.execute(ws, task.manifest.execution)

            durations.append(res.duration_seconds)
            digest = _digest_output(res.stdout, res.stderr)
            run_records.append(
                ReproducibilityRun(
                    run_index=idx,
                    exit_code=res.exit_code,
                    passed=res.passed,
                    timed_out=res.timed_out,
                    duration_seconds=res.duration_seconds,
                    output_digest=digest,
                    fingerprint=res.environment_fingerprint,
                )
            )
            if baseline_fp is None:
                baseline_fp = res.environment_fingerprint
            else:
                for key, val in res.environment_fingerprint.items():
                    if baseline_fp.get(key) != val:
                        diff_msg = (
                            f"Run {idx} differed on '{key}': {baseline_fp.get(key)!r} -> {val!r}"
                        )
                        if diff_msg not in env_diffs:
                            env_diffs.append(diff_msg)

        passed_count = sum(1 for r in run_records if r.passed)
        failed_count = len(run_records) - passed_count
        exit_codes = {r.exit_code for r in run_records}
        timeout_states = {r.timed_out for r in run_records}

        consistent = len(exit_codes) == 1 and len(timeout_states) == 1
        flaky = (passed_count > 0 and failed_count > 0) or not consistent

        mean_dur = round(statistics.mean(durations), 4) if durations else 0.0
        stddev_dur = round(statistics.pstdev(durations), 4) if len(durations) > 1 else 0.0

        logger.info(
            "Reproducibility check for %s: runs=%d passed=%d flaky=%s",
            task.manifest.id,
            len(run_records),
            passed_count,
            flaky,
        )
        return ReproducibilitySummary(
            runs_requested=total_runs,
            runs_completed=len(run_records),
            passed_count=passed_count,
            failed_count=failed_count,
            consistent_outcomes=consistent,
            flaky_detected=flaky,
            mean_duration_seconds=mean_dur,
            stddev_duration_seconds=stddev_dur,
            environment_diffs=env_diffs,
            runs=run_records,
        )
