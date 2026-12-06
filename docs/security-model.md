# Security Model

TaskSentinel executes code from task repositories (`starter`, `reference`, `tests`, and candidate solutions). Because benchmark tasks may originate from untrusted contributors or AI-generated patches, isolation is critical.

## Container Isolation (`--mode docker`)

`DockerContainerExecutor` constructs `docker run` commands without shell interpolation (`shell=False`) and enforces:

- `--network none` (when `network_disabled: true`) to block external exfiltration or network-dependent tests.
- `--read-only` root filesystem with bounded `--tmpfs /tmp:rw,noexec,nosuid,size=64m`.
- Read-only workspace bind mount (`:/workspace:ro`) with pytest cache redirected to `/tmp/pytest_cache`.
- `--memory` and `--cpus` resource limits from `task.yaml`.
- `--pids-limit 128` to mitigate fork bombs.
- `--security-opt no-new-privileges` and non-root container user (`sentinel`, UID 10001).
- Explicit container timeout with forced `docker rm -f` cleanup.

## Local Execution (`--mode local`)

`LocalSubprocessExecutor` stages files into isolated temporary directories with explicit `PYTHONPATH` and subprocess timeouts, but runs with the host user's OS permissions. **Use `--mode docker` for untrusted tasks.**

## Agent Patch Sanitization

`AgentEvaluator` rejects candidate paths containing `..` traversal segments or targeting `tests/`, ensuring an AI agent cannot rewrite the test suite to cheat.
