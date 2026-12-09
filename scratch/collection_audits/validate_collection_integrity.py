"""Validate finished exports, keeping source anomalies separate from scrape errors."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path('collection/play_store').resolve()))
import batch
import validate

parser = argparse.ArgumentParser()
parser.add_argument('--skip-recovering', action='store_true')
args = parser.parse_args()
recovering = {'art_design_us_2026-10-21', 'shopping_us_remaining_2026-10-21',
              'social_us_remaining_2026-10-21', 'entertainment_us_remaining_2026-10-21',
              'personalization_us_remaining_2026-10-21', 'photography_us_remaining_2026-10-21',
              'productivity_us_remaining_2026-10-21'}
output = Path('scratch/outputs/scraping_recovery')
results = []
for raw in sorted(Path('data/raw/play_store').iterdir()):
    if not (raw / 'config.json').exists() or (args.skip_recovering and raw.name in recovering):
        continue
    name = raw.name
    print(f'Validating {name}', flush=True)
    out = Path('scratch/outputs/play_store') / name
    status = batch.read_if_present(out / 'status.json')
    result = batch.read_if_present(out / 'validation.json')
    current = result.get('checked_at', '') >= status.get('updated_at', '')
    checks = result.get('checks', {})
    # Existing unchanged-export checks can be reused. The oldest validator
    # had a combined identifier/score check: only reuse it when it passed.
    reusable = current and ('review_identifiers_valid_and_joinable' in checks
                            or checks.get('review_records_valid_and_joinable') is True)
    if reusable:
        if 'review_identifiers_valid_and_joinable' not in checks:
            checks['review_identifiers_valid_and_joinable'] = True
        if 'every_app_finished_under_review_policy' not in checks:
            checks['every_app_finished_under_review_policy'] = checks.get('every_app_reached_reported_review_end', False)
        result.update(validate.collection_result(checks), classification_updated_at=batch.now())
        batch.save_json(out / 'validation.json', result)
        # Regenerate the explanatory report using the existing validation,
        # without re-reading millions of unchanged review records.
        import csv
        with (Path('data/processed/play_store') / name / 'apps.csv').open(encoding='utf-8', newline='') as handle:
            apps = list(csv.DictReader(handle))
        import sqlite3
        with sqlite3.connect(f'file:data/interim/play_store/{name}/collection.sqlite?mode=ro', uri=True) as db:
            counts = dict(db.execute('SELECT app_id,COUNT(*) FROM reviews GROUP BY app_id'))
        config = batch.read_if_present(raw / 'config.json')
        config['effective_policy'] = batch.read_if_present(Path('data/interim/play_store') / name / 'collection_policy.json')
        chart = batch.read_if_present(raw / f'chart_{config["category"]}.json')
        validate.report(apps, counts, result, chart, out / 'index.html', config)
    else:
        validate.main(name)
    result = batch.read_if_present(out / 'validation.json')
    results.append({'run_name': name, 'collection_passed': result['collection_passed'],
                    'checks': result['collection_checks'], 'source_notes': result['source_and_coverage_notes']})
    batch.save_json(output / 'integrity_validation_progress.json', {'updated_at': batch.now(), 'runs': results})
batch.save_json(output / ('integrity_other_categories.json' if args.skip_recovering else 'integrity_all_categories.json'),
                {'updated_at': batch.now(), 'runs': results})
if not all(row['collection_passed'] for row in results):
    raise SystemExit('Collection failures remain; see the validation summary')
