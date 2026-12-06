"""Unit tests for TaskRegistry and TaskValidator."""

from __future__ import annotations

from pathlib import Path

import pytest

from tasksentinel.registry import DuplicateTaskError, TaskLoadError, TaskRegistry
from tasksentinel.validator import TaskValidator


def test_registry_discovers_examples(examples_dir: Path) -> None:
    report = TaskRegistry().discover(examples_dir)
    ids = {t.manifest.id for t in report.tasks}
    assert {"python-async-job-queue", "weak-tests-calculator", "flaky-rate-limiter"} <= ids
    assert not report.errors


def test_registry_detects_duplicates(tmp_path: Path, synthetic_task_factory) -> None:
    d1 = synthetic_task_factory("dup-a")
    d2 = synthetic_task_factory("dup-b")
    # Give both directories the same task id + version
    (d2 / "task.yaml").write_text((d1 / "task.yaml").read_text(encoding="utf-8"), encoding="utf-8")

    registry = TaskRegistry()
    report = registry.discover(tmp_path, fail_on_duplicate=False)
    assert len(report.tasks) == 1
    assert len(report.duplicates) == 1

    with pytest.raises(DuplicateTaskError):
        registry.discover(tmp_path, fail_on_duplicate=True)


def test_registry_raises_on_missing_manifest(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(TaskLoadError):
        TaskRegistry().load_task(empty_dir)


def test_validator_passes_valid_task(synthetic_task_factory) -> None:
    task_dir = synthetic_task_factory("valid-one")
    task = TaskRegistry().load_task(task_dir)
    res = TaskValidator().validate(task)
    assert res.valid is True
    assert res.discovered_tests == ["test_solution.py"]


def test_validator_rejects_reference_import_in_tests(synthetic_task_factory) -> None:
    task_dir = synthetic_task_factory(
        "leaky-tests",
        test_code=(
            "from reference.solution import add\n\n"
            "def test_leak() -> None:\n    assert add(1, 2) == 3\n"
        ),
    )
    task = TaskRegistry().load_task(task_dir)
    res = TaskValidator().validate(task)
    assert res.valid is False
    assert any(i.code == "TEST_REFERENCES_REFERENCE_MODULE" for i in res.issues)


def test_validator_rejects_syntax_error(synthetic_task_factory) -> None:
    task_dir = synthetic_task_factory("syntax-err", reference_code="def broken(:\n    pass\n")
    task = TaskRegistry().load_task(task_dir)
    res = TaskValidator().validate(task)
    assert res.valid is False
    assert any(i.code == "PYTHON_SYNTAX_ERROR" for i in res.issues)
