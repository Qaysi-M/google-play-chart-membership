"""Resumable Google Play category collection. Run from the project root."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import importlib
import importlib.metadata
import json
from pathlib import Path
import sys
import time

from storage import (CHART_DIR, ROOT, connect, encode, export_apps, fetch_chart,
                     now, read_json, save_json, store_review_page)
from transport import install_transport, task_context
from queries import art_queries, auto_queries, beauty_queries
from categories import CATEGORY_NAMES, category_queries
from review_pages import fetch_page
from collection_policy import DEFAULT_POLICY, apply_review_cap, review_budget, capped_rows, DiscoveryBudget
from review_audit import record_app_policy, record_policy_application

import google_play_scraper as api
from google_play_scraper.constants.element import ElementSpecs
from google_play_scraper.constants.request import Formats

CATEGORY = 'ART_AND_DESIGN'
QUERY_BUILDERS = {'ART_AND_DESIGN': art_queries, 'AUTO_AND_VEHICLES': auto_queries,
                  'BEAUTY': beauty_queries}
CONFIG = {'category': CATEGORY, 'country': 'us', 'language': 'en', 'target_apps': 2000,
          'chart': 'TOP_FREE', 'free_only': True, 'review_page_size': 4500,
          'review_limit': None, 'request_interval_seconds': 0.25, 'workers': 6,
          'sampling': 'All eligible chart apps, then search-discovered apps; not random.'}
POLICY = dict(DEFAULT_POLICY)


def prepare(raw, work):
    raw.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    config_path = raw / 'config.json'
    if config_path.exists() and read_json(config_path) != CONFIG:
        raise ValueError('Configuration changed; use a separate run directory.')
    if not config_path.exists():
        save_json(config_path, CONFIG)
        queries = QUERY_BUILDERS[CATEGORY]() if CATEGORY in QUERY_BUILDERS else category_queries(CATEGORY)
        save_json(raw / 'queries.json', queries)
        save_json(raw / 'versions.json', {'python': sys.version,
                  'python_scraper': importlib.metadata.version('google-play-scraper'),
                  'node_scraper': read_json(CHART_DIR / 'package.json')['dependencies']['google-play-scraper']})
    db = connect(work / 'collection.sqlite')
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS candidates(app_id TEXT PRIMARY KEY, source TEXT, status TEXT DEFAULT 'pending', error TEXT);
      CREATE TABLE IF NOT EXISTS searches(query TEXT PRIMARY KEY, collected_at TEXT, hits INTEGER, error TEXT);
      CREATE TABLE IF NOT EXISTS errors(at TEXT, stage TEXT, app_id TEXT, error TEXT);
    ''')
    with db:
        db.execute("UPDATE candidates SET status='invalid_identifier',error='Search result had no app ID' WHERE app_id IS NULL OR app_id=''")
    return db


def planned_queries(raw):
    queries = read_json(raw / 'queries.json')
    extra = raw / 'extra_queries.json'
    if extra.exists():
        queries += read_json(extra)
    return list(dict.fromkeys(queries))


def record_error(db, stage, app_id, error):
    with db:
        db.execute('INSERT INTO errors VALUES (?, ?, ?, ?)', (now(), stage, app_id, str(error)))


def append_raw(raw, name, row):
    with (raw / name).open('a', encoding='utf-8') as handle:
        handle.write(encode(row) + '\n')


def retry_call(function):
    for attempt in range(3):
        try:
            return function()
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))


def metadata_task(app_id):
    task_context.set({'stage': 'metadata', 'app_id': app_id})
    module = importlib.import_module('google_play_scraper.features.app')
    request = importlib.import_module('google_play_scraper.utils.request')
    url = Formats.Detail.build(app_id=app_id, lang='en', country='us')
    # The public wrapper retries a 404 without a country. Keep this study's
    # storefront explicit even when a particular listing is unavailable.
    def fetch_listing():
        details = module.parse_dom(request.get(url), app_id, url)
        # A response with no usable listing is a fetch/parse failure, not
        # evidence that the app belongs to another category or is paid.
        if not details.get('genreId') or not isinstance(details.get('free'), bool):
            raise ValueError('Listing missing category or price eligibility fields; retry required')
        return details

    details = retry_call(fetch_listing)
    if details.get('genreId') != CATEGORY or details.get('free') is not True:
        return {'eligible': False, 'details': details, 'permissions': None, 'at': now()}
    permission_error = None
    try:
        task_context.set({'stage': 'permissions', 'app_id': app_id})
        permissions = retry_call(lambda: api.permissions(app_id, lang='en', country='us'))
    except Exception as error:
        permissions, permission_error = None, str(error)
    return {'eligible': True, 'details': details, 'permissions': permissions,
            'permission_error': permission_error, 'at': now()}


def collect_metadata(db, pool, raw, report, app_ids=None):
    remaining = CONFIG['target_apps'] - db.execute('SELECT COUNT(*) FROM apps').fetchone()[0]
    if app_ids is None:
        rows = db.execute("SELECT app_id,source FROM candidates WHERE status='pending' ORDER BY CASE WHEN source='chart' THEN 0 ELSE 1 END, rowid LIMIT ?",
                          (max(0, min(remaining, 60)),)).fetchall()
    else:
        # Explicit recovery may add a skipped chart app after the target was
        # reached. Preserve all previously collected apps rather than replace one.
        rows = []
        for app_id in dict.fromkeys(app_ids):
            candidate = db.execute('SELECT app_id,source FROM candidates WHERE app_id=? AND NOT EXISTS (SELECT 1 FROM apps WHERE apps.app_id=candidates.app_id)', (app_id,)).fetchone()
            if candidate:
                rows.append(candidate)
    futures = {pool.submit(metadata_task, app_id): (app_id, source) for app_id, source in rows}
    for future in as_completed(futures):
        app_id, source = futures[future]
        try:
            result = future.result()
            append_raw(raw, 'app_records.jsonl', dict(result, app_id=app_id, discovery=source))
            with db:
                db.execute('UPDATE candidates SET status=? WHERE app_id=?',
                           ('accepted' if result['eligible'] else 'ineligible', app_id))
                if result['eligible']:
                    db.execute('INSERT OR IGNORE INTO apps VALUES (?, ?, ?, ?, ?, ?)',
                      (app_id, CATEGORY, result['at'], source, encode(result['details']), encode(result['permissions'])))
            if result.get('permission_error'):
                record_error(db, 'permissions', app_id, result['permission_error'])
        except Exception as error:
            with db:
                db.execute("UPDATE candidates SET status='error',error=? WHERE app_id=?", (str(error), app_id))
            record_error(db, 'metadata', app_id, error)
        report('collecting app details')
    return len(rows)


def search_task(query):
    task_context.set({'stage': 'search', 'query': query})
    return retry_call(lambda: api.search(query, n_hits=250, lang='en', country='us'))


def discover(db, pool, queries, raw, report, with_reviews=False):
    pending = []
    if with_reviews:
        pending = db.execute('''SELECT a.app_id, COALESCE(p.pages,0), p.token FROM apps a
          LEFT JOIN progress p ON a.app_id=p.app_id
          WHERE p.status IS NULL OR p.status='more_available'
          ORDER BY COALESCE(p.pages,0), a.rowid LIMIT ?''', (2 * len(queries),)).fetchall()
    futures = {}
    for i, query in enumerate(queries):
        futures[pool.submit(search_task, query)] = ('search', query)
        for app_id, pages, token in pending[2*i:2*i+2]:
            count = review_budget(db, app_id, POLICY['review_limit'], CONFIG['review_page_size'])
            future = pool.submit(review_task, app_id, json.loads(token) if token else None, count)
            futures[future] = ('reviews', (app_id, pages, token))
    for future in as_completed(futures):
        kind, value = futures[future]
        if kind == 'reviews':
            save_review_result(db, raw, value, future)
            report('discovering apps and collecting reviews')
            continue
        query = value
        try:
            rows = future.result()
            append_raw(raw, 'search_results.jsonl', {'query': query, 'at': now(), 'results': rows})
            with db:
                db.execute('INSERT OR REPLACE INTO searches VALUES (?, ?, ?, NULL)', (query, now(), len(rows)))
                for row in rows:
                    if (isinstance(row.get('appId'), str) and row['appId'].strip()
                            and row.get('genre') in CATEGORY_NAMES[CATEGORY]
                            and row.get('free') is True):
                        db.execute('INSERT OR IGNORE INTO candidates(app_id,source) VALUES (?, ?)',
                                   (row['appId'], 'search:' + query))
        except Exception as error:
            with db:
                db.execute('INSERT OR REPLACE INTO searches VALUES (?, ?, 0, ?)', (query, now(), str(error)))
            record_error(db, 'search', query, error)
        report('discovering apps and collecting reviews' if with_reviews else 'discovering apps')


def review_task(app_id, cursor, count=None):
    task_context.set({'stage': 'reviews', 'app_id': app_id})
    items, token = retry_call(lambda: fetch_page(app_id, cursor, count or CONFIG['review_page_size']))
    if token is not None and not isinstance(token, str):
        raise ValueError('Unexpected review continuation token; checkpoint preserved')
    rows = [{key: spec.extract_content(item) for key, spec in ElementSpecs.Review.items()} for item in items]
    if any(not row.get('reviewId') for row in rows):
        raise ValueError('Review page contains a missing identifier')
    return rows, token


def save_review_result(db, raw, previous_state, future):
    app_id, pages, previous = previous_state
    try:
        reviews, token = future.result()
        if token and (not reviews or (previous and json.loads(previous) == token)):
            raise ValueError('Review pagination stalled; checkpoint preserved')
        kept, resume_token, state = capped_rows(db, app_id, reviews, token,
            json.loads(previous) if previous else None, POLICY['review_limit'])
        saved_before = db.execute('SELECT COUNT(*) FROM reviews WHERE app_id=?', (app_id,)).fetchone()[0]
        append_raw(raw, 'review_pages.jsonl', {'app_id': app_id, 'collected_at': now(),
          'collection_policy': dict(POLICY),
          'page': pages + 1, 'input_token': json.loads(previous) if previous else None,
          'next_token': token, 'resume_token': resume_token, 'status': state, 'reviews': reviews})
        store_review_page(db, app_id, kept, resume_token, pages + 1, state)
        saved_after = db.execute('SELECT COUNT(*) FROM reviews WHERE app_id=?', (app_id,)).fetchone()[0]
        record_app_policy(raw, app_id, POLICY, 'review_page_saved', page=pages + 1,
                          saved_reviews_before=saved_before, saved_reviews_after=saved_after,
                          status_after=state)
    except Exception as error:
        record_error(db, 'reviews', app_id, error)
        with db:
            db.execute('INSERT OR REPLACE INTO progress VALUES (?, ?, ?, ?)',
                       (app_id, pages, previous or 'null', 'error'))


def collect_reviews(db, pool, raw, report, max_batches=None):
    batches = 0
    while True:
        if max_batches is not None and batches >= max_batches:
            break
        rows = db.execute('''SELECT a.app_id, COALESCE(p.pages,0), p.token FROM apps a
          LEFT JOIN progress p ON a.app_id=p.app_id
          WHERE p.status IS NULL OR p.status='more_available'
          ORDER BY COALESCE(p.pages,0), a.rowid LIMIT 12''').fetchall()
        if not rows or (raw / 'STOP').exists():
            break
        futures = {pool.submit(review_task, app_id, json.loads(token) if token else None,
                   review_budget(db, app_id, POLICY['review_limit'], CONFIG['review_page_size'])): (app_id, pages, token)
                   for app_id, pages, token in rows}
        batches += 1
        for future in as_completed(futures):
            save_review_result(db, raw, futures[future], future)
            report('collecting reviews')


def reporter(db, directory, chart):
    last = [0.0]
    directory.mkdir(parents=True, exist_ok=True)

    def report(stage, force=False):
        if not force and time.monotonic() - last[0] < 15:
            return
        last[0] = time.monotonic()
        counts = {name: db.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0] for name in ('apps','reviews','candidates','searches')}
        counts['historical_error_events'] = db.execute('SELECT COUNT(*) FROM errors').fetchone()[0]
        counts['failed_metadata_candidates'] = db.execute("SELECT COUNT(*) FROM candidates WHERE status='error'").fetchone()[0]
        progress = dict(db.execute('SELECT status,COUNT(*) FROM progress GROUP BY status'))
        charted = db.execute("SELECT COUNT(*) FROM apps WHERE discovery='chart'").fetchone()[0]
        status = dict(updated_at=now(), stage=stage, target=CONFIG['target_apps'], **counts,
                      chart_entries=len(chart['apps']), chart_apps_saved=charted,
                      chart_depth_complete=len(chart['apps']) == 200,
                      review_statuses=progress,
                      collection_policy=POLICY,
                      limitations='Search discovery is not random. end_reported means no further cursor returned, not proof of all worldwide reviews.')
        save_json(directory / 'status.json', status)
        title = CATEGORY_NAMES[CATEGORY][0].replace('&', '&amp;')
        document = f'<!doctype html><html><meta charset="utf-8"><meta http-equiv="refresh" content="30"><title>{title} collection</title>'
        document += '<style>body{max-width:960px;margin:50px auto;padding:20px;font:17px/1.6 system-ui;background:#f5f4ef;color:#193f3a}pre{white-space:pre-wrap;background:white;padding:24px;border-radius:12px}</style>'
        review_description = (f'Up to {POLICY["review_limit"]:,} newest accessible reviews per app; previously collected surplus is retained.'
                              if POLICY['review_limit'] else 'Reviews continue until no further cursor is returned.')
        document += f'<h1>{title} · U.S. Google Play</h1><p>Collection target: {CONFIG["target_apps"]:,} free apps, including the observed Top Free chart. {review_description} English requests; reviewer residence is unknown.</p>'
        if len(chart['apps']) < 200:
            document += f'<p>Only {len(chart["apps"])} chart entries were returned. Apps outside this snapshot retain an unknown top-200 label pending chart completeness verification.</p>'
        base = f'../../../../data/processed/play_store/{directory.name}/'
        document += '<pre>' + json.dumps(status, indent=2) + f'</pre><p>Download files appear when the export is written: <a href="{base}apps.csv">App features CSV</a> · <a href="{base}reviews.jsonl">Reviews JSONL</a></p></html>'
        (directory / 'index.html').write_text(document, encoding='utf-8')
        print(encode(status), flush=True)
    return report


def main():
    global CATEGORY
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--retry-errors', action='store_true')
    parser.add_argument('--allow-partial-chart', action='store_true',
                        help='Collect data with a short chart; unseen apps retain unknown chart labels')
    parser.add_argument('--category', choices=CATEGORY_NAMES, default=CATEGORY)
    parser.add_argument('--target-apps', type=int)
    parser.add_argument('--run-name', default='art_design_us_2026-10-21')
    parser.add_argument('--review-limit', type=int)
    parser.add_argument('--reviews-only', action='store_true',
                        help='Finish reviews for saved apps without further app discovery')
    parser.add_argument('--recover-app', action='append', default=[],
                        help='Retry a specific existing metadata candidate, even after the app target')
    parser.add_argument('--discovery-window-minutes', type=float, default=15)
    parser.add_argument('--discovery-min-new-apps', type=int, default=50)
    parser.add_argument('--discovery-max-minutes', type=float, default=60)
    args = parser.parse_args()
    if not args.run_name or Path(args.run_name).name != args.run_name or args.run_name in ('.', '..'):
        parser.error('--run-name must be a single directory name')
    CATEGORY = args.category
    CONFIG['category'] = CATEGORY
    if args.target_apps is not None:
        if args.target_apps < 200:
            parser.error('--target-apps must be at least 200 to include the chart')
        CONFIG['target_apps'] = args.target_apps
    name = args.run_name
    if args.review_limit is not None and args.review_limit < 1:
        parser.error('--review-limit must be positive')
    if min(args.discovery_window_minutes, args.discovery_min_new_apps, args.discovery_max_minutes) <= 0:
        parser.error('Discovery budgets must be positive')
    POLICY.update(review_limit=args.review_limit, discovery_window_minutes=args.discovery_window_minutes,
                  discovery_min_new_apps=args.discovery_min_new_apps, discovery_max_minutes=args.discovery_max_minutes)
    raw, work, exports = (ROOT / 'data' / kind / 'play_store' / name for kind in ('raw','interim','processed'))
    db = prepare(raw, work)
    policy_path = work / 'collection_policy.json'
    previous_policy = read_json(policy_path) if policy_path.exists() else None
    if previous_policy != POLICY:
        append_raw(raw, 'policy_history.jsonl', {'recorded_at': now(), 'policy': POLICY,
                   'note': 'Frozen original config and existing reviews preserved.'})
        save_json(policy_path, POLICY)
    shared_pacer = install_transport(raw / 'http', CONFIG['request_interval_seconds'])
    if shared_pacer and not (raw / f'chart_{CATEGORY}.json').exists():
        shared_pacer.wait()
    chart = fetch_chart(CATEGORY, CONFIG, raw)
    if len(chart['apps']) != 200 and not args.allow_partial_chart:
        raise ValueError('Full chart unavailable; do not assign negative chart labels')
    if len(chart['apps']) < 200 and not (raw / 'partial_chart_policy.json').exists():
        save_json(raw / 'partial_chart_policy.json', {
            'recorded_at': now(), 'returned_entries': len(chart['apps']),
            'policy': 'Continue collecting app data and reviews. Preserve unknown chart labels outside the observed snapshot; do not infer negative top-200 membership.'})
    with db:
        for row in chart['apps']:
            db.execute("INSERT OR IGNORE INTO candidates(app_id,source) VALUES (?, 'chart')", (row['appId'],))
        if args.retry_errors:
            db.execute("UPDATE candidates SET status='pending',error=NULL WHERE status='error'")
            db.execute("UPDATE progress SET status='more_available' WHERE status='error'")
    record_policy_application(db, raw, POLICY, previous_policy)
    apply_review_cap(db, POLICY['review_limit'])
    budget = DiscoveryBudget(work / 'discovery_progress.json',
        db.execute('SELECT COUNT(*) FROM apps').fetchone()[0],
        db.execute('SELECT COUNT(*) FROM searches').fetchone()[0], save_json)
    discovery_reason = None
    report = reporter(db, ROOT / 'scratch/outputs/play_store' / name, chart)
    report('starting', True)
    try:
        with ThreadPoolExecutor(max_workers=CONFIG['workers']) as pool:
            if args.recover_app and not (raw / 'STOP').exists():
                collect_metadata(db, pool, raw, report, args.recover_app)
            while not args.reviews_only and db.execute('SELECT COUNT(*) FROM apps').fetchone()[0] < CONFIG['target_apps']:
                if (raw / 'STOP').exists():
                    break
                if collect_metadata(db, pool, raw, report):
                    if (db.execute('SELECT COUNT(*) FROM apps').fetchone()[0] >= 200
                            and db.execute('SELECT COUNT(*) FROM progress').fetchone()[0] == 0):
                        collect_reviews(db, pool, raw, report, max_batches=1)
                    continue
                discovery_reason = budget.checkpoint(POLICY,
                    db.execute('SELECT COUNT(*) FROM apps').fetchone()[0],
                    db.execute('SELECT COUNT(*) FROM searches').fetchone()[0])
                if discovery_reason:
                    report(discovery_reason + '; collecting remaining reviews', True)
                    break
                completed = {row[0] for row in db.execute('SELECT query FROM searches')}
                queries = [query for query in planned_queries(raw) if query not in completed][:24]
                if not queries:
                    break
                discover(db, pool, queries, raw, report, with_reviews=True)
            exports.mkdir(parents=True, exist_ok=True)
            report('app discovery finished; collecting reviews', True)
            collect_reviews(db, pool, raw, report)
            for attempt in range(2):
                failed = db.execute("SELECT COUNT(*) FROM progress WHERE status='error'").fetchone()[0]
                if not failed or (raw / 'STOP').exists():
                    break
                report(f'cooldown before retrying {failed} failed review cursors', True)
                time.sleep(60)
                with db:
                    db.execute("UPDATE progress SET status='more_available' WHERE status='error'")
                collect_reviews(db, pool, raw, report)
        report('exporting saved data', True)
        export_apps(db, {CATEGORY: chart}, exports)
        count = db.execute('SELECT COUNT(*) FROM apps').fetchone()[0]
        pending = db.execute("SELECT COUNT(*) FROM apps a LEFT JOIN progress p ON a.app_id=p.app_id WHERE p.status IS NULL OR p.status NOT IN ('end_reported','cap_reached')").fetchone()[0]
        missing_recovery = [app_id for app_id in args.recover_app
                            if not db.execute('SELECT 1 FROM apps WHERE app_id=?', (app_id,)).fetchone()]
        stage = ('stopped by request; checkpoints saved' if (raw / 'STOP').exists() else
                 'recovery incomplete; requested apps still missing' if missing_recovery else
                 'review recovery finished; source values preserved' if args.reviews_only and pending == 0 else
                 'finished; completeness review required' if count == CONFIG['target_apps'] and pending == 0 else
                 discovery_reason + '; reviews finished under policy' if discovery_reason and pending == 0 else
                 'incomplete; see counts and errors')
        report(stage, True)
    except BaseException as error:
        record_error(db, 'run', '', error)
        exports.mkdir(parents=True, exist_ok=True)
        export_apps(db, {CATEGORY: chart}, exports)
        report('interrupted or failed; checkpoints saved', True)
        raise
    finally:
        db.close()
    if stage in ('finished; completeness review required', 'review recovery finished; source values preserved'):
        from validate import main as validate_main
        if validate_main(name) != 0:
            raise RuntimeError('Final exported-data validation failed; see validation.json')
    elif args.reviews_only and stage != 'stopped by request; checkpoints saved':
        raise RuntimeError('Review recovery remains incomplete; see saved status and errors')


if __name__ == '__main__':
    main()
