"""Rate limiter that spaces the requests sent to one host"""
import time
import threading

# A late caller may make up this much of a missed slot, so that waking up a
# little late does not add up to a slower crawl
MAX_CATCH_UP = 0.02


class RateLimiter:
    """
    Ensures smooth, steady request distribution.
    Prevents bursting by spacing out requests evenly over time.

    The rate follows the server. A refusal (429) halves it, after which it
    climbs back to just below the rate that was refused. With max_per_second
    it also climbs above the starting rate while responses stay quick, and
    eases off again when they slow down.
    """

    def __init__(self, requests_per_second=1.0, max_per_second=None):
        """
        Initialize rate limiter.

        Args:
            requests_per_second: Starting request rate (e.g., 1.0 = 1 req/sec, 0.5 = 1 req every 2 sec)
            max_per_second: Highest rate a fast server may be sped up to; None keeps the starting rate
        """
        self.base_interval = 1.0 / max(0.01, requests_per_second)
        self.min_interval = self.base_interval
        # Shortest interval the rate may climb to
        self.shortest_interval = min(self.base_interval, 1.0 / (max_per_second or requests_per_second or 0.01))
        self.next_slot = 0.0
        self.held_until = 0.0
        self.refusals = 0
        # Page fetches waiting for a turn, and turns given so far
        self._pages_waiting = 0
        self._turns = 0
        self.lock = threading.Lock()
        # Responses since the rate was last reviewed, and how quick they are
        self._reviewed_at = time.monotonic()
        self._answered = 0
        self._latency = None
        self._best_latency = None
        # Climbs in big steps until the server first struggles, then in small ones
        self._step = 1.5

    def acquire(self, running=lambda: True, background=False):
        """
        Block until this caller may make a request. Returns False, without
        taking a turn, once running() is false: a stopped crawl must not send
        the requests its workers were still queued up for.

        background requests (image and link checks) get one turn in four
        while pages are waiting, and every turn otherwise.
        """
        if not background:
            with self.lock:
                self._pages_waiting += 1
        try:
            while running():
                with self.lock:
                    now = time.monotonic()
                    wait = self.next_slot - now
                    if wait <= 0:
                        if not background or not self._pages_waiting or self._turns % 4 == 0:
                            self._turns += 1
                            self.next_slot = max(self.next_slot, now - MAX_CATCH_UP) + self.min_interval
                            return True
                        wait = self.min_interval  # a page's turn
                # Sleep outside the lock so back_off() takes effect at once
                time.sleep(min(wait, 0.25))
            return False
        finally:
            if not background:
                with self.lock:
                    self._pages_waiting -= 1

    def answered(self, seconds):
        """The server answered normally after this long. About once a second
        of steady use, the rate is moved a step up or down."""
        with self.lock:
            self._answered += 1
            self._latency = seconds if self._latency is None else 0.8 * self._latency + 0.2 * seconds
            now = time.monotonic()
            elapsed = now - self._reviewed_at
            if elapsed < 1 or now < self.held_until:
                return
            if self._best_latency is None or self._latency < self._best_latency:
                self._best_latency = self._latency
            in_use = self._answered >= 0.6 * elapsed / self.min_interval
            self._reviewed_at, self._answered = now, 0
            if self._latency > 2 * self._best_latency + 0.2:
                # Slowing down under load: back towards the starting rate
                self._step = 1.15
                if self.min_interval < self.base_interval:
                    self.min_interval = min(self.base_interval, self.min_interval * 1.25)
            elif in_use and self.min_interval > self.shortest_interval:
                self.min_interval = max(self.shortest_interval, self.min_interval / self._step)

    def back_off(self, seconds):
        """The server refused a request as too fast: halve the rate and let
        nobody through for this long.

        Parallel workers are refused together, so refusals arriving while
        already held belong to the same event and don't halve it again.
        """
        with self.lock:
            now = time.monotonic()
            self.refusals += 1
            self._step = 1.15
            if now >= self.held_until:
                # Never climb back to the rate that was just refused
                self.shortest_interval = max(self.shortest_interval, min(100.0, self.min_interval * 1.2))
                self.min_interval = min(100.0, self.min_interval * 2)
            self.held_until = max(self.held_until, now + max(seconds, self.min_interval))
            self.next_slot = max(self.next_slot, self.held_until)
            self._reviewed_at, self._answered = self.held_until, 0
