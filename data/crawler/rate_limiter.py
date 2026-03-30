import random
import time


class RateLimiter:
    def __init__(self, base_ms: int = 1200, jitter_ms: int = 400) -> None:
        self.base_ms = max(base_ms, 0)
        self.jitter_ms = max(jitter_ms, 0)

    def wait(self) -> None:
        delay_ms = self.base_ms + random.randint(0, self.jitter_ms)
        time.sleep(delay_ms / 1000.0)
