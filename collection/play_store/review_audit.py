"""Append-only, per-app records of review policy applications and saved pages."""
from datetime import datetime, timezone
import json


def record_app_policy(raw, app_id, policy, event, **details):
    row = {'recorded_at': datetime.now(timezone.utc).isoformat(),
           'app_id': app_id, 'event': event, 'policy': dict(policy), **details}
    with (raw / 'app_review_policy_history.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(row) + '\n')


def record_policy_application(db, raw, policy, previous_policy):
    counts = dict(db.execute('SELECT app_id,COUNT(*) FROM reviews GROUP BY app_id'))
    rows = db.execute('''SELECT a.app_id,p.status FROM apps a
                        LEFT JOIN progress p ON a.app_id=p.app_id''').fetchall()
    for app_id, status in rows:
        record_app_policy(raw, app_id, policy, 'policy_applied_on_resume',
                          previous_category_policy=previous_policy,
                          saved_reviews_before=counts.get(app_id, 0),
                          status_before=status or 'not_started',
                          review_collection_already_ended=status == 'end_reported')
