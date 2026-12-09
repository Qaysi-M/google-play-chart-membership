import csv
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import run
import validate
from review_pages import decode_page


class ReviewResponses(unittest.TestCase):
    def body(self, value):
        return ")]}'\n\n" + json.dumps([['wrb.fr', 'oCPfdb', json.dumps(value)]])

    def test_explicit_null_rows_without_cursor_are_empty(self):
        self.assertEqual(decode_page(self.body([None, None, [['server metadata']]])), ([], None))

    def test_valid_page_preserves_cursor(self):
        self.assertEqual(decode_page(self.body([[['review']], ['next'], []])), ([['review']], 'next'))

    def test_invalid_response_is_not_empty_reviews(self):
        for body in ['not JSON', self.body(None), self.body([[], {'unexpected': 'cursor'}, []])]:
            with self.subTest(body=body), self.assertRaises((ValueError, TypeError)):
                decode_page(body)


class CollectionChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.raw = Path(self.temp.name)
        self.db = run.connect(':memory:')
        self.db.execute('CREATE TABLE errors(at TEXT, stage TEXT, app_id TEXT, error TEXT)')
        self.db.execute('INSERT INTO apps VALUES (?, ?, ?, ?, ?, ?)',
                        ('test.app', run.CATEGORY, 'test', 'fixture', '{}', 'null'))

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def collect(self, effect):
        with patch.object(run, 'review_task', side_effect=effect), ThreadPoolExecutor(max_workers=1) as pool:
            run.collect_reviews(self.db, pool, self.raw, lambda *args: None)

    def test_failure_preserves_successful_page_and_cursor(self):
        self.collect([([{'reviewId': 'r1'}], 'next'), RuntimeError('network failed')])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0], 1)
        self.assertEqual(self.db.execute('SELECT pages, token, status FROM progress').fetchone(),
                         (1, json.dumps('next'), 'error'))

    def test_repeated_cursor_does_not_advance_checkpoint(self):
        self.collect([([{'reviewId': 'r1'}], 'next'), ([{'reviewId': 'r2'}], 'next')])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0], 1)
        self.assertEqual(self.db.execute('SELECT pages,status FROM progress').fetchone(), (1, 'error'))

    def test_end_page_keeps_unique_reviews_and_marks_observed_end(self):
        self.collect([([{'reviewId': 'r1'}], 'next'), ([{'reviewId': 'r1'}, {'reviewId': 'r2'}], None)])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0], 2)
        self.assertEqual(self.db.execute('SELECT pages,status FROM progress').fetchone(), (2, 'end_reported'))

    def test_search_results_without_ids_are_not_queued(self):
        self.db.executescript('''CREATE TABLE candidates(app_id TEXT PRIMARY KEY,source TEXT);
          CREATE TABLE searches(query TEXT PRIMARY KEY,collected_at TEXT,hits INTEGER,error TEXT);''')
        rows = [{'appId': None, 'genre': 'Art & Design', 'free': True},
                {'appId': 'valid.app', 'genre': 'Art & Design', 'free': True}]
        with (patch.object(run, 'search_task', return_value=rows),
              patch.object(run, 'review_task', return_value=([{'reviewId': 'r1'}], None)),
              ThreadPoolExecutor(max_workers=1) as pool):
            run.discover(self.db, pool, ['test'], self.raw, lambda *args: None, with_reviews=True)
        self.assertEqual(self.db.execute('SELECT app_id FROM candidates').fetchall(), [('valid.app',)])
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0], 1)

    def test_auto_search_excludes_other_categories_and_paid_apps(self):
        self.db.executescript('''CREATE TABLE candidates(app_id TEXT PRIMARY KEY,source TEXT);
          CREATE TABLE searches(query TEXT PRIMARY KEY,collected_at TEXT,hits INTEGER,error TEXT);''')
        rows = [{'appId': 'auto.app', 'genre': 'Auto & Vehicles', 'free': True},
                {'appId': 'art.app', 'genre': 'Art & Design', 'free': True},
                {'appId': 'paid.app', 'genre': 'Auto & Vehicles', 'free': False}]
        with (patch.object(run, 'CATEGORY', 'AUTO_AND_VEHICLES'),
              patch.object(run, 'search_task', return_value=rows),
              ThreadPoolExecutor(max_workers=1) as pool):
            run.discover(self.db, pool, ['car'], self.raw, lambda *args: None)
        self.assertEqual(self.db.execute('SELECT app_id FROM candidates').fetchall(), [('auto.app',)])

    def test_metadata_batch_respects_remaining_app_target(self):
        self.db.execute('CREATE TABLE candidates(app_id TEXT PRIMARY KEY,source TEXT,status TEXT)')
        self.db.executemany('INSERT INTO candidates VALUES (?, ?, ?)',
                            [('new.one', 'chart', 'pending'), ('new.two', 'chart', 'pending')])
        result = {'eligible': True, 'details': {}, 'permissions': {}, 'at': 'test'}
        with (patch.dict(run.CONFIG, target_apps=2),
              patch.object(run, 'metadata_task', return_value=result),
              ThreadPoolExecutor(max_workers=1) as pool):
            run.collect_metadata(self.db, pool, self.raw, lambda *args: None)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM apps').fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM candidates WHERE status='pending'").fetchone()[0], 1)

    def test_explicit_chart_recovery_keeps_existing_apps_after_target(self):
        self.db.execute('CREATE TABLE candidates(app_id TEXT PRIMARY KEY,source TEXT,status TEXT)')
        self.db.execute("INSERT INTO candidates VALUES ('missed.app','chart','ineligible')")
        result = {'eligible': True, 'details': {}, 'permissions': {}, 'at': 'test'}
        with (patch.dict(run.CONFIG, target_apps=1),
              patch.object(run, 'metadata_task', return_value=result),
              ThreadPoolExecutor(max_workers=1) as pool):
            run.collect_metadata(self.db, pool, self.raw, lambda *args: None, ['missed.app'])
        self.assertEqual(set(row[0] for row in self.db.execute('SELECT app_id FROM apps')),
                         {'test.app', 'missed.app'})

    def test_empty_listing_is_retried_instead_of_rejected(self):
        details = {'title': 'Recovered', 'genreId': run.CATEGORY, 'free': True}
        with (patch('google_play_scraper.features.app.parse_dom', side_effect=[{}, details]) as parse,
              patch('google_play_scraper.utils.request.get', return_value='html'),
              patch.object(run.api, 'permissions', return_value={}),
              patch.object(run.time, 'sleep')):
            result = run.metadata_task('test.app')
        self.assertTrue(result['eligible'])
        self.assertEqual(parse.call_count, 2)

    def test_repeated_empty_listing_is_error_not_ineligible(self):
        with (patch('google_play_scraper.features.app.parse_dom', return_value={}),
              patch('google_play_scraper.utils.request.get', return_value='html'),
              patch.object(run.time, 'sleep'), self.assertRaises(ValueError)):
            run.metadata_task('test.app')

    def test_optional_missing_source_fields_are_preserved(self):
        details = {'title': None, 'genreId': run.CATEGORY, 'free': True, 'score': None}
        with (patch('google_play_scraper.features.app.parse_dom', return_value=details),
              patch('google_play_scraper.utils.request.get', return_value='html'),
              patch.object(run.api, 'permissions', return_value={})):
            result = run.metadata_task('test.app')
        self.assertTrue(result['eligible'])
        self.assertIsNone(result['details']['title'])
        self.assertIsNone(result['details']['score'])

    def test_source_score_anomaly_does_not_hide_identifier_failures(self):
        checks = {'review_records_valid_and_joinable': False,
                  'review_scores_in_expected_range': False,
                  'frozen_chart_has_200_unique_ids': False,
                  'review_identifiers_valid_and_joinable': True}
        self.assertTrue(validate.collection_result(checks)['collection_passed'])
        checks['review_identifiers_valid_and_joinable'] = False
        self.assertFalse(validate.collection_result(checks)['collection_passed'])

    def test_zero_score_is_preserved_from_response(self):
        with patch.object(run, 'fetch_page', return_value=([['review-id', [], 0]], None)):
            reviews, token = run.review_task('test.app', None)
        self.assertEqual(reviews[0]['score'], 0)
        self.assertIsNone(token)

    def test_short_chart_keeps_unseen_app_membership_unknown(self):
        self.db.execute('INSERT INTO apps VALUES (?, ?, ?, ?, ?, ?)',
                        ('chart.app', run.CATEGORY, 'test', 'chart', '{}', 'null'))
        chart = {'apps': [{'appId': 'chart.app'}], 'collected_at': 'test'}
        run.export_apps(self.db, {run.CATEGORY: chart}, self.raw)
        with (self.raw / 'apps.csv').open(encoding='utf-8', newline='') as handle:
            labels = {r['appId']: r['charted_top_200'] for r in csv.DictReader(handle)}
        self.assertEqual(labels, {'test.app': '', 'chart.app': 'True'})


if __name__ == '__main__':
    unittest.main()
