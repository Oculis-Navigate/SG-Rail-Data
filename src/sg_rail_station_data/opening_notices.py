"""Dated passenger opening leads, not an assertion of passenger service."""
from datetime import date, timedelta
from hashlib import sha256
import re


# Require an explicit passenger opening and full date. Do not use the first
# date on a card: it may be the publication, preview or works date.
RAIL = re.compile(r'\b(?:stations?|MRT|LRT|(?:coast|downtown|east|west|south|circle|island|region) line|'
                  r'(?:TEL|DTL|CCL|EWL|NSL|NEL|JRL|CRL)\d*e?)\b', re.I)
MONTHS = 'jan feb mar apr may jun jul aug sep oct nov dec'.split()
SERVICE = re.compile(
    r'\b(?:open(?:s|ing)?(?: for (?:passenger service|passengers|revenue service|operations))?'
    r'|(?:commence|start|begin)s? (?:passenger service|operations)|welcomes? commuters)'
    r'(?: at \d{1,2}(?:[.:]\d{2})? ?[ap]m)? (?:on|from) '
    r'(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,? )?'
    r'(\d{1,2}) (jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|'
    r'aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?) (\d{4})\b', re.I)
HOLD = re.compile(r'\b(?:cancelled|delayed|deferred|postponed|will not|no longer)\b', re.I)
OTHER = re.compile(r'\b(?:bus (?:station|interchange)|integrated transport hub|light rail vehicles?|new trains?|charging stations?'
                   r'|petrol stations?)\b', re.I)


def dated_opening(source, node, headline):
    announced, synopsis = '', ''
    if source == 'LTA':
        card = node.find_parent('li')
        stamp = card.select_one('span.date')
        paragraph = card.select_one('p.news-paragraph')
        if not stamp or not paragraph:
            raise ValueError('missing LTA publication date or synopsis')
        announced = date.fromisoformat(stamp.get_text(strip=True)).isoformat()
        synopsis = paragraph.get_text(' ', strip=True)
    text = ' '.join((headline + ' ' + synopsis).split())
    if not RAIL.search(text) or HOLD.search(text) or OTHER.search(headline):
        return None
    if not RAIL.search(headline) and 'passenger service' not in synopsis.casefold():
        return None  # A passing reference to a nearby station is not the subject.
    dates = {date(int(year), MONTHS.index(month[:3].lower()) + 1, int(day))
             for day, month, year in SERVICE.findall(text)}
    if len(dates) != 1:  # Ambiguous and undated notices still go to ordinary notice review.
        return None
    path = node['href']
    fingerprint = sha256(f'{path}\n{text}'.encode()).hexdigest()
    # Never forward free text, query strings, credentials or arbitrary domains.
    if not re.fullmatch(r'/[a-zA-Z0-9_./-]{1,240}', path) or '..' in path or '//' in path:
        path = ''  # Link to the fixed publisher index instead.
    return {'day': dates.pop().isoformat(), 'source': source, 'announced': announced,
            'path': path, 'revision': fingerprint}


def upcoming(notices, today):
    # Catch announcements already in the reference, missed scans, and late notices.
    # Never replay the whole historical archive as new work.
    return sorted((n for n in notices if date.fromisoformat(n['day']) >= today - timedelta(days=7)),
                  key=lambda n: (n['day'], n['source'], n['revision']))
