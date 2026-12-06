"""Unit tests for LocalSubprocessExecutor and DockerContainerExecutor."""

from __future__ import annotations

from pathlib import Path

from tasksentinel.execution import (
    DockerContainerExecutor,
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
    assert any(part.endswith(":/workspace:ro") for part in cmd)


def test_staged_workspace_isolates_variants(async_queue_task: TaskDefinition) -> None:
    with staged_workspace(async_queue_task, source_variant="starter", include_tests=True) as ws:
        assert (ws / "job_queue.py").is_file()
        assert (ws / "tests" / "test_job_queue.py").is_file()
        assert "NotImplementedError" in (ws / "job_queue.py").read_text(encoding="utf-8")
