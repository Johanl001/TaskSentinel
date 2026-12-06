"""Path traversal prevention, symlink checking, and size-limit enforcement."""

from __future__ import annotations

from pathlib import Path

MAX_MANIFEST_BYTES = 256 * 1024  # 256 KiB
MAX_TASK_FILE_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_TASK_TOTAL_BYTES = 20 * 1024 * 1024  # 20 MiB

IGNORED_SCAN_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git", ".venv"}


class PathSecurityError(ValueError):
    """Raised when a path escapes its permitted root or uses unsafe symlinks."""


def safe_resolve_within(root_dir: Path, relative_path: str) -> Path:
    """Resolve `relative_path` inside `root_dir`, rejecting traversal and escaping symlinks.

    Args:
        root_dir: Trusted base directory.
        relative_path: Untrusted relative path string from a manifest or candidate.

    Returns:
        Resolved `Path` guaranteed to reside inside `root_dir.resolve()`.

    Raises:
        PathSecurityError: If `relative_path` is absolute, contains `..`, is a symlink
            escaping `root_dir`, or resolves outside `root_dir`.
    """
    if not relative_path or "\x00" in relative_path:
        raise PathSecurityError("Empty or NUL-containing path is not allowed.")

    candidate_rel = Path(relative_path)
    if candidate_rel.is_absolute():
        raise PathSecurityError(f"Absolute paths are not allowed: {relative_path!r}")

    if ".." in candidate_rel.parts:
        raise PathSecurityError(f"Path traversal ('..') is not allowed: {relative_path!r}")

    base_resolved = root_dir.resolve()
    joined = base_resolved / candidate_rel

    # Walk each path component to catch symlinks before resolving through them
    cur = base_resolved
    for part in candidate_rel.parts:
        cur = cur / part
        if cur.is_symlink():
            target = cur.resolve()
            if not target.is_relative_to(base_resolved):
                raise PathSecurityError(f"Symlink {cur} resolves outside task root ({target}).")
            raise PathSecurityError(f"Unexpected symlink inside untrusted task tree: {cur}")

    resolved = joined.resolve()
    if not resolved.is_relative_to(base_resolved):
        raise PathSecurityError(f"Resolved path {resolved} escapes root directory {base_resolved}.")
    return resolved


def scan_tree_security(
    root_dir: Path,
    *,
    max_file_bytes: int = MAX_TASK_FILE_BYTES,
    max_total_bytes: int = MAX_TASK_TOTAL_BYTES,
) -> list[str]:
    """Inspect a task directory tree for symlinks and oversized files.

    Returns a list of security violation messages (empty if clean).
    """
    findings: list[str] = []
    base = root_dir.resolve()
    total_bytes = 0

    for item in sorted(root_dir.rglob("*")):
        rel_parts = item.relative_to(root_dir).parts
        if any(part in IGNORED_SCAN_DIRS for part in rel_parts):
            continue

        rel_display = item.relative_to(root_dir).as_posix()
        if item.is_symlink():
            findings.append(f"Unexpected symlink rejected in task directory: {rel_display}")
            continue

        try:
            resolved = item.resolve()
        except OSError as exc:
            findings.append(f"Failed to resolve path {rel_display}: {exc}")
            continue

        if not resolved.is_relative_to(base):
            findings.append(f"Path {rel_display} resolves outside task root: {resolved}")
            continue

        if item.is_file():
            size = item.stat().st_size
            total_bytes += size
            if size > max_file_bytes:
                findings.append(
                    f"File {rel_display} exceeds maximum allowed size "
                    f"({size} > {max_file_bytes} bytes)."
                )

    if total_bytes > max_total_bytes:
        findings.append(
            f"Total task directory size ({total_bytes} bytes) exceeds limit "
            f"({max_total_bytes} bytes)."
        )
    return findings
