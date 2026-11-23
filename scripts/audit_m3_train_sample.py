"""Audit the seeded automatic train sample against raw evidence or independent reviews."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from scripts.prepare_m3_train_rule_review import write_json
from src.matching.inputs import compute_content_sha256
from src.matching.labelling import _audit_metrics, validate_labels


def records(path):
    with path.open(encoding='utf-8') as stream:
        for line in stream:
            yield json.loads(line)


def key(row):
    return row['arxiv_id'], row['citation_key']


def audit(folder, output, reviews=None):
    if output.exists():
        raise FileExistsError(output)
    manifest = json.loads((folder / 'rule_review_manifest.json').read_bytes())
    for name in ('audit_context.jsonl', 'audit_reviews.jsonl', 'train_suggestions.jsonl'):
        if compute_content_sha256(folder / name) != manifest['files_sha256'][name]:
            raise ValueError(f'Changed audit input: {name}')
    sample = {key(r) for r in records(folder / 'audit_reviews.jsonl')}
    predicted = {key(r):r for r in records(folder / 'train_suggestions.jsonl') if key(r) in sample}
    contexts = list(records(folder / 'audit_context.jsonl'))
    entries = [e for c in contexts for e in c['entries']]
    references = [r for c in contexts for r in c['candidates']]
    if set(predicted) != sample or {key(e) for e in entries} != sample or len(sample) != len(entries):
        raise ValueError('Incomplete audit sample')
    validate_labels(list(predicted.values()), entries, references)
    result = dict(selection_hash=manifest['selection_hash'], scope='automatic train sample',
                  config_sha256=manifest['config_sha256'], seed=manifest['audit_seed'], size=len(sample))
    if reviews:
        reviewed = []
        grouped = defaultdict(list)
        for r in records(reviews):
            p = predicted[key(r)]
            if r['status'] == 'PENDING':
                raise ValueError(f'Incomplete review: {key(r)}')
            if not r['reviewer'] or not r['reviewer'].strip() or not r['evidence'] or not r['evidence'].strip():
                raise ValueError(f'Missing attribution or evidence: {key(r)}')
            review = {**p, **{f:r[f] for f in ('status','groundtruth_arxiv_id','reviewer','evidence')}}
            reviewed.append(review)
            grouped[json.loads(p['evidence'])['rule']].append(review)
        validate_labels(reviewed, entries, references)
        if {key(r) for r in reviewed} != sample:
            raise ValueError('Review keys differ from audit sample')
        result.update(review_file_sha256=compute_content_sha256(reviews), reviewed_sample_metrics={
            rule:_audit_metrics([predicted[key(r)] for r in rows], rows) for rule, rows in grouped.items()})
    else:
        # Check only evidence that can be established directly from the raw registry.
        # A weak or absent signal is left open rather than used to infer a negative.
        rows = []
        for c in contexts:
            candidates = {r['ref_arxiv_id'] for r in c['candidates']}
            for entry in c['entries']:
                p = predicted[key(entry)]
                fields = ' '.join(str(entry.get(f) or '') for f in ('url','doi','journal','title'))
                explicit = set(re.findall(
                    r'(?:arxiv\s*:\s*|arxiv\.org/(?:abs|pdf)/|10\.48550/arxiv\.)'
                    r'([0-9]{4}\.[0-9]{4,5}|[a-z][a-z.\-]+/[0-9]{7})(?:v\d+)?\b',
                    fields, re.I))
                explicit = {v.lower() for v in explicit}
                finding, target = 'needs_independent_review', None
                if not candidates:
                    finding = 'consistent_empty_pool' if p['status'] == 'NO_MATCH' else 'inspect_empty_pool'
                elif len(explicit) == 1 and explicit <= candidates:
                    target = next(iter(explicit))
                    finding = ('consistent_explicit_id' if (p['status'],p['groundtruth_arxiv_id']) == ('MATCH',target)
                               else 'inspect_explicit_id')
                rows.append(dict(arxiv_id=key(entry)[0], citation_key=key(entry)[1],
                                 rule=json.loads(p['evidence'])['rule'], finding=finding, raw_candidate_id=target))
        result.update(method='mechanical check of raw explicit IDs and verified empty pools',
                      findings=Counter(r['finding'] for r in rows), items=rows)
    write_json(output, result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--reviews', type=Path)
    args = parser.parse_args()
    audit(args.folder, args.output, args.reviews)
