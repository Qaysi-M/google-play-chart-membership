"""Serialize full browser records without changing CSV quotes or line endings."""
import csv
import json
from collections import defaultdict
from pathlib import Path


def main():
    release = Path('data/processed/play_store_capped_5000/v1')
    categories = defaultdict(dict)
    with (release / 'apps.csv').open(encoding='utf-8', newline='') as handle:
        for row in csv.DictReader(handle):
            categories[row['category']][row['app_id']] = row
    records = release / 'records'
    records.mkdir(exist_ok=True)
    for category, apps in sorted(categories.items()):
        prefix = 'window.APP_RECORDS=window.APP_RECORDS||{};window.APP_RECORDS['
        prefix += json.dumps(category) + ']='
        content = prefix + json.dumps(apps, ensure_ascii=False, separators=(',', ':')) + ';\n'
        (records / f'{category}.js').write_text(content, encoding='utf-8', newline='\n')
        print(f'Prepared app records: {category} {len(apps)}')


if __name__ == '__main__':
    main()
