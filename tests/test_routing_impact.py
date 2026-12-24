import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import dataset, watch_rail
from sg_rail_station_data.routing_impact import guards, impact, review_keys
from sg_rail_station_data.stage2 import _canonical_digest


def bind(pair):
    pair[1]['stage1_sha256'] = _canonical_digest(pair[0])
    return pair


class RoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pair = watch_rail.baseline()
        for doc in pair:
            row = next(r for r in doc['stations'] if r['id'] == 'macpherson')
            doc['stations'] = [row]
            doc['summary']['station_count'] = 1
            doc['summary']['exit_identity_count'] = len(row['exits'])
        # Preserve the actual release schema. Only later inventories have opening exits.
        if 'reviewed_lta_opening_exit_count' in pair[1]['summary']:
            pair[1]['summary']['reviewed_lta_opening_exit_count'] = 0
        cls.before = bind(pair)

    def setUp(self):
        self.pair = copy.deepcopy(self.before)
        self.station = self.pair[0]['stations'][0]
        self.points = self.pair[1]['stations'][0]

    def test_no_calibration_churn_for_trips_or_poi_only(self):
        self.station['gtfs_matches'][0]['route_ids'].append('new-short-turn')
        self.station['exits'][0]['nearby_landmarks'].append('new shop')
        self.station['platforms'][0]['source_row'] += 1
        self.pair[0]['gtfs']['source_zip_sha256'] = '1' * 64
        self.assertEqual(guards(self.before), guards(bind(self.pair)))
        result = impact(self.before, self.pair)
        self.assertEqual(result['work'], {})
        self.assertEqual(result['check_service_bindings'], {})

    def test_layout_invalidates_both_directions_and_approaches(self):
        self.station['platforms'][0]['level'] = 'B99'
        result = impact(self.before, bind(self.pair))
        task = result['work']['macpherson']
        self.assertEqual(task['layout'], ['platforms'])
        after = task['after']
        a, b = after['platform_stops'][:2]
        self.assertIn([a, b], after['directed_transfer_checks'])
        self.assertIn([b, a], after['directed_transfer_checks'])
        self.assertNotEqual(after['layout_guard'], task['before']['layout_guard'])
        old = guards(self.before)['stations']['macpherson']['approaches']
        new = guards(self.pair)['stations']['macpherson']['approaches']
        self.assertTrue(all(old[e] != new[e] for e in old))
        self.assertEqual(sorted(old), sorted(after['check_both_ways']))

    def test_coordinate_only_is_local_even_under_one_metre_and_keys_bind_values(self):
        pin = self.points['exits'][0]
        pin['coordinates'][0] += .000001
        result = impact(self.before, self.pair)
        key = pin['id']
        row = result['work']['macpherson']
        self.assertLess(row['exits'][key]['metres'], 1)
        self.assertEqual(list(row['after']['check_both_ways']), [key])
        self.assertEqual(row['after']['directed_transfer_checks'], [])
        old = guards(self.before)['stations']['macpherson']
        new = guards(self.pair)['stations']['macpherson']
        self.assertEqual(old['layout'], new['layout'])
        self.assertEqual([e for e in new['approaches'] if old['approaches'][e] != new['approaches'][e]], [key])
        pin['coordinates'][0] += .000001
        self.assertNotEqual(review_keys(result), review_keys(impact(self.before, self.pair)))

    def test_closure_hours_access_and_bus_relocation(self):
        row = self.station['exits'][0]
        row.update(operating_status='source_reported_closed', operating_hours=['restricted'])
        row['accessibility']['status'] = 'not_accessible'
        link = next(m for m in self.station['bus_links'] if row['id'] in m['resolved_exit_ids'])
        link['lta']['Latitude'] += .0003
        task = impact(self.before, bind(self.pair))['work']['macpherson']
        self.assertTrue(task['after']['check_both_ways'][row['id']]['closed'])
        self.assertEqual(task['exits'][row['id']]['fields'],
                         ['accessibility', 'bus_points', 'operating_hours', 'operating_status'])

    def test_changed_heading_is_a_service_review_not_a_new_walk(self):
        self.station['platforms'][0]['heading_verbatim'] = 'Revised terminus'
        result = impact(self.before, bind(self.pair))
        self.assertEqual(result['work'], {})
        self.assertEqual(result['check_service_bindings'], {'macpherson': ['directions']})
        self.assertNotEqual(guards(self.before)['stations']['macpherson']['service'],
                            guards(self.pair)['stations']['macpherson']['service'])

    def test_physical_network_change_is_not_lost_even_without_visible_station_changes(self):
        self.pair[0]['gtfs'].update(network_fingerprint='rail-network-v1:'+'7'*64,
                                    source_zip_sha256='8'*64)
        report = impact(self.before, bind(self.pair))
        self.assertTrue(report['network_changed'])
        self.assertIn('@network', report['work'])

    def test_reject_mixed_incomplete_and_duplicate_evidence(self):
        self.station['platforms'][0]['level'] = 'B99'
        with self.assertRaisesRegex(ValueError, 'different runs'):
            impact(self.before, self.pair)
        bind(self.pair)
        self.pair[1]['status'] = 'failed'
        with self.assertRaises(ValueError):
            impact(self.before, self.pair)
        self.pair[1]['status'] = 'complete'
        self.points['source']['page_id'] += 1
        with self.assertRaisesRegex(ValueError, 'stage mismatch'):
            impact(self.before, self.pair)
        self.points['source']['page_id'] -= 1
        self.points['exits'].append(self.points['exits'][0])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            impact(self.before, self.pair)

    def test_failed_run_is_not_a_removal(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, 'manifest.json').write_text('{"status":"failed"}')
            with self.assertRaisesRegex(ValueError, 'failed or partial'):
                watch_rail.from_run(Path(td))

    def test_notes_require_a_traceable_disposition_and_new_signoff(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ledger = root/'ledger'
            ledger.write_text(json.dumps({'operation': 'approve', 'disposition': 'approved',
                                          'event_id': 'S-007', 'decision_id': 'D-007', 'note': 'fixture'}))
            (root/'findings.json').write_text('[]')
            dataset.write(root/'fixture-map.json', {'decision_id': 'fixture'})
            m = {'version': '2027.01.01.1', 'base': 'test', 'service_date': '2027-01-01',
                 'run_id': 'fixture', 'previous': None, 'findings_sha256': dataset.digest(root/'findings.json')}
            key = 'Routing station (areas) fixture'
            r = {'reviewer': 'fixture', 'summary': 'fixture', 'evidence': 'fixture',
                 'signoffs': ['S-007'], 'explanations': {}}
            # The review fixture has no station additions. Opening checks have
            # their own coverage; malformed baseline bytes must not satisfy a negative case.
            with (patch.object(dataset, 'LEDGER', str(ledger)), patch.object(dataset, 'git', return_value=b''),
                  patch.object(dataset, 'GEOMETRY_RELEASE', str(root/'fixture-map.json')),
                  patch.object(dataset, 'check_opening', return_value=False),
                  patch.object(dataset, 'review_keys', return_value=[key])):
                for text in ['', 'S-007', 'Retest: S-007', 'Retest: reports/ticket S-001']:
                    r['explanations'] = {key: text} if text else {}
                    dataset.write(root/'review.json', r)
                    with self.assertRaises(ValueError):
                        dataset.notes(root, m)
                r['explanations'][key] = 'Retest: eastbound passage; reports/ticket S-007'
                dataset.write(root/'review.json', r)
                self.assertIn('Retest: eastbound passage', dataset.notes(root, m))

    def test_new_release_cannot_omit_routing_review_and_old_format_is_preserved(self):
        self.station['areas'][0]['level'] = 'B99'
        bind(self.pair)
        with (patch.object(dataset, 'changes', return_value=[]),
              patch.object(dataset, 'git', side_effect=[json.dumps(d) for d in self.before]),
              patch.object(dataset, 'load', side_effect=self.pair)):
            self.assertEqual(dataset.review_keys('base', [], '2026.12.17.1'), [])
            keys = dataset.review_keys('base', [], '2026.12.17.2')
            self.assertEqual(keys, review_keys(impact(self.before, self.pair)))
            self.assertTrue(keys[0].startswith('Routing macpherson (areas) '))
