"""Unit tests for LocalSubprocessExecutor and DockerContainerExecutor."""

from __future__ import annotations

from pathlib import Path

import pytest

from tasksentinel.execution import (
    DockerContainerExecutor,
    DockerUnavailableError,
    LocalSubprocessExecutor,
    staged_workspace,
)
from tasksentinel.models import ExecutionConfig, TaskDefinition


def test_local_executor_timeout(tmp_path: Path) -> None:
    (tmp_path / "test_sleep.py").write_text(
        "import time\n\ndef test_slow() -> None:\n    time.sleep(3)\n",
        encoding="utf-8",
    )
    cfg = ExecutionConfig(test_command=["pytest", "-q"], timeout_seconds=1)
    result = LocalSubprocessExecutor().execute(tmp_path, cfg)
    assert result.timed_out is True
    assert result.passed is False
    assert result.exit_code == -1


def test_docker_command_builder_enforces_hardening(tmp_path: Path) -> None:
    executor = DockerContainerExecutor(image="tasksentinel-runner:latest")
    cfg = ExecutionConfig(
        test_command=["pytest", "-q"],
        memory_limit_mb=256,
        cpu_limit=0.5,
        network_disabled=True,
    )
    cmd = executor.build_docker_command(tmp_path, cfg, container_name="ts_test")
    assert "--network" in cmd and "none" in cmd
    assert "--read-only" in cmd
    assert "--memory" in cmd and "256m" in cmd
    assert "--cpus" in cmd and "0.5" in cmd
    assert "no-new-privileges" in cmd
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--user" in cmd and "65534:65534" in cmd
    assert any(part.endswith(":/workspace:ro") for part in cmd)


def test_staged_workspace_isolates_variants(async_queue_task: TaskDefinition) -> None:
    with staged_workspace(async_queue_task, source_variant="starter", include_tests=True) as ws:
        assert (ws / "job_queue.py").is_file()
        assert (ws / "tests" / "test_job_queue.py").is_file()
        assert "NotImplementedError" in (ws / "job_queue.py").read_text(encoding="utf-8")


def test_docker_is_available_returns_tuple() -> None:
    """is_available() returns a (bool, str) tuple regardless of daemon state."""
    available, detail = DockerContainerExecutor().is_available()
    assert isinstance(available, bool)
    assert isinstance(detail, str)


def test_docker_execute_raises_when_unavailable(tmp_path: Path) -> None:
    """execute() raises DockerUnavailableError when the daemon is not reachable."""
    from unittest.mock import patch

    executor = DockerContainerExecutor()
    with patch.object(executor, "is_available", return_value=(False, "docker CLI not found")):
        cfg = ExecutionConfig(test_command=["pytest", "-q"])
        with pytest.raises(DockerUnavailableError):
            executor.execute(tmp_path, cfg)


def test_docker_command_vector_is_well_formed(tmp_path: Path) -> None:
    """build_docker_command() produces a complete, well-formed docker run vector."""
    executor = DockerContainerExecutor(image="custom-runner:1.2.3")
    cfg = ExecutionConfig(
        test_command=["pytest", "-q", "tests/"],
        memory_limit_mb=512,
        cpu_limit=1.0,
        network_disabled=False,
    )
    cmd = executor.build_docker_command(tmp_path, cfg, container_name="ts_run_abc123")

    # Must start with docker run --rm --name
    assert cmd[:4] == ["docker", "run", "--rm", "--name"]
    assert "ts_run_abc123" in cmd
    assert "custom-runner:1.2.3" in cmd
    assert "--memory" in cmd and "512m" in cmd
    assert "--cpus" in cmd and "1.0" in cmd
    assert "--read-only" in cmd
    assert "--security-opt" in cmd and "no-new-privileges" in cmd
    assert "--cap-drop" in cmd and "ALL" in cmd
    assert "--user" in cmd and "65534:65534" in cmd
    # Image must come before inner command arguments
    image_idx = cmd.index("custom-runner:1.2.3")
    pytest_idx = cmd.index("pytest")
    assert image_idx < pytest_idx
