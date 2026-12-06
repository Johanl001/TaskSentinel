"""Shared pytest fixtures for TaskSentinel unit and integration tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from tasksentinel.models import TaskDefinition
from tasksentinel.registry import TaskRegistry

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES_DIR = REPO_ROOT / "examples"


@pytest.fixture
def examples_dir() -> Path:
    return EXAMPLES_DIR


@pytest.fixture
def async_queue_task(examples_dir: Path) -> TaskDefinition:
    return TaskRegistry().load_task(examples_dir / "python-async-job-queue")


@pytest.fixture
def weak_calc_task(examples_dir: Path) -> TaskDefinition:
    return TaskRegistry().load_task(examples_dir / "weak-tests-calculator")


@pytest.fixture
def synthetic_task_factory(tmp_path: Path):
    """Create minimal valid or deliberately broken tasks inside `tmp_path`."""

    def _create(
        name: str = "sample-task",
        *,
        starter_code: str = "def add(a: int, b: int) -> int:\n    raise NotImplementedError\n",
        reference_code: str = "def add(a: int, b: int) -> int:\n    return a + b\n",
        test_code: str = (
            "from solution import add\n\n"
            "def test_add() -> None:\n"
            "    assert add(2, 3) == 5\n"
            "    assert add(-1, 4) == 3\n"
            "    assert add(0, 0) == 0\n"
        ),
        module_name: str = "solution.py",
        problem_text: str = (
            "# Addition Task\n\nImplement `add(a: int, b: int) -> int` returning the arithmetic "
            "sum of two integers, handling positive, negative, and zero operands cleanly.\n"
        ),
        reproducibility_runs: int = 2,
    ) -> Path:
        task_dir = tmp_path / name
        (task_dir / "starter").mkdir(parents=True)
        (task_dir / "reference").mkdir(parents=True)
        (task_dir / "tests").mkdir(parents=True)

        (task_dir / "task.yaml").write_text(
            f"""id: {name}
version: "1.0.0"
title: Sample Task {name}
description: A synthetic test task used for automated verification.
language: python
difficulty_declared: easy
author: Test Suite
execution:
  test_command: ["pytest", "-q"]
  timeout_seconds: 15
  reproducibility_runs: {reproducibility_runs}
""",
            encoding="utf-8",
        )
        (task_dir / "problem.md").write_text(problem_text, encoding="utf-8")
        (task_dir / "starter" / module_name).write_text(starter_code, encoding="utf-8")
        (task_dir / "reference" / module_name).write_text(reference_code, encoding="utf-8")
        (task_dir / "tests" / "test_solution.py").write_text(test_code, encoding="utf-8")
        return task_dir

    return _create
