"""Isolated Docker container execution engine."""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Literal

from tasksentinel.execution.base import (
    DockerUnavailableError,
    collect_environment_fingerprint,
)
from tasksentinel.logging import get_logger
from tasksentinel.models import ExecutionConfig, ExecutionResult
from tasksentinel.security import redact_command, redact_secrets, validate_test_command

logger = get_logger("execution.docker")


class DockerContainerExecutor:
    """Executes task test commands inside a resource-limited Docker container."""

    mode: Literal["local", "docker"] = "docker"

    def __init__(self, image: str = "tasksentinel-runner:latest") -> None:
        self.image = image

    def is_available(self) -> tuple[bool, str]:
        """Return whether the `docker` CLI is installed and the daemon is reachable."""
        if shutil.which("docker") is None:
            return False, "docker CLI is not installed on PATH"
        try:
            proc = subprocess.run(
                ["docker", "info", "--format", "{{.ServerVersion}}"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, "docker info timed out"
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip() or "docker daemon unreachable"
            return False, detail
        return True, proc.stdout.strip()

    def build_docker_command(
        self,
        workspace_dir: Path,
        config: ExecutionConfig,
        *,
        container_name: str,
        extra_env: dict[str, str] | None = None,
        command_override: list[str] | None = None,
    ) -> list[str]:
        """Construct the `docker run` argument vector without invoking a shell."""
        raw_cmd = command_override if command_override is not None else config.test_command
        inner_cmd = validate_test_command(raw_cmd)
        # Ensure pytest writes cache to /tmp when workspace is mounted read-only
        if inner_cmd and inner_cmd[0] in {"pytest", "py.test"}:
            inner_cmd = [
                "python",
                "-m",
                "pytest",
                "-o",
                "cache_dir=/tmp/pytest_cache",
                *inner_cmd[1:],
            ]

        cmd: list[str] = [
            "docker",
            "run",
            "--rm",
            "--name",
            container_name,
            "--memory",
            f"{config.memory_limit_mb}m",
            "--cpus",
            f"{config.cpu_limit}",
            "--pids-limit",
            "128",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "ALL",
            "--user",
            "65534:65534",
            "-v",
            f"{workspace_dir.resolve()}:/workspace:ro",
            "-w",
            "/workspace",
            "-e",
            "PYTHONPATH=/workspace",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-e",
            "PYTHONHASHSEED=0",
            "-e",
            "COVERAGE_FILE=/tmp/.coverage",
        ]
        if config.network_disabled:
            cmd.extend(["--network", "none"])

        merged_env = dict(config.env)
        if extra_env:
            merged_env.update(extra_env)
        for key, value in sorted(merged_env.items()):
            cmd.extend(["-e", f"{key}={value}"])

        cmd.append(self.image)
        cmd.extend(inner_cmd)
        return cmd

    def execute(
        self,
        workspace_dir: Path,
        config: ExecutionConfig,
        *,
        extra_env: dict[str, str] | None = None,
        command_override: list[str] | None = None,
    ) -> ExecutionResult:
        available, detail = self.is_available()
        if not available:
            raise DockerUnavailableError(f"Docker execution requested but unavailable: {detail}")

        container_name = f"ts_run_{uuid.uuid4().hex[:12]}"
        cmd = self.build_docker_command(
            workspace_dir,
            config,
            container_name=container_name,
            extra_env=extra_env,
            command_override=command_override,
        )
        fingerprint = collect_environment_fingerprint("docker")
        fingerprint["docker_image"] = self.image

        logger.debug("Running Docker container %s with image %s", container_name, self.image)
        start = time.perf_counter()
        timed_out = False
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=config.timeout_seconds + 5,
                check=False,
            )
            exit_code = completed.returncode
            stdout = completed.stdout
            stderr = completed.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = -1
            self._force_remove_container(container_name)
            stdout = (
                exc.stdout.decode("utf-8", errors="replace")
                if isinstance(exc.stdout, bytes)
                else (exc.stdout or "")
            )
            stderr = (
                exc.stderr.decode("utf-8", errors="replace")
                if isinstance(exc.stderr, bytes)
                else (exc.stderr or "")
            )
            timeout_msg = f"Container execution timed out after {config.timeout_seconds}s."
            stderr = f"{stderr}\n{timeout_msg}".strip()

        duration = round(time.perf_counter() - start, 4)
        passed = (exit_code == 0) and not timed_out

        return ExecutionResult(
            command=redact_command(cmd),
            exit_code=exit_code,
            passed=passed,
            timed_out=timed_out,
            duration_seconds=duration,
            stdout=redact_secrets(stdout),
            stderr=redact_secrets(stderr),
            executor_type="docker",
            environment_fingerprint=fingerprint,
        )

    @staticmethod
    def _force_remove_container(container_name: str) -> None:
        try:
            subprocess.run(
                ["docker", "rm", "-f", container_name],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except Exception:
            logger.warning("Failed to remove timed-out container %s", container_name)
