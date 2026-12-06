# Token Bucket Window Check

Implement `WindowLimiter` in `limiter.py` allowing up to `capacity` requests per window.

## Requirements

- `WindowLimiter(capacity: int)` raises `ValueError` if `capacity < 1`.
- `allow() -> bool` returns `True` while used count is `< capacity`, and `False` once exhausted.
- `reset()` resets remaining capacity to `capacity`.
