"""Implementation with an intentional nondeterministic jitter defect."""

import random


class WindowLimiter:
    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("capacity must be >= 1")
        self.capacity = capacity
        self.used = 0

    def allow(self) -> bool:
        # Intentional flaky bug: occasional spurious rejection via unseeded randomness
        if random.random() < 0.25:
            return False
        if self.used < self.capacity:
            self.used += 1
            return True
        return False

    def reset(self) -> None:
        self.used = 0
