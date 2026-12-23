"""Conservative station timing invalidation, independent of timetable frequency."""
from __future__ import annotations

from datetime import date
from itertools import permutations

from .rail_network import LEGACY_BINDINGS, fingerprint_valid
from .stage2 import (_canonical_digest, _distance_metres, _stage1_identity_index,
                     _validate_stage2_comparison_document)


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _network(stage):
    gtfs = stage['gtfs']
    date.fromisoformat(gtfs['service_date'])
    known = LEGACY_BINDINGS.get(gtfs['source_zip_sha256'])
    value = gtfs.get('network_fingerprint', known)
    _require(value and fingerprint_valid(value) and (not known or value == known),
             'Missing or conflicting physical network identity')
    return value


def _index(stage1, stage2):
    # Reuse the release contracts, including scope and coordinate source validation.
    projected, identities = _stage1_identity_index(stage1)
    coordinates = _validate_stage2_comparison_document(stage2, 'routing.stage2')
    _require(stage2['stage1_sha256'] == _canonical_digest(stage1), 'Stages from different runs')
    _require(stage2['status'] == 'complete' and stage2['publication_allowed'] is True
             and not stage2['summary']['unresolved_exit_count'], 'Incomplete coordinate evidence')
    _require(identities.keys() == coordinates.keys(), 'Exit sets differ between stages')
    for doc in (stage1, stage2):
        _require(len(projected) == len(doc['stations']) == doc['summary']['station_count']
                 and len(identities) == doc['summary']['exit_identity_count'], 'Inconsistent coverage')
    for key, expected in identities.items():
        actual = coordinates[key]
        for part, fields in [('station', ('name', 'codes', 'source')), ('exit', ('label', 'scopes'))]:
            _require(all(expected[part][f] == actual[part][f] for f in fields), f'{key}: stage mismatch')
        _require(actual['exit']['coordinate_status'] == 'resolved', f'{key}: unresolved')

    result, seen = {}, set()
    for station in stage1['stations']:
        sid = station['id']
        stops = sorted(p for match in station['gtfs_matches'] for p in match['child_stop_ids'])
        _require(stops and all(isinstance(p, str) and p.strip() for p in stops)
                 and len(stops) == len(set(stops)) and not seen.intersection(stops),
                 f'{sid}: missing or duplicate platform stop')
        seen.update(stops)
        _require(station['exit_inventory_status'] == 'complete' and station['platforms']
                 and station['areas'], f'{sid}: incomplete station')
        # Ignore evidence positions and the trip variants that serve an unchanged stop.
        layout = {
            'platforms': _physical(station['platforms']),
            'areas': _physical(station['areas']),
            'coverage': station['layout_coverage'],
            'platform_stops': stops,
            'codes': sorted(station['codes']),
            'connections': _physical(station['station_connections']),
        }
        service = {
            'bindings': sorted((m['stop_id'], sorted(m['child_stop_ids']), sorted(m['route_names']))
                               for m in station['gtfs_matches']),
            'directions': [{k: p.get(k) for k in ('level', 'label', 'line_keys', 'heading_verbatim',
                                                    'gtfs_stop_id', 'heading_source')}
                           for p in station['platforms']],
        }
        exits = {}
        for row in station['exits']:
            eid = row['id']
            point = coordinates[sid, eid]['exit']
            exits[eid] = {
                **{k: row[k] for k in ('accessibility', 'operating_hours', 'operating_status',
                                      'status_notes', 'alternative_exits', 'destinations')},
                'coordinates': point['coordinates'],
                'bus_stops': sorted(row['bus_stop_codes']),
                'bus_points': sorted((m['bus_stop_code'], m['lta']['Longitude'], m['lta']['Latitude'])
                                     for m in station['bus_links'] if eid in m['resolved_exit_ids']),
            }
        result[sid] = {'id': sid, 'layout': layout, 'service': service, 'exits': exits,
                       'page': [station['source']['page_id'], station['source']['revision_id']]}
    return result


def _physical(value):
    if isinstance(value, list):
        return [_physical(v) for v in value]
    if isinstance(value, dict):
        return {k: _physical(v) for k, v in value.items() if k not in {
            'source_row', 'heading_verbatim', 'heading_source', 'sgwiki_heading_verbatim',
            'gtfs_stop_id', 'provisional', 'service_verbatim', 'evidence',
        }}
    return value


def _diff(a, b):
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k) or (k in a) != (k in b))


def _guards(row):
    # Keep graph binding, physical transfer walk and each exit approach separate.
    layout = _canonical_digest(['layout-v1', row['id'], row['layout']])
    return {
        'layout': layout,
        'service': _canonical_digest(['service-v1', row['id'], row['service']]),
        'approaches': {eid: _canonical_digest(['access-v1', layout, eid, record])
                       for eid, record in row['exits'].items()},
    }


def guards(pair):
    return {'schema_version': 1, 'publication_allowed': False,
            'network': _network(pair[0]), 'service_date': pair[0]['gtfs']['service_date'],
            'stations': {sid: _guards(row) for sid, row in _index(*pair).items()}}


def _scope(row, whole, changes):
    if not row:
        return None
    stops = row['layout']['platform_stops']
    exits = row['exits']
    affected = sorted(exits if whole else changes.keys() & exits.keys())
    # Candidate directions are test identities, NOT an assertion of a walkable link.
    return {
        'layout_guard': _guards(row)['layout'],
        'platform_stops': stops,
        'directed_transfer_checks': list(map(list, permutations(stops, 2))) if whole else [],
        'check_both_ways': {e: {'closed': exits[e]['operating_status'] == 'source_reported_closed',
                                'bus_stops': exits[e]['bus_stops']} for e in affected},
    }


def impact(before, after):
    """Compare two (Stage 1, Stage 2) pairs. Do not infer a closure from a failed run."""
    old, new = _index(*before), _index(*after)
    previous, current = _network(before[0]), _network(after[0])
    report = {'schema_version': 1, 'publication_allowed': False,
              'from_service_date': before[0]['gtfs']['service_date'],
              'to_service_date': after[0]['gtfs']['service_date'],
              'network_changed': previous != current, 'work': {}, 'check_service_bindings': {},
              'source_revisions': {}}
    if previous != current:
        report['work']['@network'] = {'reason': 'check_physical_network', 'from': previous, 'to': current}
    for sid in sorted(old.keys() | new.keys()):
        a, b = old.get(sid), new.get(sid)
        exits, layout = {}, []
        if not a or not b:
            layout = ['station_added' if b else 'station_removed']
        else:
            if a['page'] != b['page']:
                report['source_revisions'][sid] = [a['page'], b['page']]
            service = _diff(a['service'], b['service'])
            if service:
                report['check_service_bindings'][sid] = service
            layout = _diff(a['layout'], b['layout'])
            for eid in sorted(a['exits'].keys() | b['exits'].keys()):
                x, y = a['exits'].get(eid), b['exits'].get(eid)
                if not x or not y:
                    exits[eid] = {'fields': ['added' if y else 'removed']}
                elif fields := _diff(x, y):
                    exits[eid] = {'fields': fields, 'from': {k: x[k] for k in fields},
                                  'to': {k: y[k] for k in fields}}
                    if 'coordinates' in fields:
                        exits[eid]['metres'] = round(_distance_metres(x['coordinates'], y['coordinates']), 2)
        if layout or exits:
            report['work'][sid] = {
                'layout': layout, 'exits': exits,
                'before': _scope(a, bool(layout), exits), 'after': _scope(b, bool(layout), exits),
                # Bind disposition to the values, not just field names or a station ID.
                'change_sha256': _canonical_digest([a, b]),
            }
    return report


def review_keys(report):
    keys = []
    for sid, task in report['work'].items():
        scope = ', '.join(task.get('layout', []) + list(task.get('exits', {}))) or 'network'
        keys.append(f'Routing {sid} ({scope}) {_canonical_digest(task)}')
    return keys
