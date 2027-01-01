/**
 * Requests tab: every HTTP request of the crawl, like a browser's network
 * panel. Not Crawled tab: URLs that were found but skipped, and why.
 *
 * Both fetch only while their tab is open.
 */

const MAX_REQUEST_ROWS = 10000;

function activeTabId() {
    return document.querySelector('.tab-pane.active')?.id;
}

/** Called on every crawl poll. */
function refreshOpenRequestTab() {
    if (activeTabId() === 'requests-tab') requestsView.refresh();
    if (activeTabId() === 'skipped-tab') skippedView.refresh();
}

function downloadCsv(filename, header, rows) {
    const cell = value => {
        let text = String(value ?? '');
        // Spreadsheets run cells that start like a formula; crawled sites choose these texts
        if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
        return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
    };
    const csv = [header, ...rows].map(row => row.map(cell).join(',')).join('\r\n');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob(['\ufeff', csv], { type: 'text/csv' }));
    link.download = filename;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

function formatBytes(size) {
    if (size === null || size === undefined) return '-';
    if (size < 1024) return `${size} B`;
    return size < 1048576 ? `${(size / 1024).toFixed(1)} KB` : `${(size / 1048576).toFixed(1)} MB`;
}

const requestsView = {
    byId: new Map(),
    seq: 0,
    epoch: '',
    total: 0,
    pace: [],
    selected: null,
    scroller: null,
    loading: false,

    clear() {
        this.byId.clear();
        this.seq = 0;
        this.epoch = '';
        this.total = 0;
        this.pace = [];
        this.select(null);
    },

    async refresh() {
        if (this.loading) return;
        this.loading = true;
        try {
            const response = await fetch(`/api/requests?${new URLSearchParams({ since: this.seq, epoch: this.epoch })}`);
            const data = await response.json();
            if (data.reset) this.clear();
            for (const entry of data.requests) this.byId.set(entry.id, entry);
            for (const id of this.byId.keys()) {  // oldest first
                if (this.byId.size <= MAX_REQUEST_ROWS) break;
                this.byId.delete(id);
            }
            this.seq = data.seq;
            this.epoch = data.epoch;
            this.total = data.total;
            this.pace = data.pace;
            this.render();
        } catch (error) {
            console.error('Could not load requests:', error);
        } finally {
            this.loading = false;
        }
    },

    header(entry, name) {
        const key = Object.keys(entry.response_headers).find(k => k.toLowerCase() === name);
        return key ? entry.response_headers[key] : '';
    },

    cache(entry) {
        return this.header(entry, 'cf-cache-status') || this.header(entry, 'x-cache') || this.header(entry, 'cache-control');
    },

    visible() {
        const query = document.getElementById('requestsSearch').value.trim().toLowerCase();
        const result = document.getElementById('requestsStatus').value;
        const matches = {
            '': () => true,
            ok: s => s >= 200 && s < 300,
            redirect: s => s >= 300 && s < 400,
            failed: s => s === 0 || s >= 400,
            refused: s => s === 429 || s === 503
        }[result];
        return [...this.byId.values()].filter(entry => matches(entry.status) && (!query ||
            [entry.url, entry.type, entry.purpose, this.header(entry, 'server')].some(text => text.toLowerCase().includes(query))
        )).reverse();  // newest first
    },

    render() {
        if (!this.scroller) {
            this.scroller = new VirtualScroller(document.querySelector('#requests-tab .table-container'), {
                rowHeight: 36, buffer: 25, renderRow: (row, entry) => this.renderRow(row, entry)
            });
        }
        const rows = this.visible();
        this.scroller.setData(rows);
        const shown = this.total > this.byId.size ? `${rows.length} of the latest ${this.byId.size} requests (${this.total} in all)`
            : `${rows.length} of ${this.total} requests`;
        // The crawled site comes first, other hosts only get image and link checks
        const site = this.pace[0];
        const refused = this.pace.reduce((sum, host) => sum + host.refused, 0);
        document.getElementById('requestsSummary').textContent = shown +
            (site ? ` · ${site.host}: up to ${site.per_second} per second` : '') +
            (refused ? ` · ${refused} refused as too fast` : '');
    },

    renderRow(row, entry) {
        row.tabIndex = 0;
        row.classList.toggle('selected', entry.id === this.selected);
        row.onclick = event => { if (!event.target.closest('a')) this.select(entry.id); };
        row.onkeydown = event => { if (event.key === 'Enter' && event.target === row) this.select(entry.id); };
        row.appendChild(makeTextCell(new Date(entry.time * 1000).toLocaleTimeString()));
        row.appendChild(makeUrlCell(entry.url));
        row.appendChild(makeTextCell(entry.purpose));
        row.appendChild(makeTextCell(entry.method));
        const status = makeStatusBadgeCell(entry.status);
        if (!entry.status) {
            status.textContent = entry.error;
            status.style.color = '#ef4444';
        }
        row.appendChild(status);
        row.appendChild(makeTextCell(entry.type || '-'));
        row.appendChild(makeTextCell(formatBytes(entry.size)));
        row.appendChild(makeTextCell(entry.wait_ms ?? '-'));
        row.appendChild(makeTextCell(entry.total_ms ?? '-'));
        row.appendChild(makeTextCell(entry.http || '-'));
        row.appendChild(makeTextCell(this.header(entry, 'server') || '-'));
        row.appendChild(makeTextCell(this.cache(entry) || '-'));
    },

    /** Show one request's headers beside the table; null closes the panel. */
    select(id) {
        this.selected = id === this.selected ? null : id;
        const panel = document.getElementById('requestDetails');
        const entry = this.byId.get(this.selected);
        panel.hidden = !entry;
        if (entry) {
            const list = values => `<dl>${Object.entries(values).map(([name, value]) =>
                `<dt>${escapeAttr(name)}</dt><dd>${escapeAttr(value)}</dd>`).join('')}</dl>`;
            panel.innerHTML = `
                <button class="btn btn-secondary" onclick="requestsView.select(null)">Close</button>
                <h4>Request</h4>
                ${list({ URL: entry.url, Method: entry.method, Purpose: entry.purpose, Result: entry.status || entry.error })}
                <h4>Request headers</h4>${list(entry.request_headers)}
                <h4>Response headers</h4>${list(entry.response_headers)}`;
        }
        if (this.scroller) this.render();
    },

    exportCsv() {
        downloadCsv('popz_requests.csv',
            ['Time', 'URL', 'Purpose', 'Method', 'Status', 'Error', 'Type', 'Size (bytes)', 'Wait (ms)', 'Total (ms)', 'HTTP', 'Server', 'Cache'],
            this.visible().map(e => [new Date(e.time * 1000).toISOString(), e.url, e.purpose, e.method, e.status, e.error,
                e.type, e.size, e.wait_ms, e.total_ms, e.http, this.header(e, 'server'), this.cache(e)]));
    }
};

const skippedView = {
    rows: [],
    complete: true,
    scroller: null,
    loading: false,

    clear() {
        this.rows = [];
        if (this.scroller) this.render();
    },

    async refresh() {
        if (this.loading) return;
        this.loading = true;
        try {
            const data = await (await fetch('/api/skipped_urls')).json();
            this.rows = data.skipped;
            this.complete = data.complete;
            this.render();
        } catch (error) {
            console.error('Could not load skipped URLs:', error);
        } finally {
            this.loading = false;
        }
    },

    visible() {
        const reason = document.getElementById('skippedReason').value;
        return this.rows.filter(row => !reason || row.reason === reason);
    },

    render() {
        if (!this.scroller) {
            this.scroller = new VirtualScroller(document.querySelector('#skipped-tab .table-container'), {
                rowHeight: 48, buffer: 25, renderRow: (row, item) => {
                    row.appendChild(makeUrlCell(item.url, 'break-all'));
                    row.appendChild(makeTextCell(item.reason));
                    row.appendChild(item.source.startsWith('http') ? makeUrlCell(item.source, 'break-all')
                        : makeTextCell(item.source === 'sitemap' ? 'XML sitemap' : '-'));
                }
            });
        }
        const counts = new Map();
        for (const row of this.rows) counts.set(row.reason, (counts.get(row.reason) || 0) + 1);
        const select = document.getElementById('skippedReason');
        const chosen = counts.has(select.value) ? select.value : '';
        select.replaceChildren(new Option('All reasons', ''),
            ...[...counts].map(([reason, count]) => new Option(`${reason} (${count})`, reason)));
        select.value = chosen;
        this.scroller.setData(this.visible());
        const found = this.rows.length ? `${this.rows.length} URLs were found on this site but not crawled. ` : '';
        document.getElementById('skippedSummary').textContent = !this.complete
            ? `${found}This list is not kept with saved crawls, so crawl the site again for all of it`
            : found || (crawlState.urls.length ? 'No skipped URLs so far on this site' : '');
    },

    exportCsv() {
        downloadCsv('popz_not_crawled.csv', ['URL', 'Reason', 'Found on'],
            this.visible().map(row => [row.url, row.reason, row.source]));
    }
};
