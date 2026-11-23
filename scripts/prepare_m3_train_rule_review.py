"""Run the proposed matcher on locked training publications and build a blind audit."""
import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict
import json
from pathlib import Path
import random
import tempfile

from src.matching.contracts import MatcherConfig
from src.matching.inputs import (
    _read_table, _safe_file, _snapshot, compute_content_sha256,
)
from src.matching.labelling import label_publication_entries, suggest_label, validate_labels
from src.matching.pipeline import _clean_entry_robust, _clean_reference_robust
from src.matching.splitting import load_selection


def write_json(path, value):
    path.write_bytes((json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode())


def record(stream, row):
    stream.write(json.dumps(row, ensure_ascii=False) + '\n')


def run(locked, source, dest, rule_version='khanh-cascade-m3-v2'):
    if dest.exists():
        raise FileExistsError(dest)
    pubs, manual_entries = load_selection(locked)
    selection = json.loads((locked / 'selection_manifest.json').read_bytes())
    meta = selection['metadata']
    if meta['status'] != 'locked' or any(p['status'] != 'locked' for p in pubs):
        raise ValueError('Expected locked selection')
    corpus = source / 'corpus'
    manifest = json.loads((corpus / 'manifest.json').read_bytes())
    inventory_file = source / 'common_inventory.csv'
    if (manifest['snapshot_id'] != meta['snapshot_id'] or _snapshot(manifest) != meta['snapshot_id']
            or compute_content_sha256(inventory_file) != meta['inventory_sha256']):
        raise ValueError('Corpus or inventory differs from locked selection')
    for item in manifest['files']:
        if item['table'] in ('bibtex', 'references'):
            if compute_content_sha256(_safe_file(corpus, item['path'])) != item['sha256']:
                raise ValueError(f"Corrupt shard {item['path']}")
    with inventory_file.open(encoding='utf-8-sig', newline='') as f:
        inventory = {r['arxiv_id']: r for r in csv.DictReader(f)}
    train = {p['arxiv_id']: p['pool'] for p in pubs if p['partition'] == 'train'}
    manual_keys = defaultdict(set)
    for r in manual_entries:
        if train.get(r['arxiv_id']) == 'manual':
            manual_keys[r['arxiv_id']].add(r['citation_key'])
    by_table = {}
    for table in ('bibtex', 'references'):
        groups = defaultdict(list)
        for r in _read_table(corpus, manifest, table, filter_pids=set(train)):
            if r['arxiv_id'] not in train:
                raise ValueError('Unexpected publication outside training scope')
            groups[r['arxiv_id']].append(r)
        by_table[table] = groups

    config = MatcherConfig(rule_version, 0.90, 'ignore', 'automatic')
    seed = 42
    strata = defaultdict(list)
    counts = defaultdict(Counter)
    complete = Counter()
    rule_counts = Counter()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / 'review'
        stage.mkdir()
        write_json(stage / 'rule_config.json', asdict(config))
        with (stage / 'train_suggestions.jsonl').open('w', encoding='utf-8') as auto, (
            stage / 'manual_train_predictions.jsonl'
        ).open('w', encoding='utf-8') as dev, (
            stage / 'cleaning_diagnostics.jsonl'
        ).open('w', encoding='utf-8') as issues, (
            stage / 'pending_train.jsonl'
        ).open('w', encoding='utf-8') as queue:
            for i, (pid, pool) in enumerate(sorted(train.items()), 1):
                inv = inventory[pid]
                entries = by_table['bibtex'][pid]
                refs = by_table['references'][pid]
                ready = inv['m1_status']
                if (inv['m2_status'] != 'EXPORT_READY' or ready not in ('READY', 'READY_EMPTY')
                        or (ready == 'READY_EMPTY' and refs)
                        or len(entries) != int(inv['bibtex_entries']) or not entries
                        or len(refs) != int(inv['arxiv_reference_candidates'])):
                    raise ValueError(f'Incomplete publication {pid}')
                if pool == 'manual':
                    entries = [e for e in entries if e['citation_key'] in manual_keys[pid]]
                    if len(entries) != len(manual_keys[pid]):
                        raise ValueError(f'Missing manual train entry {pid}')
                
                diagnostics = []
                labels, diagnostics = label_publication_entries(pid, entries, refs, config, diagnostics=diagnostics)
                for label in labels:
                    rule = json.loads(label['evidence'])['rule']
                    counts[pool][label['status']] += 1
                    if pool == 'automatic':
                        strata[rule].append((pid, label['citation_key']))
                        rule_counts[rule] += 1
                        if label['status'] == 'PENDING':
                            record(queue, label)
                    record(auto if pool == 'automatic' else dev, label)
                validate_labels(labels, entries, refs)
                if all(r['status'] != 'PENDING' for r in labels):
                    complete[pool] += 1
                for diagnostic in diagnostics:
                    record(issues, diagnostic)
                if i % 250 == 0:
                    print(f'{i}/{len(train)} training publications', flush=True)

        rng = random.Random(seed)
        sample = set()
        for rule, keys in sorted(strata.items()):
            sample.update(rng.sample(sorted(keys), min(10, len(keys))))
        sample_by_pid = defaultdict(set)
        for pid, key in sorted(sample):
            sample_by_pid[pid].add(key)
        with (stage / 'audit_context.jsonl').open('w', encoding='utf-8') as ctx, (
            stage / 'audit_reviews.jsonl'
        ).open('w', encoding='utf-8') as reviews:
            for pid, keys in sample_by_pid.items():
                record(ctx, dict(arxiv_id=pid, candidates=by_table['references'][pid],
                                 entries=[e for e in by_table['bibtex'][pid] if e['citation_key'] in keys]))
                for key in sorted(keys):
                    record(reviews, dict(arxiv_id=pid, citation_key=key, status='PENDING',
                                         groundtruth_arxiv_id=None, reviewer=None, evidence=None))

        code = Path(__file__).resolve().parents[1] / 'src/matching'
        write_json(stage / 'rule_review_manifest.json', dict(
            status='CONFIG_PINNED_AWAITING_JOINT_FREEZE', scope='train',
            selection_hash=selection['selection_hash'], snapshot_id=meta['snapshot_id'],
            config_sha256=compute_content_sha256(stage / 'rule_config.json'),
            runner_sha256=compute_content_sha256(Path(__file__)),
            code_sha256={n: compute_content_sha256(code/n) for n in
                         ('contracts.py', 'cleaning.py', 'labelling.py', 'pipeline.py')},
            publications=Counter(train.values()), entry_status=counts, automatic_rule_counts=rule_counts,
            publications_without_pending=complete, official_heldout_labels=0,
            audit_seed=seed, audit_method='Up to 10 automatic train entries per observed rule',
            audit_sample_size=len(sample), independent_reviews_completed_at_creation=0,
            files_sha256={p.name: compute_content_sha256(p) for p in stage.iterdir()}))
        stage.rename(dest)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('locked', 'source', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--rule-version', default='khanh-cascade-m3-v2')
    args = parser.parse_args()
    run(args.locked, args.source, args.output, rule_version=args.rule_version)
