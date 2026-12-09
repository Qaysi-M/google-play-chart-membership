import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import run
import batch
import validate
from collection_policy import apply_review_cap, capped_rows, discovery_stop, DiscoveryBudget
from shared_pacing import SharedPacer
from review_audit import record_policy_application


class PolicyChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.raw = Path(self.temp.name)
        self.db = run.connect(':memory:')
        self.db.execute('CREATE TABLE errors(at TEXT,stage TEXT,app_id TEXT,error TEXT)')
        self.db.execute("INSERT INTO apps VALUES ('app','BEAUTY','test','test','{}','null')")

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_cap_keeps_input_cursor_and_raw_page_without_deleting_existing(self):
        run.store_review_page(self.db, 'app', [{'reviewId':'one'}], 'input', 1, 'more_available')
        page = [{'reviewId':'one'}, {'reviewId':'two'}, {'reviewId':'three'}]
        with (patch.dict(run.POLICY, review_limit=2),
              patch.object(run, 'review_task', return_value=(page, 'next')) as fetch,
              ThreadPoolExecutor(max_workers=1) as pool):
            run.collect_reviews(self.db, pool, self.raw, lambda *args: None)
        fetch.assert_called_once_with('app', 'input', 1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0],2)
        self.assertEqual(self.db.execute('SELECT token,status FROM progress').fetchone(),
                         (json.dumps('input'), 'cap_reached'))
        raw_page = json.loads((self.raw/'review_pages.jsonl').read_text(encoding='utf-8'))
        self.assertEqual(len(raw_page['reviews']), 3)
        self.assertEqual(raw_page['next_token'], 'next')
        self.assertEqual(raw_page['collection_policy']['review_limit'], 2)
        audit = json.loads((self.raw/'app_review_policy_history.jsonl').read_text())
        self.assertEqual(audit['app_id'], 'app')
        self.assertEqual(audit['policy']['review_limit'], 2)
        self.assertEqual((audit['saved_reviews_before'], audit['saved_reviews_after']), (1, 2))

    def test_policy_audit_preserves_prior_caps_and_marks_already_ended_apps(self):
        run.store_review_page(self.db, 'app', [{'reviewId':'one'}], None, 1, 'end_reported')
        earlier = {'review_limit':10000}
        current = {'review_limit':5000}
        record_policy_application(self.db, self.raw, earlier, None)
        record_policy_application(self.db, self.raw, current, earlier)
        audit = [json.loads(line) for line in
                 (self.raw/'app_review_policy_history.jsonl').read_text().splitlines()]
        self.assertEqual([row['policy']['review_limit'] for row in audit], [10000,5000])
        self.assertEqual(audit[1]['previous_category_policy'], earlier)
        self.assertTrue(audit[1]['review_collection_already_ended'])
        self.assertEqual(audit[1]['saved_reviews_before'], 1)
        self.assertEqual(self.db.execute('SELECT status FROM progress').fetchone()[0], 'end_reported')

    def test_existing_surplus_is_preserved_and_ended_apps_stay_ended(self):
        reviews = [{'reviewId':str(i)} for i in range(5)]
        run.store_review_page(self.db, 'app', reviews, 'next', 1, 'more_available')
        apply_review_cap(self.db, 2)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0],5)
        self.assertEqual(self.db.execute('SELECT status FROM progress').fetchone()[0],'cap_reached')
        apply_review_cap(self.db, 10)
        self.assertEqual(self.db.execute('SELECT status FROM progress').fetchone()[0],'more_available')
        self.db.execute("UPDATE progress SET status='end_reported'")
        apply_review_cap(self.db,2)
        self.assertEqual(self.db.execute('SELECT status FROM progress').fetchone()[0],'end_reported')

    def test_natural_end_is_distinct_from_a_cap(self):
        kept, token, status = capped_rows(self.db,'app',[{'reviewId':'a'}],None,None,1000)
        self.assertEqual(status,'end_reported')
        self.assertEqual(len(kept),1)

    def test_capped_reviews_count_as_finished_for_queue(self):
        status={'apps':1000,'review_statuses':{'end_reported':700,'cap_reached':300}}
        self.assertEqual(batch.outcome(status,{'passed':True}),'complete')

    def test_validation_distinguishes_valid_caps_from_missing_reviews(self):
        metadata={'title':'Test','genreId':'BEAUTY','free':True,
                  'url':'https://play.google.com/store/apps/details?id=app&gl=us&hl=en'}
        self.db.execute('UPDATE apps SET metadata=?,permissions=?',(json.dumps(metadata),'{}'))
        self.db.execute('CREATE TABLE candidates(app_id TEXT,status TEXT)')
        self.db.execute('CREATE TABLE searches(query TEXT)')
        run.store_review_page(self.db,'app',[{'reviewId':'one','score':5},{'reviewId':'two','score':4}],
                              'input',1,'cap_reached')
        chart={'apps':[{'appId':'app'}],'collected_at':'test'}
        run.export_apps(self.db,{'BEAUTY':chart},self.raw)
        config={'category':'BEAUTY','target_apps':1,'effective_policy':{'review_limit':2}}
        _,_,result=validate.inspect_exports(self.db,self.raw,chart,config)
        self.assertTrue(result['checks']['every_app_finished_under_review_policy'])
        self.assertTrue(result['checks']['capped_apps_meet_recorded_limit'])
        config['effective_policy']['review_limit']=3
        _,_,result=validate.inspect_exports(self.db,self.raw,chart,config)
        self.assertFalse(result['checks']['capped_apps_meet_recorded_limit'])

    def test_low_yield_and_overall_discovery_limits(self):
        policy={'discovery_max_minutes':120,'discovery_window_minutes':30,'discovery_min_new_apps':10}
        state={'elapsed_seconds':1801,'window_start_seconds':0,'window_start_apps':100,'window_start_searches':10}
        self.assertEqual(discovery_stop(dict(state),policy,105,50),'discovery_yield_exhausted')
        self.assertIsNone(discovery_stop(dict(state),policy,110,50))
        state['elapsed_seconds']=7201
        self.assertEqual(discovery_stop(state,policy,900,100),'discovery_time_budget_reached')

    def test_discovery_budget_persists_and_excludes_paused_time(self):
        policy={'discovery_max_minutes':120,'discovery_window_minutes':30,'discovery_min_new_apps':10}
        with patch('collection_policy.time.monotonic',side_effect=[100,110,10000,10010]):
            first=DiscoveryBudget(self.raw/'budget.json',100,10,run.save_json)
            first.checkpoint(policy,101,11)
            resumed=DiscoveryBudget(self.raw/'budget.json',101,11,run.save_json)
            resumed.checkpoint(policy,102,12)
        self.assertEqual(resumed.state['elapsed_seconds'],20)


class PacingRecovery(unittest.TestCase):
    def test_successes_recover_gradually_without_shortening_retry_after(self):
        with tempfile.TemporaryDirectory() as temporary:
            path=Path(temporary)/'pace.sqlite'
            pacer=SharedPacer(path)
            for _ in range(4):
                pacer.cooldown(180,at=100)
            for _ in range(100):
                pacer.success(at=150)
            self.assertEqual(pacer.try_acquire(at=200),80)
            for _ in range(30):
                pacer.success(at=401)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute('SELECT interval FROM pacing').fetchone()[0],6)
            db.close()
            for step in range(1,20):
                for _ in range(30):
                    pacer.success(at=401+step*121)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute('SELECT interval FROM pacing').fetchone()[0],.5)
            db.close()
            # Reopening/migrating an existing seven-column schedule remains safe.
            SharedPacer(path)


if __name__ == '__main__':
    unittest.main()
