"""Saved charts, resumable review storage and exports for Google Play collection."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess

CHART_DIR = Path(__file__).resolve().parent / 'chart'
ROOT = Path(__file__).resolve().parents[2]


def now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, default=lambda x: x.isoformat())


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(encode(value), encoding='utf-8')
    temporary.replace(path)


def connect(path):
    db = sqlite3.connect(path)
    db.executescript('''
      CREATE TABLE IF NOT EXISTS apps (
        app_id TEXT PRIMARY KEY, category TEXT, collected_at TEXT,
        discovery TEXT, metadata TEXT, permissions TEXT);
      CREATE TABLE IF NOT EXISTS reviews (
        app_id TEXT, review_id TEXT, collected_at TEXT, payload TEXT,
        PRIMARY KEY(app_id, review_id));
      CREATE TABLE IF NOT EXISTS progress (
        app_id TEXT PRIMARY KEY, pages INTEGER, token TEXT, status TEXT);
    ''')
    return db


def store_review_page(db, app_id, rows, token, pages, status):
    if any(not row.get('reviewId') for row in rows):
        raise ValueError('Review without identifier; checkpoint not advanced')
    # Rows and cursor commit together, so a crash cannot skip a downloaded page.
    with db:
        db.executemany('INSERT OR IGNORE INTO reviews VALUES (?, ?, ?, ?)',
                       [(app_id, row['reviewId'], now(), encode(row)) for row in rows])
        db.execute('INSERT OR REPLACE INTO progress VALUES (?, ?, ?, ?)',
                   (app_id, pages, encode(token), status))


def fetch_chart(category, config, output):
    path = output / ('chart_' + category + '.json')
    if path.exists():
        return json.loads(path.read_text(encoding='utf-8'))
    result = subprocess.run(['node', str(CHART_DIR / 'charts.cjs'), category,
                             config['country'], config['language']],
                            capture_output=True, text=True, encoding='utf-8', timeout=180)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'Chart adapter failed')
    rows = json.loads(result.stdout)
    ids = [row['appId'] for row in rows]
    if not ids or len(ids) != len(set(ids)) or len(ids) > 200:
        raise ValueError('Empty, duplicate, or oversized chart')
    chart = {'collected_at': now(), 'category': category, 'country': config['country'],
             'language': config['language'], 'type': 'TOP_FREE', 'apps': rows,
             'status': '200_entries_returned' if len(ids) == 200 else 'partial_depth'}
    save_json(path, chart)
    return chart


def export_apps(db, charts, output):
    rows = []
    for app_id, category, timestamp, discovery, raw, permissions in db.execute('SELECT * FROM apps'):
        details = json.loads(raw)
        chart = charts.get(category)
        ids = [app['appId'] for app in chart['apps']] if chart else []
        rank = ids.index(app_id) + 1 if app_id in ids else None
        charted = True if rank else (False if len(ids) == 200 else None)
        row = dict(details, appId=app_id, collected_at=timestamp, discovery=discovery,
                   observed_chart_rank=rank, charted_top_200=charted,
                   chart_collected_at=chart['collected_at'] if chart else None,
                   permissions=json.loads(permissions))
        rows.append({key: encode(value) if isinstance(value, (list, dict)) else value for key, value in row.items()})
    if rows:
        with (output / 'apps.csv').open('w', encoding='utf-8', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=sorted(set().union(*(row.keys() for row in rows))))
            writer.writeheader()
            writer.writerows(rows)
    with (output / 'reviews.jsonl').open('w', encoding='utf-8') as handle:
        for app_id, review_id, timestamp, payload in db.execute('SELECT * FROM reviews'):
            handle.write(encode({'app_id': app_id, 'review_id': review_id,
                                  'collected_at': timestamp, 'review': json.loads(payload)}) + '\n')
