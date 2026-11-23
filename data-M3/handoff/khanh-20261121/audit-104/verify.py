"""Recompute the train audit scorecard from the published handoff ZIPs and reviews."""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile


def index(records):
    keyed = {(r['arxiv_id'], r['citation_key']): r for r in records}
    if len(keyed) != len(records):
        raise ValueError('Duplicate citation key within a publication')
    return keyed


def checked_rows(archive, name, manifest):
    data = archive.read('train-rule-review/' + name)
    if hashlib.sha256(data).hexdigest() != manifest['files_sha256'][name]:
        raise ValueError('Checksum mismatch: ' + name)
    return [json.loads(line) for line in data.splitlines()]


def scorecard(root):
    prefix = 'train-rule-review/'
    with ZipFile(root.parent / 'Khang-rule-review.zip') as review_zip:
        m = json.loads(review_zip.read(prefix + 'rule_review_manifest.json'))
        sample = index(checked_rows(review_zip, 'audit_reviews.jsonl', m))
        context = checked_rows(review_zip, 'audit_context.jsonl', m)
    with ZipFile(root.parent / 'automatic-train.zip') as auto:
        predictions = index([r for r in checked_rows(auto, 'train_suggestions.jsonl', m)
                             if (r['arxiv_id'], r['citation_key']) in sample])
    locked = root.parents[1] / 'khang-20261120/locked'
    selection = json.loads((locked / 'selection_manifest.json').read_bytes())
    if (selection['metadata']['status'] != 'locked' or selection['selection_hash'] != m['selection_hash']
            or selection['metadata']['snapshot_id'] != m['snapshot_id']):
        raise ValueError('Locked selection mismatch')
    with (locked / 'publications.csv').open(encoding='utf-8-sig', newline='') as f:
        train = {p['arxiv_id'] for p in csv.DictReader(f) if (p['pool'], p['partition']) == ('automatic', 'train')}
    pools = {c['arxiv_id']: {r['ref_arxiv_id'] for r in c['candidates']} for c in context}
    entries = index([e for c in context for e in c['entries']])
    raw = (root / 'reviews.jsonl').read_bytes()
    reviews = index([json.loads(line) for line in raw.splitlines()])
    if not (sample.keys() == predictions.keys() == reviews.keys() == entries.keys() and len(reviews) == m['audit_sample_size']):
        raise ValueError('Review or prediction keys differ from the seeded sample')
    counts, by_rule = Counter(), defaultdict(Counter)
    mismatches = []
    open_keys = []
    for key, review in reviews.items():
        pred = predictions[key]
        status, target = review['status'], review['groundtruth_arxiv_id']
        if (key[0] not in train or status not in ('MATCH', 'NO_MATCH', 'PENDING')
                or (target is not None) != (status == 'MATCH') or (target is not None and target not in pools[key[0]])
                or not review['reviewer'].strip() or not review['evidence'].strip()):
            raise ValueError(f'Invalid review for {key}')
        cell = pred['status'] + ' -> ' + status
        counts[cell] += 1
        by_rule[json.loads(pred['evidence'])['rule']][cell] += 1
        if status == 'PENDING':
            open_keys.append(key)
        elif pred['status'] != 'PENDING' and (pred['status'], pred['groundtruth_arxiv_id']) != (status, target):
            mismatches.append(key)
    return dict(selection_hash=m['selection_hash'], config_sha256=m['config_sha256'],
                snapshot_id=m['snapshot_id'], sample_seed=m['audit_seed'], sampling_method=m['audit_method'],
                reviews_sha256=hashlib.sha256(raw).hexdigest(), entries=len(reviews), publications=len(pools),
                review_type='AI bibliographic audit with post-audit adjudication by Khanh', counts=counts, by_rule=by_rule,
                open_keys=open_keys, disagreements_on_final_decisions=mismatches)


if __name__ == '__main__':
    print(json.dumps(scorecard(Path(__file__).resolve().parent), indent=2, sort_keys=True))
