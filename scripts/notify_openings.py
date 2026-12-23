"""One append-only review thread per Singapore opening day. Trusted main only."""
from datetime import date, datetime, timedelta
import hashlib
import json
import os
import re
import subprocess
from zoneinfo import ZoneInfo


REPO = 'Oculis-Navigate/SG-Rail-Data'
RAIL = f'https://github.com/{REPO}'
JOURNEY = 'https://github.com/Oculis-Navigate/SG-Journey-Data'
BOT = 'github-actions[bot]'
PUBLISHERS = {
    'LTA': ('https://www.lta.gov.sg', '/content/ltagov/en/newsroom/', '/content/ltagov/en/newsroom.html'),
    'SMRT': ('https://www.smrt.com.sg', '/news-publications/newsroom/media-releases/', ''),
    'SMRTService': ('https://www.smrt.com.sg', '/news-publications/newsroom/service-announcements/', ''),
    'SBS': ('https://www.sbstransit.com.sg', '/news/', '/news'),
}
EAST_NOTICE = '/content/ltagov/en/newsroom/2026/11/news-releases/tel5-dtl3e-passenger-service-26-dec-2026.html'
MARKER = re.compile(r'<!-- rail-opening:(\d{4}-\d{2}-\d{2}):(announced|final|cutover):([a-f0-9]{64}) -->')


def group_notices(rows, today):
    """The scan may supply IDs and constrained publisher paths, never issue prose."""
    if not isinstance(rows, list) or len(rows) > 16:
        raise ValueError('review unexpected opening volume')
    groups = {}
    for row in rows:
        source, path, day = row['source'], row['path'], row['day']
        _, prefix, _ = PUBLISHERS[source]
        if (set(row) != {'source', 'day', 'path', 'revision', 'announced'}
                or not re.fullmatch('[0-9a-f]{64}', row['revision'])
                or date.fromisoformat(day).isoformat() != day
                or date.fromisoformat(day) < today - timedelta(days=7)
                or (row['announced'] and date.fromisoformat(row['announced']).isoformat() != row['announced'])
                or (path and (not path.startswith(prefix) or '..' in path or '//' in path
                              or not re.fullmatch(r'/[a-zA-Z0-9_./-]{1,240}', path)))):
            raise ValueError('invalid opening metadata')
        groups.setdefault(day, []).append(row)
    if len(groups) > 4:
        raise ValueError('review unexpected number of opening dates')
    return groups


def evidence(rows):
    for row in rows:
        source = row['source']
        site, prefix, index = PUBLISHERS[source]
        label = source + (' · ' + row['announced'] if row['announced'] else '')
        yield f"[{label}]({site}{row['path'] or index or prefix})"


def checklist(day):
    return f"""### Maintainer checklist
- [ ] Confirm opening date, first passenger trains, stations, exits, closures and accessible paths with the operators. Record changes or delays here.
- [ ] [Collect locally]({RAIL}/blob/main/docs/dataset-releases.md#local-review-including-the-first-release): refresh LTA train GTFS and **the entire SgWiki network**, not only new stations. Compare both stages with the prior approved data.
- [ ] [Generate the impact report]({RAIL}/blob/main/docs/infrastructure-watch.md#generate-the-timing-worklist). Check changed entrances both ways, outdoor/bus links and service headings. Inspect [walking evidence]({JOURNEY}/blob/main/walking-evidence.md) for changed paths; measure new interchanges in both directions. A pin or heading change alone does not invalidate an internal walk.
- [ ] Repeat the **full** collection and comparison in the final three days. Resolve new findings and record the run IDs. Never upload raw runs or credentials.
- [ ] Submit reviewed normalized snapshots, decisions and effective date in a Rail dataset PR. Require offline replay and human approval. [Promote only after confirmed opening]({RAIL}/blob/main/docs/dataset-releases.md#prepare-a-network-opening-in-advance).
- [ ] Rebuild and qualify [Journey]({JOURNEY}/blob/main/MAINTENANCE.md) against the exact promoted Rail manifest and network fingerprint. Check both sides of cutover, first/last trains and affected routes. Link both releases or assigned follow-ups before closing.

On a fresh review branch from current main, pin the approved base **before** changing data. Use a fresh run ID each time:
```sh
base=$(git rev-parse origin/main)
run=opening-$(date -u +%Y%m%dT%H%M%SZ)
uv run --frozen sg-rail-station-data pipeline run --service-date {day} --run-id "$run"
# Only for a complete pair of stages (review findings are expected):
uv run --frozen python scripts/watch_rail.py impact --base "$base" --run "runs/$run"
```"""


def github(path='', **fields):
    cmd = ['gh', 'api', f'repos/{REPO}/issues{path}']
    if fields:
        for key, value in fields.items():
            cmd.extend(['-f', f'{key}={value}'])
        subprocess.run(cmd + ['--silent', '-X', 'POST'], check=True)
    else:
        pages = json.loads(subprocess.check_output(cmd + ['--paginate', '--slurp']))
        return [item for page in pages for item in page if 'pull_request' not in item and item['user']['login'] == BOT]


def marker(item):
    return MARKER.fullmatch((item['body'] or '').partition('\n')[0])


def notify(rows, complete, today, owner, run, api=github):
    groups = group_notices(rows, today)
    if not re.fullmatch(r'(Oculis-Navigate/)?[A-Za-z0-9][A-Za-z0-9-]{0,99}', owner):
        raise ValueError('invalid maintainer')
    threads = {}
    for issue in api('?state=all&creator=github-actions%5Bbot%5D&per_page=100'):
        if (m := marker(issue)):
            day = m[1]
            threads[day] = issue
            # A rolling index must not silently drop a pending reminder.
            if issue['state'] == 'open' and date.fromisoformat(day) >= today - timedelta(days=7):
                groups.setdefault(day, [])
    for day, notices in groups.items():
        remaining = (date.fromisoformat(day) - today).days
        phase = 'announced' if remaining > 3 else 'final' if remaining > 0 else 'cutover'
        notices.sort(key=lambda n: (n['source'], n['revision']))
        revision = hashlib.sha256(json.dumps(notices, sort_keys=True).encode()).hexdigest()
        issue = threads.get(day)
        if issue:
            number = int(issue['number'])
            comments = api(f'/{number}/comments?per_page=100')
            last = next((m for c in reversed(comments) if (m := marker(c)) and m[1] == day), marker(issue))
            if not complete:
                revision = last[3]  # Still remind, but never infer removal from a partial scan.
            if last[3] == revision and (last[2] == phase or issue['state'] == 'closed'):
                continue
        token = f'<!-- rail-opening:{day}:{phase}:{revision} -->'
        action = {
            'announced': 'Start full-network review now and repeat it shortly before opening.',
            'final': 'Final check due now: repeat the full local collection and impact report before opening.',
            'cutover': 'Check actual passenger service and both release gates now. Hold if unconfirmed.',
        }[phase]
        if not complete:
            action += ' Notice coverage incomplete. Check the original sources manually; hold until verified.'
        elif not notices:
            action += ' The dated lead is no longer visible. Check for rescheduling or a rolling index. Hold promotion until verified.'
        title = f'[Rail] New infrastructure — passenger opening review · {day}'
        lines = [token, f'@{owner} **{day} SGT** · {action}', '',
                 'Review lead only, not confirmation. ' + ' · '.join([*evidence(notices), f'[Scan]({RAIL}/actions/runs/{int(run)})'])]
        if day == '2026-12-26' and any(n['path'] == EAST_NOTICE for n in notices):
            title = '[Rail] New infrastructure — TEL5 / DTL3e opening · 2026-12-26'
            lines += ['', '**Expected:** TE30 Bedok South, TE31/DT37 Sungei Bedok interchange, DT36 Xilin.',
                      f'[Not before 12:00 SGT]({RAIL}/blob/main/docs/dataset-releases.md#tel5-and-dtl3e-26-december-2026). Confirm first trains; do not assume midnight service.']
        if issue:
            if last[3] != revision:
                lines += ['', '**Evidence changed.** Recheck the date, scope and prior decisions, even if the checklist was completed.']
            api(f'/{number}/comments', body='\n'.join(lines))
        else:
            api(title=title, body='\n'.join([*lines, '', checklist(day)]))


if __name__ == '__main__':
    if os.environ['GITHUB_REPOSITORY'] != REPO or os.environ['GITHUB_REF'] != 'refs/heads/main':
        raise SystemExit('only the upstream main workflow may notify')
    data = json.loads(os.environ['OPENINGS'])
    notify(data['rows'], data['complete'] is True, datetime.now(ZoneInfo('Asia/Singapore')).date(),
           os.environ['OWNER'], os.environ['GITHUB_RUN_ID'])
