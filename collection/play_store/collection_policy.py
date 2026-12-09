"""Review caps and persistent discovery budgets, separate from frozen raw config."""
import json
import time

DEFAULT_POLICY = {'review_limit': None, 'discovery_window_minutes': 15,
                  'discovery_min_new_apps': 50, 'discovery_max_minutes': 60}
REVIEW_FINISHED = ('end_reported', 'cap_reached')


def apply_review_cap(db, limit):
    if limit is None:
        with db:
            db.execute("UPDATE progress SET status='more_available' WHERE status='cap_reached'")
        return
    counts = dict(db.execute('SELECT app_id,COUNT(*) FROM reviews GROUP BY app_id'))
    progress = db.execute('SELECT app_id,status FROM progress').fetchall()
    with db:
        for app_id, status in progress:
            if status == 'end_reported':
                continue
            if counts.get(app_id, 0) >= limit:
                db.execute("UPDATE progress SET status='cap_reached' WHERE app_id=?", (app_id,))
            elif status == 'cap_reached':
                db.execute("UPDATE progress SET status='more_available' WHERE app_id=?", (app_id,))


def review_budget(db, app_id, limit, page_size):
    if limit is None:
        return page_size
    count = db.execute('SELECT COUNT(*) FROM reviews WHERE app_id=?', (app_id,)).fetchone()[0]
    return max(0, min(page_size, limit-count))


def capped_rows(db, app_id, reviews, token, previous_token, limit):
    if limit is None:
        return reviews, token, 'more_available' if token else 'end_reported'
    existing = {row[0] for row in db.execute('SELECT review_id FROM reviews WHERE app_id=?', (app_id,))}
    room = max(0, limit-len(existing))
    unique = []
    seen = set(existing)
    for row in reviews:
        if row['reviewId'] not in seen:
            unique.append(row)
            seen.add(row['reviewId'])
    kept = unique[:room]
    capped = len(unique)>room or (token is not None and len(existing)+len(kept)>=limit)
    # Retain the INPUT cursor at a cap: a future larger cap can replay this
    # page and deduplicate it, without skipping any unretained review rows.
    if capped:
        return kept, previous_token, 'cap_reached'
    return kept, token, 'more_available' if token else 'end_reported'


def discovery_stop(state, policy, apps, searches):
    if not policy.get('discovery_max_minutes'):
        return None
    if state['elapsed_seconds'] >= policy['discovery_max_minutes']*60:
        return 'discovery_time_budget_reached'
    window = state['elapsed_seconds']-state['window_start_seconds']
    if window >= policy['discovery_window_minutes']*60:
        if searches > state['window_start_searches'] and apps-state['window_start_apps'] < policy['discovery_min_new_apps']:
            return 'discovery_yield_exhausted'
        state.update(window_start_seconds=state['elapsed_seconds'], window_start_apps=apps,
                     window_start_searches=searches)
    return None


class DiscoveryBudget:
    def __init__(self, path, apps, searches, save):
        self.path, self.save = path, save
        self.state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
            'elapsed_seconds': 0, 'window_start_seconds': 0,
            'window_start_apps': apps, 'window_start_searches': searches}
        self.last = time.monotonic()

    def checkpoint(self, policy, apps, searches):
        current = time.monotonic()
        self.state['elapsed_seconds'] += current-self.last
        self.last = current
        reason = self.state.get('stop_reason') or discovery_stop(self.state, policy, apps, searches)
        if reason:
            self.state['stop_reason'] = reason
        self.save(self.path, self.state)
        return reason
