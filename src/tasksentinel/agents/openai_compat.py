"""OpenAI, OpenRouter, and local OpenAI-compatible HTTP agent provider."""

from __future__ import annotations

import os
from typing import Any

import httpx

from tasksentinel.agents.base import (
    AgentGeneration,
    AgentProviderError,
    build_agent_prompt,
    parse_agent_response,
)
from tasksentinel.models import AgentConfig, TaskDefinition


class OpenAICompatProvider:
    """Calls OpenAI, OpenRouter, or local OpenAI-compatible `/chat/completions` endpoints."""

    def __init__(self, provider_name: str = "openai") -> None:
        self.name = provider_name

    def _resolve_endpoint_and_key(self, config: AgentConfig) -> tuple[str, str | None]:
        if self.name == "openrouter":
            base = config.base_url or "https://openrouter.ai/api/v1"
            key = config.api_key or os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY")
            if not key:
                raise AgentProviderError("OPENROUTER_API_KEY is required for openrouter provider.")
            return base.rstrip("/"), key

        if self.name == "local":
            base = config.base_url or os.getenv("OPENAI_BASE_URL") or "http://localhost:11434/v1"
            key = config.api_key or os.getenv("OPENAI_API_KEY")
            return base.rstrip("/"), key

        base = config.base_url or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        key = config.api_key or os.getenv("OPENAI_API_KEY")
        if not key:
            raise AgentProviderError("OPENAI_API_KEY is required for openai provider.")
        return base.rstrip("/"), key

    def generate_solution(
        self, task: TaskDefinition, config: AgentConfig, attempt_index: int
    ) -> AgentGeneration:
        base_url, api_key = self._resolve_endpoint_and_key(config)
        prompt = build_agent_prompt(task)
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        payload: dict[str, Any] = {
            "model": config.model,
            "temperature": config.temperature,
            "max_tokens": config.max_tokens,
            "messages": [
                {"role": "system", "content": "Respond with valid JSON only."},
                {"role": "user", "content": prompt},
            ],
        }

        try:
            with httpx.Client(timeout=90.0) as client:
                response = client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise AgentProviderError(f"{self.name} API request failed: {exc}") from exc

        choices = data.get("choices", [])
        if not choices:
            raise AgentProviderError(f"{self.name} response contained no choices.")

        content = str(choices[0].get("message", {}).get("content", ""))
        usage = data.get("usage", {})
        tokens = usage.get("total_tokens")
        files = parse_agent_response(content, task.starter_files)
        return AgentGeneration(
            files=files,
            tokens_used=int(tokens) if isinstance(tokens, int) else None,
            raw_response=content,
        )
