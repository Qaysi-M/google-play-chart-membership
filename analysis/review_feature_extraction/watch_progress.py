"""Build a detailed, standalone progress report from read-only checkpoints."""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
WORK = ROOT/'data/interim/review_feature_extraction/v1'
LOG = ROOT/'scratch/outputs/review_feature_extraction/run'
OUT = ROOT/'scratch/outputs/review_feature_extraction/progress.html'
RELEASE = ROOT/'data/processed/play_store_review_features'
CAPS = [25,50,100,200]


def connect():
    return sqlite3.connect(f'file:{(WORK/"labels.sqlite").as_posix()}?mode=ro',uri=True,timeout=60)


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def relative(path):
    return os.path.relpath(path,OUT.parent).replace('\\','/')


def atomic_write(path,text):
    tmp = path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(text,encoding='utf-8')
    for attempt in range(10):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(.2)


def app_counts(db,force=False):
    cache = LOG/'app_progress_cache.json'
    saved = read_json(cache) if cache.exists() else None
    db.execute('BEGIN')
    watermark = db.execute('SELECT COALESCE(MAX(rowid),0) FROM annotations').fetchone()[0]
    snapshot_at = datetime.now(timezone.utc).isoformat()
    if force or not isinstance(saved,dict) or saved['watermark'] > watermark:
        rows = db.execute('''SELECT s.app_id,COUNT(*),SUM(a.text_hash IS NOT NULL),
            SUM(s.sample_rank<=25 AND a.text_hash IS NOT NULL),
            SUM(s.sample_rank<=50 AND a.text_hash IS NOT NULL),
            SUM(s.sample_rank<=100 AND a.text_hash IS NOT NULL)
            FROM selections s LEFT JOIN annotations a USING(text_hash) GROUP BY s.app_id''').fetchall()
        counts = {r[0]:list(r[1:]) for r in rows}
    else:
        counts = saved['counts']
        # Annotations are append-only. The rowid watermark and counts share a
        # single SQLite read snapshot and one atomic cache, avoiding repeated
        # scans of all 2.8 million selections on every tracker refresh.
        changes = db.execute('''SELECT s.app_id,COUNT(*),SUM(s.sample_rank<=25),
            SUM(s.sample_rank<=50),SUM(s.sample_rank<=100)
            FROM annotations a CROSS JOIN selections s
            WHERE a.rowid>? AND a.rowid<=? AND s.text_hash=a.text_hash
            GROUP BY s.app_id''',(saved['watermark'],watermark)).fetchall()
        for app_id,n,n25,n50,n100 in changes:
            for i,value in enumerate([n,n25,n50,n100],1):
                counts[app_id][i] += value
    db.commit()
    atomic_write(cache,json.dumps(dict(watermark=watermark,snapshot_at=snapshot_at,counts=counts),separators=(',',':')))
    return counts,snapshot_at


def history():
    points = {}
    for name in ['batch_run_first_pass.log','batch_run.log']:
        path = LOG.parent/name
        if not path.exists():
            continue
        raw = path.read_bytes()
        encoding = 'utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
        for line in raw.decode(encoding,errors='replace').splitlines():
            try:
                item = json.loads(line)
                if 'unique_texts_labeled_total' in item:
                    points[item['updated_at']] = item['unique_texts_labeled_total']
            except (ValueError,TypeError):
                continue
    return sorted(points.items())


def build_data(apps,target,force=False):
    progress = read_json(LOG/'progress.json')
    db = connect()
    counts,apps_at = app_counts(db,force)
    labeled = db.execute('SELECT COUNT(*) FROM annotations').fetchone()[0]
    tasks = db.execute('SELECT cap,status,COUNT(*) FROM batch_tasks GROUP BY cap,status').fetchall()
    active = db.execute('''SELECT b.batch_id,b.attempts,b.cap,COUNT(i.text_hash)
        FROM batch_tasks b JOIN batch_items i USING(batch_id)
        WHERE b.status='running' GROUP BY b.batch_id''').fetchall()
    failed = db.execute('SELECT batch_id,attempts,error FROM batch_tasks WHERE status="failed"').fetchall()
    retries = db.execute('SELECT COUNT(*),COALESCE(SUM(attempts-1),0) FROM batch_tasks WHERE attempts>1').fetchone()
    recent = db.execute('SELECT batch_id FROM batch_tasks WHERE status="done" ORDER BY batch_id DESC LIMIT 60').fetchall()
    db.close()
    task_totals = defaultdict(lambda:defaultdict(int))
    for cap,state,n in tasks:
        task_totals[cap][state] = n
    categories = {}
    app_rows = []
    totals = dict(apps=len(apps),no_reviews=0,complete=0,partial=0,waiting=0,selected=0,labeled=0,retained=0)
    labeled_stages = [0]*4
    for app_id,title,category,retained in apps:
        selected,done,n25,n50,n100 = counts.get(app_id,[0,0,0,0,0])
        assert selected == min(retained,200) and 0 <= done <= selected
        state = 'no_reviews' if not selected else ('complete' if done == selected else ('partial' if done else 'waiting'))
        totals[state] += 1
        totals['selected'] += selected
        totals['labeled'] += done
        totals['retained'] += retained
        for i,n in enumerate([n25,n50,n100,done]):
            labeled_stages[i] += n
        app_rows.append([app_id,title,category,retained,selected,done,state])
        cat = categories.setdefault(category,dict(category=category,apps=0,no_reviews=0,complete=0,partial=0,waiting=0,selected=0,labeled=0))
        cat['apps'] += 1
        cat[state] += 1
        cat['selected'] += selected
        cat['labeled'] += done
    stages = []
    for i,cap in enumerate(CAPS):
        folder = RELEASE/f'sample_{cap}'
        validation = folder/'aggregation_validation.json'
        passed = validation.exists() and read_json(validation).get('status') == 'passed'
        selected = sum(min(app[3],cap) for app in apps)
        state = 'Validated' if passed else ('Aggregating / checking' if labeled_stages[i] == selected else ('Labeling' if progress['max_per_app'] == cap else 'Waiting'))
        stages.append(dict(cap=cap,selected=selected,labeled=labeled_stages[i],state=state,
            batches=dict(task_totals[cap]),scores=relative(folder/'app_review_features.csv') if passed else None,
            evidence=relative(folder/'app_review_feature_support.csv') if passed else None))
    durations = []
    for (batch_id,) in recent:
        path = LOG/'batches'/f'{batch_id:06d}'/'metrics.json'
        if path.exists():
            m = read_json(path)
            elapsed = m.get('elapsed_seconds')
            if elapsed and 0 < elapsed < 300:
                durations.append((m['unique_texts'],elapsed))
    rate = 3*sum(n for n,_ in durations)/sum(t for _,t in durations) if len(durations)>=5 else None
    active_rows = []
    for batch_id,attempts,cap,n in active:
        folder = LOG/'batches'/f'{batch_id:06d}'
        task = folder/'task.json'
        events = folder/'events.jsonl'
        active_rows.append(dict(id=batch_id,attempt=attempts,cap=cap,texts=n,
            started=datetime.fromtimestamp(task.stat().st_mtime,timezone.utc).isoformat() if task.exists() else None,
            last_activity=datetime.fromtimestamp(events.stat().st_mtime,timezone.utc).isoformat() if events.exists() else None))
    manifest = RELEASE/'v1/manifest.json'
    complete = manifest.exists() and read_json(manifest).get('complete',False)
    files = []
    for name,label in [('app_review_features.csv','App feature scores'),('app_review_feature_support.csv','Evidence counts'),('review_labels.jsonl.gz','Saved per-review analyses')]:
        path = RELEASE/'v1'/name
        files.append(dict(name=label,path=relative(path) if complete else None,bytes=path.stat().st_size if path.exists() else 0,state='Verified' if complete else ('Written; verification pending' if path.exists() else 'Pending')))
    return dict(updated_at=datetime.now(timezone.utc).isoformat(),apps_updated_at=apps_at,progress=progress,
        unique=dict(labeled=labeled,total=target,remaining=target-labeled),totals=totals,categories=sorted(categories.values(),key=lambda c:c['category']),
        apps=app_rows,stages=stages,active=active_rows,failed=failed,retries=dict(batches=retries[0],attempts=retries[1]),
        rate=rate,rate_batches=len(durations),eta_seconds=(target-labeled)/rate if rate else None,
        history=history(),complete=complete,files=files,
        audit=relative(LOG.parent/'benchmark/production_audit_notes.json'))


def refresh(apps,target,force=False):
    data = build_data(apps,target,force)
    encoded = json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
    template = (HERE/'progress_template.html').read_text(encoding='utf-8')
    atomic_write(OUT,template.replace('__PROGRESS_DATA__',encoded))
    atomic_write(LOG/'tracker_summary.json',json.dumps({k:v for k,v in data.items() if k not in ['apps','history']},indent=2))
    return data['complete']


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--watch',action='store_true')
    parser.add_argument('--force-app-refresh',action='store_true')
    args = parser.parse_args()
    db = connect()
    target = db.execute('SELECT COUNT(*) FROM texts').fetchone()[0]
    apps = db.execute('SELECT app_id,title,category,retained_reviews FROM apps ORDER BY app_id').fetchall()
    db.close()
    force = args.force_app_refresh
    while True:
        complete = refresh(apps,target,force)
        force = False
        if complete or not args.watch:
            break
        time.sleep(30)
