from copy import deepcopy
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from bs4 import BeautifulSoup

from scripts.dataset import SOURCES, check_exit_review_approvals, finding_history
from scripts.review_landmarks import check_triage, worklist
from sg_rail_station_data.contracts import ContractError
from sg_rail_station_data.landmarks import split_cell, validate_reviews
from sg_rail_station_data.pipeline import run_pipeline
from sg_rail_station_data.sources.sgwiki_parser import html_inventory, landmark_cell
from sg_rail_station_data.stage1 import load_reviewed_decisions
from sg_rail_station_data.stage1_semantics import build_full_stage1
from sg_rail_station_data.station_catalog import load_station_catalog
from tests.helpers import SERVICE_DATE, gtfs_inventory, sgwiki_snapshot, write_replay_bundle, write_test_project
from tests.test_stage1_semantics import BUS_STOPS


def cell(content):
    td = BeautifulSoup(f'<td>{content}</td>', 'html.parser').td
    return landmark_cell(td, 1, 'nearby point of interest')


class TokenizationTests(unittest.TestCase):
    def test_header_selects_middle_not_last_column_and_keeps_linked_commas(self):
        html = '''<h2>Exits</h2><table><tr><th>Exit</th><th>Nearby Points of Interest</th>
        <th>Location</th></tr><tr><td>A</td><td><a href="/wiki/Hall">Hall, <b>West</b></a>,
        <a href="/wiki/School">St John's</a></td><td>Taxi</td></tr></table>'''
        entry, = html_inventory(html, {'codes': ['NS99']})['entries']
        self.assertEqual(split_cell(entry['landmark_cell']), (['Hall, West', "St John's"], []))
        with self.assertRaisesRegex(ContractError, 'Ambiguous'):
            html_inventory(html.replace('Location', 'Nearby Point of Interest'), {'codes': ['NS99']})
        entry, = html_inventory(html.replace('Nearby Points of Interest', 'Wheelchair Access'),
                                {'codes': ['NS99']})['entries']
        self.assertNotIn('landmark_cell', entry)

    def test_nested_commas_quotes_and_possessives(self):
        names = ['SGH (A, B (C, D))', '“Bank, East”', '"Hall, A"', "'St John's, West'",
                 'Girls’ School', 'St. Andrew’s', "S'pore", 'North [A, B]']
        self.assertEqual(split_cell(cell(', '.join(names))), (names, []))
        self.assertEqual(split_cell(cell('  ')), ([], []))

    def test_malformed_and_unexpected_input_is_not_silent(self):
        for text, issue in [('A, , B', 'empty_entry'), ('A, <img src="skytrain">', 'unexpected_tag:img'),
                            ('A (B, C', 'unclosed_delimiter'), ('A)', 'unmatched_delimiter'),
                            ('“A,B', 'unclosed_delimiter'), ('A; B', 'unexpected_separator'),
                            ('<a>A</a><a>B</a>', 'adjacent_links'), ('A, A', 'duplicate_name'),
                            ('<a href="/wiki/A">A</a> & B', 'linked_conjunction'),
                            ('<span class="hidden">Test</span>', 'unexpected_tag:span')]:
            with self.subTest(text=text):
                self.assertIn(issue, split_cell(cell(text))[1])


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        config = self.config = write_test_project(self.root)
        self.catalog = load_station_catalog(config.paths.station_catalog, expected_count=1)
        self.decisions = load_reviewed_decisions(config.paths.stage1_reviewed_decisions)
        self.snapshot = sgwiki_snapshot()
        self.baseline = self.build().dataset
        self.source = self.snapshot['stations'][0]['source']
        self.entry = self.source['entries'][0]
        self.entry['row_verbatim'].append('Hall, East')
        self.entry['landmark_cell'] = cell('Hall, East')
        self.key = 'example/MRT:A'

    def build(self, rules=None):
        return build_full_stage1(sgwiki_snapshot=self.snapshot, gtfs_inventory=gtfs_inventory(),
                                 bus_stops=BUS_STOPS, catalog=self.catalog,
                                 decisions=replace(self.decisions, landmark_reviews=validate_reviews(rules or {})))

    def draft(self, rules=None):
        return worklist(self.snapshot['stations'], self.baseline,
                        replace(self.decisions, landmark_reviews=rules or {}))

    def test_merge_is_exact_scoped_and_does_not_change_source_or_destination(self):
        draft = self.draft()
        self.assertFalse(draft['publication_allowed'])
        self.assertEqual(draft['items'][self.key]['names'], ['Hall', 'East'])
        self.assertFalse(self.build().dataset['publication_allowed'])
        rules = {self.key: {'action': 'merge', 'guard': draft['items'][self.key]['guard'],
                            'names': ['Hall, East'], 'evidence': ['fixture']}}
        self.source['revision_id'] += 1
        self.entry['row'] += 1
        before = deepcopy(self.snapshot)
        reviewed = self.build(rules).dataset
        self.assertTrue(reviewed['publication_allowed'])
        self.assertEqual(self.snapshot, before)
        exit_row, = reviewed['stations'][0]['exits']
        self.assertEqual(exit_row['nearby_landmarks'], ['Hall, East'])
        self.assertEqual(exit_row['destinations'], ['Test Landmark'])
        self.assertEqual(self.draft(rules)['unchanged'], [self.key])
        self.entry['landmark_cell'] = cell('<a href="/x">Hall, East</a>')
        changed = self.build(rules)
        self.assertEqual(changed.reviews['groups'][0]['reason'], 'landmark_changed')
        self.assertEqual(changed.dataset['stations'][0]['exits'][0]['nearby_landmarks'], [])
        self.assertEqual(self.draft(rules)['items'][self.key]['previous'], rules[self.key])
        self.entry['landmark_cell'] = cell('')
        self.entry['row_verbatim'][1] = ''
        self.assertEqual(self.build(rules).reviews['groups'][0]['reason'], 'landmark_removed')
        self.assertIn('review_retirement', self.draft(rules)['items'][self.key]['issues'])
        orphan = {'example/LRT:A': rules[self.key]}
        self.assertEqual(self.build(orphan).reviews['groups'][0]['reason'], 'landmark_exit_removed')

    def test_flagged_cell_needs_exception_and_guard_validates_against_literal_text(self):
        self.entry['landmark_cell'] = cell('Hall, <img src="x">')
        self.entry['row_verbatim'][1] = 'Hall,'
        item = self.draft()['items'][self.key]
        rules = {self.key: {'action': 'accept', 'names': item['names'], 'guard': item['guard'], 'evidence': ['fixture']}}
        self.assertEqual(self.build(rules).reviews['groups'][0]['reason'], 'landmark_acceptance_mismatch')
        rules[self.key].update(action='exclude', names=[])
        self.assertTrue(self.build(rules).dataset['publication_allowed'])
        self.entry['row_verbatim'][1] = 'Something different'
        with self.assertRaisesRegex(ContractError, 'differs from source row'):
            self.build(rules)

    def test_unresolved_review_defers_coordinates_then_stage2_accepts_enriched_stage1(self):
        bundle = write_replay_bundle(self.root / 'bundle')
        (bundle / 'sources/sgwiki/snapshot.json').write_text(json.dumps(self.snapshot))
        def run(name):
            return run_pipeline(config=self.config, service_date=date.fromisoformat(SERVICE_DATE),
                                replay_sources=bundle, runs_root=self.root / 'runs', run_id=name)
        result = run('pending')
        self.assertEqual(result.exit_code, 2)
        self.assertEqual(json.loads(result.manifest_path.read_text())['stages']['stage2']['status'], 'deferred')
        path = self.config.paths.stage1_reviewed_decisions
        document = json.loads(path.read_text())
        document['landmark_reviews'] = {self.key: {
            'action': 'merge', 'guard': self.draft()['items'][self.key]['guard'],
            'names': ['Hall, East'], 'evidence': ['fixture'],
        }}
        path.write_text(json.dumps(document))
        output = run('reviewed').run_directory
        def first_exit(stage):
            return json.loads((output / stage / 'stations.json').read_text())['stations'][0]['exits'][0]
        self.assertEqual(first_exit('stage1')['nearby_landmarks'], ['Hall, East'])
        self.assertEqual(first_exit('stage1')['destinations'], ['Test Landmark'])
        self.assertEqual(first_exit('stage2')['coordinate_status'], 'resolved')
        self.assertNotIn('nearby_landmarks', first_exit('stage2'))

    def test_triage_requires_complete_non_overlapping_coverage_and_unmodified_accepts(self):
        draft = dict(self.draft(), snapshot_sha256='a' * 64)
        item = draft['items'][self.key]
        record = {'action': 'accept', 'guard': item['guard'], 'names': item['names'], 'evidence': [item['source']]}
        triage = {'publication_allowed': False, 'kind': 'landmark_first_pass', 'snapshot_sha256': 'a' * 64,
                  'proposals': {self.key: record}, 'unresolved': {}, 'already_covered': [], 'notes': {}}
        check_triage(draft, triage)
        for bad in (dict(triage, unresolved={self.key: record}), dict(triage, proposals={}),
                    dict(triage, snapshot_sha256='b' * 64), dict(triage, publication_allowed=True),
                    dict(triage, proposals={self.key: dict(record, names=['Other'])})):
            with self.assertRaises(ContractError):
                check_triage(draft, bad)

    def test_audit_gate_requires_this_batch_not_an_unrelated_approval(self):
        config_path = 'config/stage1-reviewed-decisions.json'
        config = {'landmark_reviews': {'some': 'rule'}}
        decision = {'targets': [{'path': config_path, 'pointer': '', 'after': config}]}
        ledger = self.root / 'ledger.jsonl'
        ledger.write_text(json.dumps({'operation': 'propose', 'decision_id': 'D-999', 'decision_path': 'fixture'}))
        with patch('scripts.dataset.LEDGER', ledger), patch('scripts.dataset.load',
                side_effect=lambda path: config if path == config_path else decision):
            with self.assertRaisesRegex(ValueError, 'exact audit approval'):
                check_exit_review_approvals({'effective_states': {'approved': ['D-001']}})
            status = {'effective_states': {'approved': ['D-999']}}
            check_exit_review_approvals(status)
            decision['targets'][0].update(pointer='/landmark_reviews', after={'some': 'other'})
            with self.assertRaisesRegex(ValueError, 'exact audit approval'):
                check_exit_review_approvals(status)
            decision['targets'][0]['after'] = config['landmark_reviews']
            config['lift_access_reviews'] = {'one': 'exit'}
            with self.assertRaisesRegex(ValueError, 'lift_access_reviews'):
                check_exit_review_approvals(status)
            decision['targets'].append({'path': config_path, 'pointer': '/lift_access_reviews',
                                        'after': deepcopy(config['lift_access_reviews'])})
            check_exit_review_approvals(status)
            config['destination_reviews'] = {'example/MRT:A': 'correction'}
            with self.assertRaisesRegex(ValueError, 'destination_reviews'):
                check_exit_review_approvals(status)
            decision['targets'].append({'path': config_path, 'pointer': '/destination_reviews',
                                        'after': deepcopy(config['destination_reviews'])})
            check_exit_review_approvals(status)
            config['platform_heading_reviews'] = {'rows': {'DT35_B': 'provisional'}}
            with self.assertRaisesRegex(ValueError, 'platform_heading_reviews'):
                check_exit_review_approvals(status)
            decision['targets'].append({'path': config_path, 'pointer': '/platform_heading_reviews',
                                        'after': deepcopy(config['platform_heading_reviews'])})
            check_exit_review_approvals(status)
            config['lift_access_reviews']['one'] = 'changed'
            with self.assertRaisesRegex(ValueError, 'lift_access_reviews'):
                check_exit_review_approvals(status)

    def test_original_failed_and_deferred_runs_survive_a_clean_replay(self):
        with TemporaryDirectory() as tmp:
            def run(name, states, changed=False):
                path = Path(tmp) / name
                path.mkdir()
                stages = dict(zip(('collection', 'stage1', 'stage2'), states, strict=True))
                manifest = {'run_id': name, 'pipeline_mode': 'full', 'configuration': {'service_date': '2026-12-15'},
                            'stages': {s: {'status': v} for s, v in stages.items()}, 'status': states[1],
                            'failure': {'type': 'ContractError', 'message': 'local-only detail'}}
                if 'failed' in states:
                    manifest['status'] = 'failed'
                (path / 'manifest.json').write_text(json.dumps(manifest))
                for source in SOURCES[:-1] if states[0] == 'failed' else SOURCES:
                    file = path / 'sources' / source
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text(str(changed))
                for stage in ('stage1', 'stage2'):
                    if stages[stage] not in {'complete', 'review_required'}:
                        continue
                    (path / stage).mkdir()
                    (path / stage / 'changes.json').write_text('{"items": []}')
                    groups = [] if stages[stage] == 'complete' else [{'reason': 'landmark_pending', 'findings': [{'x': 1}]}]
                    (path / stage / 'reviews.json').write_text(json.dumps({'groups': groups}))
                return path
            run('first', ['failed', 'pending', 'pending'])
            live = run('live', ['complete', 'failed', 'pending'])
            run('middle', ['complete', 'review_required', 'deferred'])
            run('retry', ['complete', 'review_required', 'deferred'])
            unrelated = run('other', ['complete', 'review_required', 'deferred'], changed=True)
            final = run('final', ['complete'] * 3)
            ids, rows = finding_history(live, final)
            self.assertEqual(ids, ['final', 'first', 'live', 'middle', 'retry'])
            self.assertEqual(len(rows), 3)
            self.assertNotIn('local-only detail', json.dumps(rows))
            self.assertEqual(rows[-1]['run_ids'], ['middle', 'retry'])
            with self.assertRaisesRegex(ValueError, 'does not match'):
                finding_history(live, final, [unrelated])
