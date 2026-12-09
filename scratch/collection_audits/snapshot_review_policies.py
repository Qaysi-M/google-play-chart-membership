"""Snapshot per-app counts and category policy context before a queue restart."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

ROOT = Path('.')
QUEUE = ROOT / 'scratch/outputs/play_store/remaining_2026-10-21'
TERMINAL = {'complete', 'complete_with_flags', 'incomplete', 'failed', 'discovery_exhausted'}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def snapshot_apps(item, config_path, new_policy, recorded_at):
    run_name = config_path.parent.name
    config = read_json(config_path)
    work = ROOT / 'data/interim/play_store' / run_name
    policy_path = work / 'collection_policy.json'
    previous = read_json(policy_path) if policy_path.exists() else config
    resume = bool(item and item['state'] not in TERMINAL)
    after = new_policy if resume else previous
    database = work / 'collection.sqlite'
    if not database.exists():
        return []
    db = sqlite3.connect(f'file:{database.as_posix()}?mode=ro', uri=True)
    try:
        counts = dict(db.execute('SELECT app_id,COUNT(*) FROM reviews GROUP BY app_id'))
        apps = db.execute('''SELECT a.app_id,p.status FROM apps a
                             LEFT JOIN progress p ON a.app_id=p.app_id''').fetchall()
    finally:
        db.close()
    rows = []
    for app_id, status in apps:
        row = {'recorded_at':recorded_at, 'run_name':run_name,
               'category':config.get('category'), 'app_id':app_id,
               'saved_reviews':counts.get(app_id,0), 'review_status':status or 'not_started',
               'category_action':'resume' if resume else 'leave untouched',
               'already_ended_no_more_requests':status == 'end_reported',
               'policy_scope':'category setting at snapshot; not a claim about all earlier pages',
               'category_policy_history':str(config_path.parent/'policy_history.jsonl'),
               'app_policy_history':str(config_path.parent/'app_review_policy_history.jsonl')}
        for key in ('review_limit','discovery_window_minutes','discovery_min_new_apps','discovery_max_minutes'):
            fallback = 'uncapped' if key == 'review_limit' else 'not configured'
            row['before_'+key] = previous.get(key) or fallback
            row['after_'+key] = after.get(key) or fallback
        rows.append(row)
    return rows


def main():
    queue = read_json(QUEUE/'status.json')
    assert queue['state'] == 'stopped', 'Stop the queue before taking a policy transition snapshot.'
    policy = read_json(QUEUE/'collection_policy.json')
    items = {item['run_name']:item for item in queue['categories']}
    recorded_at = datetime.now(timezone.utc).isoformat()
    destination = QUEUE / ('app_policy_snapshot_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.csv')
    rows = []
    for config_path in sorted((ROOT/'data/raw/play_store').glob('*/config.json')):
        rows.extend(snapshot_apps(items.get(config_path.parent.name), config_path, policy, recorded_at))
    with destination.open('x',encoding='utf-8',newline='') as handle:
        writer = csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with (QUEUE/'policy_changes.jsonl').open('a',encoding='utf-8') as handle:
        handle.write(json.dumps({'at':recorded_at,'policy':policy,
            'reason':'Review cap reduced to 5000 for unfinished/future categories only; saved surplus preserved. App-level audit added; completed categories not revisited.',
            'app_snapshot':destination.as_posix(),'apps_in_snapshot':len(rows)})+'\n')
    print(json.dumps({'snapshot':destination.as_posix(),'apps':len(rows)}))


if __name__ == '__main__':
    main()
