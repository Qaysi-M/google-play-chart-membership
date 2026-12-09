"""Retry other candidates affected by the same empty-listing rejection bug."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path('collection/play_store').resolve()))
import batch
from parallel_batch import AttachedProcess

output = Path('scratch/outputs/scraping_recovery')
records = batch.read_if_present(output / 'unresolved_empty_listings.json')
runs = {}
for row in records:
    runs.setdefault(row['run_name'], []).append(row['app_id'])
# Leave room for Art & Design in the shared three-category schedule.
while True:
    status = batch.read_if_present(output / 'status.json')
    if status and all(job.get('exit_code') is not None for job in status['jobs']
                      if job['category'] in ('SHOPPING', 'SOCIAL')):
        break
    time.sleep(10)
os.environ['PLAY_STORE_RATE_DB'] = str(Path('data/interim/play_store/remaining_2026-10-21/shared_pacing.sqlite').resolve())
jobs = batch.read_if_present(output / 'additional_recovery.json').get('jobs', [])
for name, app_ids in runs.items():
    if any(job['run_name'] == name and job.get('exit_code') == 0 for job in jobs):
        continue
    raw, work, out = batch.paths(name)
    config = batch.read_if_present(raw / 'config.json')
    policy = batch.read_if_present(work / 'collection_policy.json')
    previous = batch.read_if_present(out / 'process.json')
    # Windows can reuse a long-finished collector PID for a system service.
    old_name = subprocess.run(['powershell.exe', '-NoProfile', '-Command',
        f"(Get-Process -Id {int(previous['pid'])} -ErrorAction SilentlyContinue).ProcessName"],
        capture_output=True, text=True).stdout.strip()
    if old_name.lower().startswith('python'):
        attached = AttachedProcess(previous['pid'])
        try:
            assert attached.poll() is not None
        finally:
            attached.close()
    assert not (raw / 'STOP').exists()
    command = [sys.executable, '-u', 'collection/play_store/run.py', '--category', config['category'],
               '--run-name', name, '--target-apps', str(config['target_apps']),
               '--reviews-only', '--retry-errors', '--allow-partial-chart',
               '--review-limit', str(policy['review_limit'])]
    for setting in ('discovery_window_minutes', 'discovery_min_new_apps', 'discovery_max_minutes'):
        command += ['--' + setting.replace('_', '-'), str(policy[setting])]
    for app_id in app_ids:
        command += ['--recover-app', app_id]
    stamp = time.strftime('%Y%m%d_%H%M%S')
    stdout = output / f'{name}_{stamp}.log'
    stderr = output / f'{name}_{stamp}_errors.log'
    with stdout.open('x', encoding='utf-8') as log, stderr.open('x', encoding='utf-8') as errors:
        child = subprocess.Popen(command, stdout=log, stderr=errors, creationflags=subprocess.CREATE_NO_WINDOW)
    job = {'run_name': name, 'category': config['category'], 'app_ids': app_ids,
           'pid': child.pid, 'started_at': batch.now(), 'command': command,
           'stdout': str(stdout), 'stderr': str(stderr), 'exit_code': None}
    batch.save_json(out / 'process.json', job)
    jobs.append(job)
    while child.poll() is None:
        job['progress'] = batch.read_if_present(out / 'status.json')
        batch.save_json(output / 'additional_recovery.json', {'updated_at': batch.now(), 'jobs': jobs})
        if (output / 'STOP').exists():
            (raw / 'STOP').touch(exist_ok=True)
        time.sleep(10)
    job['exit_code'] = child.returncode
    job['progress'] = batch.read_if_present(out / 'status.json')
    batch.save_json(output / 'additional_recovery.json', {'updated_at': batch.now(), 'jobs': jobs})
    if child.returncode:
        raise RuntimeError(f'{name} recovery failed; see {stderr}')
