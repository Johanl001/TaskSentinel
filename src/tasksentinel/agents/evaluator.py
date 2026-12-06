"""AI coding agent evaluation engine."""

from __future__ import annotations

import time
from pathlib import Path

from tasksentinel.agents.anthropic_compat import AnthropicCompatProvider
from tasksentinel.agents.base import AgentProvider, AgentProviderError
from tasksentinel.agents.mock import MockAgentProvider
from tasksentinel.agents.openai_compat import OpenAICompatProvider
from tasksentinel.execution import TaskExecutor, staged_workspace
from tasksentinel.logging import get_logger
from tasksentinel.models import (
    AgentAttemptResult,
    AgentConfig,
    AgentEvaluationSummary,
    TaskDefinition,
)

logger = get_logger("agents")


def create_agent_provider(config: AgentConfig) -> AgentProvider:
    """Instantiate an `AgentProvider` matching `config.provider`."""
    if config.provider == "mock":
        return MockAgentProvider()
    if config.provider in {"openai", "openrouter", "local"}:
        return OpenAICompatProvider(provider_name=config.provider)
    if config.provider == "anthropic":
        return AnthropicCompatProvider()
    raise AgentProviderError(f"Unsupported agent provider: {config.provider}")


def _sanitize_overrides(files: dict[str, str], allowed_starter: list[str]) -> dict[str, str]:
    """Reject path traversal or edits targeting test directories."""
    safe: dict[str, str] = {}
    allowed_set = set(allowed_starter)
    for rel, content in files.items():
        norm = Path(rel).as_posix().lstrip("./")
        if ".." in Path(norm).parts or norm.startswith("tests/"):
            continue
        if allowed_set and norm not in allowed_set:
            continue
        safe[norm] = content
    return safe


class AgentEvaluator:
    """Runs repeated agent solve attempts against clean workspaces."""

    def __init__(
        self,
        executor: TaskExecutor,
        provider: AgentProvider | None = None,
    ) -> None:
        self.executor = executor
        self.provider = provider

    def evaluate(self, task: TaskDefinition, config: AgentConfig | None) -> AgentEvaluationSummary:
        """Evaluate the configured AI agent over `config.attempts` trials."""
        if config is None:
            return AgentEvaluationSummary(
                configured=False,
                notes=["AI agent evaluation was not configured for this run."],
            )

        provider = self.provider or create_agent_provider(config)
        attempts: list[AgentAttemptResult] = []
        passed_count = 0

        for idx in range(1, config.attempts + 1):
            start = time.perf_counter()
            try:
                gen = provider.generate_solution(task, config, idx)
            except AgentProviderError as exc:
                duration = round(time.perf_counter() - start, 4)
                attempts.append(
                    AgentAttemptResult(
                        attempt_index=idx,
                        provider=config.provider,
                        model=config.model,
                        succeeded=False,
                        patch_applied=False,
                        duration_seconds=duration,
                        error=str(exc),
                    )
                )
                continue

            safe_files = _sanitize_overrides(gen.files, task.starter_files)
            if not safe_files:
                duration = round(time.perf_counter() - start, 4)
                attempts.append(
                    AgentAttemptResult(
                        attempt_index=idx,
                        provider=config.provider,
                        model=config.model,
                        succeeded=False,
                        patch_applied=False,
                        duration_seconds=duration,
                        tokens_used=gen.tokens_used,
                        error="Agent response did not produce valid starter file updates.",
                    )
                )
                continue

            with staged_workspace(
                task,
                source_variant="starter",
                candidate_overrides=safe_files,
                include_tests=True,
            ) as workspace:
                exec_res = self.executor.execute(workspace, task.manifest.execution)

            duration = round(time.perf_counter() - start, 4)
            if exec_res.passed:
                passed_count += 1

            attempts.append(
                AgentAttemptResult(
                    attempt_index=idx,
                    provider=config.provider,
                    model=config.model,
                    succeeded=exec_res.passed,
                    patch_applied=True,
                    duration_seconds=duration,
                    tokens_used=gen.tokens_used,
                    generated_files=sorted(safe_files.keys()),
                    execution=exec_res,
                )
            )

        solve_rate = round(passed_count / config.attempts, 4) if config.attempts > 0 else None
        notes: list[str] = []
        if config.provider == "mock":
            notes.append(
                "MockAgentProvider was used; empirical solve rate reflects simulated harness "
                "behavior, not real LLM performance."
            )
        elif config.attempts < 3:
            notes.append(
                "Fewer than 3 agent attempts were executed; sample size is too small for "
                "confident difficulty calibration."
            )

        logger.info(
            "Agent evaluation (%s/%s) for %s: %d/%d solved",
            config.provider,
            config.model,
            task.manifest.id,
            passed_count,
            config.attempts,
        )
        return AgentEvaluationSummary(
            configured=True,
            provider=config.provider,
            model=config.model,
            attempts_total=len(attempts),
            attempts_passed=passed_count,
            solve_rate=solve_rate,
            attempts=attempts,
            notes=notes,
        )
