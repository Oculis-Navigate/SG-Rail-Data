from copy import deepcopy
import json
from pathlib import Path
import unittest

from sg_rail_station_data.contracts import ContractError
from sg_rail_station_data.platform_headings import apply_headings, validate_headings


class PlatformHeadingTests(unittest.TestCase):
    def setUp(self):
        self.gtfs = {'service_date': '2026-12-26', 'source_zip_sha256': '1' * 64,
                     'network_fingerprint': 'rail-network-v1:' + '2' * 64}
        self.rule = {'station_id': 'example', 'codes': ['CC1', 'DT2'], 'page_id': 1, 'revision_id': 2,
                     'source_row': 3, 'level': 'B2', 'line_keys': [], 'label': 'D',
                     'from_heading': 'D Platform Alighting only', 'to_heading': 'Provisional: Towards New End'}
        self.batch = {'service_date': '2026-12-26', 'schedule_sha256': '1' * 64,
                      'network_fingerprint': self.gtfs['network_fingerprint'], 'rows': {'DT2_B': self.rule}}
        self.platform = {'source_row': 3, 'level': 'B2', 'line_keys': [], 'label': 'D',
                         'heading_verbatim': self.rule['from_heading'], 'source_group_label': None}
        self.station = {'id': 'example', 'codes': ['CC1', 'DT2'], 'source': {'page_id': 1, 'revision_id': 2},
                        'gtfs_matches': [{'child_stop_ids': ['CC1_B', 'DT2_B']}], 'platforms': [self.platform]}

    def test_pins_actual_platform_not_stop_suffix_and_keeps_literal_heading(self):
        prior = deepcopy(self.station)
        apply_headings([self.station], dict(self.gtfs, service_date='2026-12-25'), validate_headings(self.batch))
        self.assertEqual(self.station, prior)
        apply_headings([self.station], self.gtfs, self.batch)
        self.assertEqual(self.platform['sgwiki_heading_verbatim'], self.rule['from_heading'])
        self.assertEqual(self.platform['heading_verbatim'], self.rule['to_heading'])
        self.assertTrue(self.platform['provisional'])
        self.assertEqual((self.platform['gtfs_stop_id'], self.platform['label']), ('DT2_B', 'D'))
        self.assertEqual(self.platform['line_keys'], [])
        with self.assertRaises(ContractError):
            apply_headings([self.station], self.gtfs, self.batch)

    def test_reject_unpinned_timetable_page_row_or_stop(self):
        for field, value in [('source_zip_sha256', '2' * 64), ('network_fingerprint', None),
                             ('service_date', '2026-12-27')]:
            with self.subTest(field=field), self.assertRaises(ContractError):
                apply_headings([self.station], {**self.gtfs, field: value}, self.batch)
        for field, value in [('revision_id', 3), ('page_id', 3), ('station_id', 'other'), ('codes', ['DT2']),
                             ('level', 'L1'), ('line_keys', ['DTL']), ('label', 'B'), ('source_row', 1),
                             ('from_heading', 'different')]:
            batch = deepcopy(self.batch)
            batch['rows']['DT2_B'][field] = value
            with self.subTest(field=field), self.assertRaises(ContractError):
                apply_headings([self.station], self.gtfs, batch)
        for platforms in ([], [self.platform] * 2, [dict(self.platform, source_group_label='C/D')]):
            with self.assertRaises(ContractError):
                apply_headings([dict(self.station, platforms=platforms)], self.gtfs, self.batch)
        self.station['gtfs_matches'] = []
        with self.assertRaises(ContractError):
            apply_headings([self.station], self.gtfs, self.batch)

    def test_bad_review_shape_does_not_load(self):
        for field, value in [('to_heading', 'Confirmed'), ('page_id', True), ('codes', ['CC1']), ('extra', 'x')]:
            batch = deepcopy(self.batch)
            batch['rows']['DT2_B'][field] = value
            with self.subTest(field=field), self.assertRaises(ContractError):
                validate_headings(batch)
        for field, value in [('service_date', '20261226'), ('schedule_sha256', ''), ('rows', {})]:
            with self.subTest(field=field), self.assertRaises(ContractError):
                validate_headings({**self.batch, field: value})

    def test_opening_proposal_matches_pre_opening_sources_and_declares_exceptions(self):
        root = Path(__file__).resolve().parents[1]
        evidence = json.loads((root / 'audit/evidence/2026-12-18-heading-proposal.json').read_bytes())
        self.assertFalse(evidence['publication_allowed'])
        rows = evidence['headings']
        self.assertEqual(len(rows), 64)
        self.assertEqual((rows['DT35_B']['label'], rows['TE29_A']['label'], rows['DT16_B']['label']),
                         ('D', 'A', 'A'))
        for stop, row in rows.items():
            self.assertEqual(row['label'], row['platform_code'])
            days = row['calls_by_service_and_final_stop'].values()
            self.assertEqual(len(days), 3)
            if stop in ('DT1_A', 'TE1_B'):
                self.assertTrue(all(set(day) == {'last_call'} for day in days))
                self.assertIn('Check displays', row['to_heading'])
            else:
                terminal = 'DT37_B' if stop.startswith('DT') else 'TE31_A'
                self.assertTrue(all(day.get(terminal, 0) > 0 for day in days))
                self.assertIn('Sungei Bedok', row['to_heading'])
