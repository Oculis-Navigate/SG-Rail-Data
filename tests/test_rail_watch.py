import copy
from datetime import date, timedelta
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import watch_rail as cli
from sg_rail_station_data import rail_watch as watch


STATION = {'id': 'test', 'source': {'page_id': 9, 'revision_id': 5, 'title': 'Test station'},
           'layout_coverage': {}}
PAGE = {'pageid': 9, 'lastrevid': 5, 'ns': 0, 'title': 'Test station'}
HTML = '''<input name="TrainLine" checked value="DTL">
<select id="Station"><option selected value="NEW">Newton</option></select>
<div class="document"><img src="data:image/png;base64,abc">
<h4>Exits</h4><p>A and B</p><h4>Lifts</h4><p>Lift at A</p></div>'''


def query(*pages):
    return json.dumps({'batchcomplete': True, 'query': {'pages': pages}})


class PublicInputsTests(unittest.TestCase):
    def test_exact_wiki_coverage_including_redirects(self):
        pages = {9: STATION}
        self.assertFalse(watch.wiki_batch(query(PAGE), pages))
        for edit in ({'lastrevid': 6}, {'redirect': True}, {'title': 'Moved station'}):
            self.assertEqual(watch.wiki_batch(query({**PAGE, **edit}), pages)[0]['station'], 'test')
        for raw in (query(), query(PAGE, PAGE), query({**PAGE, 'pageid': 8}),
                    query({**PAGE, 'missing': True}), query({**PAGE, 'lastrevid': True}),
                    query(PAGE).replace('true', 'false'), query(PAGE).replace('"query"', '"continue": {}, "query"'),
                    query(PAGE).replace('"pageid":', '"pageid": 9, "pageid":')):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                watch.wiki_batch(raw, pages)

    def test_sbs_wrong_station_missing_sections_and_image_change(self):
        old = watch.station_page(HTML, 'DTL', 'NEW')[1]
        for key, before, after in [('maps', 'abc', 'def'), ('lifts', 'Lift at A', 'Lift at B'),
                                   ('exits', 'A and B', 'B and C')]:
            new = watch.station_page(HTML.replace(before, after), 'DTL', 'NEW')[1]
            self.assertEqual([k for k in old if old[k] != new[k]], [key])
        for html in [HTML.replace('NEW', 'BKP'), HTML.replace('DTL', 'NEL'),
                     HTML.replace('Lifts', 'Unknown'), HTML.replace('data:image/', ''), 'Blocked']:
            with self.assertRaises(ValueError):
                watch.station_page(html, 'DTL', 'NEW')

    def test_notice_reordering_ignored_but_same_url_title_edit_matters(self):
        rows = [f'<a href="/news/{i}">Article {i}</a>' for i in range(4)]
        old, _ = watch.news_index(''.join(rows), 'SBS')
        self.assertEqual(old, watch.news_index(''.join(reversed(rows)), 'SBS')[0])
        self.assertNotEqual(old, watch.news_index(''.join(rows).replace('Article', 'Change'), 'SBS')[0])
        for html in ['login', ''.join(rows + rows)]:
            with self.assertRaises(ValueError):
                watch.news_index(html, 'SBS')

    def test_operator_scope_never_requests_wiki_and_keeps_operator_failures(self):
        calls = []

        def get(url):
            calls.append(url)
            raise TimeoutError('operator unavailable')

        result = watch.collect([STATION], get=get, pause=lambda _: None, include_wiki=False)
        self.assertEqual(result['wiki'], [])
        self.assertEqual(len(calls), len(watch.NEWS) + len(watch.LINES))
        self.assertFalse(any(url.startswith(watch.WIKI) for url in calls))
        self.assertEqual({row['source'] for row in result['failed']},
                         {'notice:LTA', 'notice:SMRT', 'notice:SMRTService', 'notice:SBS', 'DTL:NEW', 'NEL:CQY'})

    def test_failed_sources_do_not_hide_other_findings(self):
        def get(url):
            if url.startswith(watch.WIKI):
                return query({**PAGE, 'lastrevid': 6})
            raise TimeoutError('server content must not escape')
        result = watch.collect([STATION], get=get, pause=lambda _: None)
        self.assertEqual(len(result['failed']), 6)
        self.assertEqual(result['wiki'][0]['to'], 6)
        self.assertNotIn('server content', str(result))


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.ref = cli.decode(cli.REFERENCE.read_bytes())
        self.day = date.fromisoformat(self.ref['observed'])
        self.stage = {'gtfs': {'service_date': self.day.isoformat()}, 'stations': [copy.deepcopy(STATION)]}
        self.scan = {'failed': [], 'wiki': [], 'headlines': {}, 'signals': copy.deepcopy(self.ref['signals'])}

    def compare(self):
        return watch.compare_scan(self.ref, self.stage, self.scan, self.day)

    def test_actions_always_uses_operator_scope_and_reports_it(self):
        for actions, flag, wiki in [('true', False, False), ('true', True, False),
                                    ('false', True, False), ('false', False, True)]:
            args = SimpleNamespace(command='scan', snapshot=None, operators_only=flag)
            with (self.subTest(actions=actions, operators_only=flag),
                  patch.dict(os.environ, GITHUB_ACTIONS=actions),
                  patch.object(cli, 'baseline', return_value=[self.stage]), patch.object(cli, 'guards'),
                  patch.object(watch, 'collect', return_value=self.scan) as collect):
                code, result = cli.public(args, self.day)
                collect.assert_called_once_with(self.stage['stations'], include_wiki=wiki)
                self.assertEqual(code, 0)
                self.assertEqual(result['scope'], 'full_local' if wiki else 'operators_only')
                self.assertEqual(result['stations_expected'], 1 if wiki else 0)
                with tempfile.TemporaryDirectory() as temp:
                    dest = Path(temp, 'summary')
                    cli.summary(result, dest)
                    self.assertEqual('SgWiki is collected locally' in dest.read_text(), not wiki)

    def test_operator_scan_still_flags_changes_and_does_not_write_snapshots(self):
        args = SimpleNamespace(command='scan', snapshot=None, operators_only=True)
        self.scan['signals']['DTL:TPE']['maps'] = 'b' * 64
        with (patch.object(cli, 'baseline', return_value=[self.stage]), patch.object(cli, 'guards'),
              patch.object(watch, 'collect', return_value=self.scan)):
            code, result = cli.public(args, self.day)
            self.assertEqual(code, 2)
            self.assertEqual(result['changes']['DTL:TPE']['fields'], ['maps'])
            self.scan['failed'].append({'source': 'notice:LTA', 'error': 'TimeoutError'})
            self.assertEqual(cli.public(args, self.day)[0], 1)
            args.snapshot = Path('unused')
            with self.assertRaisesRegex(ValueError, 'full local scan'):
                cli.public(args, self.day)

    def test_missing_station_not_a_removal_and_unavailable_source_not_clean(self):
        self.assertFalse(any(self.compare().values()))
        del self.scan['signals']['DTL:NEW']
        self.assertEqual(self.compare()['changes']['DTL:NEW']['fields'], ['no_longer_listed'])
        self.scan['failed'].append({'source': 'DTL:NEW', 'error': 'TimeoutError'})
        self.assertFalse(self.compare()['changes'])
        self.assertTrue(self.compare()['failed'])
        with (tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, GITHUB_ACTIONS='false'),
              patch.object(watch, 'collect', return_value=self.scan)):
            target = Path(temp, 'snapshot')
            args = SimpleNamespace(command='scan', snapshot=target, operators_only=False)
            with self.assertRaisesRegex(ValueError, 'partial snapshot'):
                cli.public(args, self.day)
            self.assertFalse(target.exists())

    def test_stale_reference_and_dated_provisional_layout(self):
        self.stage['stations'][0]['layout_coverage']['provisional'] = True
        self.stage['gtfs']['service_date'] = (self.day + timedelta(days=1)).isoformat()
        self.assertFalse(self.compare()['due'])
        self.day += timedelta(days=1)
        self.assertEqual(self.compare()['due'], ['provisional_layout:test'])
        self.day += timedelta(days=90)
        self.assertIn('quarterly_local_collection', self.compare()['due'])
        self.assertIn('operator_reference_review', self.compare()['due'])

    def test_invalid_monitoring_reference_never_becomes_a_clean_scan(self):
        with self.assertRaises(ValueError):
            watch.validate_reference(self.ref, self.day - timedelta(days=1))
        self.ref['signals']['DTL:NEW']['maps'] = 'short'
        with self.assertRaises(ValueError):
            self.compare()

    def test_review_links_use_catalog_ids_not_untrusted_operator_names(self):
        changed = {'wiki': [{'station': 'orchard'}, {'station': 'invalid@channel'}],
                   'changes': {'NEL:SER': {'name': '@channel'}, 'notice:LTA': {}},
                   'due': ['operator_reference_review']}
        self.assertEqual(cli.affected_stations(changed), ['orchard', 'serangoon'])

    def test_no_external_headlines_in_github_summary(self):
        self.scan['signals']['notice:SBS']['index'] = 'a' * 64
        self.scan['headlines']['SBS'] = {'unseen': '::error:: <img src="test"> @channel'}
        result = self.compare()
        self.assertTrue(result['changes']['notice:SBS']['new_headlines'])
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp, 'summary')
            cli.summary(dict(result, observed='2026-01-01', status='review_required', scope='full_local',
                             stations_expected=1, signals_received=55), output)
            self.assertIn('notice:SBS', output.read_text())
            self.assertNotIn('@channel', output.read_text())
