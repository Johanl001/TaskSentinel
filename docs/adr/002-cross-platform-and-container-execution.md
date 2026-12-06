# ADR 002: Cross-Platform and Container Execution

## Context
TaskSentinel must develop and run smoothly on Windows 10/11 (PowerShell) as well as Linux CI and isolated Docker containers.

## Decision
- Define a `TaskExecutor` protocol implemented by `LocalSubprocessExecutor` and `DockerContainerExecutor`.
- Use `pathlib`, `tempfile.TemporaryDirectory`, and `sys.executable -m pytest` in local mode rather than POSIX shell commands.
- Support hardened Docker container execution (`--network none`, `--read-only`, `--tmpfs /tmp`, `--memory`, `--cpus`, `--pids-limit`, `no-new-privileges`) for untrusted workloads.
