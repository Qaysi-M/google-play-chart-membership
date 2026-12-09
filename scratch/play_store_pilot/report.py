"""Audit saved pilot data and build a readable HTML report, without network calls."""
import argparse
import hashlib
import html
import json
import sqlite3
from pathlib import Path

from collect import now, save_json


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def escape(value):
    if value is None:
        value = 'Not returned'
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, indent=2)
    return html.escape(str(value), quote=True)


def audit(db, output):
    status = read_json(output / 'status.json')
    apps = list(db.execute('SELECT app_id, category, metadata, permissions FROM apps'))
    reviews = list(db.execute('SELECT app_id, review_id, collected_at, payload FROM reviews'))
    ids = [(row[0], row[1]) for row in reviews]
    checks = {
        'two_apps_saved': len(apps) == 2,
        'database_integrity': db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok',
        'unique_review_ids_within_each_app': len(ids) == len(set(ids)),
        'review_scores_in_range': all(json.loads(row[3]).get('score') in range(1, 6) for row in reviews),
        'app_categories_match_configuration': all(json.loads(row[2]).get('genreId') == row[1] for row in apps),
        'permissions_returned_for_both_apps': all(bool(json.loads(row[3])) for row in apps),
        'latest_run_without_recorded_errors': not status['errors'] and not status.get('transport_errors'),
    }
    charts = [read_json(path) for path in output.glob('chart_*.json')]
    checks['chart_has_200_distinct_apps'] = bool(charts) and all(
        len(chart['apps']) == len({row['appId'] for row in chart['apps']}) == 200 for chart in charts)
    receipts = list((output / 'http').glob('*.json'))
    checks['saved_http_bodies_match_hashes'] = bool(receipts) and all(
        receipt.get('sha256') == hashlib.sha256(path.with_suffix('.bin').read_bytes()).hexdigest()
        for path in receipts for receipt in [read_json(path)] if 'sha256' in receipt)
    initial = output / 'initial_attempt.json'
    if initial.exists():
        first = read_json(initial)
        retained = sum(row[2] <= first['finished_at'] for row in reviews)
        first_pages = {row[0]: row[1] for row in first['review_statuses']}
        checks['resume_retained_first_run_reviews'] = retained == first['reviews_collected']
        checks['resume_added_reviews'] = len(reviews) > first['reviews_collected']
        checks['resume_advanced_each_cursor'] = all(
            pages > first_pages[app_id] for app_id, pages in db.execute('SELECT app_id, pages FROM progress'))
    result = {'checked_at': now(), 'checks': checks, 'passed': all(checks.values()),
              'apps': len(apps), 'reviews': len(reviews), 'http_receipts': len(receipts),
              'scope': 'Two-app access and storage test; not proof of completeness or representativeness.'}
    save_json(output / 'validation.json', result)
    return result


def app_card(db, record, charts):
    app_id, category, timestamp, discovery, metadata, permissions = record
    app = json.loads(metadata)
    chart = charts.get(category)
    ids = [row['appId'] for row in chart['apps']] if chart else []
    label = f'Rank {ids.index(app_id) + 1}' if app_id in ids else (
        'Outside observed top 200' if len(ids) == 200 else 'Unknown')
    count = db.execute('SELECT COUNT(*) FROM reviews WHERE app_id=?', (app_id,)).fetchone()[0]
    nulls = sum(value is None for value in app.values())
    text = f'<section><h2>{escape(app["title"])}</h2><p class="muted">{escape(app_id)}</p>'
    text += f'<p><strong>{label}</strong> · {count:,} reviews saved · {len(app)} metadata fields ({nulls} null)</p>'
    text += '<table><tbody>'
    for key in ('developer', 'genre', 'score', 'installs', 'ratings', 'reviews', 'free', 'offersIAP', 'containsAds', 'released', 'lastUpdatedOn'):
        text += f'<tr><th>{escape(key)}</th><td>{escape(app.get(key))}</td></tr>'
    text += f'</tbody></table><p class="muted">Metadata captured {escape(timestamp)}. Discovery: {escape(discovery)}.</p>'
    text += '<details><summary>All returned metadata fields</summary><table><tbody>'
    for key, value in app.items():
        text += f'<tr><th>{escape(key)}</th><td><pre>{escape(value)}</pre></td></tr>'
    text += '</tbody></table></details><details><summary>Returned permissions</summary><pre>'
    text += escape(json.loads(permissions)) + '</pre></details>'
    text += '<details><summary>Five recent review examples</summary>'
    rows = db.execute("SELECT payload FROM reviews WHERE app_id=? ORDER BY json_extract(payload, '$.at') DESC LIMIT 5", (app_id,))
    for (payload,) in rows:
        review = json.loads(payload)
        text += f'<article><p class="muted">{escape(review["at"])} · {review["score"]}/5</p><p>{escape(review.get("content"))}</p></article>'
    return text + '</details></section>'


def render(db, output, result):
    status = read_json(output / 'status.json')
    charts = {chart['category']: chart for path in output.glob('chart_*.json') for chart in [read_json(path)]}
    document = '''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Two-app Play Store test</title>
<style>body{margin:0;background:#f4f3ed;color:#183f3b;font:16px/1.6 system-ui,sans-serif}
main{max-width:1050px;margin:auto;padding:48px 22px}h1{font-size:2.5rem;line-height:1.15}
h2{margin-top:0}.muted{color:#586763;font-size:.9rem}section{background:#fff;padding:28px;margin:24px 0;border-radius:14px}
table{width:100%;border-collapse:collapse}th,td{text-align:left;vertical-align:top;border-bottom:1px solid #e2e8e3;padding:8px;overflow-wrap:anywhere}
th{width:30%}pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:0;font:14px/1.5 monospace}
details{margin-top:18px}summary{cursor:pointer;font-weight:650}article{border-top:1px solid #ddd;margin-top:18px}
a{color:#156d63}.banner{padding:16px 20px;background:#dcebe2;border-radius:10px}.files{display:flex;gap:22px;flex-wrap:wrap}</style><main>
<p class="muted">GOOGLE PLAY · U.S. STOREFRONT · ENGLISH · PRODUCTIVITY</p><h1>Two-app collection test</h1>'''
    label = 'Passed the saved-data checks' if result['passed'] else 'Needs review'
    document += f'<p class="banner"><strong>{label}</strong> — {result["apps"]} apps, {result["reviews"]:,} unique reviews, and a 200-entry category chart.</p>'
    document += f'<p>Latest collection finished {escape(status["finished_at"])}. The first run saved 400 reviews per app; the resumed run added 400 per app. These are limited review samples, not all reviews.</p>'
    document += '<p>Chart membership refers to the returned U.S. Top Free Productivity chart at its recorded time. This checks collection mechanics, not whether chart membership is the best definition of success. It does not validate collection at 64,000-app scale.</p>'
    document += '<nav class="files"><a href="apps.csv">App features CSV</a><a href="reviews.jsonl">All collected reviews JSONL</a><a href="chart_PRODUCTIVITY.json">Chart snapshot</a><a href="validation.json">Validation results</a></nav>'
    for record in db.execute('SELECT * FROM apps'):
        document += app_card(db, record, charts)
    document += '<section><h2>Validation</h2><table>'
    for key, value in result['checks'].items():
        document += f'<tr><td>{escape(key.replace("_", " "))}</td><td>{"Pass" if value else "Fail"}</td></tr>'
    document += '</table><p>All fields returned by the metadata scraper are preserved, including missing values and nested values. Store display counts and internal scraper counts can differ; these are not independently verified exact totals. Media remain links. Review files preserve the returned fields; this preview omits reviewer names and photos.</p>'
    document += '<p>The live test exposed a Node module-loading error in chart collection. It was fixed before the successful resumed run. Search discovery selected these two apps before the chart was available; this is not a random sample.</p></section></main></html>'
    (output / 'index.html').write_text(document, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent / 'output_two_apps')
    output = parser.parse_args().output
    with sqlite3.connect(output / 'collection.sqlite') as db:
        result = audit(db, output)
        render(db, output, result)
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
