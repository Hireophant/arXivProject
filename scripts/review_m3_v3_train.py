"""Recheck published v3 automatic labels on the locked training split."""
import argparse
from collections import Counter, defaultdict
import csv
from dataclasses import asdict
import json
from pathlib import Path
import random
import tempfile
from zipfile import ZipFile

from scripts.prepare_m3_train_rule_review import record, write_json
from src.matching.contracts import MatcherConfig, normalize_arxiv_id
from src.matching.inputs import _read_table, _safe_file, _snapshot, compute_content_sha256
from src.matching.labelling import label_publication_entries, validate_labels
from src.matching.splitting import load_selection


WEAK_NO_MATCH = {
    'authors_disjoint_external_work', 'cited_id_outside_pool', 'no_candidate_passed',
    'non_arxiv_reference', 'unresolved_citation_no_candidate_in_pool',
}


def _key(row):
    return row['arxiv_id'], row['citation_key']


def _decision(row):
    return row['status'], row.get('groundtruth_arxiv_id')


def _index(rows):
    indexed = {}
    for row in rows:
        key = _key(row)
        if key in indexed:
            raise ValueError(f'Duplicate citation key {key!r}')
        indexed[key] = row
    return indexed


def _read_jsonl(path):
    with path.open(encoding='utf-8') as stream:
        return _index(json.loads(line) for line in stream if line.strip())


def _load_published(archive, train, expected):
    manifest = json.loads(archive.with_name(archive.stem + '-manifest.json').read_bytes())
    if (manifest['selection_hash'] != expected['selection_hash']
            or manifest['snapshot_id'] != expected['metadata']['snapshot_id']
            or compute_content_sha256(archive) != manifest['files_sha256'][archive.name]):
        raise ValueError('Published v3 archive does not match the locked inputs')
    with ZipFile(archive) as bundle, bundle.open('automatic_labels.jsonl') as stream:
        rows = (json.loads(line) for line in stream if line.strip())
        return _index(row for row in rows if row['arxiv_id'] in train)


def _load_overlays(paths, entries):
    overlays = {}
    for path in paths:
        rows = _read_jsonl(path)
        bibtex = [dict(row, arxiv_id=normalize_arxiv_id(row['arxiv_id'])) for row in rows.values()]
        bibtex = _index(bibtex)
        pids = {pid for pid, _ in bibtex}
        expected = {key for key in entries if key[0] in pids}
        if len(pids) != 1 or bibtex.keys() != expected or bibtex.keys() & overlays.keys():
            raise ValueError(f'{path}: reprocessed publication differs from the locked key registry')
        overlays.update(bibtex)
    return overlays


def _reviewed_label(label, decision):
    if not decision.get('evidence') or not decision.get('reviewer'):
        raise ValueError(f'{_key(label)!r}: review requires evidence and reviewer')
    return dict(label, status=decision['status'], groundtruth_arxiv_id=decision['groundtruth_arxiv_id'],
                reviewer=decision['reviewer'], evidence=json.dumps(
                    {'rule': 'citation_review', 'finding': decision['evidence'],
                     'runner_evidence': json.loads(label['evidence'])}, ensure_ascii=False))


def _keep_unresolved(label, published, published_rule, trace):
    if trace.get('reason') in {'cited_id_disagrees_with_text', 'audit_pending'}:
        reason = 'review_citation_conflict'
    elif label['status'] == 'NO_MATCH' and published['status'] == 'MATCH':
        reason = 'review_removed_match'
    elif (label['status'] == 'NO_MATCH' and published_rule in WEAK_NO_MATCH
          and published['rule_version'] == 'khanh-cascade-m3-v3'):
        reason = 'review_weak_no_match'
    else:
        return label
    return dict(label, status='PENDING', groundtruth_arxiv_id=None, evidence=json.dumps(
        {'rule': reason, 'published_rule': published_rule,
         'runner_evidence': json.loads(label['evidence'])}, ensure_ascii=False))


def run(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    selection = json.loads((args.locked / 'selection_manifest.json').read_bytes())
    publications, _ = load_selection(args.locked)
    meta = selection['metadata']
    if meta['status'] != 'locked' or any(row['status'] != 'locked' for row in publications):
        raise ValueError('Expected locked selection')
    train = {row['arxiv_id'] for row in publications
             if row['partition'] == 'train' and row['pool'] == 'automatic'}

    corpus = args.source / 'corpus'
    manifest = json.loads((corpus / 'manifest.json').read_bytes())
    inventory_path = args.source / 'common_inventory.csv'
    if (manifest['snapshot_id'] != meta['snapshot_id'] or _snapshot(manifest) != meta['snapshot_id']
            or compute_content_sha256(inventory_path) != meta['inventory_sha256']):
        raise ValueError('Corpus or inventory differs from the locked selection')
    for item in manifest['files']:
        if item['table'] in ('bibtex', 'references'):
            if compute_content_sha256(_safe_file(corpus, item['path'])) != item['sha256']:
                raise ValueError(f"Corrupt shard {item['path']}")
    with inventory_path.open(encoding='utf-8-sig', newline='') as stream:
        inventory = {row['arxiv_id']: row for row in csv.DictReader(stream) if row['arxiv_id'] in train}

    entries = _index(_read_table(corpus, manifest, 'bibtex', filter_pids=train))
    refs_by_pub = defaultdict(list)
    for row in _read_table(corpus, manifest, 'references', filter_pids=train):
        refs_by_pub[row['arxiv_id']].append(row)
    published = _load_published(args.published, train, selection)
    if published.keys() != entries.keys():
        raise ValueError('Published v3 keys differ from the locked automatic train registry')

    historical_reviews = _read_jsonl(args.historical_reviews)
    source_reviews = _read_jsonl(args.source_reviews)
    trace = _read_jsonl(args.trace)
    for rows in (historical_reviews, source_reviews, trace):
        if rows.keys() - entries.keys():
            raise ValueError('Audit contains keys outside the automatic train registry')
    overlays = _load_overlays(args.m2_bibtex, entries)
    keys_by_pub = defaultdict(list)
    for key in sorted(entries):
        keys_by_pub[key[0]].append(key)

    config = MatcherConfig('khanh-cascade-m3-v3-train-review', 0.90, 'ignore', 'automatic')
    status = Counter()
    transitions = Counter()
    weak = Counter()
    trace_status = Counter()
    historical_status = Counter()
    strata = defaultdict(list)
    complete = 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        stage = Path(temp) / 'review'
        stage.mkdir()
        with (stage / 'train_suggestions.jsonl').open('w', encoding='utf-8', newline='\n') as suggestions, (
            stage / 'review_queue.jsonl'
        ).open('w', encoding='utf-8', newline='\n') as queue:
            for pid in sorted(train):
                inv = inventory[pid]
                keys, refs = keys_by_pub[pid], refs_by_pub[pid]
                ready = inv['m1_status']
                if (inv['m2_status'] != 'EXPORT_READY' or ready not in ('READY', 'READY_EMPTY')
                        or manifest['m1_readiness'].get(pid) != ready or bool(refs) != (ready == 'READY')
                        or len(refs) != int(inv['arxiv_reference_candidates'])
                        or not keys or len(keys) != int(inv['bibtex_entries'])):
                    raise ValueError(f'Incomplete publication {pid}')
                updated = [overlays.get(key, entries[key]) for key in keys]
                labels, _ = label_publication_entries(pid, updated, refs, config)
                proposed = []
                for label in labels:
                    key = _key(label)
                    old = published[key]
                    old_rule = json.loads(old['evidence']).get('rule')
                    weak_rule = (old_rule if old['status'] == 'NO_MATCH'
                                 and old['rule_version'] == 'khanh-cascade-m3-v3' else None)
                    if weak_rule in WEAK_NO_MATCH and key not in source_reviews and key not in historical_reviews:
                        weak[weak_rule] += 1
                        strata[weak_rule].append(key)

                    previous = trace.get(key, {})
                    review = source_reviews.get(key) or historical_reviews.get(key)
                    result = (_reviewed_label(label, review) if review
                              else _keep_unresolved(label, old, old_rule, previous))
                    proposed.append(result)
                    record(suggestions, result)
                    status[result['status']] += 1
                    transitions[f"{old['status']} -> {result['status']}"] += 1
                    if _decision(old) != _decision(result) and old['status'] == result['status']:
                        transitions['changed_match_target'] += 1
                    if key in trace:
                        trace_status[result['status']] += 1
                    if key in historical_reviews:
                        historical_status['checked'] += 1
                        historical_status['published_agrees'] += _decision(old) == _decision(historical_reviews[key])
                        historical_status['runner_agrees'] += _decision(label) == _decision(historical_reviews[key])
                    if (_decision(old) != _decision(result) or weak_rule in WEAK_NO_MATCH
                            or key in trace or key in historical_reviews or key in source_reviews):
                        record(queue, dict(arxiv_id=pid, citation_key=label['citation_key'], owner=inv['owner'],
                                           account=inv['account'], published_rule=old_rule,
                                           published=_decision(old), runner=_decision(label), proposed=_decision(result),
                                           proposed_evidence=json.loads(result['evidence']),
                                           first_observed_problem=previous.get('first_observed_problem'),
                                           m2_missing_fields=previous.get('m2_missing_fields', []),
                                           m2_overlay=key in overlays, review_evidence=review and review['evidence']))
                validate_labels(proposed, updated, refs)
                complete += all(row['status'] != 'PENDING' for row in proposed)

        rng = random.Random(42)
        sample = sorted(key for keys in (strata[rule] for rule in sorted(strata))
                        for key in rng.sample(keys, min(10, len(keys))))
        with (stage / 'blind_sample.jsonl').open('w', encoding='utf-8', newline='\n') as stream:
            for pid, citation_key in sample:
                key = pid, citation_key
                record(stream, dict(arxiv_id=pid, citation_key=citation_key,
                                    entry=overlays.get(key, entries[key]), candidates=refs_by_pub[pid]))

        code = Path(__file__).resolve().parents[1] / 'src/matching'
        write_json(stage / 'manifest.json', dict(
            status='AWAITING_APPROVAL', scope='automatic train', config=asdict(config),
            selection_hash=selection['selection_hash'], snapshot_id=meta['snapshot_id'],
            publications=len(train), publications_without_pending=complete, citations=len(entries),
            proposed_status=status, published_to_proposed=transitions, unreviewed_weak_no_match=weak,
            previous_pending_review_status=trace_status, historical_review_comparison=historical_status,
            source_review_count=len(source_reviews), m2_overlay_citations=len(overlays),
            sample_seed=42, blind_sample_size=len(sample),
            input_sha256={str(path): compute_content_sha256(path) for path in
                          (args.published, args.trace, args.historical_reviews, args.source_reviews, *args.m2_bibtex)},
            matcher_sha256={name: compute_content_sha256(code / name) for name in
                            ('cleaning.py', 'contracts.py', 'labelling.py')},
            runner_sha256=compute_content_sha256(Path(__file__)),
            files_sha256={path.name: compute_content_sha256(path) for path in stage.iterdir()},
        ))
        stage.rename(args.output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('locked', 'source', 'published', 'trace', 'historical_reviews', 'source_reviews', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--m2-bibtex', type=Path, action='append', default=[])
    run(parser.parse_args())
