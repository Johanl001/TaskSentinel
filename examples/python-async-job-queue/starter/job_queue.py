"""Starter stub for Bounded Async Priority Job Queue."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal


@dataclass
class JobResult:
    job_id: str
    status: Literal["completed", "failed", "cancelled"]
    value: Any = None
    error: str | None = None
    attempts: int = 0


class AsyncJobQueue:
    """In-memory bounded async priority job queue."""

    def __init__(self, max_concurrency: int = 2) -> None:
        raise NotImplementedError

    def enqueue(
        self,
        job_id: str,
        coro_factory: Callable[[], Awaitable[Any]],
        *,
        priority: int = 10,
        max_retries: int = 0,
    ) -> None:
        raise NotImplementedError

    def cancel(self, job_id: str) -> bool:
        raise NotImplementedError

    async def run_all(self) -> dict[str, JobResult]:
        raise NotImplementedError

    def dead_letters(self) -> list[JobResult]:
        raise NotImplementedError

    def stats(self) -> dict[str, int]:
        raise NotImplementedError
