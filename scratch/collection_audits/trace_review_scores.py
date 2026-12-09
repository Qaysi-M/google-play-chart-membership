"""Trace one anomalous stored score per flagged category to its original HTTP body."""
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, str(Path('collection/play_store').resolve()))
from review_pages import decode_page
from google_play_scraper.constants.element import ElementSpecs

out = Path('scratch/outputs/scraping_recovery')
out.mkdir(parents=True, exist_ok=True)
results = []
for raw in sorted(Path('data/raw/play_store').iterdir()):
    validation_path = Path('scratch/outputs/play_store') / raw.name / 'validation.json'
    if not validation_path.exists():
        continue
    validation = json.loads(validation_path.read_text(encoding='utf-8'))
    if not (validation.get('review_scores_out_of_range', 0) or raw.name == 'auto_vehicles_us_2026-10-21'):
        continue
    db_path = Path('data/interim/play_store') / raw.name / 'collection.sqlite'
    with sqlite3.connect(f'file:{db_path.as_posix()}?mode=ro', uri=True) as db:
        sample = db.execute("""SELECT app_id,review_id,collected_at,payload FROM reviews
          WHERE json_extract(payload,'$.score') IS NULL OR json_extract(payload,'$.score') NOT IN (1,2,3,4,5)
          LIMIT 1""").fetchone()
    if not sample:
        continue
    app_id, review_id, saved_at, payload = sample
    score = json.loads(payload).get('score')
    record = {'run_name': raw.name, 'app_id': app_id, 'review_id': review_id,
              'stored_score': score, 'saved_at': saved_at, 'verified': False}
    matches = subprocess.run(['rg', '-l', '-F', '--glob', '*.json', '--', app_id, str(raw / 'http')],
                             capture_output=True, text=True)
    if matches.returncode not in (0, 1):
        raise RuntimeError(matches.stderr)
    receipts = []
    for name in matches.stdout.splitlines():
        receipt = json.loads(Path(name).read_text(encoding='utf-8'))
        if receipt.get('stage') != 'reviews' or receipt.get('app_id') != app_id or receipt.get('http_status') != 200:
            continue
        delta = (datetime.fromisoformat(saved_at) - datetime.fromisoformat(receipt['requested_at'])).total_seconds()
        if 0 <= delta <= 600:
            receipts.append((delta, Path(name), receipt))
    for delta, path, receipt in sorted(receipts, key=lambda x: x[0]):
        body_path = path.with_suffix('.response.gz')
        if not body_path.exists():
            continue
        body = gzip.decompress(body_path.read_bytes())
        assert hashlib.sha256(body).hexdigest() == receipt['sha256']
        items, token = decode_page(body.decode('utf-8'))
        for item in items:
            if item[0] == review_id:
                source_score = item[2] if len(item) > 2 else None
                parsed_score = ElementSpecs.Review['score'].extract_content(item)
                record.update(source_score=source_score, reparsed_score=parsed_score,
                              verified=source_score == parsed_score == score,
                              receipt=str(path), response=str(body_path), response_sha256=receipt['sha256'])
                break
        if 'source_score' in record:
            break
    results.append(record)
    (out / 'source_score_trace.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    print(json.dumps(record), flush=True)
if not results or not all(record['verified'] for record in results):
    raise RuntimeError('Some source-score traces need investigation')
