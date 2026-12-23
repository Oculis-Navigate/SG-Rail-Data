"""Synthetic CSV in memory, with the working Rail baselines as identity evidence."""
from hashlib import sha256
import unittest
from unittest.mock import patch

from scripts import vet_interchanges as tool
from sg_rail_station_data.routing_impact import guards
from sg_rail_station_data.stage2 import _canonical_digest


def sample(*directions):
    rows = ['name,x,from,y,to,seconds']
    rows.extend(f'{name},,{a},,{b},{seconds}' for name, a, b, seconds in directions)
    rows.extend(f'Fictional {n},,XX1,,YY2,101' for n in range(72 - len(directions)))
    return '\n'.join(rows).encode()


FORWARD = 'macpherson/CC10/DT26'
REVERSE = 'macpherson/DT26/CC10'


class InterchangeTests(unittest.TestCase):
    def setUp(self):
        self.raw = sample(('MacPherson', 'CC10', 'DT26', 113), ('MacPherson', 'DT26', 'CC10', 127),
                          ('Marina Bay', 'CE2', 'NS27', 139), ('Bayfront', 'DT16', 'CE1', 141),
                          ('Tanah Merah', 'CG', 'EW4', 143), ('Jurong East', 'NS1', 'EW24', 149),
                          ('Paya Lebar', 'CC9', 'EW8', 151), ('Promenade', 'DT15', 'CC4', 157),
                          ('Expo', 'CG1', 'DT35', 163), ('MacPherson', 'CC1', 'DT26', 167))
        self.enterContext(patch.object(tool, 'SURVEY_SHA', sha256(self.raw).hexdigest()))
        self.pair = tool.baseline()
        self.station = next(s for s in self.pair[0]['stations'] if s['id'] == 'macpherson')

    def review(self, previous=None, offset=None):
        self.pair[1]['stage1_sha256'] = _canonical_digest(self.pair[0])
        return tool.vet(self.raw, self.pair, previous, offset)

    def test_pin_size_duplicates_and_invalid_seconds(self):
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            tool.survey(self.raw + b'\n')
        for raw in (sample(('X', 'CE1', 'DT1', 12), ('X', 'CC34', 'DT1', 13)),
                    sample(('X', 'A', 'B', 0)), self.raw.rsplit(b'\n', 1)[0]):
            with patch.object(tool, 'SURVEY_SHA', sha256(raw).hexdigest()), self.assertRaises(ValueError):
                tool.survey(raw)

    def test_directed_groups_and_optional_experiment(self):
        report = self.review(offset=40)
        self.assertIs(report['publication_allowed'], False)
        self.assertEqual(report['separate_boarding_margin_s'], 60)
        rows = report['directions']
        self.assertEqual(rows[FORWARD]['experimental_walk_s'], 153)
        self.assertEqual(rows[REVERSE]['historical_walk_s'], 127)
        binding = rows[FORWARD]['binding']
        self.assertEqual(binding['from_stops'], ['CC10_A', 'CC10_B'])
        self.assertEqual(binding['to_stops'], rows[REVERSE]['binding']['from_stops'])
        self.assertEqual(binding['layout'], guards(self.pair)['stations']['macpherson']['layout'])
        self.assertEqual(rows['marina-bay/CC33/NS27']['status'], 'proposed')
        self.assertNotIn('experimental_walk_s', self.review()['directions'][FORWARD])

    def test_only_used_stop_groups_raise_new_direction_reviews(self):
        stations = {'site': {'codes': ['AA1', 'BB2', 'CC3'], 'gtfs_matches': [
            {'child_stop_ids': ['AA1_A', 'AA1_B']}, {'child_stop_ids': ['BB2_A']}]}}
        self.assertEqual(list(tool.unseeded(stations, {('site', 'AA1', 'BB2')})), ['site/BB2/AA1'])
        with self.assertRaisesRegex(ValueError, 'offset'):
            self.review(offset=100)

    def test_withhold_without_timings(self):
        rows = self.review(offset=45)['directions']
        for key, reason in {
            'bayfront/DT16/CC34': 'cross_platform', 'jurong-east/NS1/EW24': 'changed_layout_or_islands',
            'tanah-merah/CG/EW4': 'changed_layout_or_islands', 'paya-lebar/CC9/EW8': 'grouped_platforms',
            'promenade/DT15/CC4': 'ambiguous_platforms', 'expo/CG1/DT35': 'research_control',
            'macpherson/CC1/DT26': 'unjoined_code', 'fictional-0/XX1/YY2': 'unjoined_station',
        }.items():
            self.assertIn(reason, rows[key]['reasons'])
            self.assertEqual(rows[key]['status'], 'withhold')
            self.assertNotIn('historical_walk_s', rows[key])
            self.assertNotIn('experimental_walk_s', rows[key])

    def test_local_drift_and_unrelated_churn(self):
        original = self.review()
        self.station['gtfs_matches'][0]['route_ids'].append('new-trip')
        self.station['exits'][0]['nearby_landmarks'].append('new shop')
        self.assertEqual(original['directions'], self.review(original)['directions'])
        self.station['areas'][0]['level'] = 'B99'
        with self.assertRaisesRegex(ValueError, 'different runs'):
            tool.vet(self.raw, self.pair, original)
        changed = self.review(original)
        for key in (FORWARD, REVERSE):
            row = changed['directions'][key]
            self.assertEqual(row['status'], 're_review')
            self.assertEqual(row['reasons'], ['changed_layout'])
            self.assertNotIn('historical_walk_s', row)
        self.assertEqual(changed['directions']['marina-bay/CC33/NS27']['status'], 'proposed')

    def test_service_only_and_new_ambiguity(self):
        original = self.review()
        self.assertEqual(self.review(original), original)
        platform = self.station['platforms'][0]
        platform['heading_verbatim'] = 'changed heading'
        changed = self.review(original)
        self.assertEqual(changed['directions'][FORWARD]['reasons'], ['changed_service'])
        self.assertEqual(self.review(changed)['directions'][FORWARD]['status'], 're_review')
        platform['level'] = 'B99'
        row = self.review(original)['directions'][FORWARD]
        self.assertEqual(row['status'], 'withhold')
        self.assertIn('changed_layout', row['reasons'])
        self.assertIn('ambiguous_platforms', row['reasons'])

    def test_stale_network_survey_or_missing_direction(self):
        old = self.review()
        old['network'] = 'rail-network-v1:' + '0' * 64
        old['survey_sha256'] = '1' * 64
        row = self.review(old)['directions'][FORWARD]
        self.assertEqual(row['reasons'], ['changed_network', 'changed_survey_sha256'])
        self.assertEqual(row['status'], 're_review')
        del old['directions'][REVERSE]
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.review(old)
