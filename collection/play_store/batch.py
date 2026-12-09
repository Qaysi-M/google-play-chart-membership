"""Run the remaining categories sequentially with persistent progress checks."""
import argparse
from datetime import datetime
import html
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import threading

from categories import CATEGORY_NAMES, REMAINING_CATEGORIES
from storage import ROOT, now, read_json, save_json

CHECK_SECONDS = 60
STALL_SECONDS = 30 * 60
MIN_FREE_BYTES = 20 * 1024 ** 3
TERMINAL = {'complete', 'complete_with_flags', 'incomplete', 'failed', 'discovery_exhausted'}
OUTPUT_LOCK = threading.RLock()


def read_if_present(path):
    return read_json(path) if path.exists() else {}


def paths(name):
    return (ROOT / 'data/raw/play_store' / name,
            ROOT / 'data/interim/play_store' / name,
            ROOT / 'scratch/outputs/play_store' / name)


def progress_key(status):
    return tuple(status.get(key, 0) for key in ('apps', 'reviews', 'searches', 'candidates')) + (
        json.dumps(status.get('review_statuses', {}), sort_keys=True),)


def outcome(status, validation):
    progress = status.get('review_statuses', {})
    if 'collection_passed' in validation:
        finished = progress.get('end_reported', 0) + progress.get('cap_reached', 0)
        if finished != status.get('apps'):
            return 'incomplete'
        return 'complete' if validation['collection_passed'] else 'failed'
    if status.get('apps') != 1000 or progress.get('end_reported', 0)+progress.get('cap_reached', 0) != 1000:
        return 'incomplete'
    if not validation:
        return 'failed'
    return 'complete' if validation.get('passed') else 'complete_with_flags'


def critical_failures(validation):
    if 'collection_checks' in validation:
        return [key for key, passed in validation['collection_checks'].items() if not passed]
    # Chart depth and returned score anomalies are recorded for analysis; they
    # do not justify losing the rest of the collection. Export corruption does.
    critical = {'target_number_of_distinct_apps', 'every_app_in_requested_category',
                'every_app_free', 'every_listing_requested_for_us_in_english',
                'chart_labels_match_snapshot', 'unseen_chart_labels_respect_snapshot_depth',
                'export_app_ids_match_database', 'review_identifiers_valid_and_joinable',
                'review_export_counts_match_database', 'capped_apps_meet_recorded_limit', 'database_integrity'}
    return [key for key, passed in validation.get('checks', {}).items()
            if key in critical and not passed]


def initial_state(name):
    return {'queue_name': name, 'created_at': now(), 'state': 'starting',
            'settings': {'target_apps': 1000, 'country': 'us', 'language': 'en',
                         'review_limit': None, 'check_seconds': CHECK_SECONDS,
                         'stall_seconds': STALL_SECONDS, 'minimum_free_gb': 20},
            'categories': [{'category': category, 'run_name': f'{category.lower()}_us_{name}',
                            'state': 'queued', 'attempts': 0}
                           for category in REMAINING_CATEGORIES]}


def record_event(directory, event, **details):
    row = {'at': now(), 'event': event, **details}
    with OUTPUT_LOCK:
        with (directory / 'checks.jsonl').open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(row) + '\n')
        print(json.dumps(row), flush=True)


def publish(directory, state):
    with OUTPUT_LOCK:
        _publish(directory, state)


def _publish(directory, state):
    state['checked_at'] = now()
    save_json(directory / 'status.json', state)
    esc = lambda value: html.escape(str(value), quote=True)
    document = '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="60">
<title>Google Play collection queue</title><style>
body{margin:0;background:#f5f4ef;color:#193f3a;font:16px/1.6 system-ui}main{max-width:1200px;margin:auto;padding:40px 22px}
h1{line-height:1.2}section{background:white;padding:22px;border-radius:14px;margin:20px 0;overflow:auto}
table{border-collapse:collapse;width:100%}th,td{padding:10px;text-align:left;border-bottom:1px solid #dfe7df}
a{color:#156d63}.muted{color:#617368}</style><main><h1>Google Play collection queue</h1>'''
    document += f'<p><strong>{esc(state["state"])}</strong> · Last check: {esc(state["checked_at"])}</p>'
    concurrency = state.get('settings', {}).get('concurrent_categories', 1)
    limit = state.get('settings', {}).get('review_limit')
    review_text = f'Up to {limit:,} newest accessible reviews per app (previous surplus retained)' if limit else 'Uncapped accessible review pages'
    document += f'<p>1,000 free apps per category · U.S./English requests · {review_text}. Up to {concurrency} categories run at a time; progress is checked every minute.</p>'
    if state.get('message'):
        document += f'<p>{esc(state["message"])}</p>'
    document += '<section><table><thead><tr><th>Category</th><th>Status</th><th>Apps</th><th>Reviews</th><th>Reviews finished for</th><th>Chart entries</th></tr></thead><tbody>'
    for item in state['categories']:
        status = item.get('progress', {})
        label = esc(CATEGORY_NAMES[item['category']][0])
        if status:
            label = f'<a href="../{esc(item["run_name"])}/index.html">{label}</a>'
        document += f'<tr><td>{label}</td><td>{esc(item["state"])}</td>'
        for value in [status.get('apps', 0), status.get('reviews', 0),
                      sum(status.get('review_statuses', {}).get(s, 0) for s in ('end_reported','cap_reached')), status.get('chart_entries', '')]:
            document += f'<td>{value:,}</td>' if isinstance(value, int) else f'<td>{esc(value)}</td>'
        document += '</tr>'
    document += '</tbody></table></section><p class="muted">Completed with flags means collection finished but validation has findings to review. A short chart leaves unseen apps with unknown chart membership. Search discovery is not random, and reported review pagination end does not establish worldwide completeness.</p></main></html>'
    (directory / 'index.html').write_text(document, encoding='utf-8')


def expand_queries(raw, work):
    """One recorded discovery extension; never replace the original plan."""
    destination = raw / 'extra_queries.json'
    if destination.exists() or not (work / 'collection.sqlite').exists():
        return 0
    existing = set(read_json(raw / 'queries.json'))
    with sqlite3.connect(f'file:{(work / "collection.sqlite").as_posix()}?mode=ro', uri=True) as db:
        metadata = [json.loads(row[0]) for row in db.execute('SELECT metadata FROM apps ORDER BY rowid DESC')]
    queries = []
    for row in metadata:
        for key in ('title', 'developer'):
            value = row.get(key)
            if isinstance(value, str) and len(value.strip()) > 2:
                queries.append(value.strip())
    queries = list(dict.fromkeys(query for query in queries if query not in existing))
    if queries:
        save_json(destination, queries)
        save_json(raw / 'extra_queries_provenance.json', {
            'created_at': now(), 'count': len(queries),
            'method': 'Previously collected app titles and developer names; same storefront and category screening.',
            'reason': 'Original search vocabulary exhausted below the 1000-app target.'})
    return len(queries)


def monitor(process, item, state, directory):
    raw, _, output = paths(item['run_name'])
    previous, last_change, last_check = None, time.monotonic(), 0
    stop_reason = None
    while process.poll() is None:
        elapsed = time.monotonic()
        if elapsed - last_check >= CHECK_SECONDS:
            last_check = elapsed
            status = read_if_present(output / 'status.json')
            item['progress'] = status
            key = progress_key(status)
            export_path = ROOT / 'data/processed/play_store' / item['run_name'] / 'reviews.jsonl'
            if export_path.exists():
                export_stat = export_path.stat()
                key += (export_stat.st_size, export_stat.st_mtime_ns)
            if key != previous:
                previous, last_change = key, elapsed
            if elapsed - last_change >= STALL_SECONDS:
                stop_reason = stop_reason or 'No measurable progress for 30 minutes; checkpointed stop requested.'
            if shutil.disk_usage(ROOT).free < MIN_FREE_BYTES:
                stop_reason = stop_reason or 'Less than 20 GB free disk space; checkpointed stop requested.'
            record_event(directory, 'progress_check', category=item['category'],
                         pid=process.pid, progress=status, seconds_without_progress=round(elapsed-last_change))
            publish(directory, state)
        if (directory / 'STOP').exists() or (raw / 'STOP').exists():
            stop_reason = stop_reason or 'Stopped by request.'
        if stop_reason:
            raw.mkdir(parents=True, exist_ok=True)
            (raw / 'STOP').touch(exist_ok=True)
            if state['state'] != 'stopping':
                state.update(state='stopping', message=stop_reason)
                record_event(directory, 'stop_requested', reason=stop_reason)
                publish(directory, state)
        time.sleep(1)
    item['progress'] = read_if_present(output / 'status.json')
    if (directory / 'STOP').exists() or (raw / 'STOP').exists():
        stop_reason = stop_reason or 'Stopped by request.'
    return process.returncode, stop_reason


def run_category(item, state, directory):
    raw, work, output = paths(item['run_name'])
    output.mkdir(parents=True, exist_ok=True)
    while True:
        if (directory / 'STOP').exists() or (raw / 'STOP').exists():
            return 'Stopped by request. Remove both STOP files only when resuming intentionally.'
        if shutil.disk_usage(ROOT).free < MIN_FREE_BYTES:
            return 'Less than 20 GB free disk space; queue stopped before starting another collector.'
        item['attempts'] += 1
        item['state'] = 'running'
        state['state'] = 'running'
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        command = [sys.executable, '-u', 'collection/play_store/run.py', '--category', item['category'],
                   '--target-apps', '1000', '--run-name', item['run_name'],
                   '--allow-partial-chart', '--retry-errors']
        for setting in ('review_limit', 'discovery_window_minutes', 'discovery_min_new_apps', 'discovery_max_minutes'):
            value = state.get('settings', {}).get(setting)
            if value is not None:
                command += ['--'+setting.replace('_','-'), str(value)]
        log = output / f'batch_{stamp}_{item["attempts"]}.log'
        errors = output / f'batch_{stamp}_{item["attempts"]}_errors.log'
        with log.open('x', encoding='utf-8') as stdout, errors.open('x', encoding='utf-8') as stderr:
            process = subprocess.Popen(command, cwd=ROOT, stdout=stdout, stderr=stderr,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            save_json(output / 'process.json', {'pid': process.pid, 'started_at': now(),
                      'command': command, 'queue': str(directory.relative_to(ROOT)),
                      'stdout': str(log.relative_to(ROOT)), 'stderr': str(errors.relative_to(ROOT))})
            record_event(directory, 'category_started', category=item['category'], pid=process.pid)
            publish(directory, state)
            code, stop_reason = monitor(process, item, state, directory)
        item['exit_code'] = code
        if stop_reason:
            item['state'] = 'stopped'
            return stop_reason
        status = item['progress']
        validation = read_if_present(output / 'validation.json')
        item['validation_flags'] = [key for key, passed in validation.get('checks', {}).items() if not passed]
        critical = critical_failures(validation)
        if critical:
            item['state'] = 'failed'
            return 'Data integrity check failed: ' + ', '.join(critical)
        result = outcome(status, validation)
        if result.startswith('complete'):
            item['state'] = result
            record_event(directory, 'category_finished', category=item['category'], outcome=result,
                         progress=status, flags=item['validation_flags'])
            return None
        if status.get('stage', '').startswith(('discovery_time_budget_reached', 'discovery_yield_exhausted')):
            item['state'] = 'discovery_exhausted'
            batch_reason = status['stage']
            record_event(directory, 'discovery_budget_finished', category=item['category'], progress=status, reason=batch_reason)
            return None
        if status.get('apps', 0) < 1000 and status.get('stage') == 'incomplete; see counts and errors':
            added = expand_queries(raw, work)
            if added:
                record_event(directory, 'extended_search_plan', category=item['category'], queries=added)
                continue
        # One additional resume can recover transient network/review errors.
        # A fully exhausted search plan is recorded as a shortfall and skipped.
        exhausted = (status.get('stage') == 'incomplete; see counts and errors'
                     and status.get('apps', 0) < 1000
                     and sum(status.get('review_statuses', {}).get(s, 0) for s in ('end_reported','cap_reached')) == status.get('apps', 0))
        if not exhausted and not item.get('recovery_attempted'):
            item['recovery_attempted'] = True
            item['state'] = 'retry_cooldown'
            publish(directory, state)
            record_event(directory, 'retry_cooldown', category=item['category'], seconds=120)
            for _ in range(120):
                if (directory / 'STOP').exists():
                    return 'Stopped by request during retry cooldown.'
                time.sleep(1)
            continue
        item['state'] = 'incomplete' if status else 'failed'
        record_event(directory, 'category_unfinished', category=item['category'], progress=status, exit_code=code)
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queue-name', required=True)
    args = parser.parse_args()
    if Path(args.queue_name).name != args.queue_name or args.queue_name in ('', '.', '..'):
        parser.error('--queue-name must be a single directory name')
    directory = ROOT / 'scratch/outputs/play_store' / args.queue_name
    directory.mkdir(parents=True, exist_ok=True)
    # Windows releases the byte-range lock if the supervisor exits or crashes.
    import msvcrt
    with (directory / 'supervisor.lock').open('a+b') as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b'0')
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        state = read_if_present(directory / 'status.json') or initial_state(args.queue_name)
        state.update(supervisor_pid=os.getpid(), message='')
        if not (directory / 'plan.json').exists():
            save_json(directory / 'plan.json', state)
        try:
            for item in state['categories']:
                if item['state'] in TERMINAL:
                    continue
                reason = run_category(item, state, directory)
                if reason:
                    state.update(state='stopped', message=reason)
                    publish(directory, state)
                    return
                publish(directory, state)
            state.update(state='queue_finished', message='All queued categories have been attempted. Review category status and validation flags.')
            publish(directory, state)
        except BaseException as error:
            for item in state['categories']:
                if item['state'] == 'running':
                    raw, _, _ = paths(item['run_name'])
                    raw.mkdir(parents=True, exist_ok=True)
                    (raw / 'STOP').touch(exist_ok=True)
            state.update(state='supervisor_error', message=str(error))
            publish(directory, state)
            raise


if __name__ == '__main__':
    main()
