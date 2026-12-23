"""Review-only public tripwires and offline routing impact. Run from the repo root."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zoneinfo import ZoneInfo

from sg_rail_station_data import rail_watch as watch
from sg_rail_station_data.routing_impact import guards, impact, review_keys


REFERENCE = Path('monitoring/public-signals.json')
BASELINES = [Path(f'config/stage{i}-approved-baseline.json') for i in (1, 2)]


def decode(raw):
    return json.loads(raw, object_pairs_hook=watch.unique)


def baseline(ref=None):
    if ref is None:
        return [decode(p.read_bytes()) for p in BASELINES]
    revision = subprocess.check_output(['git', 'rev-parse', '--verify', '--end-of-options',
                                        ref+'^{commit}'], text=True).strip()
    watch.require(re.fullmatch('[0-9a-f]{40}', revision), 'invalid review base')
    return [decode(subprocess.check_output(['git', 'show', f'{revision}:{p}'])) for p in BASELINES]


def from_run(root):
    meta = decode((root/'manifest.json').read_bytes())
    watch.require(meta['status'] in ('complete', 'review_required') and
                  meta['stages']['collection']['status'] == 'complete' and
                  all(meta['stages'][s]['status'] in ('complete', 'review_required') for s in ('stage1', 'stage2')),
                  'failed or partial run; inspect manifest and stage findings first')
    stages = [decode((root/stage/'stations.json').read_bytes()) for stage in ('stage1', 'stage2')]
    watch.require(stages[0]['gtfs']['service_date'] == meta['configuration']['service_date'],
                  'service date mismatch')
    return stages, meta['status']


def public(args, today):
    stages = baseline()
    guards(stages)  # Require the same fully bound station identities as offline review.
    reference = decode(REFERENCE.read_bytes())
    watch.validate_reference(reference, today)
    if args.command == 'validate':
        return 0, {'status': 'valid_inputs', 'live_checks': False}
    stage = stages[0]
    # Live SgWiki collection is local. Actions replays the reviewed snapshots
    # in the dataset gate, not the public operator scan.
    include_wiki = not args.operators_only and os.getenv('GITHUB_ACTIONS') != 'true'
    watch.require(include_wiki or not args.snapshot, 'reference updates require a full local scan')
    scan = watch.collect(stage['stations'], include_wiki=include_wiki)
    result = watch.compare_scan(reference, stage, scan, today)
    # The opening inbox tracks its own lifecycle. A known future service day
    # is not a new generic operator delta every day through cutover.
    openings = result.pop('openings')
    code = 1 if result['failed'] else 2 if any(result.values()) or openings else 0
    if args.snapshot:
        watch.require(not result['failed'], 'not saving a partial snapshot')
        candidate = {'schema_version': 1, 'observed': today.isoformat(), 'signals': scan['signals']}
        watch.validate_reference(candidate, today)
        with args.snapshot.open('x', encoding='utf-8') as stream:
            json.dump(candidate, stream, indent=2, sort_keys=True, ensure_ascii=False)
            stream.write('\n')
    return code, {'status': ('no_delta', 'incomplete', 'review_required')[code],
                  'observed': today.isoformat(), 'scope': 'full_local' if include_wiki else 'operators_only',
                  'stations_expected': len(stage['stations']) if include_wiki else 0,
                  'signals_received': len(scan['signals']), 'event': watch.digest(result), **result,
                  'openings': openings}


def affected_stations(result):
    # Only reviewed station IDs can be linked. Never turn a live headline or
    # renamed operator label into an issue mention, URL or workflow output.
    known = {s['name'].casefold(): s['id'] for s in baseline()[0]['stations']}
    names = decode(REFERENCE.read_bytes())['signals']
    ids = {row['station'] for row in result['wiki']}
    for key in result['changes']:
        label = names.get(key, {}).get('name', '').casefold()
        if label in known:
            ids.add(known[label])
    ids.update(key.split(':', 1)[1] for key in result['due'] if key.startswith('provisional_layout:'))
    return sorted(s for s in ids if s in known.values() and re.fullmatch('[a-z0-9-]+', s))


def summary(result, path):
    # No external text in Markdown, annotations, job outputs, or issue bodies.
    scope = ('Operator checks only; SgWiki is collected locally' if result['scope'] == 'operators_only'
             else f"{result['stations_expected']} SgWiki station pages expected")
    lines = ['## Station infrastructure watch',
             f"{result['observed']} SGT: **{result['status']}**. "
             f"{scope}; {result['signals_received']} operator/notice signals received."]
    for row in result['failed']:
        lines.append(f"- Incomplete: `{row['source']}` ({row['error']}). Do not infer a removal.")
    for item in result['wiki']:
        lines.append(f"- `{item['station']}`: [inspect revision {item['from']} → {item['to']}]"
                     f"(https://sgwiki.miraheze.org/index.php?oldid={item['from']}&diff={item['to']})")
    for key, item in result['changes'].items():
        if key.startswith('notice:'):
            url = watch.NEWS[key[7:]][0]
        else:
            line, code = key.split(':')
            url = f'{watch.SBS}?Station={code}&TrainLine={line}'
        lines.append(f"- [{key}]({url}): {', '.join(item['fields'])}")
    lines.extend(f'- Due: `{task}`' for task in result['due'])
    for item in result['openings']:
        lines.append(f"- [{item['source']}]({watch.NEWS[item['source']][0]}): possible passenger opening "
                     f"**{item['day']} SGT**. Full local collection and pre-opening recheck required.")
    for sid in result.get('affected', []):
        lines.append(f'- [{sid}: check indexed walks](https://github.com/Oculis-Navigate/SG-Journey-Data/blob/main/walking-evidence.md#{sid}) if the path changed. An unlisted station needs new evidence.')
    lines.append('Review leads only. See docs/infrastructure-watch.md. No automatic timing or data change.')
    with path.open('a', encoding='utf-8') as stream:
        stream.write('\n'.join(lines)+'\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('validate', help='offline integrity only')
    p = sub.add_parser('guards', help='offline dependencies for timing evidence')
    p.add_argument('--base', help='Git ref; defaults to the working baselines')
    p = sub.add_parser('scan', help='public read-only checks; no DataMall access')
    p.add_argument('--operators-only', action='store_true', help='skip SgWiki (always skipped on GitHub Actions)')
    p.add_argument('--snapshot', type=Path, help='write a NEW candidate monitoring reference after a full local scan')
    p.add_argument('--summary', type=Path, help='append safe Markdown for GitHub Actions')
    p = sub.add_parser('impact', help='compare an immutable Git base with the working baselines or one run')
    p.add_argument('--base', required=True, help='prior reviewed Git commit or ref, not the candidate')
    p.add_argument('--run', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'guards':
            code, result = 0, guards(baseline(args.base))
        elif args.command == 'impact':
            pair, state = from_run(args.run) if args.run else (baseline(), 'working_tree')
            result = impact(baseline(args.base), pair)
            result['input'] = state
            result['required_explanations'] = review_keys(result)
            code = 2 if state == 'review_required' or any(result[k] for k in
                      ('work', 'check_service_bindings', 'source_revisions')) else 0
        else:
            code, result = public(args, datetime.now(ZoneInfo('Asia/Singapore')).date())
            if args.command == 'scan' and code:
                result['affected'] = affected_stations(result)
            if args.command == 'scan' and args.summary:
                summary(result, args.summary)
        print(json.dumps(result, ensure_ascii=True, indent=2, sort_keys=True, allow_nan=False))
        return code
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError,
            subprocess.CalledProcessError) as error:
        print(f'Incomplete: {type(error).__name__}: {str(error)[:200]}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
