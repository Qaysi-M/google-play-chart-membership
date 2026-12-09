"""Build a reversible 5,000-review-per-app release without changing collection data.

Run from the project root. Python handles streaming/file packaging; the companion
R script prepares the category summaries used by the local dashboard.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import time

ROOT = Path(__file__).resolve().parents[2]
CAP = 5000
MODULUS = 1 << 256
DEFAULT_OUTPUT = Path('data/processed/play_store_capped_5000/v1')


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    # Windows readers/indexers may briefly hold the destination open.
    for attempt in range(12):
        try:
            temporary.replace(path)
            break
        except PermissionError:
            if attempt == 11:
                raise
            time.sleep(min(0.1 * 2 ** attempt, 2))


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def fingerprint(path):
    stat = path.stat()
    return {'path': path.relative_to(ROOT).as_posix(), 'bytes': stat.st_size, 'mtime_ns': stat.st_mtime_ns}


def open_database(path):
    db = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
    db.execute('PRAGMA query_only=ON')
    db.execute('PRAGMA cache_size=-65536')
    return db


def source_runs():
    sources, seen = [], set()
    for directory in sorted((ROOT / 'data/processed/play_store').iterdir()):
        apps_path = directory / 'apps.csv'
        if not apps_path.exists():
            continue
        name = directory.name
        raw = ROOT / 'data/raw/play_store' / name
        config = read_json(raw / 'config.json')
        chart_path = raw / f'chart_{config["category"]}.json'
        validation = read_json(ROOT / 'scratch/outputs/play_store' / name / 'validation.json')
        if not validation.get('collection_passed'):
            raise ValueError(f'Collection integrity has not passed: {name}')
        with apps_path.open(encoding='utf-8', newline='') as handle:
            reader = csv.DictReader(handle)
            fields, apps = reader.fieldnames, list(reader)
        for app in apps:
            if not app['appId'] or app['appId'] in seen:
                raise ValueError(f'Duplicate or missing app ID: {app.get("appId")}. Resolve explicitly before packaging.')
            seen.add(app['appId'])
        database = ROOT / 'data/interim/play_store' / name / 'collection.sqlite'
        files = [apps_path, database, chart_path]
        wal = database.with_name(database.name + '-wal')
        if wal.exists() and wal.stat().st_size:
            files.append(wal)
        sources.append({'name': name, 'category': config['category'], 'apps': apps,
                        'fields': fields, 'database': database, 'chart': read_json(chart_path),
                        'fingerprints': [fingerprint(path) for path in files],
                        'apps_sha256': file_hash(apps_path), 'chart_sha256': file_hash(chart_path)})
    if len(sources) != 32:
        raise ValueError(f'Expected 32 category runs, found {len(sources)}')
    return sources


def select_newest_ids(db, app_id, cap):
    # Dates are used only for selection. The original payload is never edited.
    # SQLite interprets stored ISO timestamps; null/unparseable dates sort last.
    rows = db.execute("""SELECT rowid, julianday(json_extract(payload,'$.at')) AS posted
        FROM reviews WHERE app_id=?
        ORDER BY posted IS NULL, posted DESC, review_id COLLATE BINARY ASC LIMIT ?""",
        (app_id, cap)).fetchall()
    return {row[0] for row in rows}, sum(row[1] is None for row in rows)


def encode_review(app_id, review_id, collected_at, payload):
    # Retain the stored review JSON verbatim, including all fields and nulls.
    prefix = json.dumps({'app_id': app_id, 'review_id': review_id,
                         'collected_at': collected_at}, ensure_ascii=False, separators=(',', ':'))
    return (prefix[:-1] + ',"review":' + payload + '}\n').encode('utf-8')


def package_run(source, retained, archive, output):
    name = source['name']
    app_ids = {app['appId'] for app in source['apps']}
    stats = {app_id: {'collected': 0, 'retained': 0, 'archived': 0} for app_id in app_ids}
    digest_sum = 0
    last_report = time.monotonic()
    with open_database(source['database']) as db:
        counts = dict(db.execute('SELECT app_id,COUNT(*) FROM reviews GROUP BY app_id'))
        if set(counts) - app_ids:
            raise ValueError(f'Reviews with no app record in {name}')
        capped_apps = {app_id for app_id, count in counts.items() if count > CAP}
        selected = set()
        undated_retained = 0
        for index, app_id in enumerate(sorted(capped_apps), 1):
            ids, undated = select_newest_ids(db, app_id, CAP)
            if len(ids) != CAP:
                raise ValueError(f'Incorrect selection size for {app_id}')
            selected.update(ids)
            undated_retained += undated
            if time.monotonic() - last_report > 15:
                progress = {'updated_at': now(), 'stage': 'selecting newest reviews',
                            'category': source['category'], 'apps_selected': index,
                            'apps_above_cap': len(capped_apps)}
                save_json(output / 'build_progress.json', progress)
                print(json.dumps(progress), flush=True)
                last_report = time.monotonic()
        with gzip.GzipFile(filename='', mode='wb', fileobj=archive, compresslevel=3, mtime=0) as compressed:
            for rid, app_id, review_id, captured, payload in db.execute(
                    'SELECT rowid,app_id,review_id,collected_at,payload FROM reviews'):
                line = encode_review(app_id, review_id, captured, payload)
                keep = app_id not in capped_apps or rid in selected
                (retained if keep else compressed).write(line)
                stats[app_id]['collected'] += 1
                stats[app_id]['retained' if keep else 'archived'] += 1
                digest_sum = (digest_sum + int.from_bytes(hashlib.sha256(line).digest(), 'big')) % MODULUS
                if time.monotonic() - last_report > 15:
                    progress = {'updated_at': now(), 'stage': 'writing reviews', 'category': source['category'],
                                'reviews_written': sum(x['collected'] for x in stats.values()),
                                'source_reviews': sum(counts.values())}
                    save_json(output / 'build_progress.json', progress)
                    print(json.dumps(progress), flush=True)
                    last_report = time.monotonic()
    for app_id, row in stats.items():
        assert row['collected'] == counts.get(app_id, 0)
        assert row['retained'] == min(CAP, row['collected'])
        assert row['retained'] + row['archived'] == row['collected']
    retained.flush()
    archive.flush()
    result = {'category': source['category'], 'apps': stats,
              'retained_undated_reviews_in_trimmed_apps': undated_retained,
              'source_digest_sum': f'{digest_sum:064x}', 'completed_at': now()}
    save_json(output / 'provenance' / f'{name}.json', result)
    return result


def write_apps(sources, results, output):
    original_fields = sorted({field for source in sources for field in source['fields']})
    added = ['app_id', 'category', 'collected_review_count', 'retained_review_count',
             'archived_review_count', 'source_run']
    fields = added + original_fields
    with (output / 'apps.csv').open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for source in sources:
            stats = results[source['name']]['apps']
            for original in sorted(source['apps'], key=lambda row: row['appId']):
                row = dict(original)
                counts = stats[row['appId']]
                row.update(app_id=row['appId'], category=source['category'],
                           collected_review_count=counts['collected'], retained_review_count=counts['retained'],
                           archived_review_count=counts['archived'], source_run=source['name'])
                writer.writerow(row)
    return fields


def verify_outputs(output, sources, results):
    expected = {app_id: stats for result in results.values() for app_id, stats in result['apps'].items()}
    observed = {'retained': Counter(), 'archived': Counter()}
    digest_sum, line_count = 0, 0
    last_report = time.monotonic()
    for name, opener, kind in [('reviews.jsonl', open, 'retained'),
                              ('archive/excess_reviews.jsonl.gz', gzip.open, 'archived')]:
        with opener(output / name, 'rb') as handle:
            for line in handle:
                # The small JSON wrapper has a fixed separator; payload bytes
                # are verified against the source stream's cryptographic sum.
                header = json.loads(line.split(b',"review":', 1)[0] + b'}')
                app_id = header['app_id']
                if app_id not in expected or not header['review_id']:
                    raise ValueError('Unjoinable output review')
                observed[kind][app_id] += 1
                digest_sum = (digest_sum + int.from_bytes(hashlib.sha256(line).digest(), 'big')) % MODULUS
                line_count += 1
                if time.monotonic() - last_report > 20:
                    progress = {'updated_at': now(), 'stage': 'verifying retained and archived records',
                                'records_checked': line_count}
                    save_json(output / 'build_progress.json', progress)
                    print(json.dumps(progress), flush=True)
                    last_report = time.monotonic()
    for app_id, stats in expected.items():
        assert observed['retained'][app_id] == stats['retained'] <= CAP
        assert observed['archived'][app_id] == stats['archived']
    expected_digest = sum(int(result['source_digest_sum'], 16) for result in results.values()) % MODULUS
    assert digest_sum == expected_digest, 'Retained + archived records differ from the source stream'
    with (output / 'apps.csv').open(encoding='utf-8', newline='') as handle:
        apps = list(csv.DictReader(handle))
    by_id = {app['app_id']: app for app in apps}
    assert len(by_id) == len(apps) == len(expected)
    for source in sources:
        for original in source['apps']:
            assert all(by_id[original['appId']][key] == value for key, value in original.items()), 'Original app field altered'
        for saved in source['fingerprints']:
            assert fingerprint(ROOT / saved['path']) == saved, 'Collection source changed during packaging'
    return {'passed': True, 'checked_at': now(), 'apps': len(apps),
            'retained_reviews': sum(observed['retained'].values()),
            'archived_reviews': sum(observed['archived'].values()),
            'source_reviews': line_count, 'maximum_reviews_per_app': max(observed['retained'].values()),
            'apps_with_reviews_archived': sum(stats['archived'] > 0 for stats in expected.values()),
            'original_app_fields_unchanged': True, 'retained_plus_archived_match_source': True,
            'source_files_unchanged': True, 'selection': 'newest stored review timestamp; missing/unparseable dates last; ties by review ID'}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = (ROOT / args.output).resolve()
    if not output.is_relative_to(ROOT / 'data/processed/play_store_capped_5000'):
        raise ValueError('Output must be inside data/processed/play_store_capped_5000')
    if (output / 'manifest.json').exists():
        raise ValueError('This release is already complete. Use another version directory to rebuild.')
    if shutil.disk_usage(ROOT).free < 80 * 1024**3:
        raise ValueError('At least 80 GB of free space is required for packaging and verification')
    output.mkdir(parents=True, exist_ok=True)
    (output / 'archive').mkdir(exist_ok=True)
    sources = source_runs()
    source_info = {s['name']: {'category': s['category'], 'files': s['fingerprints'],
                              'apps_sha256': s['apps_sha256'], 'chart_sha256': s['chart_sha256']} for s in sources}
    checkpoint_path = output / 'checkpoint.json'
    if checkpoint_path.exists():
        checkpoint = read_json(checkpoint_path)
        if checkpoint['sources'] != source_info:
            raise ValueError('Collection changed since the previous checkpoint; start another version')
    else:
        checkpoint = {'created_at': now(), 'sources': source_info, 'completed': [],
                      'retained_offset': 0, 'archive_offset': 0}
        save_json(checkpoint_path, checkpoint)
    retained_path, archive_path = output / 'reviews.jsonl', output / 'archive/excess_reviews.jsonl.gz'
    for path, key in [(retained_path, 'retained_offset'), (archive_path, 'archive_offset')]:
        # Only truncate this generated release's uncommitted tail on resume.
        if not path.exists():
            path.touch()
        with path.open('r+b') as handle:
            handle.truncate(checkpoint[key])
    results = {name: read_json(output / 'provenance' / f'{name}.json') for name in checkpoint['completed']}
    with retained_path.open('ab', buffering=1024*1024) as retained, archive_path.open('ab', buffering=1024*1024) as archive:
        for source in sources:
            if source['name'] in results:
                continue
            print(f'Packaging {source["name"]}', flush=True)
            results[source['name']] = package_run(source, retained, archive, output)
            checkpoint['completed'].append(source['name'])
            checkpoint.update(retained_offset=retained.tell(), archive_offset=archive.tell())
            save_json(checkpoint_path, checkpoint)
    fields = write_apps(sources, results, output)
    validation = verify_outputs(output, sources, results)
    save_json(output / 'validation.json', validation)
    files = {name: {'bytes': (output / name).stat().st_size, 'sha256': file_hash(output / name)}
             for name in ['apps.csv', 'reviews.jsonl', 'archive/excess_reviews.jsonl.gz']}
    manifest = {'version': '1', 'created_at': checkpoint['created_at'], 'finished_at': now(),
                'review_cap': CAP, 'categories': len(sources), 'validation': validation,
                'files': files, 'app_fields': fields, 'sources': source_info,
                'selection_policy': validation['selection'],
                'review_format': 'UTF-8 JSON Lines; one original review object per line, linked by app_id',
                'archive_format': 'Standard gzip with one concatenated member per category; original review record structure',
                'notes': ['Original raw data and uncapped category exports are unchanged.',
                          'Source values, nulls, chart ranks, and chart membership are preserved.',
                          'reviews in apps.csv is the store-reported count; retained_review_count is the exported count.',
                          'Newest refers to stored review.at timestamps, not the order in the JSONL file.']}
    save_json(output / 'manifest.json', manifest)
    save_json(output / 'build_progress.json', {'stage': 'complete', 'updated_at': now(), **validation})
    print(json.dumps(validation, indent=2), flush=True)


if __name__ == '__main__':
    main()
