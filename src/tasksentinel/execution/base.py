"""Execution abstractions, workspace staging, and environment fingerprinting."""

from __future__ import annotations

import os
import platform
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, Protocol

from tasksentinel.models import ExecutionConfig, ExecutionResult, TaskDefinition
from tasksentinel.security import PathSecurityError, safe_resolve_within, validate_test_command


class ExecutorError(Exception):
    """Raised when an execution backend encounters an operational failure."""


class DockerUnavailableError(ExecutorError):
    """Raised when Docker execution is requested but the Docker daemon is unavailable."""


class TaskExecutor(Protocol):
    """Protocol implemented by local and container execution backends."""

    mode: Literal["local", "docker"]

    def execute(
        self,
        workspace_dir: Path,
        config: ExecutionConfig,
        *,
        extra_env: dict[str, str] | None = None,
        command_override: list[str] | None = None,
    ) -> ExecutionResult:
        """Run the configured test command inside `workspace_dir`."""
        ...


def collect_environment_fingerprint(executor_type: str) -> dict[str, str]:
    """Capture non-sensitive environment metadata for reproducibility comparison."""
    return {
        "executor": executor_type,
        "python_version": platform.python_version(),
        "platform": platform.system(),
        "machine": platform.machine(),
    }


def _copy_tree_contents(src_dir: Path, dst_dir: Path) -> None:
    """Copy all files from `src_dir` into `dst_dir`, refusing symlinks."""
    if not src_dir.is_dir():
        return
    for item in src_dir.iterdir():
        if item.name in {"__pycache__", ".pytest_cache", ".mypy_cache"}:
            continue
        if item.is_symlink():
            raise PathSecurityError(f"Refusing to copy symlink into sandbox workspace: {item}")
        target = dst_dir / item.name
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            _copy_tree_contents(item, target)
        else:
            shutil.copy2(item, target)


@contextmanager
def staged_workspace(
    task: TaskDefinition,
    *,
    source_variant: Literal["starter", "reference"] | None = None,
    candidate_dir: Path | None = None,
    candidate_overrides: dict[str, str] | None = None,
    include_tests: bool = True,
) -> Iterator[Path]:
    """Stage an isolated temporary directory containing candidate code and tests.

    Args:
        task: Loaded task definition.
        source_variant: Copy either `starter` or `reference` files into the workspace.
        candidate_dir: Optional directory whose contents overlay the workspace.
        candidate_overrides: Optional mapping of relative file path -> Python source text.
        include_tests: Whether to copy the task's test directory into the workspace.
    """
    with TemporaryDirectory(prefix=f"ts_{task.manifest.id}_") as tmp_dir:
        workspace = Path(tmp_dir)
        if source_variant == "starter":
            _copy_tree_contents(task.root_dir / task.manifest.paths.starter, workspace)
        elif source_variant == "reference":
            _copy_tree_contents(task.root_dir / task.manifest.paths.reference, workspace)

        if candidate_dir is not None:
            _copy_tree_contents(candidate_dir, workspace)

        if candidate_overrides:
            for rel_path, content in candidate_overrides.items():
                dest = safe_resolve_within(workspace, rel_path)
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(content, encoding="utf-8")

        if include_tests:
            tests_target = workspace / "tests"
            tests_target.mkdir(parents=True, exist_ok=True)
            _copy_tree_contents(task.root_dir / task.manifest.paths.tests, tests_target)

        yield workspace


_SAFE_ENV_KEYS = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "COMSPEC",
    "WINDIR",
    "TEMP",
    "TMP",
    "HOME",
    "LANG",
    "LC_ALL",
    "VIRTUAL_ENV",
)


def build_clean_env(
    workspace_dir: Path,
    config: ExecutionConfig,
    extra_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Construct a clean, credential-free subprocess environment dict."""
    env: dict[str, str] = {key: os.environ[key] for key in _SAFE_ENV_KEYS if key in os.environ}
    env["PYTHONPATH"] = str(workspace_dir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONHASHSEED"] = "0"
    env.update(config.env)
    if extra_env:
        env.update(extra_env)
    return env


def resolve_local_command(command: list[str]) -> list[str]:
    """Validate and normalize `pytest` / `python` invocations to the active Python interpreter."""
    validated = validate_test_command(command)
    head = Path(validated[0]).name.lower()
    if head in {"pytest", "py.test"}:
        return [sys.executable, "-m", "pytest", *validated[1:]]
    if head in {"python", "python3"}:
        return [sys.executable, *validated[1:]]
    return list(validated)
