"""Read-only app-level collection snapshot for the R review-coverage report."""
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / 'scratch/outputs/review_coverage'


def snapshot(database):
    run_name = database.parent.name
    raw = ROOT / 'data/raw/play_store' / run_name
    config = json.loads((raw / 'config.json').read_text(encoding='utf-8'))
    chart_path = raw / f'chart_{config["category"]}.json'
    chart = json.loads(chart_path.read_text(encoding='utf-8')) if chart_path.exists() else {'apps': []}
    chart_ids = {row['appId'] for row in chart['apps']}
    db = sqlite3.connect(f'file:{database.as_posix()}?mode=ro', uri=True)
    try:
        db.execute('BEGIN')
        counts = dict(db.execute('SELECT app_id,COUNT(*) FROM reviews GROUP BY app_id'))
        progress = {row[0]: row[1] for row in db.execute('SELECT app_id,status FROM progress')}
        rows = []
        for app_id, category, captured, discovery, metadata, permissions in db.execute('SELECT * FROM apps'):
            details = json.loads(metadata)
            rows.append(dict(run_name=run_name, category=category, app_id=app_id,
                             title=details.get('title'), reviews_saved=counts.get(app_id, 0),
                             review_status=progress.get(app_id, 'not_started'),
                             charted='yes' if app_id in chart_ids else 'no' if len(chart_ids)==200 else 'unknown',
                             store_reviews=details.get('reviews'), store_ratings=details.get('ratings'),
                             metadata_captured_at=captured))
        return rows
    finally:
        db.close()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    rows, sources = [], []
    for database in sorted((ROOT / 'data/interim/play_store').glob('*/collection.sqlite')):
        captured = datetime.now(timezone.utc).isoformat()
        records = snapshot(database)
        rows.extend(records)
        sources.append({'run_name': database.parent.name, 'captured_at': captured, 'apps': len(records)})
        print(f'{database.parent.name}: {len(records)} apps', flush=True)
    with (OUTPUT / 'app_review_counts.csv').open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (OUTPUT / 'snapshot.json').write_text(json.dumps({'created_at': datetime.now(timezone.utc).isoformat(),
        'sources': sources, 'note': 'Saved review counts, not complete store totals. Original databases were opened read-only.'}, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
