"""Execution backends and workspace staging helpers."""

from tasksentinel.execution.base import (
    DockerUnavailableError,
    ExecutorError,
    TaskExecutor,
    build_clean_env,
    collect_environment_fingerprint,
    resolve_local_command,
    staged_workspace,
)
from tasksentinel.execution.docker import DockerContainerExecutor
from tasksentinel.execution.local import LocalSubprocessExecutor

__all__ = [
    "DockerContainerExecutor",
    "DockerUnavailableError",
    "ExecutorError",
    "LocalSubprocessExecutor",
    "TaskExecutor",
    "build_clean_env",
    "collect_environment_fingerprint",
    "resolve_local_command",
    "staged_workspace",
]
