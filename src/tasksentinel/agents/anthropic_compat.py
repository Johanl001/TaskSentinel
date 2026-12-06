"""Anthropic Messages API compatible agent provider."""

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


class AnthropicCompatProvider:
    """Calls Anthropic or Anthropic-compatible `/v1/messages` endpoints."""

    name = "anthropic"

    def generate_solution(
        self, task: TaskDefinition, config: AgentConfig, attempt_index: int
    ) -> AgentGeneration:
        api_key = config.api_key or os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise AgentProviderError("ANTHROPIC_API_KEY is required for anthropic provider.")

        base_url = (
            config.base_url or os.getenv("ANTHROPIC_BASE_URL") or "https://api.anthropic.com"
        ).rstrip("/")
        prompt = build_agent_prompt(task)
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        payload: dict[str, Any] = {
            "model": config.model,
            "max_tokens": config.max_tokens,
            "temperature": config.temperature,
            "messages": [{"role": "user", "content": prompt}],
        }

        try:
            with httpx.Client(timeout=90.0) as client:
                response = client.post(
                    f"{base_url}/v1/messages",
                    headers=headers,
                    json=payload,
                )
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPError as exc:
            raise AgentProviderError(f"anthropic API request failed: {exc}") from exc

        blocks = data.get("content", [])
        text_parts = [
            str(b.get("text", ""))
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        ]
        content = "\n".join(text_parts)
        usage = data.get("usage", {})
        in_tok = usage.get("input_tokens")
        out_tok = usage.get("output_tokens")
        tokens_used = (
            int(in_tok) + int(out_tok)
            if isinstance(in_tok, int) and isinstance(out_tok, int)
            else None
        )
        files = parse_agent_response(content, task.starter_files)
        return AgentGeneration(files=files, tokens_used=tokens_used, raw_response=content)
