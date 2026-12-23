import json
from datetime import date, timedelta
import unittest

from scripts import notify_openings as inbox
from scripts.watch_rail import REFERENCE
from sg_rail_station_data import rail_watch as watch


DAY = date(2026, 12, 26)
TITLE = 'Thomson-East Coast Line Stage 5 and Downtown Line 3 Extension to Open for Passenger Service from 26 December 2026'


def leads(title=TITLE, summary='TE30 Bedok South, TE31/DT37 Sungei Bedok and DT36 Xilin.', path=inbox.EAST_NOTICE):
    def card(href, text, body):
        return (f'<li class="item"><span class="date">2026-11-04</span>'
                f'<h5 class="title"><a href="{href}">{text}</a></h5><p class="news-paragraph">{body}</p></li>')
    extra = ''.join(card(f'/content/ltagov/en/newsroom/{i}', 'Routine notice', 'Works') for i in range(3))
    rows = []
    watch.news_index(extra + card(path, title, summary), 'LTA', rows)
    return rows


class OpeningTests(unittest.TestCase):
    def test_known_headline_still_triggers_and_archive_ages_out(self):
        ref = json.loads(REFERENCE.read_text())
        ref['observed'] = '2026-12-22'
        scan = {'signals': ref['signals'], 'failed': [], 'wiki': [], 'notices': leads()}
        stage = {'gtfs': {'service_date': '2026-12-17'}, 'stations': []}
        result = watch.compare_scan(ref, stage, scan, DAY - timedelta(days=3))
        self.assertEqual(result['changes'], {})
        self.assertEqual(result['openings'][0]['day'], '2026-12-26')
        self.assertEqual(result['openings'][0]['announced'], '2026-11-04')
        self.assertTrue(watch.compare_scan(ref, stage, scan, DAY + timedelta(days=7))['openings'])
        self.assertFalse(watch.compare_scan(ref, stage, scan, DAY + timedelta(days=8))['openings'])

    def test_passenger_date_not_the_preview_or_publication_date(self):
        title = 'Circle Line Stage 6 to Open for Public Preview on 4 July 2026'
        self.assertEqual(leads(title, 'Free rides from 4 July 2026.'), [])
        summary = 'Following the public preview, CCL6 will open for passenger service on 12 July 2026.'
        self.assertEqual(leads(title, summary)[0]['day'], '2026-07-12')
        self.assertEqual(leads('Punggol Coast Station to open for passenger service at 3.00pm on Tuesday, 10 December 2024')[0]['day'], '2024-12-10')
        self.assertEqual(leads('Teck Lee LRT Station to Start Operations on 15 August 2024')[0]['day'], '2024-08-15')

    def test_ambiguous_or_unrelated_notices_stay_in_general_review(self):
        for title in ['Rail station opening postponed from 26 December 2026',
                      'Bus interchange next to MRT station to open on 26 December 2026',
                      'Light Rail Vehicles on Punggol LRT begin passenger service on 26 December 2026',
                      'Circle Line works from 26 December 2026', 'New station to open on 26 December',
                      'New station to open on 4 July 2026; next station to open on 12 July 2026',
                      'Bus service to start operations on 4 July 2026']:
            with self.subTest(title=title):
                self.assertFalse(leads(title, 'See details.'))
        self.assertFalse(leads('Woodlands Integrated Transport Hub to Open on 13 June 2021',
                               'A bus interchange next to the NSL and TEL stations.'))
        with self.assertRaises(ValueError):
            leads('Hume Station to open on 31 February 2026')
        with self.assertRaises(ValueError):
            watch.news_index(''.join(f'<li class="item"><h5 class="title"><a href="/content/ltagov/en/newsroom/{i}">Title</a></h5></li>' for i in range(3)), 'LTA', [])

    def test_bad_card_flags_coverage_but_does_not_hide_valid_openings(self):
        rows, failures = [], []
        text = ''.join(f'<li class="item"><span class="date">2026-11-04</span>'
                       f'<h5 class="title"><a href="/content/ltagov/en/newsroom/{i}">{t}</a></h5>'
                       f'<p class="news-paragraph">Notice</p></li>'
                       for i, t in enumerate(['Station to open on 31 February 2026', TITLE, 'Other']))
        index, _ = watch.news_index(text, 'LTA', rows, failures)
        self.assertEqual(index['count'], 3)
        self.assertEqual([r['day'] for r in rows], ['2026-12-26'])
        self.assertEqual(failures, [{'source': 'notice:LTA', 'error': 'invalid_opening_card'}])

    def test_smrt_service_and_sbs_headlines_work_without_lta_cards(self):
        for source in ('SMRT', 'SMRTService', 'SBS'):
            prefix = watch.NEWS[source][2]
            rows = []
            text = ''.join(f'<a href="{prefix}notice-{i}">Update</a>' for i in range(3))
            watch.news_index(text + f'<a href="{prefix}opening">Hume Station to open on 28 Feb 2025</a>', source, rows)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['day'], '2025-02-28')
            self.assertTrue(next(inbox.evidence(rows)).endswith(f'{prefix}opening)'))


class InboxTests(unittest.TestCase):
    def setUp(self):
        self.issues = []
        self.comments = []

    def api(self, path='', **fields):
        if not fields:
            return self.comments if '/comments' in path else self.issues
        if 'title' in fields:
            self.issues.append(dict(fields, number=7, state='open'))
        else:
            self.assertEqual(path, '/7/comments')
            self.comments.append(fields)

    def scan(self, offset, rows=None, complete=True):
        inbox.notify(leads() if rows is None else rows, complete, DAY + timedelta(days=offset),
                     'Oculis-Navigate/dataset-admins', 1234, self.api)

    def test_one_checklist_preserves_human_edits_and_catches_missed_days(self):
        self.scan(-52)
        item, = self.issues
        self.assertIn('TEL5 / DTL3e', item['title'])
        for text in ['2026-11-04', '12:00 SGT', 'entire SgWiki network', 'DT36 Xilin',
                     'scripts/watch_rail.py impact', 'Journey', 'offline replay', inbox.EAST_NOTICE]:
            self.assertIn(text, item['body'])
        item['body'] = item['body'].replace('[ ]', '[x]', 1)
        item['title'] = 'Reviewed title'
        self.scan(-4)
        self.assertEqual(self.comments, [])
        for offset in (-2, -1, 0, 1, 7):
            self.scan(offset)
        self.assertEqual(len(self.issues), 1)
        self.assertIn('[x]', item['body'])
        final, cutover = self.comments
        self.assertIn('Final check due', final['body'])
        self.assertIn('Check actual passenger service', cutover['body'])

    def test_late_discovery_revisions_and_incomplete_coverage(self):
        self.scan(-3)
        self.assertIn('Final check due', self.issues[0]['body'])
        self.scan(-3, [], complete=False)
        self.assertFalse(self.comments)
        self.scan(-3, [])
        self.scan(-3, [])
        self.assertEqual(len(self.comments), 1)
        self.assertIn('no longer visible', self.comments[0]['body'])
        self.scan(-2)
        self.scan(-2, leads(summary='Amended scope'))
        self.assertEqual(len(self.comments), 3)
        self.assertIn('Evidence changed', self.comments[-1]['body'])

    def test_rolling_index_or_partial_failure_does_not_cancel_the_deadline(self):
        self.scan(-34)
        self.scan(-3, [], complete=False)
        self.scan(-2, [], complete=False)
        self.scan(0, [])
        final, cutover = self.comments
        self.assertIn('Final check due', final['body'])
        self.assertNotIn('no longer visible', final['body'])
        self.assertIn('no longer visible', cutover['body'])
        self.scan(8, [])
        self.assertEqual(len(self.comments), 2)

    def test_same_day_corroboration_different_dates_and_closed_threads(self):
        other = leads('Hume Station to open on 26 Dec 2026', path='/content/ltagov/en/newsroom/hume')
        self.scan(-10, leads() + other)
        self.assertEqual(len(self.issues), 1)
        self.assertIn('newsroom/hume', self.issues[0]['body'])
        self.issues[0]['state'] = 'closed'
        self.scan(-2, leads() + other)
        self.assertFalse(self.comments)
        self.scan(-2, leads('New station to open on 7 March 2027', path='/content/ltagov/en/newsroom/new'))
        self.assertEqual(len(self.issues), 2)
        self.assertNotIn('TEL5', self.issues[-1]['title'])

    def test_no_untrusted_prose_commands_or_arbitrary_links(self):
        bad = '/content/ltagov/en/newsroom/test?x=abc)@other'
        rows = leads(summary='::warning:: @bad', path=bad)
        self.scan(-3, rows)
        self.assertNotIn('@bad', self.issues[0]['body'])
        self.assertNotIn('@other', self.issues[0]['body'])
        self.assertIn('newsroom.html', self.issues[0]['body'])
        for edit in [dict(path=bad), dict(path='/content/ltagov/en/newsroom/../outside'),
                     dict(path='//other.host/'), dict(day='2026-12-26\nboom'), dict(source='unknown'),
                     dict(revision='!'), dict(extra='injected')]:
            with self.subTest(edit=edit), self.assertRaises((ValueError, KeyError)):
                self.scan(-3, [dict(rows[0], **edit)])
        with self.assertRaises(ValueError):
            self.scan(-3, rows * 17)
