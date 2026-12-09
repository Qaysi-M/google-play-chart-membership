"""Check that the R-generated browser records preserve every exported CSV value."""
import csv
import json
from pathlib import Path


def main():
    release = Path('data/processed/play_store_capped_5000/v1')
    with (release / 'apps.csv').open(encoding='utf-8', newline='') as handle:
        apps = {row['app_id']: row for row in csv.DictReader(handle)}
    seen = set()
    for path in sorted((release / 'records').glob('*.js')):
        content = path.read_text(encoding='utf-8')
        records = json.loads(content.split(']=', 1)[1].strip().removesuffix(';'))
        for app_id, record in records.items():
            assert app_id not in seen, f'Duplicate dashboard record: {app_id}'
            assert record == apps[app_id], f'Dashboard record changed CSV values: {app_id}'
            assert record['category'] == path.stem
            seen.add(app_id)
    assert seen == set(apps), 'Dashboard is missing app records'
    content = (release / 'dataset.js').read_text(encoding='utf-8')
    dataset = json.loads(content.removeprefix('window.DATASET=').strip().removesuffix(';'))
    assert {row['id'] for row in dataset['apps']} == seen
    assert len(dataset['categories']) == 32
    for row in dataset['apps']:
        original = apps[row['id']]
        assert row['title'] == original['title']
        assert row['retained'] == int(original['retained_review_count'])
        assert row['archived'] == int(original['archived_review_count'])
    report = {'passed': True, 'apps': len(seen), 'categories': 32,
              'all_dashboard_fields_match_csv': True, 'index_matches_csv': True}
    Path('scratch/outputs/capped_package/dashboard_records_validation.json').write_text(
        json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
