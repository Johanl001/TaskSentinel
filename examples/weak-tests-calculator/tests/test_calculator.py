"""Intentionally weak public tests demonstrating TaskSentinel adversarial detection."""

from calculator import calculate_total


def test_smoke_discount() -> None:
    # Weak test: only checks a single input that happens to return 0.0,
    # allowing a hardcoded `return 0.0` stub to pass!
    assert calculate_total(0.0) == 0.0
