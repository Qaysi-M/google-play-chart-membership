"""Check finished collection exports against the database and frozen chart."""
import csv
import html
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlparse, parse_qs

from categories import CATEGORY_NAMES
from storage import ROOT, now, read_json, save_json


# Source values and sampling coverage are separate from collection integrity.
SOURCE_AND_COVERAGE_CHECKS = {
    'target_number_of_distinct_apps', 'frozen_chart_has_200_unique_ids',
    'review_scores_in_expected_range', 'review_records_valid_and_joinable',
}


def collection_result(checks):
    integrity = {key: value for key, value in checks.items()
                 if key not in SOURCE_AND_COVERAGE_CHECKS}
    notes = [key for key in SOURCE_AND_COVERAGE_CHECKS if checks.get(key) is False]
    return {'collection_passed': all(integrity.values()),
            'collection_checks': integrity, 'source_and_coverage_notes': sorted(notes)}


def inspect_exports(db, exports, chart, config):
    with (exports / 'apps.csv').open(encoding='utf-8', newline='') as handle:
        apps = list(csv.DictReader(handle))
    chart_ids = {row['appId'] for row in chart['apps']}
    app_ids = {row['appId'] for row in apps}
    review_count, invalid, invalid_identifiers, invalid_scores = 0, 0, 0, 0
    counts = {}
    with (exports / 'reviews.jsonl').open(encoding='utf-8') as handle:
        for line in handle:
            row = json.loads(line)
            review_count += 1
            counts[row['app_id']] = counts.get(row['app_id'], 0) + 1
            bad_identifier = (row['app_id'] not in app_ids or not row['review_id']
                              or row['review'].get('reviewId') != row['review_id'])
            bad_score = row['review'].get('score') not in range(1, 6)
            invalid_identifiers += int(bool(bad_identifier))
            invalid_scores += int(bad_score)
            invalid += int(bool(bad_identifier or bad_score))
    stored_counts = dict(db.execute('SELECT app_id,COUNT(*) FROM reviews GROUP BY app_id'))
    progress = dict(db.execute('SELECT status,COUNT(*) FROM progress GROUP BY status'))
    capped_ids = [row[0] for row in db.execute("SELECT app_id FROM progress WHERE status='cap_reached'")]
    review_limit = config.get('effective_policy', {}).get('review_limit')
    checks = {
        'target_number_of_distinct_apps': len(apps) == len(app_ids) == config['target_apps'],
        'every_app_in_requested_category': all(row['genreId'] == config['category'] for row in apps),
        'every_app_free': all(row['free'] == 'True' for row in apps),
        'every_listing_requested_for_us_in_english': all(
            parse_qs(urlparse(row['url']).query).get('gl') == ['us'] and
            parse_qs(urlparse(row['url']).query).get('hl') == ['en'] for row in apps),
        'frozen_chart_has_200_unique_ids': len(chart['apps']) == len(chart_ids) == 200,
        'all_chart_apps_included': chart_ids.issubset(app_ids),
        'chart_labels_match_snapshot': all((row['charted_top_200'] == 'True') == (row['appId'] in chart_ids) for row in apps),
        'unseen_chart_labels_respect_snapshot_depth': all(
            row['charted_top_200'] == ('False' if len(chart_ids) == 200 else '')
            for row in apps if row['appId'] not in chart_ids),
        'export_app_ids_match_database': app_ids == {row[0] for row in db.execute('SELECT app_id FROM apps')},
        'review_records_valid_and_joinable': invalid == 0,
        'review_identifiers_valid_and_joinable': invalid_identifiers == 0,
        'review_scores_in_expected_range': invalid_scores == 0,
        'review_export_counts_match_database': counts == stored_counts,
        'every_app_finished_under_review_policy': sum(progress.get(s, 0) for s in ('end_reported','cap_reached')) == len(apps),
        'capped_apps_meet_recorded_limit': not capped_ids or (
            review_limit is not None and all(counts.get(app_id,0) >= review_limit for app_id in capped_ids)),
        'database_integrity': db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok',
    }
    return apps, counts, dict(checked_at=now(), checks=checks, passed=all(checks.values()),
       **collection_result(checks),
       apps=len(apps), charted_apps=len(app_ids & chart_ids), reviews=review_count,
       unknown_chart_labels=sum(row['charted_top_200'] == '' for row in apps),
       invalid_review_identifiers=invalid_identifiers, review_scores_out_of_range=invalid_scores,
       apps_with_reviews=len(counts), apps_without_returned_reviews=len(apps) - len(counts),
       review_statuses=progress,
       missing_permissions=sum(not row.get('permissions') or json.loads(row['permissions']) is None for row in apps),
       historical_error_events=db.execute('SELECT COUNT(*) FROM errors').fetchone()[0],
       metadata_candidates_failed=db.execute("SELECT COUNT(*) FROM candidates WHERE status='error'").fetchone()[0],
       searches=db.execute('SELECT COUNT(*) FROM searches').fetchone()[0],
       limitations='Reported pagination end is not proof that all worldwide reviews were accessible. Search sampling is not random.')


def report(apps, counts, result, chart, path, config):
    esc = lambda value: html.escape(str(value), quote=True)
    document = '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Art & Design collection</title>
<style>body{margin:0;background:#f5f4ef;color:#193f3a;font:16px/1.6 system-ui}main{max-width:1100px;margin:auto;padding:45px 22px}
h1{font-size:2.4rem;line-height:1.2}.cards{display:flex;gap:16px;flex-wrap:wrap}.card{background:white;padding:20px;border-radius:12px;flex:1;min-width:130px}
.big{font-size:2rem;font-weight:bold}section{background:white;border-radius:12px;padding:24px;margin:24px 0}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:9px;border-bottom:1px solid #e2e5df;text-align:left;vertical-align:top}
.table{overflow:auto;max-height:650px}thead{position:sticky;top:0;background:#edf3ed}a{color:#156d63}.muted{color:#5c6d66}
input{padding:10px;width:min(450px,90%);margin:12px 0;border:1px solid #99b4a8;border-radius:6px}</style><main>
<p class="muted">RAW DATA COLLECTION · U.S. STOREFRONT · ENGLISH REQUESTS</p><h1>Art & Design apps</h1><div class="cards">'''
    for label, key in [('Apps', 'apps'), ('Charted apps', 'charted_apps'), ('Written reviews saved', 'reviews')]:
        document += f'<div class="card"><div class="big">{result[key]:,}</div>{label}</div>'
    document += '</div><section><h2>Collection outcome</h2>'
    document += f'<p><strong>{"Collection integrity checks passed; source values preserved." if result["collection_passed"] else "Collection errors remain; see checks below."}</strong> Validated {esc(result["checked_at"])}.</p>'
    document += f'<p>Top Free chart captured {esc(chart["collected_at"])}. All eligible chart apps were selected first, followed by apps discovered with recorded search queries. This is a convenience sample, not a random sample of the category.</p>'
    if len(chart['apps']) < 200:
        document += f'<p>Google returned {len(chart["apps"])} chart entries. Top-200 membership remains unknown for {result["unknown_chart_labels"]} apps outside that snapshot. The returned chart is preserved at its observed depth.</p>'
    limit = config.get('effective_policy', {}).get('review_limit')
    policy_text = (f'New collection stops at {limit:,} newest accessible reviews per app, or the reported pagination end. Previously saved surplus is retained.'
                   if limit else 'Reviews were requested until Google returned no continuation token.')
    document += f'<p>{policy_text} Reported end: {result["review_statuses"].get("end_reported",0)} apps. Capped: {result["review_statuses"].get("cap_reached",0)} apps. Requests use U.S./English settings; this does not establish reviewer residence, review language, or worldwide completeness.</p>'
    document = document.replace('Art & Design', esc(CATEGORY_NAMES[config['category']][0]))
    base = f'../../../../data/processed/play_store/{path.parent.name}/'
    document += f'<p><a href="{base}apps.csv">Download app features (CSV)</a> · <a href="{base}reviews.jsonl">Download collected reviews (JSONL)</a> · <a href="validation.json">Validation details</a></p></section>'
    document += '<section><h2>Saved app records</h2><p>All returned metadata, permissions, and provenance are retained in the downloadable files. No modeling features have been derived.</p><input id="filter" placeholder="Filter by app title or ID" aria-label="Filter apps"><div class="table"><table><thead><tr><th>App</th><th>Chart rank</th><th>Reviews saved</th><th>Store-reported review count</th><th>Metadata captured</th></tr></thead><tbody id="apps">'
    for row in apps:
        rank_label = row['observed_chart_rank'] or ('Outside top 200' if row['charted_top_200'] == 'False' else 'Unknown')
        document += f'<tr><td>{esc(row["title"])}<br><small>{esc(row["appId"])}</small></td><td>{esc(rank_label)}</td><td>{counts.get(row["appId"],0):,}</td><td>{esc(row.get("reviews", ""))}</td><td>{esc(row["collected_at"])}</td></tr>'
    document += '</tbody></table></div></section><section><h2>Validation checks</h2><table>'
    for key, passed in result['checks'].items():
        label = 'Pass' if passed else 'Source value / coverage note' if key in SOURCE_AND_COVERAGE_CHECKS else 'Collection error'
        document += f'<tr><td>{esc(key.replace("_", " "))}</td><td>{label}</td></tr>'
    document += f'</table><p>Historical error events: {result["historical_error_events"]}. Failed metadata candidates: {result["metadata_candidates_failed"]}. Missing permissions: {result["missing_permissions"]}. Errors remain in the database for audit; they are not silently converted to negative chart labels or zero reviews.</p></section>'
    document += '''<script>document.getElementById('filter').addEventListener('input',e=>{const q=e.target.value.toLowerCase();for(const row of document.querySelectorAll('#apps tr'))row.hidden=!row.textContent.toLowerCase().includes(q)});</script></main></html>'''
    path.write_text(document, encoding='utf-8')


def main(name='art_design_us_2026-10-21'):
    raw = ROOT / 'data/raw/play_store' / name
    exports = ROOT / 'data/processed/play_store' / name
    output = ROOT / 'scratch/outputs/play_store' / name
    config = read_json(raw / 'config.json')
    policy_path = ROOT / 'data/interim/play_store' / name / 'collection_policy.json'
    if policy_path.exists():
        config['effective_policy'] = read_json(policy_path)
    chart = read_json(raw / f'chart_{config["category"]}.json')
    with sqlite3.connect(ROOT / 'data/interim/play_store' / name / 'collection.sqlite') as db:
        apps, counts, result = inspect_exports(db, exports, chart, config)
    save_json(output / 'validation.json', result)
    report(apps, counts, result, chart, output / 'index.html', config)
    print(json.dumps(result, indent=2))
    return 0 if result['collection_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
