# Bounded Async Priority Job Queue

Implement `AsyncJobQueue` in `job_queue.py`.

## Requirements

1. **Enqueueing (`enqueue`)**
   - Accept `job_id: str`, `coro_factory: Callable[[], Awaitable[Any]]`, `priority: int = 10`, and `max_retries: int = 0`.
   - Reject duplicate active/pending `job_id`s with `ValueError`.
   - Reject negative `max_retries` with `ValueError`.
   - Higher priority values are represented by **lower** integer numbers (`0` runs before `10`). Equal-priority jobs execute in FIFO submission order.

2. **Bounded Execution (`run_all`)**
   - Process pending jobs using at most `max_concurrency` concurrent workers (must be `>= 1`, otherwise raise `ValueError` in `__init__`).
   - Return a mapping of `job_id -> JobResult` for all jobs submitted before or during execution.

3. **Retries and Dead-Letter Queue**
   - If a job raises an exception and `attempts <= max_retries`, re-queue it until it succeeds or exhausts `max_retries + 1` total attempts.
   - Jobs that exhaust all attempts end with `status = "failed"`, store the last `error` message, and appear in `dead_letters()`.

4. **Cancellation (`cancel`)**
   - `cancel(job_id)` marks a pending (not yet started) job as `"cancelled"` and returns `True`; returns `False` if the job is unknown or already completed/failed.

5. **Statistics (`stats`)**
   - Return a dictionary with keys `"completed"`, `"failed"`, `"cancelled"`, and `"total_attempts"`.
