from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import batch
import parallel_batch
from shared_pacing import SharedPacer


class SharedPacingChecks(unittest.TestCase):
    def test_processes_share_one_request_slot(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'pacing.sqlite'
            SharedPacer(path)
            source = ('import sys; sys.path.insert(0, sys.argv[1]); '
                      'from shared_pacing import SharedPacer; '
                      'print(SharedPacer(sys.argv[2]).try_acquire(at=100))')
            workers = [subprocess.Popen([sys.executable, '-c', source,
                       str(Path(__file__).resolve().parent), str(path)],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) for _ in range(3)]
            delays = []
            for worker in workers:
                stdout, stderr = worker.communicate(timeout=30)
                self.assertEqual(worker.returncode, 0, stderr)
                delays.append(float(stdout))
            self.assertEqual(sorted(delays), [0, 0.5, 0.5])

    def test_search_spacing_and_cooldown_apply_to_other_collectors(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary)/'pacing.sqlite'
            one, two = SharedPacer(path), SharedPacer(path)
            self.assertEqual(one.try_acquire(is_search=True, at=100), 0)
            self.assertEqual(two.try_acquire(is_search=True, at=100.5), 1)
            self.assertEqual(two.try_acquire(at=100.5), 0)
            one.cooldown(180, at=101)
            self.assertEqual(two.try_acquire(at=102), 179)
            self.assertEqual(two.try_acquire(at=281), 0)
            self.assertEqual(one.try_acquire(at=281.5), 0.5)


class ParallelChecks(unittest.TestCase):
    def test_bounded_pool_replaces_finished_categories_and_skips_completed(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            state = batch.initial_state('test')
            state['categories'] = state['categories'][:6]
            state['categories'][0]['state'] = 'complete'
            mutex = threading.Lock()
            active, maximum, called = 0, 0, []

            def worker(item, state, directory):
                nonlocal active, maximum
                with mutex:
                    active += 1
                    maximum = max(maximum, active)
                    called.append(item['category'])
                time.sleep(0.05)
                item['state'] = 'complete'
                with mutex:
                    active -= 1

            with patch.object(parallel_batch, 'category_worker', side_effect=worker):
                parallel_batch.run_parallel(state, directory, 3)
            self.assertEqual(maximum, 3)
            self.assertEqual(len(set(called)), 5)
            self.assertNotIn('BOOKS_AND_REFERENCE', called)
            self.assertEqual(state['state'], 'queue_finished')

    def test_current_collector_is_adopted_without_restarting_it(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            raw, work, output = root/'raw', root/'work', root/'output'
            output.mkdir()
            state = batch.initial_state('test')
            item = state['categories'][0]
            batch.save_json(output/'process.json', {'pid': 42})
            batch.save_json(output/'validation.json', {'passed': True, 'checks': {}})

            def finished(process, item, state, directory):
                self.assertEqual(state['state'], 'waiting_for_current_category')
                item['progress'] = {'apps': 1000, 'review_statuses': {'end_reported': 1000}}
                return 0, None

            with (patch.object(parallel_batch, 'paths', return_value=(raw, work, output)),
                  patch.object(parallel_batch, 'AttachedProcess'),
                  patch.object(batch, 'monitor', side_effect=finished),
                  patch.object(batch, 'run_category') as restart):
                self.assertIsNone(parallel_batch.adopt_current(item, 42, state, root))
            restart.assert_not_called()
            self.assertEqual(item['state'], 'complete')

    def test_global_stop_reaches_all_active_collectors(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            state = batch.initial_state('test')
            state['categories'] = state['categories'][:4]
            for item in state['categories'][:3]:
                item['state'] = 'running'

            def item_paths(name):
                return root/name/'raw', root/name/'work', root/name/'output'

            with patch.object(parallel_batch, 'paths', side_effect=item_paths):
                parallel_batch.stop_queue(root, state, 'Test stop')
            self.assertTrue((root/'STOP').exists())
            for item in state['categories'][:3]:
                self.assertTrue((item_paths(item['run_name'])[0]/'STOP').exists())
            self.assertFalse((item_paths(state['categories'][3]['run_name'])[0]/'STOP').exists())

    @unittest.skipUnless(sys.platform == 'win32', 'Windows process handoff')
    def test_attached_process_observes_actual_exit(self):
        process = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(0.5)'],
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        attached = parallel_batch.AttachedProcess(process.pid)
        try:
            self.assertIsNone(attached.poll())
            process.wait(timeout=10)
            self.assertEqual(attached.poll(), 0)
        finally:
            attached.close()


if __name__ == '__main__':
    unittest.main()
