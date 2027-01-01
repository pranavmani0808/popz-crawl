"""looks_like_js_app: spot single-page-app shells that need JavaScript rendering."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.crawler import looks_like_js_app

angular = '<html><body><app-root></app-root><script src="main.js" type="module"></script></body></html>'
react = '<html><body><noscript>You need to enable JavaScript</noscript><div id="root"></div><script src="/static/js/main.js"></script></body></html>'
plain = '<html><body><h1>Hi</h1><a href="/about">About</a><script>track()</script></body></html>'
static_no_js = '<html><body><p>Short page</p></body></html>'
ssr_app = '<html><body><div id="__next"><a href="/blog">Blog</a></div><script src="x.js"></script></body></html>'

assert looks_like_js_app(angular)
assert looks_like_js_app(react)
assert not looks_like_js_app(plain), "has real links"
assert not looks_like_js_app(static_no_js), "no scripts, nothing to render"
assert not looks_like_js_app(ssr_app), "server-rendered app already has links"
print("test_looks_like_js_app: ok")
