"""Secret and credential redaction utilities for logs, reports, and output."""

from __future__ import annotations

import re
from collections.abc import Iterable

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # OpenAI / Anthropic / OpenRouter / GitHub style tokens
    (re.compile(r"\bsk-(?:proj-|ant-|or-v1-)?[A-Za-z0-9_\-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    # Authorization Bearer headers
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{12,}"), r"\1[REDACTED_TOKEN]"),
    # Environment variable assignments like OPENAI_API_KEY=...
    (
        re.compile(
            r"(?i)\b(OPENAI_API_KEY|ANTHROPIC_API_KEY|OPENROUTER_API_KEY|API_KEY|SECRET_KEY|ACCESS_TOKEN|PASSWORD)\s*=\s*([^\s'\"`]+|['\"][^'\"]+['\"])"
        ),
        r"\1=[REDACTED]",
    ),
)


def redact_secrets(text: str, extra_secrets: Iterable[str] | None = None) -> str:
    """Scrub likely API keys, bearer tokens, and explicit secret values from `text`."""
    if not text:
        return text
    sanitized = text
    if extra_secrets:
        for secret in extra_secrets:
            if secret and len(secret) >= 6:
                sanitized = sanitized.replace(secret, "[REDACTED]")
    for pattern, replacement in _SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


def redact_command(args: list[str], extra_secrets: Iterable[str] | None = None) -> list[str]:
    """Redact secrets from each command argument before it is stored in reports."""
    return [redact_secrets(arg, extra_secrets) for arg in args]
