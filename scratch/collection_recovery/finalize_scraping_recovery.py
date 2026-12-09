"""Verify the completed repair jobs and refresh the collection dashboard."""
import csv
import json
import msvcrt
from pathlib import Path
import sqlite3
import shutil
import sys
import time

sys.path.insert(0, str(Path('collection/play_store').resolve()))
import batch

output = Path('scratch/outputs/scraping_recovery')
initial = batch.read_if_present(output / 'status.json')
extra = batch.read_if_present(output / 'additional_recovery.json')
others = batch.read_if_present(output / 'integrity_other_categories.json')
assert initial.get('state') == 'finished', 'Initial repair jobs are still running'
assert all(job.get('exit_code') == 0 for job in initial['jobs'])
assert len(extra.get('jobs', [])) == 4 and all(job.get('exit_code') == 0 for job in extra['jobs'])
assert len(others.get('runs', [])) == 25 and all(row['collection_passed'] for row in others['runs'])
traces = batch.read_if_present(output / 'source_score_trace.json')
assert len(traces) == 14 and all(row['verified'] for row in traces)

rows = []
for raw in sorted(Path('data/raw/play_store').iterdir()):
    if not (raw / 'config.json').exists():
        continue
    config = batch.read_if_present(raw / 'config.json')
    out = Path('scratch/outputs/play_store') / raw.name
    status = batch.read_if_present(out / 'status.json')
    validation = batch.read_if_present(out / 'validation.json')
    assert validation.get('collection_passed'), f'{raw.name} still has collection failures'
    assert validation['checked_at'] >= status['updated_at'], f'{raw.name} validation is stale'
    finished = sum(status['review_statuses'].get(key, 0) for key in ('end_reported', 'cap_reached'))
    assert finished == status['apps'], f'{raw.name} has unfinished reviews'
    rows.append({'run_name': raw.name, 'category': config['category'], 'apps': status['apps'],
                 'reviews': status['reviews'], 'chart_entries': status['chart_entries'],
                 'chart_apps_saved': status['chart_apps_saved'], 'collection_passed': True,
                 'source_and_coverage_notes': '; '.join(validation['source_and_coverage_notes'])})
assert len(rows) == 32

recovered = []
targets = [(job['run_name'], app_id) for job in extra['jobs'] for app_id in job['app_ids']]
targets += [('shopping_us_remaining_2026-10-21', 'com.ibotta.android'),
            ('social_us_remaining_2026-10-21', 'com.weareher.her')]
for name, app_id in targets:
    with sqlite3.connect(f'file:data/interim/play_store/{name}/collection.sqlite?mode=ro', uri=True) as db:
        app = db.execute('SELECT category,metadata FROM apps WHERE app_id=?', (app_id,)).fetchone()
        assert app is not None, app_id
        review_status = db.execute('SELECT status FROM progress WHERE app_id=?', (app_id,)).fetchone()[0]
        assert review_status in ('end_reported', 'cap_reached')
        count = db.execute('SELECT COUNT(*) FROM reviews WHERE app_id=?', (app_id,)).fetchone()[0]
        recovered.append({'category': app[0], 'app_id': app_id, 'title': json.loads(app[1])['title'],
                          'reviews_saved': count, 'review_status': review_status})
with (output / 'recovered_apps.csv').open('w', newline='', encoding='utf-8') as handle:
    writer = csv.DictWriter(handle, fieldnames=list(recovered[0]))
    writer.writeheader()
    writer.writerows(recovered)
before_list = output / 'unresolved_empty_listings.json'
if before_list.exists() and not (output / 'empty_listings_before_recovery.json').exists():
    shutil.copy2(before_list, output / 'empty_listings_before_recovery.json')
batch.save_json(before_list, [])
with (output / 'category_integrity.csv').open('w', newline='', encoding='utf-8') as handle:
    writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)

queue = Path('scratch/outputs/play_store/remaining_2026-10-21')
with (queue / 'supervisor.lock').open('a+b') as lock:
    lock.seek(0)
    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
    state = batch.read_if_present(queue / 'status.json')
    for item in state['categories']:
        out = Path('scratch/outputs/play_store') / item['run_name']
        validation = batch.read_if_present(out / 'validation.json')
        item['progress'] = batch.read_if_present(out / 'status.json')
        item.update(state='complete', validation_flags=[], collection_passed=True,
                    source_and_coverage_notes=validation['source_and_coverage_notes'])
    state.update(state='queue_finished',
                 message='Collection integrity checks passed. Source-provided values and observed chart depths are preserved; sampling shortfalls are recorded separately.')
    batch.record_event(queue, 'scraping_recovery_verified', recovered_apps=len(recovered), categories_verified=len(rows))
    batch.publish(queue, state)

summary = {'verified_at': batch.now(), 'collection_passed': True,
           'categories_verified': len(rows), 'recovered_apps': recovered,
           'art_design': next(row for row in rows if row['category'] == 'ART_AND_DESIGN'),
           'original_art_reviews': initial['jobs'][0]['before']['reviews'],
           'source_score_examples_verified': len(traces),
           'note': 'No source values cleaned. Original chart snapshots and prior raw responses retained.'}
batch.save_json(output / 'summary.json', summary)
print(json.dumps(summary, indent=2), flush=True)
