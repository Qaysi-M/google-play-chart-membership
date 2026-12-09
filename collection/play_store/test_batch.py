import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import batch
from categories import CATEGORY_NAMES, REMAINING_CATEGORIES, category_queries


class BatchChecks(unittest.TestCase):
    def test_recovered_extra_app_and_source_anomaly_do_not_fail_integrity(self):
        status = {'apps': 1001, 'review_statuses': {'end_reported': 800, 'cap_reached': 201}}
        validation = {'passed': False, 'collection_passed': True,
                      'checks': {'target_number_of_distinct_apps': False},
                      'collection_checks': {'review_identifiers_valid_and_joinable': True}}
        self.assertEqual(batch.outcome(status, validation), 'complete')
        self.assertEqual(batch.critical_failures(validation), [])

    def test_all_remaining_categories_have_unique_recorded_queries(self):
        self.assertEqual(len(CATEGORY_NAMES), 32)
        self.assertEqual(len(REMAINING_CATEGORIES), 29)
        self.assertEqual(REMAINING_CATEGORIES[0], 'BOOKS_AND_REFERENCE')
        for category in REMAINING_CATEGORIES:
            queries = category_queries(category)
            self.assertEqual(len(queries), len(set(queries)))
            self.assertGreater(len(queries), 500)

    def test_incomplete_reviews_are_not_called_complete(self):
        status = {'apps': 1000, 'review_statuses': {'end_reported': 999}}
        self.assertEqual(batch.outcome(status, {'passed': True}), 'incomplete')

    def test_short_chart_and_scores_are_flags_but_identity_errors_are_critical(self):
        status = {'apps': 1000, 'review_statuses': {'end_reported': 1000}}
        validation = {'passed': False, 'checks': {
            'frozen_chart_has_200_unique_ids': False, 'review_scores_in_expected_range': False,
            'review_records_valid_and_joinable': False, 'review_identifiers_valid_and_joinable': True}}
        self.assertEqual(batch.outcome(status, validation), 'complete_with_flags')
        self.assertEqual(batch.critical_failures(validation), [])
        validation['checks']['review_identifiers_valid_and_joinable'] = False
        self.assertEqual(batch.critical_failures(validation), ['review_identifiers_valid_and_joinable'])

    def test_review_progress_resets_stall_detection(self):
        before = {'apps': 1000, 'reviews': 100, 'review_statuses': {'end_reported': 500}}
        after = dict(before, reviews=101)
        self.assertNotEqual(batch.progress_key(before), batch.progress_key(after))

    def test_user_stop_is_forwarded_to_active_collector(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory, raw, output = root/'queue', root/'raw', root/'output'
            for path in (directory, raw, output):
                path.mkdir()
            (directory/'STOP').touch()
            item = {'category': 'BOOKS_AND_REFERENCE', 'run_name': 'test', 'state': 'running'}
            state = {'state': 'running', 'categories': [item]}

            class Process:
                pid, returncode, checks = 42, 0, 0
                def poll(self):
                    self.checks += 1
                    return None if self.checks == 1 else 0

            with (patch.object(batch, 'paths', return_value=(raw, root/'work', output)),
                  patch.object(batch.time, 'sleep')):
                code, reason = batch.monitor(Process(), item, state, directory)
            self.assertEqual(code, 0)
            self.assertEqual(reason, 'Stopped by request.')
            self.assertTrue((raw/'STOP').exists())

    def test_finished_category_returns_without_retry_even_with_chart_flag(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory, raw, work, output = [root/p for p in ('queue', 'raw', 'work', 'output')]
            for path in (directory, raw, work, output):
                path.mkdir()
            item = {'category': 'BOOKS_AND_REFERENCE', 'run_name': 'test', 'state': 'queued', 'attempts': 0}
            state = {'state': 'running', 'categories': [item]}
            status = {'apps': 1000, 'review_statuses': {'end_reported': 1000}}
            batch.save_json(output/'validation.json', {'passed': False, 'checks': {'frozen_chart_has_200_unique_ids': False}})

            def completed(process, item, state, directory):
                item['progress'] = status
                return 1, None

            class Process:
                pid = 42

            with (patch.object(batch, 'ROOT', root),
                  patch.object(batch, 'paths', return_value=(raw, work, output)),
                  patch.object(batch.subprocess, 'Popen', return_value=Process()) as launch,
                  patch.object(batch, 'monitor', side_effect=completed)):
                self.assertIsNone(batch.run_category(item, state, directory))
            self.assertEqual(item['state'], 'complete_with_flags')
            self.assertEqual(launch.call_count, 1)


if __name__ == '__main__':
    unittest.main()
