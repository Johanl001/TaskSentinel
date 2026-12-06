"""Reference implementation for Bounded Async Priority Job Queue."""

from __future__ import annotations

import asyncio
import heapq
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


@dataclass
class _QueuedJob:
    priority: int
    seq: int
    job_id: str
    coro_factory: Callable[[], Awaitable[Any]]
    max_retries: int
    attempts: int = 0
    cancelled: bool = False


class AsyncJobQueue:
    """In-memory bounded async priority job queue."""

    def __init__(self, max_concurrency: int = 2) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be >= 1")
        self.max_concurrency = max_concurrency
        self._seq = 0
        self._heap: list[tuple[int, int, str]] = []
        self._jobs: dict[str, _QueuedJob] = {}
        self._results: dict[str, JobResult] = {}

    def enqueue(
        self,
        job_id: str,
        coro_factory: Callable[[], Awaitable[Any]],
        *,
        priority: int = 10,
        max_retries: int = 0,
    ) -> None:
        if max_retries < 0:
            raise ValueError("max_retries must be >= 0")
        if job_id in self._jobs or job_id in self._results:
            raise ValueError(f"Duplicate job_id: {job_id}")
        self._seq += 1
        job = _QueuedJob(
            priority=priority,
            seq=self._seq,
            job_id=job_id,
            coro_factory=coro_factory,
            max_retries=max_retries,
        )
        self._jobs[job_id] = job
        heapq.heappush(self._heap, (priority, self._seq, job_id))

    def cancel(self, job_id: str) -> bool:
        job = self._jobs.get(job_id)
        if job is None or job.cancelled or job_id in self._results:
            return False
        job.cancelled = True
        self._results[job_id] = JobResult(
            job_id=job_id,
            status="cancelled",
            attempts=job.attempts,
        )
        return True

    async def run_all(self) -> dict[str, JobResult]:
        semaphore = asyncio.Semaphore(self.max_concurrency)
        pending_tasks: set[asyncio.Task[None]] = set()

        async def _execute_one(job: _QueuedJob) -> None:
            try:
                job.attempts += 1
                value = await job.coro_factory()
                self._results[job.job_id] = JobResult(
                    job_id=job.job_id,
                    status="completed",
                    value=value,
                    attempts=job.attempts,
                )
            except Exception as exc:
                if job.attempts <= job.max_retries:
                    self._seq += 1
                    heapq.heappush(self._heap, (job.priority, self._seq, job.job_id))
                else:
                    self._results[job.job_id] = JobResult(
                        job_id=job.job_id,
                        status="failed",
                        error=str(exc),
                        attempts=job.attempts,
                    )
            finally:
                semaphore.release()

        while self._heap or pending_tasks:
            while self._heap:
                await semaphore.acquire()
                if not self._heap:
                    semaphore.release()
                    break
                _, _, job_id = heapq.heappop(self._heap)
                job = self._jobs[job_id]
                if job.cancelled:
                    semaphore.release()
                    continue
                task = asyncio.create_task(_execute_one(job))
                pending_tasks.add(task)
                task.add_done_callback(pending_tasks.discard)

            if pending_tasks:
                await asyncio.wait(pending_tasks, return_when=asyncio.FIRST_COMPLETED)

        return dict(self._results)

    def dead_letters(self) -> list[JobResult]:
        return [res for res in self._results.values() if res.status == "failed"]

    def stats(self) -> dict[str, int]:
        completed = sum(1 for r in self._results.values() if r.status == "completed")
        failed = sum(1 for r in self._results.values() if r.status == "failed")
        cancelled = sum(1 for r in self._results.values() if r.status == "cancelled")
        total_attempts = sum(r.attempts for r in self._results.values())
        return {
            "completed": completed,
            "failed": failed,
            "cancelled": cancelled,
            "total_attempts": total_attempts,
        }
