"""Finds the other pages and the images an HTML page refers to."""
import re

from src.core.page_requisites import _css_raw_urls

_REFRESH_URL = re.compile(r'''^\s*[\d.]*\s*[;,]?\s*url\s*=\s*['"]?([^'"]+)''', re.IGNORECASE)
# A srcset candidate is a URL and an optional size. URLs may contain commas
# (image CDNs: /w_300,h_200/a.png), so only a comma before a space ends one.
_SRCSET_CANDIDATE = re.compile(r'[\s,]*(\S+?)(?:,(?=\s|$)|\s+[^,]*(?:,|$)|$)')
# Scripts swap these in for src once the image scrolls into view
_LAZY_SRC = ('data-src', 'data-lazy-src', 'data-original', 'data-lazy')
_LAZY_SRCSET = ('data-srcset', 'data-lazy-srcset')
_LAZY_BACKGROUND = ('data-bg', 'data-background', 'data-background-image')
_IMAGE_META = {'og:image', 'og:image:url', 'og:image:secure_url', 'twitter:image', 'twitter:image:src'}
_IMAGE_PATH = re.compile(r'\.(jpe?g|png|gif|webp|svg|ico|avif|bmp)([?#]|$)', re.IGNORECASE)


def srcset_urls(srcset):
    return [match.group(1) for match in _SRCSET_CANDIDATE.finditer(srcset or '')]


def related_page_urls(soup):
    """Raw URLs of pages a document names outside its <a> links: frames,
    pagination, translations, canonical, AMP and meta refresh targets."""
    found = [frame['src'] for frame in soup.find_all(['iframe', 'frame'], src=True)]
    for link in soup.find_all('link', href=True):
        rel = link.get('rel') or []
        rel = {token.lower() for token in (rel.split() if isinstance(rel, str) else rel)}
        if rel & {'next', 'prev', 'canonical', 'amphtml'} or ('alternate' in rel and link.get('hreflang')):
            found.append(link['href'])
    for meta in soup.find_all('meta', content=True):
        if meta.get('http-equiv', '').lower() == 'refresh':
            match = _REFRESH_URL.match(meta['content'])
            if match:
                found.append(match.group(1))
    return [url.strip() for url in found if url.strip()]


def extra_images(soup):
    """(raw URL, where it was found, alt text or None) for each image a page
    uses other than through <img src>."""
    found = []
    for img in soup.find_all('img'):
        alt = img.get('alt')
        found += [(img[name], 'lazy', alt) for name in _LAZY_SRC if img.get(name)]
        found += [(url, 'srcset', alt) for url in srcset_urls(img.get('srcset'))]
        found += [(url, 'lazy', alt) for name in _LAZY_SRCSET for url in srcset_urls(img.get(name))]
    for source in soup.find_all('source'):
        if source.find_parent('picture'):
            found += [(url, 'picture', None) for name in ('srcset', *_LAZY_SRCSET)
                      for url in srcset_urls(source.get(name))]
    found += [(video['poster'], 'poster', None) for video in soup.find_all('video', poster=True)]
    found += [(button['src'], 'button', button.get('alt')) for button in soup.find_all('input', src=True)
              if button.get('type', '').lower() == 'image']
    found += [(url, 'css', None) for element in soup.find_all(style=True) for url in _css_raw_urls(element['style'])]
    found += [(url, 'css', None) for style in soup.find_all('style')
              for url in _css_raw_urls(style.get_text()) if _IMAGE_PATH.search(url)]
    for name in _LAZY_BACKGROUND:
        for element in soup.find_all(attrs={name: True}):
            found += [(url, 'lazy', None) for url in (_css_raw_urls(element[name]) or [element[name]])
                      if _IMAGE_PATH.search(url)]
    found += [(meta['content'], 'social', None) for meta in soup.find_all('meta', content=True)
              if (meta.get('property') or meta.get('name') or '').lower() in _IMAGE_META]
    cleaned = ((str(url).strip(), where, alt) for url, where, alt in found)
    return [(url, where, alt) for url, where, alt in cleaned if url and not url.startswith(('data:', '#'))]
