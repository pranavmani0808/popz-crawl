"""Crawl speed: one request per page, per-host pacing, back-off, size cap.

    python tests/test_speed.py
"""
import http.server
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from bs4 import BeautifulSoup
from src.core.link_manager import LinkManager
from src.core.rate_limiter import RateLimiter
from src.core.request_log import RequestLog
from src.core.seo_extractor import SEOExtractor
from src.crawler import WebCrawler

# Workers refused together halve the rate once, and all of them wait
limiter = RateLimiter(100)
for _ in range(20):
    limiter.back_off(0.2)
assert limiter.min_interval == 0.02, limiter.min_interval
started = time.monotonic()
assert limiter.acquire() and time.monotonic() - started >= 0.19
limiter.back_off(60)
assert limiter.acquire(lambda: False) is False, 'a stopped crawl must not wait or get a turn'

# After a refusal the rate climbs back, but not to the rate that was refused;
# with a maximum, a quick server is sped up and a struggling one is not
def steady(limiter, seconds, latency):
    end = time.monotonic() + seconds
    while time.monotonic() < end and limiter.acquire():
        limiter.answered(latency)


refused, fast = RateLimiter(50), RateLimiter(20, 60)
refused.back_off(0.1)
threads = [threading.Thread(target=steady, args=args) for args in ((refused, 7, 0.01), (fast, 4.5, 0.01))]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
assert 38 < 1 / refused.min_interval < 43, 1 / refused.min_interval
assert 1 / fast.min_interval > 50, 1 / fast.min_interval
steady(fast, 2.5, 2.0)
assert 1 / fast.min_interval < 50, 'a server slowing down must be eased off'

# Pages go first: image checks get a share, not the whole rate
shared, turns = RateLimiter(100), []
end = time.monotonic() + 1


def take(background):
    while shared.acquire(lambda: time.monotonic() < end, background):
        turns.append(background)


threads = [threading.Thread(target=take, args=(background,)) for background in [True] * 6 + [False] * 6]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
assert 0 < turns.count(True) < 0.45 * len(turns), (turns.count(True), len(turns))

# The request log never shows credentials, and resends an entry that changed
log = RequestLog()
entry = log.add('http://a.test/', 'GET', 200, 5, {'Cookie': 'id=1', 'X-Api-Key': 'k', 'Accept': '*/*'},
                {'Set-Cookie': 'id=1', 'Content-Type': 'text/html; charset=utf-8'})
_, entries, seq, epoch = log.since(0, '')
assert entries[0]['request_headers'] == {'Cookie': '(hidden)', 'X-Api-Key': '(hidden)', 'Accept': '*/*'}
assert entries[0]['response_headers']['Set-Cookie'] == '(hidden)' and entries[0]['type'] == 'text/html'
log.finish(entry, 1234, 9)
reset, entries, _, _ = log.since(seq, epoch)
assert not reset and [(e['id'], e['size']) for e in entries] == [(1, 1234)]


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    robots = ''
    hits = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        Site.hits.append((self.command, self.path, time.monotonic()))
        pages = {'/': ''.join(f'<a href="/p{i}">p</a>' for i in range(6)) + '<a href="/big">b</a>',
                 '/robots.txt': Site.robots, '/big': 'x' * 300_000}
        body = pages.get(self.path, 'leaf').encode()
        self.send_response(404 if self.path.startswith('/sitemap') else 200)
        self.send_header('Content-Type', 'text/html')
        if self.path == '/big':  # no Content-Length: only reading it shows the size
            self.send_header('Connection', 'close')
        else:
            self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if self.command == 'GET':
            try:
                self.wfile.write(body)
            except OSError:
                pass  # the crawler hung up on the oversized page

    do_HEAD = do_GET


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Site)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f'http://127.0.0.1:{server.server_port}'


def crawl(robots='', **config):
    Site.robots, Site.hits = robots, []
    crawler = WebCrawler()
    crawler.config.update({'max_file_size': 100_000, 'discover_sitemaps': False, **config})
    ok, message = crawler.start_crawl(base + '/')
    assert ok, message
    crawler.crawl_thread.join(60)
    return crawler


crawler = crawl(delay=0.05)
leaves = [path for _, path, _ in Site.hits if path.startswith('/p')]
assert sorted(leaves) == [f'/p{i}' for i in range(6)], Site.hits
assert not [hit for hit in Site.hits if hit[0] == 'HEAD'], 'pages take one request, not two'
rows = {row['url']: row for row in crawler.crawl_results}
assert rows[base + '/big']['error_type'] == 'file_too_large', rows[base + '/big']
assert rows[base + '/p0']['status_code'] == 200

# The site's own Crawl-delay wins over a shorter setting
crawl('User-agent: *\nCrawl-delay: 1\n', delay=0, max_urls=3)
times = [at for _, path, at in Site.hits if path != '/robots.txt']
assert min(b - a for a, b in zip(times, times[1:])) >= 0.95, times

# Counting links must not walk the document once per link
soup = BeautifulSoup('<p><a href="/a">x</a></p>' * 3000, 'html.parser')
row = SEOExtractor.create_empty_result('http://a.test/', 0)
started = time.monotonic()
SEOExtractor.extract_link_counts(soup, row, 'a.test')
assert row['internal_links'] == 3000 and time.monotonic() - started < 2

# A queued page found again nearer the start is crawled at the shorter depth
links = LinkManager('a.test')
for depth in (3, 2, 3):
    links._queue_link('http://a.test/x', 'http://a.test/', depth, lambda url: True)
assert links.get_next_url() == ('http://a.test/x', 2) and links.get_next_url() is None

print('ok')
