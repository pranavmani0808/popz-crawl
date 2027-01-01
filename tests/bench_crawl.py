"""Crawl speed benchmark against a synthetic localhost site.

    python tests/bench_crawl.py --pages 400 --latency 0.1 --delay 0

Serves a site of realistic pages (about 40 KB, 60 links, 6 images each) from a
separate process, crawls it, and prints one JSON line: pages per second, the
server's own peak rate and parallelism, and when the last page was fetched.
--limit makes the server answer 429 above that many requests per second, to
see how the crawler behaves on a site that protects itself.
"""
import argparse
import asyncio
import contextlib
import io
import json
import multiprocessing
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def page(number, pages, images):
    links = [(number * 7 + i * 13) % pages for i in range(50)] + [(number + i) % pages for i in range(1, 11)]
    filler = '<p class="c">Lorem ipsum dolor sit amet, <b>consectetur</b> adipiscing elit, sed do eiusmod.</p>' * 250
    return ('<html><head><title>Page %d</title><meta name="description" content="Page %d"></head><body><nav>%s</nav>'
            '<h1>Page %d</h1>%s%s</body></html>' % (
                number, number, ''.join(f'<a href="/p{n}">Page {n}</a>' for n in links), number, filler,
                ''.join(f'<img src="/i{number}-{i}.png" alt="i">' for i in range(images)))).encode()


def serve(port_pipe, pages, images, latency, limit):
    """Keep-alive HTTP/1.1 server; /__stats returns what it observed."""
    seen = {'requests': 0, 'refused': 0, 'active': 0, 'peak_parallel': 0}
    seconds = {}

    async def handle(reader, writer):
        try:
            while True:
                head = await reader.readuntil(b'\r\n\r\n')
                method, path = head.split(b' ', 2)[:2]
                path = path.decode()
                kind, status = 'text/html', '200 OK'
                if path == '/__stats':
                    body = json.dumps({**seen, 'peak_per_second': max(seconds.values(), default=0)}).encode()
                else:
                    now = int(time.time())
                    seen['requests'] += 1
                    seconds[now] = seconds.get(now, 0) + 1
                    seen['active'] += 1
                    seen['peak_parallel'] = max(seen['peak_parallel'], seen['active'])
                    await asyncio.sleep(latency)
                    seen['active'] -= 1
                    if limit and seconds[now] > limit:
                        seen['refused'] += 1
                        status, body = '429 Too Many Requests', b''
                    elif path == '/' or path.startswith('/p'):
                        body = page(int(path[2:] or 0), pages, images)
                    elif path.startswith('/i'):
                        kind, body = 'image/png', b'x' * 2000
                    else:
                        status, body = '404 Not Found', b''
                writer.write(f'HTTP/1.1 {status}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\n\r\n'.encode()
                             + (b'' if method == b'HEAD' else body))
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()

    async def main():
        server = await asyncio.start_server(handle, '127.0.0.1', 0)
        port_pipe.send(server.sockets[0].getsockname()[1])
        await server.serve_forever()

    asyncio.run(main())


def run(args):
    import requests
    from src.crawler import WebCrawler
    parent, child = multiprocessing.Pipe()
    server = multiprocessing.Process(
        target=serve, args=(child, args.pages, args.images, args.latency, args.limit), daemon=True)
    server.start()
    base = f'http://127.0.0.1:{parent.recv()}'
    config = {'max_depth': 10, 'max_urls': 10 ** 6, 'delay': args.delay, 'concurrency': args.concurrency,
              'discover_sitemaps': False, 'enable_duplication_check': False, **json.loads(args.config)}
    with contextlib.redirect_stdout(io.StringIO()):
        crawler = WebCrawler()
        crawler.update_config(config)
        cpu, started = time.process_time(), time.time()
        ok, message = crawler.start_crawl(base + '/')
        if ok:
            crawler.crawl_thread.join(args.timeout)
        elapsed = time.time() - started
        finished = not crawler.is_running
        crawler.is_running = False
    if not ok:
        raise SystemExit(message)
    good = {r['url'] for r in crawler.crawl_results
            if r['status_code'] == 200 and r['content_type'] == 'text/html'}
    images = sum(r['content_type'] == 'image/png' for r in crawler.crawl_results)
    page_times = [e['time'] for e in crawler.request_log.since(0, '')[1] if e['purpose'] == 'Page']
    stats = requests.get(base + '/__stats', timeout=5).json()
    server.terminate()
    return {'label': args.label, 'finished': finished, 'seconds': round(elapsed, 1), 'pages': len(good),
            'last_page_at': round(max(page_times) - started, 1),
            'pages_per_second': round(len(good) / elapsed, 1), 'images': images,
            'cpu_seconds': round(time.process_time() - cpu, 1), 'server': stats}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--label', default='')
    parser.add_argument('--pages', type=int, default=400)
    parser.add_argument('--images', type=int, default=6)
    parser.add_argument('--latency', type=float, default=0.1)
    parser.add_argument('--delay', type=float, default=0.1)
    parser.add_argument('--concurrency', type=int, default=20)
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--timeout', type=int, default=50)
    parser.add_argument('--config', default='{}', help='extra crawler config as JSON')
    print(json.dumps(run(parser.parse_args())))
