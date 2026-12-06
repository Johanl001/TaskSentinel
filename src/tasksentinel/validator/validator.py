"""Structural, metadata, AST syntax, and test-discovery validation for tasks."""

from __future__ import annotations

import ast
from pathlib import Path

from tasksentinel.logging import get_logger
from tasksentinel.models import TaskDefinition, ValidationIssue, ValidationResult

logger = get_logger("validator")

MIN_PROBLEM_WORDS = 20


class TaskValidator:
    """Validates task directory layout, YAML metadata, source syntax, and test integrity."""

    def validate(self, task: TaskDefinition) -> ValidationResult:
        """Validate a loaded `TaskDefinition` and return structured findings."""
        issues: list[ValidationIssue] = []

        self._check_problem_statement(task, issues)
        self._check_directory_files(
            task.root_dir / task.manifest.paths.starter,
            task.starter_files,
            label="starter",
            issues=issues,
        )
        self._check_directory_files(
            task.root_dir / task.manifest.paths.reference,
            task.reference_files,
            label="reference",
            issues=issues,
        )
        test_files = self._check_tests(task, issues)
        self._check_starter_reference_alignment(task, issues)
        self._check_execution_config(task, issues)

        has_errors = any(issue.severity == "error" for issue in issues)
        logger.info(
            "Validated task %s@%s: valid=%s, errors=%d, warnings=%d",
            task.manifest.id,
            task.manifest.version,
            not has_errors,
            sum(1 for i in issues if i.severity == "error"),
            sum(1 for i in issues if i.severity == "warning"),
        )

        return ValidationResult(
            valid=not has_errors,
            issues=issues,
            discovered_tests=test_files,
            discovered_starter_files=list(task.starter_files),
            discovered_reference_files=list(task.reference_files),
        )

    def _check_problem_statement(self, task: TaskDefinition, issues: list[ValidationIssue]) -> None:
        problem_rel = task.manifest.paths.problem
        problem_path = task.root_dir / problem_rel
        if not problem_path.is_file():
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_PROBLEM_STATEMENT",
                    message=f"Required problem statement file '{problem_rel}' is missing.",
                    path=problem_rel,
                )
            )
            return

        words = task.problem_statement.split()
        if not words:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="EMPTY_PROBLEM_STATEMENT",
                    message="Problem statement file is empty.",
                    path=problem_rel,
                )
            )
        elif len(words) < MIN_PROBLEM_WORDS:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="SHORT_PROBLEM_STATEMENT",
                    message=(
                        f"Problem statement has only {len(words)} words; "
                        "tasks with sparse specifications are prone to ambiguity."
                    ),
                    path=problem_rel,
                )
            )

        lowered = task.problem_statement.lower()
        if "reference/" in lowered or ("solution" in lowered and "reference solution" in lowered):
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="PROBLEM_MENTIONS_REFERENCE",
                    message=(
                        "Problem statement mentions reference solution paths; check for leakage."
                    ),
                    path=problem_rel,
                )
            )

    def _check_directory_files(
        self,
        directory: Path,
        files: list[str],
        *,
        label: str,
        issues: list[ValidationIssue],
    ) -> None:
        if not directory.is_dir():
            issues.append(
                ValidationIssue(
                    severity="error",
                    code=f"MISSING_{label.upper()}_DIR",
                    message=f"Required '{label}' directory does not exist: {directory.name}",
                    path=directory.name,
                )
            )
            return

        py_files = [f for f in files if f.endswith(".py")]
        if not py_files:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code=f"EMPTY_{label.upper()}_DIR",
                    message=f"Directory '{directory.name}' contains no Python source files.",
                    path=directory.name,
                )
            )
            return

        for rel in py_files:
            self._check_python_syntax(directory / rel, f"{directory.name}/{rel}", issues)

    def _check_tests(self, task: TaskDefinition, issues: list[ValidationIssue]) -> list[str]:
        tests_dir = task.root_dir / task.manifest.paths.tests
        if not tests_dir.is_dir():
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="MISSING_TESTS_DIR",
                    message=f"Required tests directory does not exist: {tests_dir.name}",
                    path=tests_dir.name,
                )
            )
            return []

        discovered = [
            rel
            for rel in task.test_files
            if Path(rel).name.startswith("test_") or Path(rel).name.endswith("_test.py")
        ]
        if not discovered:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="NO_TESTS_DISCOVERED",
                    message=(
                        f"No pytest test files (test_*.py / *_test.py) found in '{tests_dir.name}'."
                    ),
                    path=tests_dir.name,
                )
            )
            return []

        total_test_funcs = 0
        for rel in discovered:
            file_path = tests_dir / rel
            rel_display = f"{tests_dir.name}/{rel}"
            tree = self._check_python_syntax(file_path, rel_display, issues)
            if tree is None:
                continue

            total_test_funcs += self._count_test_callables(tree)
            if self._references_forbidden_modules(tree):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="TEST_REFERENCES_REFERENCE_MODULE",
                        message=(
                            f"Test file '{rel_display}' imports from 'reference'; "
                            "tests must import from the task target module only."
                        ),
                        path=rel_display,
                    )
                )

        if total_test_funcs == 0:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="NO_TEST_FUNCTIONS",
                    message="Discovered test files define zero `test_*` functions or methods.",
                    path=tests_dir.name,
                )
            )

        return discovered

    def _check_starter_reference_alignment(
        self, task: TaskDefinition, issues: list[ValidationIssue]
    ) -> None:
        starter_py = {f for f in task.starter_files if f.endswith(".py")}
        ref_py = {f for f in task.reference_files if f.endswith(".py")}
        missing_in_ref = sorted(starter_py - ref_py)
        if missing_in_ref:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="STARTER_REFERENCE_MISMATCH",
                    message=(
                        "Starter Python files not mirrored in reference directory: "
                        + ", ".join(missing_in_ref)
                    ),
                    path=task.manifest.paths.reference,
                )
            )

    def _check_execution_config(self, task: TaskDefinition, issues: list[ValidationIssue]) -> None:
        exec_cfg = task.manifest.execution
        if not exec_cfg.network_disabled:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="NETWORK_ENABLED",
                    message=(
                        "Execution config permits network access; "
                        "reproducibility and isolation may be degraded."
                    ),
                )
            )
        if exec_cfg.reproducibility_runs < 2:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="SINGLE_REPRODUCIBILITY_RUN",
                    message="reproducibility_runs < 2 cannot detect intermittent flakiness.",
                )
            )

    def _check_python_syntax(
        self, path: Path, display_path: str, issues: list[ValidationIssue]
    ) -> ast.AST | None:
        try:
            source = path.read_text(encoding="utf-8")
            return ast.parse(source, filename=display_path)
        except SyntaxError as exc:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="PYTHON_SYNTAX_ERROR",
                    message=f"Syntax error in {display_path} line {exc.lineno}: {exc.msg}",
                    path=display_path,
                )
            )
            return None

    @staticmethod
    def _count_test_callables(tree: ast.AST) -> int:
        count = 0
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
                "test_"
            ):
                count += 1
        return count

    @staticmethod
    def _references_forbidden_modules(tree: ast.AST) -> bool:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "reference" or alias.name.startswith("reference."):
                        return True
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module is not None
                and (node.module == "reference" or node.module.startswith("reference."))
            ):
                return True
        return False
