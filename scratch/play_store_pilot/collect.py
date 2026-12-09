"""Small, resumable access pilot. Run from the project root; not a random sample."""
import argparse
import csv
import hashlib
import html
import importlib
import importlib.metadata
import io
import json
from pathlib import Path
import socket
import sqlite3
import ssl
import sys
import time
from urllib.request import urlopen
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'collection' / 'play_store'))
from storage import connect, encode, export_apps, fetch_chart, now, save_json, store_review_page


def token_to_dict(token):
    if token is None:
        return None
    result = {key: getattr(token, key) for key in token.__slots__}
    for key, value in result.items():
        if hasattr(value, 'value'):
            result[key] = value.value
    return result


def install_transport(output, delay):
    """Capture original HTTP bodies, enforce TLS verification, pace every request."""
    transport = importlib.import_module('google_play_scraper.utils.request')
    last_request = [0.0]
    errors = []
    ssl._create_default_https_context = ssl.create_default_context

    def audited_open(request):
        time.sleep(max(0, delay - (time.monotonic() - last_request[0])))
        last_request[0] = time.monotonic()
        event = {'at': now(), 'url': getattr(request, 'full_url', request)}
        request_id = uuid.uuid4().hex
        try:
            with urlopen(request, timeout=30, context=ssl.create_default_context()) as response:
                body = response.read()
                event.update(status=response.status, sha256=hashlib.sha256(body).hexdigest())
            (output / 'http' / (request_id + '.bin')).write_bytes(body)
            return io.BytesIO(body)
        except Exception as error:
            event['error'] = str(error)
            errors.append(event)
            raise
        finally:
            save_json(output / 'http' / (request_id + '.json'), event)

    (output / 'http').mkdir(exist_ok=True)
    transport.urlopen = audited_open
    return errors


def collect_apps(db, category, queries, config, chart, output, api, errors):
    existing = db.execute('SELECT COUNT(*) FROM apps WHERE category=?', (category,)).fetchone()[0]
    if existing >= config['apps_per_category']:
        return
    chart_apps = chart['apps'] if chart else []
    sources = [('chart', chart_apps[:1])]
    for query in queries:
        rows = api.search(query, n_hits=30, lang=config['language'], country=config['country'])
        save_json(output / 'search' / (category + '_' + hashlib.sha256(query.encode()).hexdigest()[:12] + '.json'),
                  {'query': query, 'collected_at': now(), 'results': rows})
        sources.append(('search:' + query, rows))
    chart_ids = {row['appId'] for row in chart_apps}
    seen = set()
    for source, candidates in sources:
        for candidate in candidates:
            app_id = candidate['appId']
            if app_id in seen or (source.startswith('search:') and app_id in chart_ids):
                continue
            seen.add(app_id)
            if db.execute('SELECT 1 FROM apps WHERE app_id=?', (app_id,)).fetchone():
                continue
            try:
                details = api.app(app_id, lang=config['language'], country=config['country'])
                if details.get('genreId') != category or details.get('free') is not True:
                    continue
                permissions = None
                try:
                    permissions = api.permissions(app_id, lang=config['language'], country=config['country'])
                except Exception as error:
                    errors.append({'app_id': app_id, 'stage': 'permissions', 'error': str(error)})
                with db:
                    db.execute('INSERT INTO apps VALUES (?, ?, ?, ?, ?, ?)',
                               (app_id, category, now(), source, encode(details), encode(permissions)))
                existing += 1
                print(f'{category}: {existing}/{config["apps_per_category"]} {app_id}', flush=True)
            except Exception as error:
                errors.append({'app_id': app_id, 'stage': 'metadata', 'error': str(error)})
            if existing >= config['apps_per_category']:
                return


def collect_reviews(db, app_id, config, api, transport_errors):
    module = importlib.import_module('google_play_scraper.features.reviews')
    progress = db.execute('SELECT pages, token, status FROM progress WHERE app_id=?', (app_id,)).fetchone()
    pages, cursor = 0, None
    if progress:
        pages, saved, status = progress
        if status in ('end_reported_unverified', 'stalled'):
            return
        cursor = json.loads(saved)
    token = module._ContinuationToken(**cursor) if cursor else None
    limit = config['review_pages_per_app']
    for _ in range(limit):
        before_errors = len(transport_errors)
        rows, next_token = api.reviews(app_id, lang=config['language'], country=config['country'],
          sort=api.Sort.NEWEST, count=config['reviews_per_page'], continuation_token=token)
        if len(transport_errors) != before_errors:
            raise RuntimeError('Review transport failed; cursor not advanced')
        next_cursor = token_to_dict(next_token)
        has_next = bool(next_cursor and next_cursor.get('token'))
        status = 'pilot_limit'
        if not has_next:
            # The upstream library can swallow parsing errors: never claim global completeness.
            status = 'end_reported_unverified'
        elif not rows or (cursor and cursor.get('token') == next_cursor.get('token')):
            status = 'stalled'
        pages += 1
        store_review_page(db, app_id, rows, next_cursor, pages, status)
        if status != 'pilot_limit':
            break
        cursor, token = next_cursor, next_token


def render_status(output, status):
    save_json(output / 'status.json', status)
    document = '<!doctype html><meta charset="utf-8"><title>Play Store pilot</title>'
    document += '<style>body{max-width:1000px;margin:50px auto;padding:20px;font:17px/1.6 Arial;background:#faf9f6;color:#243746}pre{white-space:pre-wrap;background:#edf2ef;padding:20px}</style>'
    configuration = output / 'config.json'
    target = ''
    if configuration.exists():
        config = json.loads(configuration.read_text(encoding='utf-8'))
        total = config['apps_per_category'] * len(config['categories'])
        target = f'Target: {total} free apps across {len(config["categories"])} categories. '
    document += '<h1>Play Store collection pilot</h1><p>' + target + 'Review pagination is capped for this pilot; this is not the final 64,000-app sample.</p>'
    document += '<pre>' + html.escape(json.dumps(status, indent=2, ensure_ascii=False)) + '</pre>'
    document += '<p>Chart status stays unknown when the full chart was not retrieved. Search-discovered apps are a convenience sample. An absent review cursor does not prove all reviews were collected.</p>'
    preview = output / 'browser_preview.csv'
    if preview.exists():
        document += '<h2>Separate web lookup preview</h2><p>Three listing previews only; not automated collection results. Locale and chart membership are unverified. Counts are rounded display labels, not counts of downloaded written reviews.</p><p><a href="browser_preview.csv">Download preview CSV</a></p><ul>'
        with preview.open(encoding='utf-8') as handle:
            for row in csv.DictReader(handle):
                document += '<li><a href="' + html.escape(row['source_url'], quote=True) + '">' + html.escape(row['title']) + '</a>: ' + html.escape(row['score_display']) + ' stars; ' + html.escape(row['install_threshold_display']) + ' downloads shown.</li>'
        document += '</ul>'
    (output / 'index.html').write_text(document, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=HERE / 'pilot.json')
    parser.add_argument('--output', type=Path, default=HERE / 'output')
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding='utf-8'))
    if not (1 <= config['apps_per_category'] <= 10 and 1 <= config['review_pages_per_app'] <= 5):
        raise ValueError('This pilot is limited to 10 apps/category and 5 review pages per run.')
    args.output.mkdir(parents=True, exist_ok=True)
    configuration = args.output / 'config.json'
    if configuration.exists() and json.loads(configuration.read_text(encoding='utf-8')) != config:
        raise ValueError('Use a new output directory for a different configuration.')
    save_json(configuration, config)
    status = {'attempted_at': now(), 'state': 'preflight', 'errors': []}
    socket.setdefaulttimeout(30)
    try:
        api = importlib.import_module('google_play_scraper')
        status['scraper_version'] = importlib.metadata.version('google-play-scraper')
        ssl._create_default_https_context = ssl.create_default_context
        with urlopen('https://play.google.com/store/apps', timeout=15, context=ssl.create_default_context()) as response:
            if response.status != 200:
                raise RuntimeError('Google Play preflight failed')
    except Exception as error:
        database_path = args.output / 'collection.sqlite'
        counts = {'apps_collected': 0, 'reviews_collected': 0}
        if database_path.exists():
            with sqlite3.connect(database_path) as existing_db:
                counts = {name + '_collected': existing_db.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0]
                          for name in ('apps', 'reviews')}
        status.update(state='blocked', **counts)
        status['errors'].append(str(error))
        render_status(args.output, status)
        print('BLOCKED:', error)
        return 1
    transport_errors = install_transport(args.output, config['request_delay_seconds'])
    db = connect(args.output / 'collection.sqlite')
    charts = {}
    for category, queries in config['categories'].items():
        try:
            charts[category] = fetch_chart(category, config, args.output)
        except Exception as error:
            status['errors'].append({'stage': 'chart', 'category': category, 'error': str(error)})
        try:
            collect_apps(db, category, queries, config, charts.get(category), args.output, api, status['errors'])
        except Exception as error:
            status['errors'].append({'stage': 'discovery', 'category': category, 'error': str(error)})
    for (app_id,) in db.execute('SELECT app_id FROM apps').fetchall():
        try:
            collect_reviews(db, app_id, config, api, transport_errors)
        except Exception as error:
            status['errors'].append({'stage': 'reviews', 'app_id': app_id, 'error': str(error)})
    export_apps(db, charts, args.output)
    for category in config['categories']:
        count = db.execute('SELECT COUNT(*) FROM apps WHERE category=?', (category,)).fetchone()[0]
        if count < config['apps_per_category']:
            status['errors'].append({'stage': 'quota', 'category': category, 'collected': count,
                                     'target': config['apps_per_category']})
    status.update(state='pilot_finished_review_required',
      apps_collected=db.execute('SELECT COUNT(*) FROM apps').fetchone()[0],
      reviews_collected=db.execute('SELECT COUNT(*) FROM reviews').fetchone()[0],
      apps_by_category=dict(db.execute('SELECT category, COUNT(*) FROM apps GROUP BY category')),
      review_statuses=list(db.execute('SELECT app_id, pages, status FROM progress')),
      chart_depths={category: len(chart['apps']) for category, chart in charts.items()},
      transport_errors=transport_errors, finished_at=now())
    render_status(args.output, status)
    db.close()
    return 0 if not status['errors'] and not transport_errors else 1


if __name__ == '__main__':
    raise SystemExit(main())
