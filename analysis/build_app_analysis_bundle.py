"""Package analysis tables, applying the agreed blank-to-False chart rule."""
import csv
from collections import Counter
import hashlib
from itertools import zip_longest
import json
from pathlib import Path
from typing import NamedTuple
import shutil

from lib.app_dictionary import metadata_definitions, review_definitions

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'data/processed/app_analysis_bundle/v1'
METADATA = ROOT/'data/processed/play_store_capped_5000/v1'
REVIEWS = ROOT/'data/processed/play_store_review_features/v1'
csv.field_size_limit(10_000_000)


class CsvSummary(NamedTuple):
    fields: list
    blanks: dict
    examples: dict
    app_ids: set


def inspect_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as handle:
        reader = csv.DictReader(handle)
        fields = reader.fieldnames
        blanks = dict.fromkeys(fields,0)
        examples = dict.fromkeys(fields,'')
        ids = set()
        for row in reader:
            assert None not in row and all(value is not None for value in row.values()), 'Malformed CSV row'
            assert row['app_id'] and row['app_id'] not in ids, 'Missing or duplicate app ID'
            ids.add(row['app_id'])
            for key in fields:
                if row[key] == '':
                    blanks[key] += 1
                elif not examples[key]:
                    examples[key] = row[key][:180]+(' [truncated example]' if len(row[key])>180 else '')
        return CsvSummary(fields, blanks, examples, ids)


def write_dictionary(path,fields,definitions,blanks,examples,source):
    assert set(fields) == set(definitions), (set(fields)-set(definitions),set(definitions)-set(fields))
    columns = ['feature','description','data_type','values_or_format','missing_meaning','notes','example_value','blank_cells','source']
    with path.open('w',encoding='utf-8-sig',newline='') as handle:
        writer = csv.DictWriter(handle,fieldnames=columns)
        writer.writeheader()
        for field in fields:
            writer.writerow(dict(feature=field,**definitions[field],example_value=examples[field],blank_cells=blanks[field],source=source))
    with path.open(encoding='utf-8-sig',newline='') as handle:
        assert [r['feature'] for r in csv.DictReader(handle)] == fields


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda:handle.read(8*1024*1024),b''):
            digest.update(block)
    return digest.hexdigest()


def write_analysis_metadata(source, destination):
    """Change only blank chart labels; verify every cell before replacing the CSV."""
    field = 'charted_top_200'
    temporary = destination.with_suffix('.csv.tmp')
    before, after, by_category = Counter(), Counter(), Counter()
    with source.open(encoding='utf-8-sig', newline='') as inp, temporary.open('w', encoding='utf-8-sig', newline='') as out:
        reader = csv.DictReader(inp)
        writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
        writer.writeheader()
        for row in reader:
            assert row[field] in ('True', 'False', ''), 'Unexpected source chart label'
            before[row[field]] += 1
            if row[field] == '':
                row[field] = 'False'
                by_category[row['category']] += 1
            after[row[field]] += 1
            writer.writerow(row)
    changed = 0
    with source.open(encoding='utf-8-sig', newline='') as inp, temporary.open(encoding='utf-8-sig', newline='') as out:
        original, revised = csv.DictReader(inp), csv.DictReader(out)
        assert original.fieldnames == revised.fieldnames
        for old, new in zip_longest(original, revised):
            assert old is not None and new is not None, 'Row count changed'
            if old[field] == '':
                old[field] = 'False'
                changed += 1
            assert old == new, 'An unrelated metadata cell or row order changed'
    assert changed == before[''] == sum(by_category.values())
    assert after['True'] == before['True'] and after['False'] == before['False'] + changed
    temporary.replace(destination)
    return dict(column=field, rule='blank -> False', changed_cells=changed,
                before=dict(before), after=dict(after), recoded_by_category=dict(by_category),
                all_other_cells_and_row_order_unchanged=True)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    meta = inspect_csv(METADATA/'apps.csv')
    review = inspect_csv(REVIEWS/'app_review_features.csv')
    assert meta.app_ids == review.app_ids and len(meta.app_ids) == 28856
    assert len(meta.fields) == 57 and len(review.fields) == 15
    for source,destination,manifest_key in [(METADATA/'apps.csv',OUT/'apps_metadata.csv','apps.csv'),
            (REVIEWS/'app_review_features.csv',OUT/'apps_review_features.csv','app_review_features.csv')]:
        manifest = json.loads((source.parent/'manifest.json').read_text(encoding='utf-8'))
        expected = manifest['files'][manifest_key]['sha256']
        assert sha256(source) == expected
        if manifest_key == 'apps.csv':
            recode = write_analysis_metadata(source, destination)
        else:
            shutil.copy2(source,destination)
            assert sha256(destination) == expected, 'Copied review data differ from the validated source'
        assert sha256(source) == expected, 'Source data changed'
    meta = inspect_csv(OUT/'apps_metadata.csv')
    assert meta.blanks['charted_top_200'] == 0 and meta.app_ids == review.app_ids
    write_dictionary(OUT/'metadata_dictionary.csv',meta.fields,metadata_definitions(),meta.blanks,meta.examples,
        'apps_metadata.csv; derived from data/processed/play_store_capped_5000/v1/apps.csv with only blank charted_top_200 labels recoded to False. Every other cell and the row order are unchanged. Original scraped values, including other missing fields and scraper defaults, remain preserved.')
    write_dictionary(OUT/'review_features_dictionary.csv',review.fields,review_definitions(),review.blanks,review.examples,
        'apps_review_features.csv; unchanged copy of data/processed/play_store_review_features/v1/app_review_features.csv. Definitions follow the saved production prompt and scoring contract.')
    expected_files = {'apps_metadata.csv','apps_review_features.csv','metadata_dictionary.csv','review_features_dictionary.csv'}
    assert {p.name for p in OUT.iterdir()} == expected_files
    report = dict(apps=28856,metadata_columns=57,review_score_columns=14,join_key='app_id',
        metadata_matches_source_except_chart_recode=True,review_data_match_validated_source=True,
        original_sources_unchanged=True,chart_label_recode=recode,dictionaries_cover_every_column=True,
        metadata_sha256=sha256(OUT/'apps_metadata.csv'),
        files=[str(OUT/name) for name in sorted(expected_files)])
    report_path = ROOT/'scratch/outputs/app_analysis_bundle_validation.json'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
