import copy
from dataclasses import replace
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sg_rail_station_data.contracts import ContractError
from sg_rail_station_data.opening_exits import NETWORK, opening_features, validate_opening_exits
from sg_rail_station_data.sources.lta_bus_stops import BusStop
from sg_rail_station_data.sources.sgwiki_parser import api_url, page_url, parse_response
from sg_rail_station_data.stage1 import load_reviewed_decisions
from sg_rail_station_data.stage1_semantics import build_full_stage1
from sg_rail_station_data.stage2 import build_stage2, compare_stage2
from sg_rail_station_data.station_catalog import StationCatalog, load_station_catalog, station_slug
from tests.helpers import gtfs_inventory, source_record, write_test_project
from tests.test_stage2 import kartographer, review_inputs, stage1


ROOT = Path(__file__).resolve().parents[1]
DAY = date(2026, 12, 26)


class OpeningExitTests(unittest.TestCase):
    def setUp(self):
        full = load_station_catalog(ROOT / 'config/stations.json', expected_count=187)
        self.catalog = StationCatalog(full.path, tuple(s for s in full.stations if s.opening_exits))
        self.assertEqual([s.name for s in self.catalog.stations], ['Bedok South', 'Sungei Bedok', 'Xilin'])
        self.evidence = json.loads((ROOT / 'audit/evidence/2026-12-18-opening-exits.json').read_bytes())
        self.gtfs = gtfs_inventory()
        self.gtfs.update(service_date=DAY.isoformat(), active_station_count=3, stations=[],
                         source_zip_sha256=self.evidence['gtfs']['sha256'],
                         network_fingerprint=self.evidence['gtfs']['network_fingerprint'])
        self.snapshot = {'schema_version': 1, 'kind': 'sgwiki_station_snapshot', 'stations': []}
        for station in self.catalog.stations:
            ref = station.opening_exits
            title = station.sgwiki_title
            self.gtfs['stations'].append({
                'stop_id': station.codes[0], 'stop_code': station.codes[0], 'name': station.name,
                'codes': list(station.codes), 'route_ids': list(station.codes),
                'route_names': [c[:2] for c in station.codes],
                'child_stop_ids': [f'{c}_{k}' for c in station.codes for k in 'AB'],
            })
            self.snapshot['stations'].append({
                'name': station.name, 'codes': list(station.codes), 'sgwiki_title': title,
                # The retained collection predates the provisional layout decision.
                'catalog_status': 'operator_addition_requires_review',
                'source': {'status': 'unavailable', 'title': title, 'redirects': [],
                           'url': page_url('sgwiki', title), 'api_url': api_url('sgwiki', title),
                           'revision_url': f"https://sgwiki.miraheze.org/index.php?oldid={ref['revision_id']}",
                           **{k: ref[k] for k in ('page_id', 'revision_id', 'rendered_sha256')}},
            })

    def build(self):
        with TemporaryDirectory() as tmp:
            cfg = write_test_project(Path(tmp))
            # Keep a regular station so the mandatory bus source is exercised too.
            example = load_station_catalog(cfg.paths.station_catalog, expected_count=1)
            catalog = StationCatalog(self.catalog.path, self.catalog.stations + example.stations)
            snapshot = dict(self.snapshot, stations=self.snapshot['stations'] + [source_record()])
            gtfs = dict(self.gtfs, active_station_count=4,
                        stations=self.gtfs['stations'] + gtfs_inventory()['stations'])
            return build_full_stage1(
                sgwiki_snapshot=snapshot, gtfs_inventory=gtfs,
                bus_stops=(BusStop('99999', 'Test Road', 'Example Station Exit A', 1.3, 103.8),),
                catalog=catalog, decisions=load_reviewed_decisions(cfg.paths.stage1_reviewed_decisions),
            )

    def test_location_evidence_and_open_review_survive_stage1(self):
        self.assertEqual(opening_features(self.catalog.for_service_date(date(2026, 12, 25))), [])
        self.assertEqual(len(opening_features(self.catalog.for_service_date(DAY))), 11)
        # Retain the original nine findings when only exits are configured.
        self.catalog = replace(self.catalog, stations=tuple(
            replace(s, catalog_status='operator_addition_requires_review', provisional_layout=None)
            for s in self.catalog.stations
        ))
        result = self.build()
        self.assertFalse(result.dataset['publication_allowed'])
        self.assertEqual(result.dataset['summary']['exit_identity_count'], 11 + 1)
        self.assertEqual({r['reason']: r['station_count'] for r in result.reviews['groups']}, {
            'no_platform_records': 3, 'no_concourse_record': 3, 'operator_addition_requires_review': 3,
        })
        for s, evidence in zip(result.dataset['stations'][:-1], self.evidence['stations'], strict=True):
            self.assertEqual(s['id'], evidence['station_id'])
            self.assertFalse(s['bus_links'] or s['platforms'] or s['areas'])
            contract, = s['source']['contracts_applied']
            self.assertEqual(contract['guide_sha256'], evidence['guide']['sha256'])
            self.assertEqual(contract['exit_sha256'], self.evidence['lta']['sha256'])
            for item, row in zip(s['exits'], evidence['matches'], strict=True):
                self.assertEqual(item['id'], row['exit_id'])
                self.assertEqual(item['destinations'], [row['location']])
                self.assertEqual(item['source_rows'], [])
                self.assertEqual(item['accessibility']['status'], 'not_classified')
                self.assertEqual(item['operating_status'], 'not_stated')
        with self.assertRaisesRegex(ContractError, 'Stage 1 must be complete'):
            build_stage2(result.dataset, kartographer(), *review_inputs(), opening_catalog=self.catalog)

    def test_provisional_floors_match_reviewed_stop_codes_and_concourses(self):
        data = self.build().dataset
        self.assertEqual(data['status'], 'complete')
        self.assertNotIn('provisional', data['stations'][-1]['layout_coverage'])
        expected = {
            'bedok-south': [('L1', 'street_level'), ('B1', 'concourse'), ('B2', 'other')],
            'sungei-bedok': [('L1', 'street_level'), ('B1', 'concourse'), ('B2', 'other'), ('B3', 'other')],
            'xilin': [('L1', 'street_level'), ('B1', 'underpass'), ('B2', 'concourse'), ('B3', 'other')],
        }
        evidence = json.loads((ROOT / 'audit/evidence/2026-12-18-provisional-layouts.json').read_bytes())
        remaining = set(evidence['scheduled_stops'])
        for s in data['stations'][:-1]:
            self.assertEqual(s['catalog_status'], 'provisional_opening')
            self.assertTrue(s['layout_coverage']['provisional'])
            self.assertEqual(s['layout_coverage']['explicit_exit_to_level_relationships'], 0)
            self.assertFalse(s['bus_links'] or s['station_connections'])
            exits, layout = s['source']['contracts_applied']
            self.assertEqual(exits['sgwiki_layout'], 'unavailable')
            self.assertEqual(layout['kind'], 'provisional_opening_layout')
            self.assertEqual(layout['schedule_sha256'], evidence['gtfs']['sha256'])
            self.assertEqual([(a['level'], a['kinds'][0]) for a in s['areas']], expected[s['id']])
            for i, area in enumerate(s['areas'], 1):
                self.assertEqual(area['source_row'], i)
                self.assertTrue(area['provisional'])
                self.assertIn('(provisional)', area['area_verbatim'])
            for platform in s['platforms']:
                stop_id = platform['gtfs_stop_id']
                remaining.remove(stop_id)
                ref = evidence['scheduled_stops'][stop_id]
                self.assertEqual(platform['label'], ref['stop']['platform_code'])
                self.assertEqual(platform['line_keys'], ['TEL' if stop_id.startswith('TE') else 'DTL'])
                self.assertEqual(platform['level'], 'B3' if stop_id.startswith('DT') else 'B2')
                self.assertEqual(platform['concourse_levels'], ['B2' if s['id'] == 'xilin' else 'B1'])
                self.assertTrue(platform['provisional'])
                heading = platform['heading_verbatim']
                self.assertTrue(heading.startswith('Provisional:'))
                if ref['next_stop']:
                    self.assertIn(next(iter(ref['next_stop'])), heading)
                else:
                    self.assertIn('Check displays', heading)
                    self.assertNotIn('alighting only', heading.lower())
        self.assertFalse(remaining)

    def test_provisional_rows_require_the_reviewed_schedule_and_all_active_stops(self):
        self.gtfs['source_zip_sha256'] = 'a' * 64
        with self.assertRaisesRegex(ContractError, 'platform timetable changed'):
            self.build()
        self.gtfs['source_zip_sha256'] = self.evidence['gtfs']['sha256']
        self.gtfs['stations'][1]['child_stop_ids'].remove('TE31_A')
        with self.assertRaisesRegex(ContractError, 'active GTFS stops'):
            self.build()

    def test_estimate_cannot_be_promoted_or_changed_silently(self):
        registry = json.loads(self.catalog.path.read_bytes())
        xilin = next(r for r in registry['stations'] if r['name'] == 'Xilin')
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'stations.json'
            for edit in ('status', 'floor', 'heading', 'guard'):
                with self.subTest(edit=edit):
                    original = copy.deepcopy(xilin)
                    if edit == 'status':
                        xilin['catalog_status'] = 'v1_baseline'
                    elif edit == 'floor':
                        xilin['provisional_layout'][-1]['level'] = 'B2'
                    elif edit == 'heading':
                        xilin['provisional_layout'][-1]['platforms'][0]['heading'] = 'Verified'
                    else:
                        del xilin['opening_exits']
                    path.write_text(json.dumps(registry))
                    with self.assertRaisesRegex(ContractError, 'provisional layout'):
                        load_station_catalog(path, expected_count=187)
                    xilin.update(original)

    def test_changed_page_or_timetable_does_not_inherit_review(self):
        page = self.snapshot['stations'][0]['source']
        for key in ('revision_id', 'rendered_sha256', 'title', 'status'):
            with self.subTest(key=key):
                original = page[key]
                page[key] = 'changed'
                with self.assertRaisesRegex(ContractError, 'snapshot changed'):
                    self.build()
                page[key] = original
        self.gtfs['service_date'] = '2026-12-25'
        with self.assertRaisesRegex(ContractError, 'service date'):
            self.build()
        self.gtfs.update(service_date=DAY.isoformat(), network_fingerprint='rail-network-v1:' + 'a' * 64)
        with self.assertRaisesRegex(ContractError, 'network changed'):
            self.build()

    def test_stub_parser_is_exact_and_opt_in(self):
        station = self.catalog.stations[-1]
        body = '<div>Test stub</div>'
        guard = {**station.opening_exits, 'rendered_sha256': sha256(body.encode()).hexdigest()}
        raw = {'parse': {'title': station.sgwiki_title, 'text': body, 'pageid': guard['page_id'],
                         'revid': guard['revision_id']}}
        def parse(ref):
            return parse_response(json.dumps(raw).encode(), {'name': station.name, 'codes': list(station.codes)},
                                  source='sgwiki', opening_exits=ref)
        self.assertEqual(parse(guard)[0]['status'], 'unavailable')
        with self.assertRaises(ContractError):
            parse(None)
        raw['parse']['text'] += '<table></table>'
        with self.assertRaisesRegex(ContractError, 'opening page changed'):
            parse(guard)

    def test_rejects_a_moved_pin_different_number_missing_exit_or_early_date(self):
        station = self.catalog.stations[-1]
        for key, value in [('coordinates', [103.9, 1.3]), ('label', '7'), ('location', 'Test')]:
            ref = copy.deepcopy(station.opening_exits)
            ref['exits'][0][key] = value
            with self.assertRaises(ContractError):
                validate_opening_exits(ref, 'xilin', station.codes, DAY)
        ref = copy.deepcopy(station.opening_exits)
        ref['exits'].pop()
        with self.assertRaises(ContractError):
            validate_opening_exits(ref, 'xilin', station.codes, DAY)
        with self.assertRaises(ContractError):
            validate_opening_exits(station.opening_exits, 'xilin', station.codes, date(2026, 12, 25))

    def test_stage2_resolver_against_exact_evidence_using_complete_fixture(self):
        # Independent complete fixture, never a promotion of pending Stage 1 output.
        doc = stage1()
        doc.update(gtfs={'service_date': DAY.isoformat(), 'network_fingerprint': NETWORK}, stations=[])
        expected = {}
        for station, evidence in zip(self.catalog.stations, self.evidence['stations'], strict=True):
            ids = [r['exit_id'] for r in evidence['matches']]
            fixture = stage1(revision_id=evidence['sgwiki']['revision_id'], exit_ids=ids)['stations'][0]
            fixture.update(id=station_slug(station.name), name=station.name, codes=list(station.codes))
            fixture['source']['page_id'] = evidence['sgwiki']['page_id']
            doc['stations'].append(fixture)
            for row in evidence['matches']:
                expected[f"{fixture['id']}/{row['exit_id']}"] = row
        def resolve():
            return build_stage2(doc, kartographer(), *review_inputs(), opening_catalog=self.catalog)
        result = resolve()
        self.assertEqual(result.dataset['summary']['reviewed_lta_opening_exit_count'], 11)
        self.assertEqual(result.dataset['summary']['resolved_exit_count'], 11)
        self.assertEqual(compare_stage2(result.dataset, result.dataset)['count'], 0)
        self.assertEqual(len({tuple(f['geometry']['coordinates']) for f in result.geojson['features']}), 11)
        for feature in result.geojson['features']:
            ref = expected.pop(feature['id'])
            pin = feature['properties']['coordinate_source']
            self.assertEqual(pin['object_id'], ref['lta_properties']['OBJECTID'])
            self.assertEqual(pin['index'], ref['lta_index'])
            self.assertEqual(pin['gtfs_id'], ref['gtfs']['stop_id'])
            self.assertEqual(feature['geometry']['coordinates'], ref['coordinates'])
            x, y = ref['coordinates']
            self.assertLess(111195 * math.hypot(x - float(ref['gtfs']['stop_lon']),
                                               y - float(ref['gtfs']['stop_lat'])), .01)
        self.assertFalse(expected)
        doc['stations'][0]['source']['revision_id'] += 1
        self.assertFalse(resolve().dataset['publication_allowed'])
        doc['gtfs']['service_date'] = '2026-12-25'
        with self.assertRaisesRegex(ContractError, 'service window'):
            resolve()
