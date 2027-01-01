"""document_base: relative links resolve against <base href> like browsers do."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bs4 import BeautifulSoup
from urllib.parse import urljoin
from src.core.link_manager import document_base

page = 'http://site.test/auth/login'
soup = BeautifulSoup('<html><head><base href="/"></head><img src="images/a.svg"></html>', 'html.parser')
assert urljoin(document_base(soup, page), 'images/a.svg') == 'http://site.test/images/a.svg'

none = BeautifulSoup('<html><img src="images/a.svg"></html>', 'html.parser')
assert document_base(none, page) == page, "no <base>: the page URL"

empty = BeautifulSoup('<html><head><base href=""></head></html>', 'html.parser')
assert document_base(empty, page) == page
print("test_document_base: ok")
