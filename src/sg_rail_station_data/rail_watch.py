"""Local public-source tripwires. Nothing here changes a station or approves data."""
from __future__ import annotations

from datetime import date
import gzip
from hashlib import sha256
from http.client import HTTPException
import io
import json
import re
import time
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bs4 import BeautifulSoup

from .opening_notices import dated_opening, upcoming


WIKI = 'https://sgwiki.miraheze.org/w/api.php'
SBS = 'https://www.sbstransit.com.sg/Service/TrainInformation'
NEWS = {
    'LTA': ('https://www.lta.gov.sg/content/ltagov/en/newsroom.html',
            'li.item h5.title a[href]', '/content/ltagov/en/newsroom/'),
    'SMRT': ('https://www.smrt.com.sg/news-publications/newsroom/media-releases/',
             'a[href]', '/news-publications/newsroom/media-releases/'),
    'SMRTService': ('https://www.smrt.com.sg/news-publications/newsroom/service-announcements/',
                    'a[href]', '/news-publications/newsroom/service-announcements/'),
    'SBS': ('https://www.sbstransit.com.sg/news', 'a[href]', '/news/'),
}
LINES = {'DTL': 'NEW', 'NEL': 'CQY'}
LIMIT = 10_000_000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, 'duplicate key')
        result[key] = value
    return result


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             allow_nan=False, separators=(',', ':')).encode()).hexdigest()


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url):
    # Only hard-coded public endpoints. No account keys, cookies or live pipeline.
    req = Request(url, headers={'User-Agent': 'SG-Rail-Data/1.0 (station maintenance; github.com/Oculis-Navigate/SG-Rail-Data)',
                                'Accept-Encoding': 'identity'})
    with build_opener(NoRedirect()).open(req, timeout=18) as response:
        require(response.status == 200, 'unexpected HTTP response')
        body = response.read(LIMIT + 1)
        require(0 < len(body) <= LIMIT, 'empty or oversized response')
        size = response.headers.get('Content-Length')
        require(size is None or int(size) == len(body), 'incomplete response')
        if response.headers.get('Content-Encoding', '').lower() == 'gzip':
            with gzip.GzipFile(fileobj=io.BytesIO(body)) as stream:
                body = stream.read(LIMIT + 1)
            require(len(body) <= LIMIT, 'oversized response')
    text = body.decode('utf-8-sig')
    require(url.startswith(WIKI + '?') or '</html>' in text.lower(), 'incomplete HTML document')
    return text


def wiki_batch(text, pages):
    data = json.loads(text, object_pairs_hook=unique)
    require(data.get('batchcomplete') is True and not {'continue', 'error', 'warnings'} & data.keys(),
            'incomplete or ambiguous MediaWiki response')
    found = unique((row['pageid'], row) for row in data['query']['pages'])
    require(found.keys() == pages.keys(), 'page set differs from request')
    changes = []
    for page_id, row in found.items():
        station = pages[page_id]
        source = station['source']
        revision = row['lastrevid']
        require(type(page_id) is int and type(revision) is int and revision > 0
                and row['ns'] == 0 and not {'missing', 'invalid'} & row.keys(), 'invalid page')
        if revision != source['revision_id'] or row['title'] != source['title'] or 'redirect' in row:
            changes.append({'station': station['id'], 'page': page_id, 'from': source['revision_id'],
                            'to': revision, 'title_changed': source['title'] != row['title'],
                            'redirect': 'redirect' in row})
    return changes


def clean(tag):
    return ' '.join(tag.stripped_strings).strip()


def station_page(text, line, code):
    soup = BeautifulSoup(text, 'html.parser')
    selected = soup.select('input[name=TrainLine][checked]')
    require(len(selected) == 1 and selected[0].get('value') == line, 'wrong SBS line')
    options = soup.select('select#Station option[value]')
    require([n['value'] for n in options if n.has_attr('selected')] == [code], 'wrong SBS station')
    inventory = unique((n['value'], clean(n)) for n in options if n['value'])
    require(1 <= len(inventory) <= 80 and all(re.fullmatch('[A-Z0-9]{2,6}', k) and v
                                              for k, v in inventory.items()), 'invalid SBS inventory')
    sections = {'exits': [], 'lifts': [], 'other': []}
    for heading in soup.select('div.document h4'):
        title = clean(heading).casefold()
        if title.startswith('common facilities'):
            continue
        key = {'exit': 'exits', 'exits': 'exits', 'lift': 'lifts', 'lifts': 'lifts'}.get(title, 'other')
        body = []
        for node in heading.find_next_siblings():
            if node.name == 'h4':
                break
            if clean(node):
                body.append(clean(node))
        if body:
            sections[key].append([title, body])
    require(sections['exits'] and sections['lifts'], 'missing exit or lift section')
    # A map may change while all text stays the same. Never persist the images.
    maps = [digest(n['src']) for n in soup.select('div.document img[src^="data:image/"]')]
    require(maps, 'missing embedded map')
    return inventory, {'name': inventory[code], 'maps': digest(maps),
                       **{k: digest(v) for k, v in sections.items()}}


def news_index(text, name, notices=None, failures=None):
    _, selector, prefix = NEWS[name]
    soup = BeautifulSoup(text, 'html.parser')
    nodes = [n for n in soup.select(selector) if n['href'].startswith(prefix) and n['href'] != prefix]
    items = unique((n['href'], clean(n)) for n in nodes)
    require(len(items) >= 3 and all(items.values()), 'empty or incomplete notice index')
    if notices is not None:
        malformed = False
        for node in nodes:
            try:
                lead = dated_opening(name, node, items[node['href']])
            except ValueError:
                if failures is None:
                    raise
                malformed = True
                continue  # A bad card must not suppress other leads or the general index diff.
            if lead:
                notices.append(lead)
        if malformed:
            failures.append({'source': 'notice:'+name, 'error': 'invalid_opening_card'})
    # Include all items, not a keyword filter. Keep compact locators for recent additions.
    recent = list(items.items())
    if name == 'LTA':
        recent.reverse()
    recent = {digest([url, title]): title[:200] for url, title in recent[:32]}
    return {'count': len(items), 'index': digest(items), 'recent': sorted(recent)}, recent


def collect(stations, get=fetch, pause=time.sleep, *, include_wiki=True):
    """Skip SgWiki at the source boundary on hosted runs; never swallow a requested check's failure."""
    pages = {}
    if include_wiki:
        pages = unique((row['source']['page_id'], row) for row in stations)
        require(pages, 'no station pages')
    failures, wiki, signals, headlines, notices = [], [], {}, {}, []

    def check(key, url, parse):
        try:
            return parse(get(url))
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError, EOFError) as error:
            # No server content, signed URLs, or unbounded errors in notifications.
            failures.append({'source': key, 'error': type(error).__name__, 'http': getattr(error, 'code', None)})
            return None
        finally:
            pause(1.5)

    for offset in range(0, len(pages), 40):
        batch = {k: pages[k] for k in sorted(pages)[offset:offset+40]}
        url = WIKI + '?' + urlencode({'action': 'query', 'prop': 'info', 'pageids': '|'.join(map(str, batch)),
                                       'format': 'json', 'formatversion': 2})
        wiki.extend(check(f'SgWiki:{offset+1}-{offset+len(batch)}', url,
                          lambda text: wiki_batch(text, batch)) or [])
    for name, (url, _, _) in NEWS.items():
        result = check('notice:'+name, url, lambda text: news_index(text, name, notices, failures))
        if result:
            signals['notice:'+name], headlines[name] = result
    for line, seed in LINES.items():
        queue, inventory = [seed], None
        while queue:
            code = queue.pop(0)
            key = f'{line}:{code}'
            url = SBS + '?' + urlencode({'Station': code, 'TrainLine': line})
            result = check(key, url, lambda text: station_page(text, line, code))
            if not result:
                continue
            current, signals[key] = result
            if inventory is None:
                inventory = current
                if len(current) < {'DTL': 35, 'NEL': 17}[line]:
                    failures.append({'source': line, 'error': 'inventory_below_known_coverage'})
                queue.extend(sorted(current.keys() - {seed}))
            elif current != inventory:
                failures.append({'source': key, 'error': 'inventory_changed_during_scan'})
    return {'failed': failures, 'wiki': sorted(wiki, key=lambda x: x['station']),
            'signals': signals, 'headlines': headlines, 'notices': notices}


def validate_reference(reference, today):
    require(reference.keys() == {'schema_version', 'observed', 'signals'}
            and reference['schema_version'] == 1, 'unknown monitoring schema')
    observed = date.fromisoformat(reference['observed'])
    require(observed <= today, 'monitoring reference from the future')
    signals = reference['signals']
    for line, minimum in [('DTL', 35), ('NEL', 17)]:
        require(f'{line}:{LINES[line]}' in signals and
                sum(k.startswith(line+':') for k in signals) >= minimum, 'incomplete operator inventory')
    require({'notice:'+n for n in NEWS} <= signals.keys(), 'incomplete notice index')
    for key, row in signals.items():
        if key.startswith('notice:'):
            require(key[7:] in NEWS and row.keys() == {'index', 'count', 'recent'}
                    and type(row['count']) is int and row['count'] >= 3
                    and len(row['recent']) == min(row['count'], 32)
                    and row['recent'] == sorted(set(row['recent'])), 'bad notice reference')
            hashes = [row['index'], *row['recent']]
        else:
            require(re.fullmatch('(DTL|NEL):[A-Z0-9]{2,6}', key) and
                    row.keys() == {'name', 'maps', 'exits', 'lifts', 'other'}
                    and isinstance(row['name'], str) and row['name'], 'bad station reference')
            hashes = [row[k] for k in row if k != 'name']
        require(all(re.fullmatch('[0-9a-f]{64}', h) for h in hashes), 'bad source hash')


def compare_scan(reference, stage, scan, today):
    validate_reference(reference, today)
    signals = scan['signals']
    previous = reference['signals']
    changes = {}
    for key, row in sorted(signals.items()):
        before = previous.get(key, {})
        if before == row:
            continue
        change = {'fields': sorted(k for k in row if row[k] != before.get(k)),
                  'from': digest(before), 'to': digest(row)}
        if key.startswith('notice:'):
            titles = scan['headlines'][key[7:]]
            change['new_headlines'] = [t for h, t in titles.items() if h not in before.get('recent', [])]
        else:
            change['name'] = row['name']
        changes[key] = change
    if not scan['failed']:
        for key in sorted(previous.keys() - signals.keys()):
            changes[key] = {'fields': ['no_longer_listed'], 'from': digest(previous[key])}
    # Do not infer a station opened from a future service date or an operator page.
    due = []
    service = date.fromisoformat(stage['gtfs']['service_date'])
    if (today - service).days >= 90:
        due.append('quarterly_local_collection')
    if (today - date.fromisoformat(reference['observed'])).days >= 90:
        due.append('operator_reference_review')
    if today >= service:
        due.extend('provisional_layout:'+r['id'] for r in stage['stations']
                   if r['layout_coverage'].get('provisional'))
    return {'failed': scan['failed'], 'wiki': scan['wiki'], 'changes': changes, 'due': due,
            'openings': upcoming(scan.get('notices', []), today)}
