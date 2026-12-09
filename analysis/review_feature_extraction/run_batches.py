"""Resumable text classification through Codex's existing ChatGPT login.

No API key is used. Three small read-only classifier sessions run concurrently.
The model sees only review text and local batch indices, never star ratings.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

from classifier_command import classifier_command

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
WORK = ROOT / 'data/interim/review_feature_extraction/v1'
LOG = ROOT / 'scratch/outputs/review_feature_extraction/run'
CONTRACT = json.loads((HERE / 'contract.json').read_text(encoding='utf-8'))
FEATURES = CONTRACT['features']
MODEL = 'gpt-6-luna'
PROMPT = (HERE / 'prompt_sparse.txt').read_text(encoding='utf-8')
PROMPT_SHA = hashlib.sha256(PROMPT.encode('utf-8')).hexdigest()
VALID = set('PMZU')


def now():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, value):
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    for attempt in range(10):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(min(.1 * 2**attempt, 2))


def combine(codes):
    codes = set(codes)
    if 'U' in codes:
        return 'U'
    if 'Z' in codes or {'P', 'M'} <= codes:
        return 'Z'
    return next(iter(codes))


def parse_results(response, n):
    output = {}
    duplicate_topics = 0
    for line in response['results']:
        if not isinstance(line, str):
            raise ValueError('Non-string model result')
        index, overall, mentions = line.split('|')
        index = int(index)
        if index < 0 or index >= n or index in output or overall not in VALID:
            raise ValueError('Unexpected, repeated or invalid result index/sentiment')
        topics = {}
        for part in mentions.split(';'):
            if not part:
                continue
            topic, code = part.split(':')
            if topic not in FEATURES[:-1] or code not in VALID:
                raise ValueError('Unknown topic or sentiment')
            if topic in topics:
                duplicate_topics += 1
            topics.setdefault(topic, []).append(code)
        labels = ''.join(combine(topics[f]) if f in topics else 'X' for f in FEATURES[:-1]) + overall
        output[index] = labels
    if set(output) != set(range(n)):
        raise ValueError(f'Model returned {len(output)} of {n} expected reviews')
    return [output[i] for i in range(n)], duplicate_topics


def build_schema(result_count=None):
    mention = '(' + '|'.join(FEATURES[:-1]) + '):[PMZU]'
    pattern = r'^[0-9]+\|[PMZU]\|(' + mention + '(;' + mention + r')*)?$'
    array = {'type':'array','items':{'type':'string','pattern':pattern},'minItems':1}
    if result_count is not None:
        array.update(minItems=result_count, maxItems=result_count)
    return {'type':'object','properties':{'results':array},
            'required':['results'],'additionalProperties':False}


def completed_usage(events):
    parsed = [json.loads(line) for line in events.splitlines() if line.strip()]
    completed = [event for event in parsed if event.get('type') == 'turn.completed']
    if not completed or any(event.get('type') == 'turn.failed' for event in parsed):
        raise RuntimeError('Model turn did not finish successfully')
    for event in parsed:
        if event.get('type') == 'item.completed' and event.get('item',{}).get('type') in ['command_execution','file_change','mcp_tool_call']:
            raise RuntimeError('Classifier unexpectedly used a tool')
    # Reconnection notices are not fatal when a later turn.completed and a
    # fully validated response prove that this same request recovered.
    return completed[-1].get('usage', {})


def classify_job(job):
    folder = LOG / 'batches' / f'{job["batch_id"]:06d}'
    folder.mkdir(parents=True, exist_ok=True)
    task_path = folder / 'task.json'
    expected = {'text_hashes':[x[0] for x in job['items']], 'prompt_sha':PROMPT_SHA, 'model':MODEL}
    if task_path.exists() and json.loads(task_path.read_text(encoding='utf-8')) != expected:
        raise ValueError('Saved batch input differs; refusing to reuse results')
    save_json(task_path, expected)
    response_path = folder / 'response.json'
    metrics_path = folder / 'metrics.json'
    if response_path.exists() and metrics_path.exists():
        codes, duplicates = parse_results(json.loads(response_path.read_text(encoding='utf-8')), len(job['items']))
        return job, codes, json.loads(metrics_path.read_text(encoding='utf-8'))
    events_path = folder / 'events.jsonl'
    if response_path.exists() and events_path.exists():
        try:
            usage = completed_usage(events_path.read_text(encoding='utf-8'))
            codes, duplicates = parse_results(json.loads(response_path.read_text(encoding='utf-8')), len(job['items']))
        except (ValueError, KeyError, RuntimeError):
            pass
        else:
            metrics = {'completed_at':datetime.fromtimestamp(response_path.stat().st_mtime,timezone.utc).isoformat(),
                       'elapsed_seconds':None,'unique_texts':len(codes),'duplicate_topics_combined':duplicates,
                       'usage':usage,'model':MODEL,'prompt_sha':PROMPT_SHA,'recovered_completed_response':True}
            save_json(metrics_path,metrics)
            return job,codes,metrics
    schema_path = folder / 'output_schema.json'
    save_json(schema_path, build_schema(len(job['items'])))
    payload = [{'i':i,'text':json.loads(encoded)} for i, (_, encoded) in enumerate(job['items'])]
    prompt = PROMPT + '\nINPUT_REVIEWS_JSON:\n' + json.dumps(payload, ensure_ascii=False, separators=(',',':'))
    command = classifier_command(MODEL, 'medium', schema_path, response_path)
    started = time.monotonic()
    with (folder / 'events.jsonl').open('w', encoding='utf-8') as stdout, (folder / 'stderr.txt').open('w', encoding='utf-8') as stderr:
        result = subprocess.run(command, input=prompt, text=True, encoding='utf-8', cwd=ROOT,
                                stdout=stdout, stderr=stderr, timeout=900,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    events = (folder / 'events.jsonl').read_text(encoding='utf-8')
    stderr = (folder / 'stderr.txt').read_text(encoding='utf-8')
    if result.returncode != 0:
        error = (stderr + '\n' + events)[-3000:]
        raise RuntimeError(error)
    usage = completed_usage(events)
    codes, duplicates = parse_results(json.loads(response_path.read_text(encoding='utf-8')), len(job['items']))
    metrics = {'completed_at':now(), 'elapsed_seconds':round(time.monotonic()-started,3),
               'unique_texts':len(codes),'duplicate_topics_combined':duplicates,'usage':usage,
               'model':MODEL,'prompt_sha':PROMPT_SHA}
    save_json(metrics_path, metrics)
    return job, codes, metrics


def connect():
    db = sqlite3.connect(WORK / 'labels.sqlite', timeout=60)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA synchronous=NORMAL')
    db.executescript('''
        CREATE TABLE IF NOT EXISTS batch_tasks(batch_id INTEGER PRIMARY KEY,status TEXT,cap INTEGER,attempts INTEGER DEFAULT 0,error TEXT);
        CREATE TABLE IF NOT EXISTS batch_items(batch_id INTEGER,position INTEGER,text_hash TEXT UNIQUE,PRIMARY KEY(batch_id,position));
        CREATE INDEX IF NOT EXISTS batch_item_hash ON batch_items(text_hash);
        CREATE TABLE IF NOT EXISTS pending_texts(text_hash TEXT PRIMARY KEY,first_rank INTEGER);
    ''')
    return db


def prepare_jobs(db, cap, batch_size, max_chars):
    # One persistent queue contains each exact text once. Its first rank allows
    # nested uniform per-app samples to be completed in progressively larger stages.
    if not db.execute('SELECT 1 FROM pending_texts LIMIT 1').fetchone():
        db.execute('INSERT INTO pending_texts SELECT text_hash,MIN(sample_rank) FROM selections GROUP BY text_hash')
        db.execute('CREATE INDEX IF NOT EXISTS pending_rank ON pending_texts(first_rank)')
        db.commit()
    batch_id = db.execute('SELECT COALESCE(MAX(batch_id),0) FROM batch_tasks').fetchone()[0]
    pending = db.execute('''SELECT p.text_hash,t.text FROM pending_texts p JOIN texts t USING(text_hash)
        LEFT JOIN annotations a USING(text_hash) LEFT JOIN batch_items b USING(text_hash)
        WHERE p.first_rank<=? AND a.text_hash IS NULL AND b.text_hash IS NULL
        ORDER BY p.first_rank,p.text_hash''',(cap,)).fetchall()
    jobs = []
    current, chars = [], 0
    def flush():
        nonlocal batch_id,current,chars
        if not current:
            return
        batch_id += 1
        db.execute('INSERT INTO batch_tasks VALUES(?,"queued",?,0,NULL)',(batch_id,cap))
        db.executemany('INSERT INTO batch_items VALUES(?,?,?)',[(batch_id,i,h) for i,(h,_) in enumerate(current)])
        current, chars = [], 0
    for text_hash, encoded in pending:
        text = json.loads(encoded)
        if text is None or (isinstance(text,str) and not text.strip()):
            db.execute('INSERT OR IGNORE INTO annotations VALUES(?,?,?,?,?,?)',
                       (text_hash,'X'*13+'U','empty-text-rule',PROMPT_SHA,now(),'empty-text'))
            continue
        if not isinstance(text,str):
            raise ValueError('Non-string review content requires explicit review')
        if current and (len(current)>=batch_size or chars+len(text)>max_chars):
            flush()
        current.append((text_hash,encoded)); chars += len(text)
    flush(); db.commit()
    for (batch_id,) in db.execute('SELECT batch_id FROM batch_tasks WHERE status!="done" AND cap<=? ORDER BY batch_id',(cap,)):
        items = db.execute('SELECT b.text_hash,t.text FROM batch_items b JOIN texts t USING(text_hash) WHERE b.batch_id=? ORDER BY position',(batch_id,)).fetchall()
        jobs.append({'batch_id':batch_id,'items':items})
    return jobs


def save_progress(db, cap, total_jobs, done_jobs, started, state='running'):
    labeled = db.execute('SELECT COUNT(*) FROM annotations').fetchone()[0]
    value = {'updated_at':now(),'state':state,'max_per_app':cap,'completed_batches_this_stage':done_jobs,
             'batches_this_stage':total_jobs,'unique_texts_labeled_total':labeled,
             'elapsed_seconds':round(time.monotonic()-started),'model':MODEL,'prompt_sha':PROMPT_SHA}
    save_json(LOG / 'progress.json', value)
    print(json.dumps(value),flush=True)


def run_stage(db, cap, args):
    jobs = prepare_jobs(db, cap, args.batch_size, args.max_chars)
    started = time.monotonic(); last_report = 0; completed = 0
    queued = iter(jobs)
    active = {}
    failures = []
    def submit_one(pool):
        try:
            job = next(queued)
        except StopIteration:
            return
        db.execute('UPDATE batch_tasks SET status="running",attempts=attempts+1 WHERE batch_id=?',(job['batch_id'],))
        db.commit()
        active[pool.submit(classify_job,job)] = job
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for _ in range(args.workers):
            submit_one(pool)
        while active:
            finished,_ = wait(active,timeout=10,return_when=FIRST_COMPLETED)
            for future in finished:
                job = active.pop(future)
                try:
                    job,codes,metrics = future.result()
                    db.executemany('INSERT OR IGNORE INTO annotations VALUES(?,?,?,?,?,?)',
                                   [(item[0],code,MODEL,PROMPT_SHA,metrics['completed_at'],f'batch-{job["batch_id"]:06d}')
                                    for item,code in zip(job['items'],codes)])
                    db.execute('UPDATE batch_tasks SET status="done",error=NULL WHERE batch_id=?',(job['batch_id'],))
                    db.commit(); completed += 1
                except Exception as exc:
                    message = str(exc)[-4000:]
                    db.execute('UPDATE batch_tasks SET status="failed",error=? WHERE batch_id=?',(message,job['batch_id']))
                    db.commit(); failures.append((job['batch_id'],message))
                    print(json.dumps({'batch_failed':job['batch_id'],'error':message[-800:]}),flush=True)
                    # Stop issuing new work on account/usage limits. Existing calls finish.
                    if any(word in message.lower() for word in ['usage limit','rate limit','quota','insufficient','unauthorized','authentication']):
                        queued = iter(())
                submit_one(pool)
            if time.monotonic()-last_report>=30:
                save_progress(db,cap,len(jobs),completed,started)
                last_report=time.monotonic()
    if failures:
        save_progress(db,cap,len(jobs),completed,started,'needs_retry')
        raise RuntimeError(f'{len(failures)} batches failed; results retained. Inspect batch_tasks and logs before resuming.')
    missing = db.execute('''SELECT COUNT(*) FROM selections s LEFT JOIN annotations a USING(text_hash)
                         WHERE s.sample_rank<=? AND a.text_hash IS NULL''',(cap,)).fetchone()[0]
    if missing:
        raise RuntimeError(f'{missing} selected reviews are still unlabeled')
    save_progress(db,cap,len(jobs),completed,started,'stage_complete')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stages', default='25,50,100,200')
    parser.add_argument('--workers',type=int,default=3)
    parser.add_argument('--batch-size',type=int,default=400)
    parser.add_argument('--max-chars',type=int,default=80000)
    args = parser.parse_args()
    assert 1<=args.workers<=3
    if not (WORK/'ingestion_complete.json').exists():
        raise ValueError('Complete sample ingestion first')
    LOG.mkdir(parents=True,exist_ok=True)
    save_json(LOG/'output_schema.json',build_schema())
    db=connect()
    previous=db.execute('SELECT DISTINCT prompt_sha FROM annotations WHERE model!=?',('empty-text-rule',)).fetchall()
    if any(row[0]!=PROMPT_SHA for row in previous):
        raise ValueError('Existing annotations use another prompt; do not mix versions')
    save_json(LOG/'run_config.json',{'model':MODEL,'prompt_sha':PROMPT_SHA,'started_at':now(),**vars(args),
                                    'auth':'ChatGPT login; no API key','source':'capped v1','schema_version':CONTRACT['schema_version']})
    for cap in [int(n) for n in args.stages.split(',')]:
        for retry in range(3):
            try:
                run_stage(db,cap,args)
                break
            except RuntimeError:
                errors = [str(r[0]).lower() for r in db.execute('SELECT error FROM batch_tasks WHERE status="failed"')]
                blocked = any(word in error for error in errors for word in
                              ['usage limit','rate limit','quota','insufficient','unauthorized','authentication','invalid schema'])
                if not errors or blocked or retry == 2:
                    raise
                print(f'Retrying rejected batches for cap {cap}; completed annotations remain saved.',flush=True)
                time.sleep(5)
        # Publish complete stage snapshots; latest final target is copied at finalization.
        folder=ROOT/'data/processed/play_store_review_features'/f'sample_{cap}'
        validation = folder/'aggregation_validation.json'
        if validation.exists():
            previous = json.loads(validation.read_text(encoding='utf-8'))
            if previous.get('status') == 'passed' and previous.get('max_per_app') == cap:
                print(f'Complete sample_{cap} snapshot already exists.',flush=True)
                continue
        rscript = shutil.which('Rscript') or 'C:/Program Files/R/R-4.4.1/bin/Rscript.exe'
        result=subprocess.run([rscript,'--encoding=UTF-8',str(HERE/'aggregate_app_features.R'),
                               '--max-per-app',str(cap),'--output-dir',str(folder)],cwd=ROOT,
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        (LOG/f'aggregation_{cap}.log').write_text(result.stdout,encoding='utf-8')
        if result.returncode:
            raise RuntimeError(f'Aggregation failed for completed cap {cap}; see aggregation log')
    db.close()


if __name__=='__main__':
    main()
