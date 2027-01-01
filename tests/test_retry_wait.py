"""retry_wait: which statuses are retried and how long the crawler waits."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.crawler import retry_wait, MAX_RETRY_WAIT

assert retry_wait(404, None, 0) is None, "4xx other than 429 is final"
assert retry_wait(200, None, 0) is None
assert retry_wait(429, '3', 0) == 3, "numeric Retry-After is honoured"
assert retry_wait(429, '999', 0) == MAX_RETRY_WAIT, "Retry-After is capped"
assert 2 <= retry_wait(503, None, 2) <= 6, "exponential backoff with jitter"
assert 0.5 <= retry_wait(429, 'Wed, 21 Oct 2015 07:28:00 GMT', 0) <= 1.5
print("test_retry_wait: ok")
