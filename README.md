# Popz Crawl

A web-based multi-tenant crawler for SEO analysis and website auditing.

## Features

- Multi-tenancy with isolated browser sessions
- Custom CSS styling
- Browser localStorage persistence
- JavaScript rendering for dynamic content (React, Vue, Angular, etc.)
- SEO analysis (titles, meta descriptions, headings, etc.)
- Link analysis (internal and external links)
- PageSpeed Insights integration
- Requests tab: every HTTP request with its status, timing, size and headers
- Not Crawled tab: each URL that was found but skipped, and why
- Auto speed: up to 50 requests per second while the site keeps up, slower when it refuses
- Export formats: CSV, Excel (XLSX), JSON, XML
- Automated SEO issue detection
- N-gram analysis
- Web archiving (WARC)
- Real-time crawling progress with live statistics

## Quick Start

```bash
.venv/bin/python main.py -l
```

On macOS, the server runs on `http://localhost:5001`.

## License

MIT License, see [LICENSE](LICENSE). Based on LibreCrawl by PhialsBasement, MIT licensed.
