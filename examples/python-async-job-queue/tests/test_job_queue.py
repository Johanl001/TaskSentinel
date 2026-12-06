"""Public tests for AsyncJobQueue."""

from __future__ import annotations

import asyncio

import pytest

from job_queue import AsyncJobQueue


def test_init_rejects_invalid_concurrency() -> None:
    with pytest.raises(ValueError):
        AsyncJobQueue(max_concurrency=0)
    with pytest.raises(ValueError):
        AsyncJobQueue(max_concurrency=-2)


def test_enqueue_validation() -> None:
    q = AsyncJobQueue()
    q.enqueue("a", lambda: asyncio.sleep(0, result=1), max_retries=0)
    with pytest.raises(ValueError):
        q.enqueue("a", lambda: asyncio.sleep(0, result=2))
    with pytest.raises(ValueError):
        q.enqueue("b", lambda: asyncio.sleep(0, result=3), max_retries=-1)


def test_priority_and_fifo_ordering() -> None:
    async def scenario() -> list[str]:
        order: list[str] = []
        q = AsyncJobQueue(max_concurrency=1)

        def make_job(name: str):
            async def _run() -> str:
                order.append(name)
                return name
            return _run

        q.enqueue("low", make_job("low"), priority=20)
        q.enqueue("high1", make_job("high1"), priority=1)
        q.enqueue("high2", make_job("high2"), priority=1)
        q.enqueue("mid", make_job("mid"), priority=5)
        results = await q.run_all()
        assert results["high1"].value == "high1"
        assert results["low"].status == "completed"
        return order

    assert asyncio.run(scenario()) == ["high1", "high2", "mid", "low"]


def test_bounded_concurrency_enforced() -> None:
    async def scenario() -> int:
        active = 0
        peak = 0
        q = AsyncJobQueue(max_concurrency=2)

        async def work() -> int:
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            return 1

        for idx in range(5):
            q.enqueue(f"job_{idx}", work)
        results = await q.run_all()
        assert len(results) == 5
        assert all(r.status == "completed" for r in results.values())
        return peak

    assert asyncio.run(scenario()) == 2


def test_retries_and_dead_letters() -> None:
    async def scenario() -> None:
        q = AsyncJobQueue(max_concurrency=2)
        flaky_calls = 0

        async def flaky() -> str:
            nonlocal flaky_calls
            flaky_calls += 1
            if flaky_calls < 3:
                raise RuntimeError("transient error")
            return "recovered"

        async def always_fails() -> str:
            raise RuntimeError("permanent failure")

        q.enqueue("recover", flaky, max_retries=2)
        q.enqueue("broken", always_fails, max_retries=1)

        results = await q.run_all()
        assert results["recover"].status == "completed"
        assert results["recover"].value == "recovered"
        assert results["recover"].attempts == 3

        assert results["broken"].status == "failed"
        assert results["broken"].error == "permanent failure"
        assert results["broken"].attempts == 2

        dlq = q.dead_letters()
        assert [r.job_id for r in dlq] == ["broken"]
        assert q.stats() == {
            "completed": 1,
            "failed": 1,
            "cancelled": 0,
            "total_attempts": 5,
        }

    asyncio.run(scenario())


def test_cancellation_behavior() -> None:
    async def scenario() -> None:
        q = AsyncJobQueue(max_concurrency=1)
        ran: list[str] = []

        async def job(name: str) -> str:
            ran.append(name)
            return name

        q.enqueue("j1", lambda: job("j1"), priority=1)
        q.enqueue("j2", lambda: job("j2"), priority=2)
        assert q.cancel("j2") is True
        assert q.cancel("j2") is False
        assert q.cancel("unknown") is False

        results = await q.run_all()
        assert ran == ["j1"]
        assert results["j2"].status == "cancelled"
        assert results["j2"].attempts == 0
        assert q.cancel("j1") is False
        assert q.stats()["cancelled"] == 1

    asyncio.run(scenario())
