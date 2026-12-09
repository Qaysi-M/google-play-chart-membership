"""Measure a small classifier batch through the user's existing ChatGPT login."""
import argparse
import json
from pathlib import Path
import subprocess
import time

from classifier_command import classifier_command

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUTPUT = ROOT / 'scratch/outputs/review_feature_extraction/benchmark'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--n', type=int, default=30)
    parser.add_argument('--format', choices=['compact', 'named', 'sparse'], default='named')
    parser.add_argument('--effort', default='low')
    parser.add_argument('--input', type=Path, default=ROOT / 'scratch/outputs/review_feature_pilot/sample_reviews.jsonl')
    parser.add_argument('--tag', default='pilot')
    args = parser.parse_args()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    reviews = [json.loads(line) for line in args.input.read_text(encoding='utf-8').splitlines()]
    reviews = reviews[:args.n]
    schema = {'type': 'object', 'properties': {'results': {'type': 'array', 'items': {
        'type': 'object', 'properties': {'i': {'type': 'integer'}, 'v': {'type': 'string', 'pattern': '^[PMZXU]{13}[PMZU]$'}},
        'required': ['i', 'v'], 'additionalProperties': False}}}, 'required': ['results'], 'additionalProperties': False}
    contract = json.loads(HERE.joinpath('contract.json').read_text(encoding='utf-8'))
    if args.format == 'named':
        aspect = {'type':'object','properties':{'t':{'type':'string','enum':contract['features'][:-1]},
                  's':{'type':'string','enum':['P','M','Z','U']}},'required':['t','s'],'additionalProperties':False}
        item = {'type':'object','properties':{'i':{'type':'integer'},'o':{'type':'string','enum':['P','M','Z','U']},
                'a':{'type':'array','items':aspect}},'required':['i','o','a'],'additionalProperties':False}
        schema = {'type':'object','properties':{'results':{'type':'array','items':item}},'required':['results'],'additionalProperties':False}
    if args.format == 'sparse':
        topics = '|'.join(contract['features'][:-1])
        mention = f'({topics}):[PMZU]'
        pattern = r'^[0-9]+\|[PMZU]\|(' + mention + '(;' + mention + r')*)?$'
        schema = {'type':'object','properties':{'results':{'type':'array','items':{'type':'string','pattern':pattern}}},'required':['results'],'additionalProperties':False}
    schema_path = OUTPUT / f'output_schema_{args.format}.json'
    schema_path.write_text(json.dumps(schema), encoding='utf-8')
    prefix = f'{args.tag}_{len(reviews)}_{args.format}_{args.effort}'
    payload = [{'i': i, 'text': row['text']} for i, row in enumerate(reviews)]
    prompt = HERE.joinpath('prompt.txt').read_text(encoding='utf-8') + '\nINPUT_REVIEWS_JSON:\n' + json.dumps(payload, ensure_ascii=False)
    if args.format == 'named':
        prompt = HERE.joinpath('prompt_named.txt').read_text(encoding='utf-8') + '\nINPUT_REVIEWS_JSON:\n' + json.dumps(payload, ensure_ascii=False)
    if args.format == 'sparse':
        prompt = HERE.joinpath('prompt_sparse.txt').read_text(encoding='utf-8') + '\nINPUT_REVIEWS_JSON:\n' + json.dumps(payload, ensure_ascii=False)
    OUTPUT.joinpath(prefix + '_input.json').write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    command = classifier_command('gpt-6-luna', args.effort, schema_path,
                                 OUTPUT / (prefix + '_response.json'))
    started = time.monotonic()
    with OUTPUT.joinpath(prefix + '_events.jsonl').open('w', encoding='utf-8') as stdout, OUTPUT.joinpath(prefix + '_stderr.txt').open('w', encoding='utf-8') as stderr:
        result = subprocess.run(command, input=prompt, text=True, encoding='utf-8', cwd=ROOT,
                                stdout=stdout, stderr=stderr, timeout=600)
    elapsed = time.monotonic() - started
    report = {'returncode': result.returncode, 'seconds': elapsed, 'reviews': len(reviews)}
    if result.returncode == 0:
        response = json.loads(OUTPUT.joinpath(prefix + '_response.json').read_text(encoding='utf-8'))
        rows = response['results']
        assert len(rows) == len(reviews)
        if args.format == 'sparse':
            rows = [{'i':int(r.split('|')[0]), 'o':r.split('|')[1],
                     'a':[dict(zip(['t','s'],part.split(':'))) for part in r.split('|')[2].split(';') if part]} for r in rows]
        assert sorted(row['i'] for row in rows) == list(range(len(reviews)))
        if args.format == 'compact':
            assert all(len(row['v']) == 14 and set(row['v']) <= set('PMZXU') and row['v'][-1] != 'X' for row in rows)
        else:
            report['duplicate_topic_rows'] = sum(len({a['t'] for a in row['a']}) != len(row['a']) for row in rows)
        report['valid'] = True
    for line in OUTPUT.joinpath(prefix + '_events.jsonl').read_text(encoding='utf-8').splitlines():
        event = json.loads(line)
        if event.get('type') == 'turn.completed':
            report['usage'] = event.get('usage')
    OUTPUT.joinpath(prefix + '_benchmark.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
