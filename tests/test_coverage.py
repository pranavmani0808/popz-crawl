"""Coverage: every page, file and image a site exposes is crawled or accounted for.

    python tests/test_coverage.py

Crawls a localhost site whose full contents are known and lists anything the
crawl missed.
"""
import contextlib
import http.server
import io
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.crawler import WebCrawler

GALLERY = [f'/img/gallery-{i}.png' for i in range(120)]

# path -> HTML. Every page is reached by exactly one kind of reference.
PAGES = {
    '/': '''<head><link rel="next" href="/page/2"><link rel="alternate" hreflang="ta" href="/ta/">
            <link rel="canonical" href="/canonical-home"></head>
            <a href="/plain">a</a><map><area href="/map-area"></map><iframe src="/framed"></iframe>
            <a href="/docs/v1.2/intro">dot in a folder</a><a href="/team/john.smith">dot in a name</a>
            <a href="/legacy.shtml">unlisted extension</a><a href="/old">redirects</a>
            <a href="/refresh">meta refresh</a><a href="/gallery">images</a><a href="/flaky">fails once</a>
            <a href="/report.pdf">pdf</a><a href="/private/x">robots</a><a href="/level1">deep</a>''',
    '/page/2': 'rel next', '/ta/': 'hreflang', '/canonical-home': 'canonical', '/plain': 'link',
    '/map-area': 'area', '/framed': 'iframe', '/docs/v1.2/intro': 'x', '/team/john.smith': 'x',
    '/legacy.shtml': 'x', '/new': 'redirect target', '/flaky': 'x',
    '/refresh': '<head><meta http-equiv="refresh" content="0; url=/refreshed"></head>', '/refreshed': 'x',
    '/only-in-sitemap': 'x',
    '/level1': '<a href="/level2">', '/level2': '<a href="/level3">', '/level3': '<a href="/level4">',
    '/level4': 'below the depth limit',
    '/gallery': ''.join(f'<img src="{src}" alt="g">' for src in GALLERY) + '''
            <img src="/img/small.png" srcset="/img/medium.png 800w, /img/large.png 1600w" alt="srcset">
            <picture><source srcset="/img/modern.webp"><img src="/img/fallback.png" alt="picture"></picture>
            <img src="data:image/gif;base64,R0lGOD" data-src="/img/lazy.png" alt="lazy">
            <img data-srcset="/img/lazy-set.png 2x" alt="lazy srcset">
            <noscript><img src="/img/noscript.png" alt="noscript"></noscript>
            <div style="background-image: url('/img/background.png')"></div>
            <video poster="/img/poster.png"></video><input type="image" src="/img/button.png" alt="go">''',
}
EXPECTED_PAGES = set(PAGES) - {'/level4'}
EXPECTED_IMAGES = set(GALLERY) | {f'/img/{name}' for name in (
    'small.png', 'medium.png', 'large.png', 'modern.webp', 'fallback.png', 'lazy.png', 'lazy-set.png',
    'noscript.png', 'background.png', 'poster.png', 'button.png')}
# Deliberately not crawled, but must be reported with the reason
EXPECTED_SKIPPED = {'/report.pdf': 'extension', '/private/x': 'robots', '/level4': 'depth'}


class Site(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    flaky_failed = False

    def log_message(self, *args):
        pass

    def reply(self, status, body=b'', kind='text/html', **headers):
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command == 'GET':
            self.wfile.write(body)

    def do_GET(self):
        host = self.headers['Host']
        if self.path == '/flaky' and not Site.flaky_failed:
            Site.flaky_failed = True
            self.close_connection = True  # drop the connection without answering
        elif self.path == '/old':
            self.reply(301, Location='/new')
        elif self.path == '/robots.txt':
            self.reply(200, f'User-agent: *\nDisallow: /private/\nSitemap: http://{host}/maps/index.xml'.encode(), 'text/plain')
        elif self.path == '/maps/index.xml':
            self.reply(200, f'<sitemapindex><sitemap><loc>http://{host}/maps/1.xml</loc></sitemap></sitemapindex>'.encode(), 'text/xml')
        elif self.path == '/maps/1.xml':
            self.reply(200, f'<urlset><url><loc>http://{host}/only-in-sitemap</loc></url></urlset>'.encode(), 'text/xml')
        elif self.path in PAGES:
            self.reply(200, f'<html><title>{self.path}</title>{PAGES[self.path]}</html>'.encode())
        elif self.path in EXPECTED_IMAGES:
            self.reply(200, b'x' * 50, 'image/png')
        else:
            self.reply(404)

    do_HEAD = do_GET


def main():
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f'http://127.0.0.1:{server.server_port}'
    with contextlib.redirect_stdout(io.StringIO()):
        crawler = WebCrawler()
        crawler.config['delay'] = 0
        ok, message = crawler.start_crawl(base + '/')
        assert ok, message
        crawler.crawl_thread.join(60)

    rows = {row['url'].removeprefix(base): row for row in crawler.crawl_results}
    crawled = {path for path, row in rows.items() if row['status_code'] == 200}
    listed = {image['src'].removeprefix(base) for row in crawler.crawl_results for image in row['images']}
    skipped = {item['url'].removeprefix(base): item['reason'] for item in getattr(crawler, 'skipped_urls', {}).values()}
    problems = {
        'pages never crawled': sorted(EXPECTED_PAGES - crawled),
        'images not listed on their page': sorted(EXPECTED_IMAGES - listed),
        'images without a status row': sorted(EXPECTED_IMAGES - crawled),
        'skipped without a reason': sorted(path for path, reason in EXPECTED_SKIPPED.items()
                                           if reason not in skipped.get(path, '')),
    }
    for name, missing in problems.items():
        print(f'{"FAIL" if missing else "PASS"}  {name}: {len(missing)} {missing[:14]}')
    print(f'{len(EXPECTED_PAGES & crawled)}/{len(EXPECTED_PAGES)} pages, '
          f'{len(EXPECTED_IMAGES & crawled)}/{len(EXPECTED_IMAGES)} images')
    return any(problems.values())


if __name__ == '__main__':
    sys.exit(main())
