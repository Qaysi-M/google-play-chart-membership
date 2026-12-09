"""Read the unchanged capped JSONL once and index the R-selected sample."""
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import time

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'data/interim/review_feature_extraction/v1'


def main():
    done = WORK / 'ingestion_complete.json'
    if done.exists():
        print('Sample ingestion already complete.')
        return
    db = sqlite3.connect(WORK / 'labels.sqlite')
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA synchronous=NORMAL')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS apps(app_id TEXT PRIMARY KEY,title TEXT,category TEXT,retained_reviews INTEGER,source_run TEXT);
      CREATE TABLE IF NOT EXISTS texts(text_hash TEXT PRIMARY KEY,text TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS selections(app_id TEXT,review_id TEXT,text_hash TEXT,review_date TEXT,sample_rank INTEGER,PRIMARY KEY(app_id,review_id));
      CREATE TABLE IF NOT EXISTS annotations(text_hash TEXT PRIMARY KEY,labels TEXT,model TEXT,prompt_sha TEXT,created_at TEXT,run_id TEXT);
      CREATE TABLE IF NOT EXISTS ingestion_checkpoint(id INTEGER PRIMARY KEY,byte_offset INTEGER,counts TEXT,lines INTEGER);
    ''')
    positions = {}
    with (WORK / 'sample_positions.csv').open(encoding='utf-8', newline='') as handle:
        for row in csv.DictReader(handle):
            positions.setdefault(row['app_id'], {})[int(row['position'])] = int(row['sample_rank'])
    with (WORK / 'apps.csv').open(encoding='utf-8', newline='') as handle:
        apps = list(csv.DictReader(handle))
    db.executemany('INSERT OR IGNORE INTO apps VALUES(?,?,?,?,?)',
                   [(r['app_id'],r['title'],r['category'],int(r['retained_reviews']),r['source_run']) for r in apps])
    db.commit()
    checkpoint = db.execute('SELECT byte_offset,counts,lines FROM ingestion_checkpoint WHERE id=1').fetchone()
    offset, counts, lines = (checkpoint[0], Counter(json.loads(checkpoint[1])), checkpoint[2]) if checkpoint else (0, Counter(), 0)
    total_expected = sum(int(r['retained_reviews']) for r in apps)
    expected_selected = sum(len(p) for p in positions.values())
    source_path = ROOT / 'data/processed/play_store_capped_5000/v1/reviews.jsonl'
    stat_before = source_path.stat()
    text_buffer, selected_buffer = [], []
    last_report = time.monotonic()
    start = time.monotonic()
    with source_path.open('rb') as handle:
        handle.seek(offset)
        while True:
            line = handle.readline()
            if not line:
                break
            header = json.loads(line.split(b',"review":',1)[0] + b'}')
            app_id = header['app_id']
            counts[app_id] += 1
            lines += 1
            rank = positions.get(app_id, {}).get(counts[app_id])
            if rank is not None:
                review = json.loads(line)['review']
                text = review.get('content')
                # Missing text has its own key, distinct from an empty string.
                encoded = json.dumps(text, ensure_ascii=False, separators=(',',':'))
                text_hash = hashlib.sha256(encoded.encode('utf-8')).hexdigest()
                text_buffer.append((text_hash, encoded))
                selected_buffer.append((app_id,header['review_id'],text_hash,review.get('at'),rank))
            if len(selected_buffer) >= 10000 or time.monotonic() - last_report >= 30:
                db.executemany('INSERT OR IGNORE INTO texts VALUES(?,?)', text_buffer)
                db.executemany('INSERT INTO selections VALUES(?,?,?,?,?)', selected_buffer)
                db.execute('INSERT OR REPLACE INTO ingestion_checkpoint VALUES(1,?,?,?)',
                           (handle.tell(),json.dumps(counts),lines))
                db.commit()
                text_buffer.clear(); selected_buffer.clear()
                if time.monotonic() - last_report >= 30:
                    print(json.dumps({'stage':'indexing random sample','source_reviews_read':lines,'source_reviews_total':total_expected,
                                      'elapsed_seconds':round(time.monotonic()-start)}), flush=True)
                    last_report = time.monotonic()
        db.executemany('INSERT OR IGNORE INTO texts VALUES(?,?)', text_buffer)
        db.executemany('INSERT INTO selections VALUES(?,?,?,?,?)', selected_buffer)
        db.execute('INSERT OR REPLACE INTO ingestion_checkpoint VALUES(1,?,?,?)', (handle.tell(),json.dumps(counts),lines))
        db.commit()
    assert lines == total_expected
    assert all(counts[r['app_id']] == int(r['retained_reviews']) for r in apps)
    selected_count = db.execute('SELECT COUNT(*) FROM selections').fetchone()[0]
    assert selected_count == expected_selected
    db.execute('CREATE INDEX IF NOT EXISTS selection_text ON selections(text_hash)')
    db.execute('CREATE INDEX IF NOT EXISTS selection_rank ON selections(sample_rank)')
    db.commit()
    unique_count = db.execute('SELECT COUNT(*) FROM texts').fetchone()[0]
    stat_after = source_path.stat()
    assert (stat_before.st_size,stat_before.st_mtime_ns)==(stat_after.st_size,stat_after.st_mtime_ns)
    report = {'source_reviews':lines,'selected_reviews':selected_count,'unique_texts':unique_count,
              'source_unchanged':True,'sampling':'R seed 51682026; up to 200 per app',
              'text_storage':'texts.text is JSON-encoded original content, preserving null versus empty',
              'seconds':round(time.monotonic()-start,2)}
    done.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report),flush=True)
    db.close()


if __name__ == '__main__':
    main()
