"""Reference implementation for Tiered Discount Calculator."""


def calculate_total(amount: float, vip: bool = False) -> float:
    if amount < 0:
        raise ValueError("amount must be non-negative")
    discount = 0.0
    if amount >= 100.0:
        discount += 0.10
    if vip:
        discount += 0.05
    return round(amount * (1.0 - discount), 2)
