"""Deterministic offline mock provider for testing agent evaluation workflows."""

from __future__ import annotations

from typing import Literal

from tasksentinel.agents.base import AgentGeneration
from tasksentinel.models import AgentConfig, TaskDefinition


class MockAgentProvider:
    """Deterministic test-harness provider requiring no external API keys.

    Note: Results from `MockAgentProvider` reflect simulated test-harness modes
    (`solve`, `fail`, or `alternating`) and are explicitly marked `provider='mock'`.
    """

    name = "mock"

    def __init__(self, behavior: Literal["solve", "fail", "alternating"] = "alternating") -> None:
        self.behavior = behavior

    def generate_solution(
        self, task: TaskDefinition, config: AgentConfig, attempt_index: int
    ) -> AgentGeneration:
        use_reference = self.behavior == "solve" or (
            self.behavior == "alternating" and attempt_index % 2 == 1
        )
        source_root = (
            task.root_dir / task.manifest.paths.reference
            if use_reference
            else task.root_dir / task.manifest.paths.starter
        )
        source_files = task.reference_files if use_reference else task.starter_files

        files: dict[str, str] = {}
        for rel in source_files:
            path = source_root / rel
            if path.is_file():
                files[rel] = path.read_text(encoding="utf-8")

        return AgentGeneration(
            files=files,
            tokens_used=0,
            raw_response=f"mock:{self.behavior}:attempt={attempt_index}",
        )
