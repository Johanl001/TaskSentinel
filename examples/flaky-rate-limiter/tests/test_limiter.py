"""Tests for WindowLimiter."""

import pytest

from limiter import WindowLimiter


def test_invalid_capacity() -> None:
    with pytest.raises(ValueError):
        WindowLimiter(0)


def test_allows_up_to_capacity_and_resets() -> None:
    limiter = WindowLimiter(2)
    assert limiter.allow() is True
    assert limiter.allow() is True
    assert limiter.allow() is False
    limiter.reset()
    assert limiter.allow() is True
