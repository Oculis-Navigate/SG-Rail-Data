"""Check ordered GTFS stop pairs against actual nodes in retained OSM passenger relations."""
from collections import defaultdict
from math import cos, hypot, radians

from .storage import read_json

MATCH_RADIUS_METRES = 250


def line_point(station, line):
    # Older preview networks only carried the parent point. Never reuse a
    # different line's point when the new per-line data is present.
    if 'line_coordinates' not in station:
        return station['coordinates']
    return station['line_coordinates'][line]


def _connected(graph, start, end, stops):
    # Never bridge a gap by distance or take the long way around a loop via
    # another served stop. Crossing lines must share an actual OSM node ID.
    seen = {start}
    pending = [start]
    while pending:
        node = pending.pop()
        for other in graph.get(node, ()):
            if other == end and end != start:
                return True
            if other not in stops and other not in seen:
                seen.add(other)
                pending.append(other)
    return False


def check_continuity(network, manifest, source_dir):
    stations = defaultdict(list)
    for station in network['stations']:
        for line in station['line_ids']:
            stations[line, station['name'].casefold()].append((station['stop_id'], line_point(station, line)))
    wanted = defaultdict(set)
    for p in network['patterns']:
        ids = p['station_stop_ids']
        for a, b in zip(ids, ids[1:]):
            wanted[p['line_id'], a, b].add(p['id'])
    matches = defaultdict(list)
    stop_reviews = []
    for response in manifest['responses']:
        data = read_json(source_dir / response['file'])
        elements = {(v['type'], v['id']): v for v in data['elements']}
        relation = elements['relation', response['relation_id']]
        line = response['line_id']
        stops = []
        graph = defaultdict(set)
        for m in relation['members']:
            if m['type'] == 'node' and m.get('role') in ('stop', 'stop_entry_only', 'stop_exit_only'):
                stops.append(m['ref'])
            if m['type'] != 'way' or m.get('role', '') not in ('', 'forward', 'backward'):
                continue
            way = elements['way', m['ref']]
            tags = way['tags']
            if tags.get('service') in ('yard', 'siding', 'spur', 'crossover', 'depot') or tags.get('access') == 'private':
                continue
            # The claim is physical continuity, not signalling or permission
            # to run. Ordered relation stop members supply the service direction.
            for a, b in zip(way['nodes'], way['nodes'][1:]):
                graph[a].add(b)
                graph[b].add(a)
        mapped = []
        for node in stops:
            v = elements['node', node]
            name = v.get('tags', {}).get('name:en') or v.get('tags', {}).get('name', '')
            name = name.partition(' - ')[0].casefold()
            candidates = [stop_id for stop_id, (lon, lat) in stations[line, name]
                          if 111195 * hypot((lon - v['lon']) * cos(radians(v['lat'])),
                                            lat - v['lat']) <= MATCH_RADIUS_METRES]
            # Another direction can prove every physical pair even when this
            # particular stop was not matched. Keep that finding independently.
            if len(candidates) != 1:
                stop_reviews.append(dict(line_id=line, relation_id=relation['id'], node_id=node,
                                         name=name, candidates=sorted(candidates),
                                         reason='ambiguous_stop' if candidates else 'unmatched_stop'))
            mapped.append(candidates[0] if len(candidates) == 1 else None)
        stop_set = set(stops)
        links = [_connected(graph, a, b, stop_set) for a, b in zip(stops, stops[1:])]
        for i, a in enumerate(mapped):
            for j in range(i + 1, len(mapped)):
                if not links[j - 1] or mapped[j] is None:
                    break
                # Prove physical continuity even for a skip-stop pattern. Do
                # not infer a service direction from an undirected rail graph.
                for start, end, direction in ((a, mapped[j], 'ordered'), (mapped[j], a, 'reverse')):
                    if (line, start, end) in wanted:
                        matches[line, start, end].append(dict(relation_id=relation['id'],
                            direction=direction, stop_hops=j-i, via=mapped[i+1:j] if direction=='ordered' else mapped[i+1:j][::-1]))
    rows = [dict(line_id=k[0], from_stop=k[1], to_stop=k[2], pattern_ids=sorted(patterns),
                 evidence=sorted(matches[k], key=lambda m: (m['stop_hops'], m['direction'], m['relation_id'])), status='connected' if matches[k] else 'review_required')
            for k, patterns in sorted(wanted.items())]
    return dict(schema_version=1, kind='physical_station_pair_continuity', pair_count=len(rows),
                review_count=sum(not row['evidence'] for row in rows), pairs=rows,
                stop_review_count=len(stop_reviews), stop_reviews=stop_reviews, publication_allowed=False)
