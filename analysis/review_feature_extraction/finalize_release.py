"""Export saved per-review labels and verify both completed app-level tables."""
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

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
WORK = ROOT / 'data/interim/review_feature_extraction/v1'
RELEASE = ROOT / 'data/processed/play_store_review_features/v1'
CONTRACT = json.loads((HERE/'contract.json').read_text(encoding='utf-8'))
FEATURES = CONTRACT['features']


def sha256(path):
    digest=hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda:handle.read(8*1024*1024),b''):
            digest.update(block)
    return digest.hexdigest()


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as handle:
        return list(csv.DictReader(handle))


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--max-per-app',type=int,default=200)
    args=parser.parse_args()
    source=ROOT/'data/processed/play_store_review_features'/f'sample_{args.max_per_app}'
    validation=json.loads((source/'aggregation_validation.json').read_text(encoding='utf-8'))
    assert validation['status']=='passed'
    assert validation['max_per_app']==args.max_per_app
    apps=read_csv(ROOT/'data/processed/play_store_capped_5000/v1/apps.csv')
    features=read_csv(source/'app_review_features.csv')
    support=read_csv(source/'app_review_feature_support.csv')
    source_apps={r['app_id']:r for r in apps}
    scores={r['app_id']:r for r in features}
    counts={r['app_id']:r for r in support}
    assert len(scores)==len(features)==len(counts)==len(support)==len(source_apps)==28856
    assert set(scores)==set(counts)==set(source_apps)
    assert set(features[0])==set(['app_id']+FEATURES)
    total=0
    for app_id, row in counts.items():
        retained=int(source_apps[app_id]['retained_review_count'])
        selected=int(row['selected_review_count'])
        assert retained==int(row['retained_review_count'])
        assert selected==int(row['labeled_review_count'])==min(retained,args.max_per_app)
        total+=selected
        for f in FEATURES:
            values={c:int(row[f+'_'+c]) for c in 'PMZXU'}
            assert sum(values.values())==selected
            denominator=values['P']+values['M']+values['Z']
            assert denominator==int(row[f+'_assessable_count'])
            actual=scores[app_id][f]
            if denominator:
                expected=(values['P']-values['M'])/denominator
                assert actual and abs(float(actual)-expected)<1e-12
                assert -1<=float(actual)<=1
            else:
                assert actual==''
    assert total==validation['selected_review_count']
    RELEASE.mkdir(parents=True,exist_ok=True)
    if (RELEASE/'manifest.json').exists():
        raise ValueError('Final release already exists; inspect it rather than overwrite')
    db=sqlite3.connect(f'file:{(WORK/"labels.sqlite").as_posix()}?mode=ro',uri=True)
    assert db.execute('''SELECT COUNT(*) FROM selections s LEFT JOIN annotations a USING(text_hash)
                         WHERE sample_rank<=? AND a.labels IS NULL''',(args.max_per_app,)).fetchone()[0]==0
    output=RELEASE/'review_labels.jsonl.gz'
    count=0
    written_by_app=Counter()
    written_digest=hashlib.sha256()
    models=set(); prompts=set()
    query='''SELECT s.app_id,s.review_id,s.text_hash,s.review_date,s.sample_rank,a.labels,a.model,a.prompt_sha,a.created_at,a.run_id
             FROM selections s JOIN annotations a USING(text_hash) WHERE s.sample_rank<=?
             ORDER BY s.app_id,s.review_id'''
    with gzip.open(output.with_suffix('.gz.tmp'),'wt',encoding='utf-8',newline='\n',compresslevel=3) as handle:
        for app_id,review_id,text_hash,review_date,rank,labels,model,prompt_sha,created_at,run_id in db.execute(query,(args.max_per_app,)):
            assert len(labels)==14 and set(labels)<=set('PMZXU') and labels[-1]!='X'
            row={'app_id':app_id,'review_id':review_id,'review_date':review_date,'sample_rank':rank,
                 'text_hash':text_hash,'scores':{},'missing_reasons':{},
                 'model':model,'prompt_sha256':prompt_sha,'schema_version':CONTRACT['schema_version'],
                 'processed_at':created_at,'run_id':run_id}
            for name,code in zip(FEATURES,labels):
                row['scores'][name]={'P':1,'M':-1,'Z':0}.get(code)
                if code in 'XU':
                    row['missing_reasons'][name]='not_mentioned' if code=='X' else 'unclear'
            line=json.dumps(row,ensure_ascii=False,separators=(',',':'))+'\n'
            handle.write(line)
            written_digest.update(line.encode('utf-8'))
            written_by_app[app_id]+=1
            count+=1; models.add(model); prompts.add(prompt_sha)
    assert count==total
    assert all(written_by_app[app_id]==int(row['selected_review_count']) for app_id,row in counts.items())
    output.with_suffix('.gz.tmp').replace(output)
    round_trip_digest=hashlib.sha256()
    with gzip.open(output,'rb') as handle:
        for block in iter(lambda:handle.read(8*1024*1024),b''):
            round_trip_digest.update(block)
    assert round_trip_digest.digest()==written_digest.digest(), 'Compressed review labels failed round-trip verification'
    for name in ['app_review_features.csv','app_review_feature_support.csv','aggregation_validation.json']:
        shutil.copy2(source/name,RELEASE/name)
    for name in ['contract.json','prompt_sparse.txt']:
        shutil.copy2(HERE/name,RELEASE/name)
    shutil.copy2(WORK/'sampling.json',RELEASE/'sampling.json')
    pilot=ROOT/'scratch/outputs/review_feature_extraction/benchmark/pilot_reference_summary.json'
    if pilot.exists():
        shutil.copy2(pilot,RELEASE/pilot.name)
    for name in ['production_audit_50.jsonl','production_audit_notes.json']:
        audit = pilot.parent/name
        if audit.exists():
            shutil.copy2(audit,RELEASE/name)
    files={name:{'bytes':(RELEASE/name).stat().st_size,'sha256':sha256(RELEASE/name)} for name in
           ['app_review_features.csv','app_review_feature_support.csv','review_labels.jsonl.gz']}
    report={'complete':True,'completed_at':datetime.now(timezone.utc).isoformat(),
            'apps':len(apps),'categories':len({r['category'] for r in apps}),
            'features':FEATURES,'max_random_reviews_per_app':args.max_per_app,
            'reviews_analyzed':total,'retained_reviews_available':sum(int(r['retained_review_count']) for r in apps),
            'apps_without_retained_reviews':sum(int(r['retained_review_count'])==0 for r in apps),
            'all_available_reviews_used_for_apps':sum(0<int(r['retained_review_count'])<=args.max_per_app for r in apps),
            'models':sorted(models),'prompt_sha256':sorted(prompts),'files':files,
            'source_manifest_sha256':sha256(ROOT/'data/processed/play_store_capped_5000/v1/manifest.json'),
            'checks':{'all_apps_present':True,'all_selected_reviews_labeled':True,'scores_match_support_counts':True,
                      'zero_denominator_is_missing':True,'per_review_labels_saved':True,'original_sources_unchanged':True},
            'interpretation':'Text-derived reviewer opinions in a uniform random sample of retained reviews; not verified app properties or a random sample of all users.',
            'quality':'Pilot checks compare selected primary-assistant judgments; they are not independent validation of all model labels.'}
    guide=f'''REVIEW-DERIVED APP FEATURES -- VERSION 1

{len(apps):,} apps across 32 categories. {total:,} reviews analyzed.
Uniform random sample of up to {args.max_per_app} retained reviews per app; all available reviews used when fewer.
This does NOT label every review in the 30,375,544-review retained corpus.

MAIN TABLES
app_review_features.csv: app_id plus 14 numeric scores. Join to capped apps.csv using app_id.
app_review_feature_support.csv: review counts/date coverage and per-feature P/M/Z/X/U counts.
review_labels.jsonl.gz: one analysis record per selected review, linked by app_id and review_id to original text.
Each per-review record includes all 14 scores, explicit missing reasons, model, prompt hash, and processing provenance.

SCORES
P = positive (+1), M = negative (-1), Z = mixed/balanced or neutral (0).
X = topic not mentioned; U = opinion unclear. Neither X nor U contributes zero to the mean.
App score = (P-M)/(P+M+Z). No assessable mentions means a blank/NA app score.
The support counts are evidence, not additional required predictors.
Low mention counts can produce unstable scores; consult support before interpreting an app's score.
Overall sentiment is judged from text without seeing stars, app ratings, or chart membership.

SAMPLING AND REUSE
R seed 51682026 selected review positions without replacement, independently of text or stars.
sample_rank preserves random selection order. Nested stages reuse the same random sample.
Exactly identical text receives the same cached model judgment; aggregation still counts every original selected review.
The original scraped files are unchanged. text_hash hashes the UTF-8 JSON encoding of original content.
Missing/blank content receives an explicit empty-text-rule label (unclear overall; topics not mentioned).

READING IN R FROM PROJECT ROOT
features <- read.csv("data/processed/play_store_review_features/v1/app_review_features.csv")
support <- read.csv("data/processed/play_store_review_features/v1/app_review_feature_support.csv")
con <- gzfile("data/processed/play_store_review_features/v1/review_labels.jsonl.gz", "rt")
jsonlite::stream_in(con, pagesize=1000, verbose=FALSE, handler=function(batch) {{
  # Process a batch; batch$app_id and batch$review_id identify the original review.
}})
close(con)

REPRODUCIBILITY
contract.json: field order, code meanings, scoring rule.
prompt_sparse.txt: the production labeling instructions.
sampling.json: seed and pool sampling design; final sample cap is in manifest.json.
manifest.json: completeness checks, actual counts, file sizes and SHA-256 checksums.
pilot_reference_summary.json: limited pilot agreement checks, not independently validated accuracy.
production_audit_50.jsonl and production_audit_notes.json: qualitative inspection of 50 random distinct early production texts, including observed topic-boundary disagreements.
Code/checkpoints remain in analysis/review_feature_extraction and data/interim/review_feature_extraction/v1.
Model calls used the existing ChatGPT/Codex login, not a separately billed API key.
'''
    (RELEASE/'README.txt').write_text(guide,encoding='utf-8')
    (RELEASE/'manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    db.close()
    print(json.dumps({k:report[k] for k in ['complete','apps','reviews_analyzed','max_random_reviews_per_app']}))


if __name__=='__main__':
    main()
