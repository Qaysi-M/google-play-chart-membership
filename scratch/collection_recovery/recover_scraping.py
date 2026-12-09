"""Recover known omissions and unfinished reviews; run from the project root."""
import argparse
import json
import msvcrt
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path('collection/play_store').resolve()))
import batch
from parallel_batch import AttachedProcess


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--art-review-limit', type=int, default=5000,
                        help='Use 0 to retain the original uncapped Art & Design policy')
    args = parser.parse_args()
    queue = Path('scratch/outputs/play_store/remaining_2026-10-21')
    output = Path('scratch/outputs/scraping_recovery')
    output.mkdir(parents=True, exist_ok=True)
    runs = [('art_design_us_2026-10-21', None),
            ('shopping_us_remaining_2026-10-21', 'com.ibotta.android'),
            ('social_us_remaining_2026-10-21', 'com.weareher.her')]
    with (queue / 'supervisor.lock').open('a+b') as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        state = batch.read_if_present(queue / 'status.json')
        assert state['state'] == 'queue_finished', 'Existing queue must be finished'
        assert not (queue / 'STOP').exists(), 'Queue STOP still present'
        process = AttachedProcess(state['supervisor_pid'])
        try:
            assert process.poll() is not None, 'Previous supervisor still alive'
        finally:
            process.close()
        assert shutil.disk_usage('.').free > batch.MIN_FREE_BYTES
        os.environ['PLAY_STORE_RATE_DB'] = str(Path('data/interim/play_store/remaining_2026-10-21/shared_pacing.sqlite').resolve())
        stamp = time.strftime('%Y%m%d_%H%M%S')
        batch.save_json(output / f'queue_before_{stamp}.json', state)
        jobs = []
        for name, app_id in runs:
            raw, work, out = batch.paths(name)
            old_process = batch.read_if_present(out / 'process.json')
            if old_process.get('pid'):
                attached = AttachedProcess(old_process['pid'])
                try:
                    assert attached.poll() is not None, f'{name} still running'
                finally:
                    attached.close()
            config = batch.read_if_present(raw / 'config.json')
            policy = batch.read_if_present(work / 'collection_policy.json')
            limit = args.art_review_limit or None if config['category'] == 'ART_AND_DESIGN' else policy['review_limit']
            with sqlite3.connect(f'file:{(work / "collection.sqlite").as_posix()}?mode=ro', uri=True) as db:
                before = {'apps': db.execute('SELECT COUNT(*) FROM apps').fetchone()[0],
                          'reviews': db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0]}
            batch.save_json(output / f'{name}_before_{stamp}.json', {
                'config': config, 'policy': policy, 'counts': before,
                'status': batch.read_if_present(out / 'status.json')})
            if (raw / 'STOP').exists():
                # This is the specific prior Art & Design checkpoint stop.
                assert config['category'] == 'ART_AND_DESIGN'
                (raw / 'STOP').unlink()
            command = [sys.executable, '-u', 'collection/play_store/run.py',
                       '--category', config['category'], '--run-name', name,
                       '--target-apps', str(config['target_apps']), '--reviews-only',
                       '--retry-errors', '--allow-partial-chart']
            if limit is not None:
                command += ['--review-limit', str(limit)]
            if app_id:
                command += ['--recover-app', app_id]
            for setting in ('discovery_window_minutes', 'discovery_min_new_apps', 'discovery_max_minutes'):
                if setting in policy:
                    command += ['--' + setting.replace('_', '-'), str(policy[setting])]
            stdout = output / f'{name}_{stamp}.log'
            stderr = output / f'{name}_{stamp}_errors.log'
            with stdout.open('x', encoding='utf-8') as log, stderr.open('x', encoding='utf-8') as errors:
                child = subprocess.Popen(command, stdout=log, stderr=errors,
                                         creationflags=subprocess.CREATE_NO_WINDOW)
            record = {'run_name': name, 'category': config['category'], 'pid': child.pid,
                      'command': command, 'started_at': batch.now(), 'before': before,
                      'stdout': str(stdout), 'stderr': str(stderr)}
            batch.save_json(out / 'process.json', record)
            jobs.append((child, record, raw, out))
        try:
            while True:
                for child, record, raw, out in jobs:
                    record['exit_code'] = child.poll()
                    record['progress'] = batch.read_if_present(out / 'status.json')
                    if (output / 'STOP').exists() or shutil.disk_usage('.').free < batch.MIN_FREE_BYTES:
                        (raw / 'STOP').touch(exist_ok=True)
                finished = all(child.poll() is not None for child, *_ in jobs)
                batch.save_json(output / 'status.json', {
                    'updated_at': batch.now(), 'supervisor_pid': os.getpid(),
                    'state': 'finished' if finished else 'running',
                    'jobs': [record for _, record, *_ in jobs]})
                if finished:
                    break
                time.sleep(15)
        except BaseException:
            for child, _, raw, _ in jobs:
                if child.poll() is None:
                    (raw / 'STOP').touch(exist_ok=True)
            raise
        for _, record, _, out in jobs:
            validation = batch.read_if_present(out / 'validation.json')
            for item in state['categories']:
                if item['run_name'] == record['run_name']:
                    item['progress'] = record['progress']
                    item['exit_code'] = record['exit_code']
                    item['validation_flags'] = [k for k, v in validation.get('collection_checks', {}).items() if not v]
                    item['state'] = 'complete' if record['exit_code'] == 0 and validation.get('collection_passed') else 'incomplete'
                    item['source_and_coverage_notes'] = validation.get('source_and_coverage_notes', [])
        batch.publish(queue, state)
        if any(record['exit_code'] != 0 for _, record, *_ in jobs):
            raise RuntimeError('Some recovery jobs did not finish successfully; see status.json')


if __name__ == '__main__':
    main()
