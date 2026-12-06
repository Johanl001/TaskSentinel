"""Task complexity measurement and empirical difficulty calibration."""

from __future__ import annotations

import ast
import difflib
from pathlib import Path
from typing import Literal

from tasksentinel.models import (
    AgentEvaluationSummary,
    DifficultyEstimate,
    TaskComplexityMetrics,
    TaskDefinition,
)

_TIER_ORDER: dict[str, int] = {"easy": 0, "medium": 1, "hard": 2, "expert": 3}


def _count_nonempty_lines(files: list[str], base_dir: Path) -> int:
    total = 0
    for rel in files:
        if not rel.endswith(".py"):
            continue
        p = base_dir / rel
        if p.is_file():
            total += sum(1 for line in p.read_text(encoding="utf-8").splitlines() if line.strip())
    return total


def _count_test_functions(task: TaskDefinition) -> int:
    tests_dir = task.root_dir / task.manifest.paths.tests
    count = 0
    for rel in task.test_files:
        if not rel.endswith(".py"):
            continue
        p = tests_dir / rel
        if not p.is_file():
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test_"
            ):
                count += 1
    return count


def _count_diff_lines(task: TaskDefinition) -> int:
    starter_dir = task.root_dir / task.manifest.paths.starter
    ref_dir = task.root_dir / task.manifest.paths.reference
    all_files = sorted(
        {f for f in [*task.starter_files, *task.reference_files] if f.endswith(".py")}
    )
    diff_count = 0
    for rel in all_files:
        s_file = starter_dir / rel
        r_file = ref_dir / rel
        s_lines = s_file.read_text(encoding="utf-8").splitlines() if s_file.is_file() else []
        r_lines = r_file.read_text(encoding="utf-8").splitlines() if r_file.is_file() else []
        for line in difflib.unified_diff(s_lines, r_lines, lineterm=""):
            if line.startswith(("+", "-")) and not line.startswith(("+++", "---")):
                diff_count += 1
    return diff_count


class DifficultyAnalyzer:
    """Combines static code complexity metrics and empirical agent solve rates."""

    def analyze(
        self,
        task: TaskDefinition,
        agent_eval: AgentEvaluationSummary,
    ) -> DifficultyEstimate:
        """Estimate task difficulty and verify calibration against `difficulty_declared`."""
        metrics = TaskComplexityMetrics(
            problem_word_count=len(task.problem_statement.split()),
            starter_loc=_count_nonempty_lines(
                task.starter_files, task.root_dir / task.manifest.paths.starter
            ),
            reference_loc=_count_nonempty_lines(
                task.reference_files, task.root_dir / task.manifest.paths.reference
            ),
            test_loc=_count_nonempty_lines(
                task.test_files, task.root_dir / task.manifest.paths.tests
            ),
            test_function_count=_count_test_functions(task),
            starter_to_reference_diff_lines=_count_diff_lines(task),
        )

        declared = task.manifest.difficulty_declared
        rationale: list[str] = [
            f"Reference code has {metrics.reference_loc} non-empty LOC; "
            f"starter->reference diff is {metrics.starter_to_reference_diff_lines} lines "
            f"across {metrics.test_function_count} test function(s)."
        ]

        # Empirical calibration requires a real (non-mock) agent evaluation with >= 3 samples
        has_real_samples = (
            agent_eval.configured
            and agent_eval.provider not in {None, "mock"}
            and agent_eval.attempts_total >= 3
            and agent_eval.solve_rate is not None
        )

        if not has_real_samples:
            if not agent_eval.configured:
                rationale.append(
                    "No AI agent evaluation was executed; empirical difficulty cannot be verified."
                )
            elif agent_eval.provider == "mock":
                rationale.append(
                    "Mock agent provider cannot calibrate real model difficulty; "
                    "calibration marked unverified."
                )
            else:
                rationale.append(
                    f"Only {agent_eval.attempts_total} agent sample(s) recorded (minimum 3 "
                    "required for calibration); marking insufficient data."
                )

            return DifficultyEstimate(
                estimated_tier="insufficient_data",
                declared_tier=declared,
                calibration_status="unverified",
                confidence="low",
                empirical_solve_rate=agent_eval.solve_rate,
                complexity_metrics=metrics,
                rationale=rationale,
            )

        assert agent_eval.solve_rate is not None
        rate = agent_eval.solve_rate
        estimated: Literal["easy", "medium", "hard", "expert"]
        if rate >= 0.85:
            estimated = "easy"
        elif rate >= 0.50:
            estimated = "medium"
        elif rate >= 0.20:
            estimated = "hard"
        else:
            estimated = "expert"

        est_rank = _TIER_ORDER[estimated]
        dec_rank = _TIER_ORDER[declared]
        if est_rank == dec_rank:
            cal_status: Literal["aligned", "overestimated", "underestimated", "unverified"] = (
                "aligned"
            )
        elif dec_rank > est_rank:
            cal_status = "overestimated"
        else:
            cal_status = "underestimated"

        confidence: Literal["low", "medium", "high"] = (
            "high" if agent_eval.attempts_total >= 5 else "medium"
        )
        rationale.append(
            f"Empirical solve rate across {agent_eval.attempts_total} real attempts was "
            f"{rate:.1%}, corresponding to '{estimated}' vs declared '{declared}' ({cal_status})."
        )

        return DifficultyEstimate(
            estimated_tier=estimated,
            declared_tier=declared,
            calibration_status=cal_status,
            confidence=confidence,
            empirical_solve_rate=rate,
            complexity_metrics=metrics,
            rationale=rationale,
        )
