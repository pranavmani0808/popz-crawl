"""Rate limiter that spaces the requests sent to one host"""
import time
import threading


class RateLimiter:
    """
    Ensures smooth, steady request distribution.
    Prevents bursting by spacing out requests evenly over time.
    """

    def __init__(self, requests_per_second=1.0):
        """
        Initialize rate limiter.

        Args:
            requests_per_second: Target request rate (e.g., 1.0 = 1 req/sec, 0.5 = 1 req every 2 sec)
        """
        self.min_interval = 1.0 / max(0.01, requests_per_second)
        self.next_slot = 0.0
        self.held_until = 0.0
        self.lock = threading.Lock()

    def acquire(self, running=lambda: True):
        """
        Block until this caller may make a request. Returns False, without
        taking a turn, once running() is false: a stopped crawl must not send
        the requests its workers were still queued up for.
        """
        while running():
            with self.lock:
                now = time.monotonic()
                wait = self.next_slot - now
                if wait <= 0:
                    self.next_slot = now + self.min_interval
                    return True
            # Sleep outside the lock so back_off() takes effect at once
            time.sleep(min(wait, 0.25))
        return False

    def back_off(self, seconds):
        """The server refused a request as too fast: halve the rate and let
        nobody through for this long.

        Parallel workers are refused together, so refusals arriving while
        already held belong to the same event and don't halve it again.
        """
        with self.lock:
            now = time.monotonic()
            if now >= self.held_until:
                self.min_interval = min(100.0, self.min_interval * 2)
            self.held_until = max(self.held_until, now + max(seconds, self.min_interval))
            self.next_slot = max(self.next_slot, self.held_until)
