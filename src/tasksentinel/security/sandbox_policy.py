"""Execution command validation and sandbox policy enforcement."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

FORBIDDEN_SHELL_EXECUTABLES = frozenset(
    {
        "sh",
        "bash",
        "zsh",
        "dash",
        "fish",
        "ksh",
        "cmd",
        "cmd.exe",
        "powershell",
        "powershell.exe",
        "pwsh",
        "pwsh.exe",
    }
)

FORBIDDEN_SHELL_TOKENS = frozenset({";", "&&", "||", "|", "`", "$(", ">", "<", "\n", "\r"})

ALLOWED_PYTHON_HEADS = frozenset({"pytest", "py.test", "python", "python3"})


class SandboxPolicyError(ValueError):
    """Raised when a task execution command or configuration violates sandbox policy."""


def validate_test_command(command: list[str]) -> list[str]:
    """Validate that `command` is a safe argument vector without shell wrappers.

    Untrusted `task.yaml` files must not spawn arbitrary host shells or chain commands.
    """
    if not command:
        raise SandboxPolicyError("Execution command cannot be empty.")

    cleaned: list[str] = []
    for part in command:
        stripped = part.strip()
        if not stripped or "\x00" in part:
            raise SandboxPolicyError("Command contains empty or NUL-byte argument.")
        for token in FORBIDDEN_SHELL_TOKENS:
            if token in part:
                raise SandboxPolicyError(
                    f"Command argument {part!r} contains forbidden shell token {token!r}."
                )
        cleaned.append(part)

    head_name = Path(cleaned[0]).name.lower()
    if head_name in FORBIDDEN_SHELL_EXECUTABLES:
        raise SandboxPolicyError(
            f"Shell invocation '{head_name}' is prohibited in task test_command."
        )

    if head_name not in ALLOWED_PYTHON_HEADS:
        raise SandboxPolicyError(
            f"Unsupported test_command executable '{cleaned[0]}'. "
            f"Allowed executables: {sorted(ALLOWED_PYTHON_HEADS)}."
        )

    if head_name in {"python", "python3"}:
        if len(cleaned) < 3 or cleaned[1] != "-m":
            raise SandboxPolicyError(
                "Python test_command must invoke a test module via `python -m <module>` "
                "(e.g., `python -m pytest` or `python -m unittest`)."
            )
        if cleaned[2] not in {"pytest", "unittest", "coverage"}:
            raise SandboxPolicyError(
                f"Module '{cleaned[2]}' is not permitted in task test_command."
            )
    return cleaned


def validate_execution_backend(
    mode: Literal["local", "docker"],
    *,
    allow_local: bool = True,
) -> None:
    """Validate execution backend selection under sandbox policy."""
    if mode == "local" and not allow_local:
        raise SandboxPolicyError(
            "Local host execution is disabled by sandbox policy; use Docker execution mode."
        )
