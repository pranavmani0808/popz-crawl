"""End-to-end test for API keys and /api/v1/crawl (images, location, content).

    .venv/bin/python tests/test_api_key_crawl.py
"""
import http.server
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import src.auth_db as auth_db
import src.crawl_db as crawl_db

# Isolate SQLite DBs to a temporary directory for this test
_tmpdir = tempfile.TemporaryDirectory()
auth_db.DB_FILE = os.path.join(_tmpdir.name, 'users.db')
crawl_db.DB_FILE = os.path.join(_tmpdir.name, 'users.db')
auth_db.init_db()

ok, msg, user_id = auth_db.create_user('apitester', 'api@example.com', 'supersecret123')
assert ok, msg

# Local fixture HTTP server with images, geo/location metadata, and content
HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Popz Test Cafe</title>
  <meta name="description" content="Coffee and pastries in downtown.">
  <meta name="geo.position" content="37.7749;-122.4194">
  <meta name="geo.placename" content="San Francisco">
  <link rel="canonical" href="http://127.0.0.1:{port}/">
  <link rel="alternate" hreflang="es" href="http://127.0.0.1:{port}/es">
  <script type="application/ld+json">
    {{"@context": "https://schema.org", "@type": "LocalBusiness", "name": "Popz Cafe",
      "address": {{"@type": "PostalAddress", "streetAddress": "123 Main St", "addressLocality": "San Francisco"}}}}
  </script>
</head>
<body>
  <h1>Welcome to Popz Cafe</h1>
  <p>Fresh espresso roasted daily.</p>
  <img src="/logo.png" alt="Cafe Logo" width="120" height="40">
  <a href="/es">Spanish</a>
</body>
</html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == '/logo.png':
            body = b'\x89PNG\r\n\x1a\n'
            self.send_response(200)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        body = HTML_PAGE.format(port=server.server_port).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base_url = f'http://127.0.0.1:{server.server_port}/'

import main as app_main

app_main.LOCAL_MODE = False
client = app_main.app.test_client()

# 1. Unauthenticated call is rejected
r = client.get('/api/keys')
assert r.status_code == 401, r.get_json()

# 2. Create API key directly for our test user, then list & use it via X-API-Key
created = auth_db.create_api_key(user_id, 'Integration App')
raw_key = created['api_key']
assert raw_key.startswith('popz_'), created

r = client.get('/api/keys', headers={'X-API-Key': raw_key})
assert r.status_code == 200 and len(r.get_json()['keys']) == 1, r.get_json()

# 3. Invalid key returns 401
r = client.post('/api/v1/crawl', json={'url': base_url}, headers={'X-API-Key': 'popz_invalid'})
assert r.status_code == 401, r.get_json()

# 4. Call /api/v1/crawl to retrieve images, location, and content
r = client.post(
    '/api/v1/crawl',
    json={'url': base_url, 'max_urls': 5, 'max_depth': 1, 'wait': True, 'timeout': 30},
    headers={'X-API-Key': raw_key},
)
assert r.status_code == 200, r.get_json()
data = r.get_json()
assert data['success'] is True and data['status'] == 'completed', data

# Verify images
img_srcs = [img['src'] for img in data['images']]
assert any(src.endswith('/logo.png') for src in img_srcs), data['images']

# Verify location
loc = next(l for l in data['location'] if l['url'] == base_url)
assert loc['geo_meta'].get('geo.position') == '37.7749;-122.4194', loc
assert loc['lang'] == 'en', loc
assert len(loc['structured_locations']) >= 1, loc

# Verify content
cnt = next(c for c in data['content'] if c['url'] == base_url)
assert cnt['title'] == 'Popz Test Cafe', cnt
assert cnt['h1'] == 'Welcome to Popz Cafe', cnt
assert 'Fresh espresso' in cnt['body_text'], cnt

# 5. Retrieve via GET /api/v1/crawl/<crawl_id> using Bearer token
r = client.get(f"/api/v1/crawl/{data['crawl_id']}", headers={'Authorization': f'Bearer {raw_key}'})
assert r.status_code == 200 and r.get_json()['status'] == 'completed', r.get_json()

# 6. Revoke key and verify it no longer works
r = client.delete(f"/api/keys/{created['id']}", headers={'X-API-Key': raw_key})
assert r.status_code == 200 and r.get_json()['success'] is True, r.get_json()

r = client.post('/api/v1/crawl', json={'url': base_url}, headers={'X-API-Key': raw_key})
assert r.status_code == 401, r.get_json()

print('test_api_key_crawl: ok')
