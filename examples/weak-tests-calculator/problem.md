# Tiered Discount Calculator

Implement `calculate_total(amount: float, vip: bool = False) -> float` in `calculator.py`.

## Rules

- Reject negative `amount` with `ValueError`.
- Apply a 10% discount when `amount >= 100.0`.
- Apply an additional 5% discount (total 15%) when `vip=True`.
- Round the final total to 2 decimal places.
