"""Cross-platform local subprocess execution engine."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Literal

from tasksentinel.execution.base import (
    build_clean_env,
    collect_environment_fingerprint,
    resolve_local_command,
)
from tasksentinel.logging import get_logger
from tasksentinel.models import ExecutionConfig, ExecutionResult
from tasksentinel.security import redact_command, redact_secrets

logger = get_logger("execution.local")


class LocalSubprocessExecutor:
    """Executes task test suites in an isolated local subprocess with timeouts."""

    mode: Literal["local", "docker"] = "local"

    def execute(
        self,
        workspace_dir: Path,
        config: ExecutionConfig,
        *,
        extra_env: dict[str, str] | None = None,
        command_override: list[str] | None = None,
    ) -> ExecutionResult:
        raw_cmd = command_override if command_override is not None else config.test_command
        cmd = resolve_local_command(raw_cmd)
        env = build_clean_env(workspace_dir, config, extra_env)
        fingerprint = collect_environment_fingerprint("local")

        logger.debug("Running local command %s in %s", redact_command(cmd), workspace_dir)
        start = time.perf_counter()
        timed_out = False
        try:
            completed = subprocess.run(
                cmd,
                cwd=str(workspace_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=config.timeout_seconds,
                check=False,
            )
            exit_code = completed.returncode
            stdout = completed.stdout
            stderr = completed.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = -1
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
            stderr = f"{stderr}\nExecution timed out after {config.timeout_seconds}s.".strip()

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
            executor_type="local",
            environment_fingerprint=fingerprint,
        )
