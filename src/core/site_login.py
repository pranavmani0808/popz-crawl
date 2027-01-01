"""Crawl pages behind a login, Screaming Frog style.

The user signs in to the site themselves in a real browser window that
Popz Crawl opens. Popz Crawl never sees the password: it only keeps the
browser session the site handed out (cookies and localStorage), saved
with owner-only file permissions and reused by the crawler for that site.
"""
import hashlib
import os
import re
import threading
from urllib.parse import urlparse

STATE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'data', 'site_logins')
LOGIN_WINDOW_SECONDS = 15 * 60

# A logged-in crawl only follows links. Never follow ones that end the
# session or change data, even though they are just GET requests.
DANGEROUS_URL = re.compile(
    r'(log-?out|sign-?out|log_out|sign_out|/exit\b|delete|remove|destroy|deactivate|unsubscribe|cancel)',
    re.IGNORECASE)

_status = {}  # (user_id, origin) -> {'state': 'waiting'|'saved'|'error', 'error': str}
_lock = threading.Lock()


def origin_of(url):
    p = urlparse(url if '://' in url else 'https://' + url)
    return f'{p.scheme}://{p.netloc}'.lower()


def state_path(user_id, url):
    """Where the saved session for this user and site lives."""
    key = hashlib.sha256(f'{user_id}|{origin_of(url)}'.encode()).hexdigest()[:24]
    return os.path.join(STATE_DIR, f'{key}.json')


def saved_state(user_id, url):
    """Path of a saved session for this site, or None."""
    path = state_path(user_id, url)
    return path if os.path.isfile(path) else None


def forget(user_id, url):
    path = state_path(user_id, url)
    if os.path.isfile(path):
        os.remove(path)
    with _lock:
        _status.pop((user_id, origin_of(url)), None)


def status(user_id, url):
    with _lock:
        s = dict(_status.get((user_id, origin_of(url)), {}))
    if not s:
        s = {'state': 'saved' if saved_state(user_id, url) else 'none'}
    return s


def start_login(user_id, url):
    """Open a browser window at url for the user to sign in. Runs in the
    background; the session is saved every few seconds until the window
    closes, so whatever the user ends on is what the crawler gets."""
    key = (user_id, origin_of(url))
    with _lock:
        if _status.get(key, {}).get('state') == 'waiting':
            return False, 'A login window for this site is already open'
        _status[key] = {'state': 'waiting'}
    threading.Thread(target=_run_login, args=(key, url, state_path(user_id, url)), daemon=True).start()
    return True, 'Login window opened'


def _save(context, path):
    os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
    tmp = path + '.tmp'
    # Created owner-only before anything is written to it
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.close(fd)
    context.storage_state(path=tmp)
    os.replace(tmp, path)


def _run_login(key, url, path):
    from playwright.sync_api import sync_playwright
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            context = browser.new_context(viewport=None)
            page = context.new_page()
            page.goto(url if '://' in url else 'https://' + url)
            waited = 0
            while waited < LOGIN_WINDOW_SECONDS:
                try:
                    if not context.pages:
                        break
                    _save(context, path)
                    context.pages[0].wait_for_timeout(2000)
                except Exception:
                    break  # window closed mid-save; the last save stands
                waited += 2
            try:
                browser.close()
            except Exception:
                pass
        with _lock:
            _status[key] = {'state': 'saved'}
    except Exception as e:
        with _lock:
            _status[key] = {'state': 'error', 'error': str(e)}
