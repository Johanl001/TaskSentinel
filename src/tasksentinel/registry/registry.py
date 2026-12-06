"""Task discovery, loading, hashing, and duplicate detection."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from tasksentinel.logging import get_logger
from tasksentinel.models import TaskDefinition, TaskManifest
from tasksentinel.security import (
    MAX_MANIFEST_BYTES,
    PathSecurityError,
    SandboxPolicyError,
    safe_resolve_within,
    scan_tree_security,
    validate_test_command,
)

logger = get_logger("registry")

MANIFEST_FILENAMES = ("task.yaml", "task.yml")
IGNORED_DIR_NAMES = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git", ".venv"}


class TaskRegistryError(Exception):
    """Base error raised by the TaskRegistry."""


class TaskLoadError(TaskRegistryError):
    """Raised when a task directory or manifest cannot be loaded."""


class DuplicateTaskError(TaskRegistryError):
    """Raised when duplicate task ID + version entries are discovered."""


@dataclass
class TaskDiscoveryReport:
    """Result of scanning a directory tree for task definitions."""

    tasks: list[TaskDefinition] = field(default_factory=list)
    errors: dict[Path, str] = field(default_factory=dict)
    duplicates: list[str] = field(default_factory=list)


def _list_relative_files(base_dir: Path) -> list[str]:
    """Return sorted POSIX-style relative file paths inside `base_dir`."""
    if not base_dir.exists() or not base_dir.is_dir():
        return []
    files: list[str] = []
    for path in sorted(base_dir.rglob("*")):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIR_NAMES for part in path.relative_to(base_dir).parts):
            continue
        files.append(path.relative_to(base_dir).as_posix())
    return files


def compute_task_hash(task_dir: Path) -> str:
    """Compute a deterministic SHA-256 digest of all relevant files in a task directory."""
    hasher = hashlib.sha256()
    for path in sorted(task_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(task_dir)
        if any(part in IGNORED_DIR_NAMES for part in rel.parts):
            continue
        hasher.update(rel.as_posix().encode("utf-8"))
        hasher.update(b"\x00")
        raw = path.read_bytes()
        # Normalize CRLF -> LF for text files so hashes match across Windows and Linux
        if path.suffix in {".py", ".md", ".yaml", ".yml", ".txt", ".toml", ".json", ".ini"}:
            raw = raw.replace(b"\r\n", b"\n")
        hasher.update(raw)
        hasher.update(b"\x00")
    return hasher.hexdigest()


class TaskRegistry:
    """Discovers, loads, and indexes TaskSentinel benchmark tasks."""

    def find_manifest(self, task_dir: Path) -> Path | None:
        """Locate `task.yaml` or `task.yml` inside `task_dir`."""
        for filename in MANIFEST_FILENAMES:
            candidate = task_dir / filename
            if candidate.is_file():
                return candidate
        return None

    def load_task(self, task_dir: Path) -> TaskDefinition:
        """Load and parse a single task directory into a `TaskDefinition`."""
        resolved = task_dir.resolve()
        if not resolved.exists() or not resolved.is_dir():
            raise TaskLoadError(f"Task directory does not exist: {task_dir}")

        manifest_path = self.find_manifest(resolved)
        if manifest_path is None:
            raise TaskLoadError(f"No task.yaml or task.yml found in {resolved}")

        if manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
            raise TaskLoadError(
                f"Manifest {manifest_path} exceeds maximum size ({MAX_MANIFEST_BYTES} bytes)."
            )

        security_issues = scan_tree_security(resolved)
        if security_issues:
            raise TaskLoadError(
                f"Security validation failed for {resolved}: {'; '.join(security_issues)}"
            )

        try:
            raw_data: Any = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise TaskLoadError(f"Invalid YAML in {manifest_path}: {exc}") from exc

        if not isinstance(raw_data, dict):
            raise TaskLoadError(f"Manifest {manifest_path} must be a YAML mapping")

        try:
            manifest = TaskManifest.model_validate(raw_data)
            validate_test_command(manifest.execution.test_command)
            problem_path = safe_resolve_within(resolved, manifest.paths.problem)
            starter_dir = safe_resolve_within(resolved, manifest.paths.starter)
            reference_dir = safe_resolve_within(resolved, manifest.paths.reference)
            tests_dir = safe_resolve_within(resolved, manifest.paths.tests)
            adv_dir = (
                safe_resolve_within(resolved, manifest.paths.adversarial)
                if manifest.paths.adversarial
                else None
            )
        except (ValidationError, PathSecurityError, SandboxPolicyError) as exc:
            raise TaskLoadError(f"Manifest validation failed for {manifest_path}: {exc}") from exc

        problem_statement = ""
        if problem_path.is_file():
            problem_statement = problem_path.read_text(encoding="utf-8")

        starter_files = _list_relative_files(starter_dir)
        reference_files = _list_relative_files(reference_dir)
        test_files = _list_relative_files(tests_dir)
        custom_adv_files: list[str] = []
        if adv_dir is not None:
            custom_adv_files = _list_relative_files(adv_dir)

        content_hash = compute_task_hash(resolved)
        logger.debug("Loaded task %s@%s (%s)", manifest.id, manifest.version, content_hash[:12])

        return TaskDefinition(
            root_dir=resolved,
            manifest=manifest,
            problem_statement=problem_statement,
            content_hash=content_hash,
            starter_files=starter_files,
            reference_files=reference_files,
            test_files=test_files,
            custom_adversarial_files=custom_adv_files,
        )

    def discover(self, root: Path, *, fail_on_duplicate: bool = False) -> TaskDiscoveryReport:
        """Recursively discover tasks beneath `root`."""
        report = TaskDiscoveryReport()
        resolved_root = root.resolve()
        if not resolved_root.exists():
            report.errors[resolved_root] = f"Search root does not exist: {resolved_root}"
            return report

        seen_keys: dict[tuple[str, str], Path] = {}
        manifest_dirs: set[Path] = set()
        for filename in MANIFEST_FILENAMES:
            for manifest_file in sorted(resolved_root.rglob(filename)):
                manifest_dirs.add(manifest_file.parent)

        for task_dir in sorted(manifest_dirs):
            try:
                task_def = self.load_task(task_dir)
            except TaskLoadError as exc:
                report.errors[task_dir] = str(exc)
                continue

            key = (task_def.manifest.id, task_def.manifest.version)
            if key in seen_keys:
                msg = (
                    f"Duplicate task {key[0]}@{key[1]} found at {task_dir} "
                    f"(already loaded from {seen_keys[key]})"
                )
                report.duplicates.append(msg)
                if fail_on_duplicate:
                    raise DuplicateTaskError(msg)
                continue

            seen_keys[key] = task_dir
            report.tasks.append(task_def)

        return report
