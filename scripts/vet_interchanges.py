"""Vet historical directed walks locally. Output is restricted to private review."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
from itertools import permutations
import json
from pathlib import Path
import sys

from scripts.watch_rail import baseline, decode
from sg_rail_station_data.routing_impact import guards
from sg_rail_station_data.stage2 import _canonical_digest


# Oculis Tools/Research/StationTransferCalibration.py, original platform.csv.
SURVEY_SHA = '6b4b3a4f74e3bdceac137169817aee2714df12d2d7c7c4be7e9a56724ed10558'
ALIASES = {'CE1': 'CC34', 'CE2': 'CC33'}
CROSS_PLATFORM = {'city-hall', 'raffles-place', 'bayfront'}
CONTROLS = {'expo', 'woodlands'}
LINES = {'NS': 'NSL', 'EW': 'EWL', 'CG': 'EWL', 'NE': 'NEL', 'CC': 'CCL',
         'DT': 'DTL', 'TE': 'TEL', 'BP': 'BPLRT', 'ST': 'SKLRT', 'PT': 'PGLRT'}


def survey(raw):
    if sha256(raw).hexdigest() != SURVEY_SHA:
        raise ValueError('survey SHA-256 mismatch')
    rows = csv.reader(io.StringIO(raw.decode('utf-8-sig'), newline=''), strict=True)
    if len(next(rows, [])) != 6:
        raise ValueError('expected six survey columns')
    walks = {}
    for record, (name, _, a, _, b, seconds) in enumerate(rows, 2):
        sid = name.lower().replace(' ', '-')
        a, b = ALIASES.get(a, a), ALIASES.get(b, b)
        key = sid, a, b
        seconds = int(seconds)
        if not all(key) or a == b or key in walks or seconds <= 0:
            raise ValueError(f'invalid or duplicate direction at record {record}')
        walks[key] = record, seconds
    if len(walks) != 72:
        raise ValueError('expected 72 directed walks')
    return walks


def endpoint(station, code, reasons):
    # Child stop prefixes identify a group. Suffixes do not identify physical letters.
    matches = [m for m in station['gtfs_matches']
               if code in m['codes'] or any(s.startswith(code + '_') for s in m['child_stop_ids'])]
    stops = sorted(s for m in matches for s in m['child_stop_ids'] if s.startswith(code + '_'))
    branch = station['id'] == 'tanah-merah' and code == 'CG'
    if not stops or (not branch and code not in {ALIASES.get(c, c) for c in station['codes']}):
        reasons.add('unjoined_code')
    elif len(matches) != 1 or (not branch and code not in matches[0]['codes']):
        reasons.add('ambiguous_binding')
    line = LINES.get(code[:2])
    platforms = [p for p in station['platforms'] if p['line_keys'] == [line]]
    explicit = [p['gtfs_stop_id'] for p in platforms if p.get('gtfs_stop_id')]
    if (not line or not platforms or len(platforms) != len(stops)
            or len({p['level'] for p in platforms}) != 1
            or len(set(explicit)) != len(explicit) or set(explicit) - set(stops)
            or any(not p['level'] or not p['concourse_level_is_unique'] for p in platforms)):
        reasons.add('ambiguous_platforms')
    return stops


def join(station, fingerprints, a, b, reasons):
    sid = station['id']
    if sid in {'tanah-merah', 'jurong-east'}:
        reasons.add('changed_layout_or_islands')
    if sid in CROSS_PLATFORM:
        reasons.add('cross_platform')
    if sid in CONTROLS:
        reasons.add('research_control')
    if (station['layout_coverage']['grouped_source_platform_record_count']
            or any(p['source_group_label'] for p in station['platforms'])):
        reasons.add('grouped_platforms')
    return {
        'layout': fingerprints['layout'], 'service': fingerprints['service'],
        'from_stops': endpoint(station, a, reasons), 'to_stops': endpoint(station, b, reasons),
    }


def changes(previous, report, key, binding, timing):
    old = previous['directions'][key]
    for field in ('network', 'survey_sha256', 'experimental_offset_s'):
        if previous[field] != report[field]:
            yield f'changed_{field}'
    for field, value in binding.items():
        if old['binding'].get(field) != value:
            yield f'changed_{field}'
    if timing is None:
        return  # Already withheld on current evidence. Still show source drift above.
    if old['status'] != 'proposed':
        yield 'previously_flagged'
    elif any(old.get(k) != timing.get(k) for k in ('historical_walk_s', 'experimental_walk_s')):
        yield 'changed_timing'


def unseeded(stations, walks):
    # Group by used GTFS child identity, not planned badges or a parent pin.
    # A new code pair is a review task, not proof of a physical connection.
    for sid, station in sorted(stations.items()):
        groups = {stop.split('_')[0] for match in station['gtfs_matches'] for stop in match['child_stop_ids']}
        for a, b in permutations(sorted(groups), 2):
            if (sid, a, b) not in walks:
                yield f'{sid}/{a}/{b}'


def vet(raw, pair, previous=None, offset=None):
    if offset is not None and offset not in (35, 40, 45, 50):
        raise ValueError('unknown experimental offset')
    walks = survey(raw)
    rail = guards(pair)
    stations = {s['id']: s for s in pair[0]['stations']}
    directions = {}
    report = {
        'kind': 'interchange-review-v1', 'publication_allowed': False,
        'rights': 'Private research only. No production or redistribution rights assumed.',
        'survey_sha256': SURVEY_SHA, 'network': rail['network'], 'service_date': rail['service_date'],
        'stage_sha256': [_canonical_digest(stage) for stage in pair],
        'experimental_offset_s': offset, 'separate_boarding_margin_s': 60,
        'directions': directions, 'unseeded_review': list(unseeded(stations, walks)),
    }
    if previous is not None:
        if (previous['kind'] != report['kind'] or previous['publication_allowed'] is not False
                or previous['directions'].keys() != {'/'.join(k) for k in walks}):
            raise ValueError('incompatible or incomplete previous review')

    for (sid, a, b), (record, seconds) in walks.items():
        key = f'{sid}/{a}/{b}'
        reasons = set()
        binding = {'record': record}
        if sid in stations:
            binding.update(join(stations[sid], rail['stations'][sid], a, b, reasons))
        else:
            reasons.add('unjoined_station')

        timing = {'historical_walk_s': seconds}
        if offset is not None:
            timing['experimental_walk_s'] = seconds + offset
        status = 'withhold' if reasons else 'proposed'
        if previous is not None:
            reasons.update(changes(previous, report, key, binding, None if reasons else timing))
            if reasons and status == 'proposed':
                status = 're_review'

        row = {'binding': binding, 'status': status, 'reasons': sorted(reasons)}
        if status == 'proposed':
            row.update(timing)
        directions[key] = row
    report['counts'] = dict(Counter(r['status'] for r in directions.values()))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path)
    parser.add_argument('--previous', type=Path)
    parser.add_argument('--experimental-offset-s', type=int, choices=(35, 40, 45, 50))
    args = parser.parse_args()
    try:
        previous = decode(args.previous.read_bytes()) if args.previous else None
        if args.previous and not isinstance(previous, dict):
            raise ValueError('expected a previous review object')
        report = vet(args.csv.read_bytes(), baseline(), previous, args.experimental_offset_s)
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, csv.Error, KeyError, TypeError, AttributeError, IndexError) as error:
        sys.exit(f'Invalid review input: {error}')


if __name__ == '__main__':
    main()
