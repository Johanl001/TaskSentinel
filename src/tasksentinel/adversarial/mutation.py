"""Cross-platform AST mutation testing engine with optional mutmut adapter."""

from __future__ import annotations

import ast
import copy
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from tasksentinel.execution import TaskExecutor, staged_workspace
from tasksentinel.logging import get_logger
from tasksentinel.models import MutantOutcome, MutationSummary, TaskDefinition

logger = get_logger("adversarial.mutation")


@dataclass
class _MutantSpec:
    mutant_id: str
    file_path: str
    line: int
    operator: str
    description: str
    mutated_source: str


_BINOP_SWAPS: dict[type[ast.operator], tuple[type[ast.operator], str]] = {
    ast.Add: (ast.Sub, "+ -> -"),
    ast.Sub: (ast.Add, "- -> +"),
    ast.Mult: (ast.FloorDiv, "* -> //"),
    ast.Div: (ast.Mult, "/ -> *"),
    ast.FloorDiv: (ast.Div, "// -> /"),
    ast.Mod: (ast.Add, "% -> +"),
}

_CMP_SWAPS: dict[type[ast.cmpop], tuple[type[ast.cmpop], str]] = {
    ast.Eq: (ast.NotEq, "== -> !="),
    ast.NotEq: (ast.Eq, "!= -> =="),
    ast.Lt: (ast.LtE, "< -> <="),
    ast.LtE: (ast.Lt, "<= -> <"),
    ast.Gt: (ast.GtE, "> -> >="),
    ast.GtE: (ast.Gt, ">= -> >"),
    ast.Is: (ast.IsNot, "is -> is not"),
    ast.IsNot: (ast.Is, "is not -> is"),
}

_BOOLOP_SWAPS: dict[type[ast.boolop], tuple[type[ast.boolop], str]] = {
    ast.And: (ast.Or, "and -> or"),
    ast.Or: (ast.And, "or -> and"),
}


def _collect_mutants_for_file(rel_path: str, source: str, limit: int) -> list[_MutantSpec]:
    """Generate deterministic single-site AST mutants for one Python file."""
    tree = ast.parse(source)
    mutants: list[_MutantSpec] = []
    counter = 0

    def add_mutant(line: int, operator: str, description: str, mutated_tree: ast.AST) -> None:
        nonlocal counter
        counter += 1
        ast.fix_missing_locations(mutated_tree)
        try:
            rendered = ast.unparse(mutated_tree)
        except Exception:
            return
        if rendered == source:
            return
        mutants.append(
            _MutantSpec(
                mutant_id=f"{Path(rel_path).stem}_M{counter:03d}",
                file_path=rel_path,
                line=line,
                operator=operator,
                description=description,
                mutated_source=rendered,
            )
        )

    # Walk nodes with indices by finding candidate target nodes in stable traversal order
    nodes = list(ast.walk(tree))
    for idx, node in enumerate(nodes):
        if len(mutants) >= limit:
            break

        lineno = getattr(node, "lineno", 0)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOP_SWAPS:
            new_op_cls, desc = _BINOP_SWAPS[type(node.op)]
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            assert isinstance(target, ast.BinOp)
            target.op = new_op_cls()
            add_mutant(lineno, "BinOp", desc, cloned)

        elif isinstance(node, ast.Compare) and node.ops and type(node.ops[0]) in _CMP_SWAPS:
            new_cmp_cls, desc = _CMP_SWAPS[type(node.ops[0])]
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            assert isinstance(target, ast.Compare)
            target.ops[0] = new_cmp_cls()
            add_mutant(lineno, "Compare", desc, cloned)

        elif isinstance(node, ast.BoolOp) and type(node.op) in _BOOLOP_SWAPS:
            new_bool_cls, desc = _BOOLOP_SWAPS[type(node.op)]
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            assert isinstance(target, ast.BoolOp)
            target.op = new_bool_cls()
            add_mutant(lineno, "BoolOp", desc, cloned)

        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            assert isinstance(target, ast.Constant)
            target.value = not node.value
            add_mutant(lineno, "BoolConst", f"{node.value} -> {not node.value}", cloned)

        elif (
            isinstance(node, ast.Return)
            and node.value is not None
            and not (isinstance(node.value, ast.Constant) and node.value.value is None)
        ):
            cloned = copy.deepcopy(tree)
            target = list(ast.walk(cloned))[idx]
            assert isinstance(target, ast.Return)
            target.value = ast.Constant(value=None)
            add_mutant(lineno, "ReturnNone", "return <expr> -> return None", cloned)

    return mutants


class MutationRunner:
    """Runs mutation testing using the built-in AST mutator or mutmut on POSIX."""

    def __init__(self, executor: TaskExecutor, *, max_mutants: int = 40) -> None:
        self.executor = executor
        self.max_mutants = max_mutants

    def run(
        self,
        task: TaskDefinition,
        *,
        baseline_duration_seconds: float | None = None,
        engine_preference: Literal["auto", "builtin_ast", "mutmut"] = "auto",
    ) -> MutationSummary:
        """Execute mutation testing against reference code and return real outcomes."""
        if engine_preference == "mutmut":
            return self._run_mutmut(task)

        if engine_preference == "auto" and sys.platform != "win32" and shutil.which("mutmut"):
            # On POSIX with mutmut installed we still default to builtin_ast unless requested,
            # or use builtin_ast which provides exact per-mutant file/line reporting and works
            # identically with both local and Docker executors.
            logger.debug("Using builtin_ast mutator for consistent cross-platform mutant tracking.")

        return self._run_builtin_ast(task, baseline_duration_seconds=baseline_duration_seconds)

    def _run_builtin_ast(
        self,
        task: TaskDefinition,
        *,
        baseline_duration_seconds: float | None = None,
    ) -> MutationSummary:
        ref_dir = task.root_dir / task.manifest.paths.reference
        py_files = [
            rel
            for rel in task.reference_files
            if rel.endswith(".py") and Path(rel).name != "__init__.py"
        ]
        if not py_files:
            return MutationSummary(
                engine="builtin_ast",
                executed=False,
                notes=["No mutable Python files found in reference directory."],
            )

        base_sources: dict[str, str] = {
            rel: (ref_dir / rel).read_text(encoding="utf-8")
            for rel in task.reference_files
            if rel.endswith(".py")
        }

        all_mutants: list[_MutantSpec] = []
        per_file_budget = max(1, self.max_mutants // len(py_files))
        for rel in py_files:
            remaining = self.max_mutants - len(all_mutants)
            if remaining <= 0:
                break
            budget = min(remaining, per_file_budget + 5)
            all_mutants.extend(_collect_mutants_for_file(rel, base_sources[rel], budget))
        all_mutants = all_mutants[: self.max_mutants]

        if not all_mutants:
            return MutationSummary(
                engine="builtin_ast",
                executed=True,
                total_mutants=0,
                mutation_score=None,
                notes=["No AST mutation sites found in reference code."],
            )

        # Keep mutant test timeout tight so infinite-loop mutants don't stall evaluation
        base_dur = baseline_duration_seconds if baseline_duration_seconds is not None else 2.0
        mutant_timeout = min(
            task.manifest.execution.timeout_seconds,
            max(5, round(base_dur * 5) + 3),
        )
        mutant_exec_cfg = task.manifest.execution.model_copy(
            update={"timeout_seconds": mutant_timeout}
        )

        outcomes: list[MutantOutcome] = []
        killed = 0
        survived = 0
        timeouts = 0
        errors = 0

        for spec in all_mutants:
            overrides = dict(base_sources)
            overrides[spec.file_path] = spec.mutated_source
            try:
                with staged_workspace(
                    task,
                    source_variant="reference",
                    candidate_overrides=overrides,
                    include_tests=True,
                ) as workspace:
                    res = self.executor.execute(workspace, mutant_exec_cfg)
            except Exception as exc:
                logger.warning("Mutant %s errored: %s", spec.mutant_id, exc)
                errors += 1
                outcomes.append(
                    MutantOutcome(
                        mutant_id=spec.mutant_id,
                        file_path=spec.file_path,
                        line=spec.line,
                        operator=spec.operator,
                        description=spec.description,
                        status="error",
                        duration_seconds=0.0,
                    )
                )
                continue

            if res.timed_out:
                status: Literal["killed", "survived", "timeout", "error"] = "timeout"
                timeouts += 1
            elif not res.passed:
                status = "killed"
                killed += 1
            else:
                status = "survived"
                survived += 1

            outcomes.append(
                MutantOutcome(
                    mutant_id=spec.mutant_id,
                    file_path=spec.file_path,
                    line=spec.line,
                    operator=spec.operator,
                    description=spec.description,
                    status=status,
                    duration_seconds=res.duration_seconds,
                )
            )

        # Timeouts indicate the mutant did not produce a clean test failure;
        # they are infrastructure/performance signals, not confirmed kills.
        decisive_total = killed + survived
        score = round(killed / decisive_total, 4) if decisive_total > 0 else None
        notes = [
            f"Evaluated {len(outcomes)} AST mutants across {len(py_files)} file(s): "
            f"{killed} killed, {timeouts} timeout (not counted as killed), "
            f"{survived} survived, {errors} errors."
        ]

        return MutationSummary(
            engine="builtin_ast",
            executed=True,
            total_mutants=len(outcomes),
            killed=killed,
            survived=survived,
            timeouts=timeouts,
            errors=errors,
            mutation_score=score,
            mutants=outcomes,
            notes=notes,
        )

    def _run_mutmut(self, task: TaskDefinition) -> MutationSummary:
        """Optional POSIX mutmut CLI integration."""
        if sys.platform == "win32":
            return MutationSummary(
                engine="unavailable",
                executed=False,
                notes=["mutmut is not supported natively on Windows; use builtin_ast or Docker."],
            )
        if shutil.which("mutmut") is None:
            return MutationSummary(
                engine="unavailable",
                executed=False,
                notes=["mutmut CLI was not found on PATH."],
            )
        with staged_workspace(task, source_variant="reference", include_tests=True) as workspace:
            proc = subprocess.run(
                ["mutmut", "run", "--paths-to-mutate", "."],
                cwd=str(workspace),
                capture_output=True,
                text=True,
                timeout=task.manifest.execution.timeout_seconds * 4,
                check=False,
            )
            results_proc = subprocess.run(
                ["mutmut", "results"],
                cwd=str(workspace),
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        return MutationSummary(
            engine="mutmut",
            executed=proc.returncode in {0, 2},
            notes=[results_proc.stdout.strip() or proc.stderr.strip()],
        )
