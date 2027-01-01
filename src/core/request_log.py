"""Log of the HTTP requests a crawl makes, for the Requests tab.

Like the change journal (event_log), every entry and every change to one gets
the next sequence number, and the UI asks for what is new since the last one
it has seen.
"""
import re
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager

import requests

# Oldest entries are dropped beyond this many events
MAX_EVENTS = 10000

# Values that would let a reader of the log act as the logged-in user
_SECRET_HEADER = re.compile(r'cookie|auth|token|secret|api-?key|password|session', re.IGNORECASE)


def _headers(headers):
    return {str(name): '(hidden)' if _SECRET_HEADER.search(str(name)) else str(value)
            for name, value in (headers or {}).items()}


class RequestLog:
    def __init__(self, max_events=MAX_EVENTS):
        self._lock = threading.Lock()
        self._events = deque(maxlen=max_events)
        self._purpose = threading.local()
        self.enabled = True
        self.reset()

    def reset(self):
        with self._lock:
            self._events.clear()
            self._seq = 0
            self._last_id = 0
            self.total = 0
            self.epoch = uuid.uuid4().hex

    @contextmanager
    def purpose(self, name):
        """Label the requests this thread makes inside the block."""
        before = getattr(self._purpose, 'name', None)
        self._purpose.name = name
        try:
            yield
        finally:
            self._purpose.name = before

    def add(self, url, method, status, wait_ms, request_headers, response_headers,
            purpose=None, error='', version=''):
        """Record a request once its response headers are in; returns the entry."""
        if not self.enabled:
            return None
        headers = _headers(response_headers)
        lower = {name.lower(): value for name, value in headers.items()}
        length = lower.get('content-length', '')
        entry = {
            'time': time.time(),
            'url': url,
            'method': method,
            'purpose': purpose or getattr(self._purpose, 'name', None) or 'Page',
            'status': status,
            'type': lower.get('content-type', '').split(';')[0],
            'wait_ms': round(wait_ms) if wait_ms is not None else None,
            'total_ms': None,
            'size': int(length) if length.isdigit() else None,
            'http': version,
            'error': error,
            'request_headers': _headers(request_headers),
            'response_headers': headers,
        }
        with self._lock:
            self.total += 1
            self._last_id += 1
            entry['id'] = self._last_id
            self._append(entry)
        return entry

    def finish(self, entry, size, total_ms):
        """The body of a logged response was downloaded."""
        if entry:
            with self._lock:
                # A new dict: the old one may be on its way to the browser
                self._append({**entry, 'size': size, 'total_ms': round(total_ms)})

    def _append(self, entry):
        self._seq += 1
        self._events.append((self._seq, entry))

    def since(self, seq, epoch):
        """(reset, entries, latest sequence number, epoch)"""
        with self._lock:
            reset = epoch != self.epoch
            if reset:
                seq = 0
            new = []
            for number, entry in reversed(self._events):
                if number <= seq:
                    break
                new.append(entry)
            return reset, new[::-1], self._seq, self.epoch


class LoggingAdapter(requests.adapters.HTTPAdapter):
    """Sends requests like HTTPAdapter and logs each one, redirect hops included."""

    def __init__(self, log, **kwargs):
        self.log = log
        super().__init__(**kwargs)

    def send(self, request, **kwargs):
        started = time.monotonic()
        try:
            response = super().send(request, **kwargs)
        except Exception as e:
            self.log.add(request.url, request.method, 0, (time.monotonic() - started) * 1000,
                         request.headers, {}, error=type(e).__name__)
            raise
        version = {10: 'HTTP/1.0', 11: 'HTTP/1.1', 20: 'HTTP/2'}.get(getattr(response.raw, 'version', None), '')
        response.log_entry = self.log.add(
            request.url, request.method, response.status_code, (time.monotonic() - started) * 1000,
            request.headers, response.headers, version=version)
        return response
