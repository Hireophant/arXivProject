"""Join verified train predictions with automatic held-out labels from the frozen v1 rule."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.prepare_m3_train_rule_review import write_json
from src.matching.contracts import MatcherConfig
from src.matching.inputs import _read_table, _safe_file, _snapshot, compute_content_sha256
from src.matching.labelling import suggest_label, validate_labels
from src.matching.pipeline import _clean_entry_robust, _clean_reference_robust
from src.matching.splitting import load_selection


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify_source(path, expected):
    # Git may check out the same Python source with LF or CRLF.
    lf = path.read_bytes().replace(b'\r\n', b'\n')
    if expected not in {sha(lf), sha(lf.replace(b'\n', b'\r\n'))}:
        raise ValueError(f'Frozen source mismatch: {path}')


def label_entries(pid, entries, references, config):
    diagnostics, candidates, unreadable = [], [], []
    for ref in references:
        try:
            candidates.append(_clean_reference_robust(ref, diagnostics))
        except ValueError as exc:
            unreadable.append(ref['ref_arxiv_id'])
            diagnostics.append(dict(rule='candidate_cleaning_error', reason=str(exc), raw_reference=ref))
    labels = []
    for e in entries:
        detail = None
        try:
            cleaned = _clean_entry_robust(e, diagnostics)
        except ValueError as exc:
            detail = dict(rule='entry_cleaning_error', reason=str(exc), raw_entry=e)
            diagnostics.append(detail)
        if detail is None and unreadable:
            detail = dict(rule='candidate_cleaning_error', unreadable_candidates=unreadable)
        if detail is None:
            labels.append(suggest_label(cleaned, candidates, config))
        else:
            labels.append(dict(arxiv_id=pid, citation_key=e['citation_key'], status='PENDING',
                               groundtruth_arxiv_id=None, label_source='automatic', reviewer=None,
                               annotator=config.rule_version, rule_version=config.rule_version,
                               evidence=json.dumps(detail, ensure_ascii=False)))
    return labels, diagnostics


def release(handoff, locked, source, output):
    if output.exists():
        raise FileExistsError(output)
    freeze_path = handoff / 'rule_freeze_v1.json'
    freeze = json.loads(freeze_path.read_bytes())
    pubs, _ = load_selection(locked)
    selection = json.loads((locked / 'selection_manifest.json').read_bytes())
    corpus = source / 'corpus'
    manifest = json.loads((corpus / 'manifest.json').read_bytes())
    inventory_file = source / 'common_inventory.csv'
    with ZipFile(handoff / 'Khang-rule-review.zip') as z:
        run = json.loads(z.read('train-rule-review/rule_review_manifest.json'))
        config_bytes = z.read('train-rule-review/rule_config.json')
    config = MatcherConfig(**json.loads(config_bytes))
    if (freeze['status'] != 'FROZEN' or selection['metadata']['status'] != 'locked'
            or any(p['status'] != 'locked' for p in pubs) or config.rule_version != freeze['rule_version']
            or not sha(config_bytes) == run['config_sha256'] == freeze['config_sha256']
            or not selection['selection_hash'] == run['selection_hash'] == freeze['selection_hash']
            or not _snapshot(manifest) == manifest['snapshot_id'] == selection['metadata']['snapshot_id']
                   == freeze['snapshot_id'] == run['snapshot_id']
            or run['code_sha256'] != freeze['code_sha256'] or run['runner_sha256'] != freeze['train_runner_sha256']
            or compute_content_sha256(inventory_file) != selection['metadata']['inventory_sha256']):
        raise ValueError('Freeze, run, selection or corpus mismatch')
    repo = Path(__file__).resolve().parents[1]
    for name, digest in freeze['code_sha256'].items():
        verify_source(repo / 'src/matching' / name, digest)
    verify_source(repo / 'scripts/prepare_m3_train_rule_review.py', freeze['train_runner_sha256'])
    for item in manifest['files']:
        if item['table'] in ('bibtex', 'references') and compute_content_sha256(_safe_file(corpus, item['path'])) != item['sha256']:
            raise ValueError(f"Corrupt shard: {item['path']}")
    with inventory_file.open(encoding='utf-8-sig', newline='') as f:
        inventory = {r['arxiv_id']: r for r in csv.DictReader(f)}
    parts = {p['arxiv_id']: p['partition'] for p in pubs if p['pool'] == 'automatic'}
    if Counter(parts.values()) != {'train':1990, 'valid':4, 'test':4}:
        raise ValueError('Unexpected automatic split')
    tables = {}
    for table in ('bibtex', 'references'):
        groups = defaultdict(list)
        for r in _read_table(corpus, manifest, table, filter_pids=set(parts)):
            groups[r['arxiv_id']].append(r)
        tables[table] = groups
    train = defaultdict(list)
    with ZipFile(handoff / 'automatic-train.zip') as z:
        with z.open('train-rule-review/train_suggestions.jsonl') as stream:
            digest = hashlib.sha256()
            for line in stream:
                digest.update(line)
                r = json.loads(line)
                train[r['arxiv_id']].append(r)
    if digest.hexdigest() != run['files_sha256']['train_suggestions.jsonl'] or set(train) != {p for p in parts if parts[p]=='train'}:
        raise ValueError('Train artifact or membership mismatch')

    # Check every originally sampled decision, including the error branches, before held-out inference.
    with ZipFile(handoff / 'Khang-rule-review.zip') as z:
        context = z.read('train-rule-review/audit_context.jsonl')
    if sha(context) != run['files_sha256']['audit_context.jsonl']:
        raise ValueError('Changed parity check input')
    reproduced = 0
    for line in context.splitlines():
        ctx = json.loads(line)
        pid = ctx['arxiv_id']
        expected = {r['citation_key']:r for r in train[pid]}
        actual, _ = label_entries(pid, ctx['entries'], ctx['candidates'], config)
        if any(r != expected[r['citation_key']] for r in actual):
            raise ValueError(f'Frozen rule parity failed on {pid}')
        reproduced += len(actual)
    if reproduced != run['audit_sample_size']:
        raise ValueError('Incomplete parity check')

    totals, complete = defaultdict(Counter), Counter()
    counts = defaultdict(int)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp)/'release'
        stage.mkdir()
        with (stage/'automatic_labels.jsonl').open('w', encoding='utf-8', newline='\n') as f, (
            stage/'heldout_diagnostics.jsonl'
        ).open('w', encoding='utf-8', newline='\n') as issues:
            for pid, part in sorted(parts.items()):
                entries, refs = tables['bibtex'][pid], tables['references'][pid]
                inv = inventory[pid]
                if (inv['m2_status'] != 'EXPORT_READY' or inv['m1_status'] not in ('READY','READY_EMPTY')
                        or (inv['m1_status']=='READY_EMPTY' and refs) or not entries
                        or len(entries) != int(inv['bibtex_entries']) or len(refs) != int(inv['arxiv_reference_candidates'])):
                    raise ValueError(f'Incomplete source: {pid}')
                if part == 'train':
                    labels = train[pid]
                else:
                    labels, diagnostics = label_entries(pid, entries, refs, config)
                    for diag in diagnostics:
                        issues.write(json.dumps(diag, ensure_ascii=False)+'\n')
                validate_labels(labels, entries, refs)
                if ({r['citation_key'] for r in labels} != {e['citation_key'] for e in entries}
                        or any(r['rule_version'] != config.rule_version or r['label_source'] != 'automatic' for r in labels)):
                    raise ValueError(f'Label coverage or provenance mismatch: {pid}')
                counts[part] += len(labels)
                totals[part].update(r['status'] for r in labels)
                complete[part] += int(all(r['status'] != 'PENDING' for r in labels))
                for row in labels:
                    f.write(json.dumps(row, ensure_ascii=False)+'\n')
        archive = stage/'automatic-v1.zip'
        with ZipFile(archive, 'x', ZIP_DEFLATED) as z:
            for name in ('automatic_labels.jsonl','heldout_diagnostics.jsonl'):
                z.write(stage/name, name)
        write_json(stage/'manifest.json', dict(rule_version=config.rule_version, config_sha256=sha(config_bytes),
            selection_hash=selection['selection_hash'], snapshot_id=manifest['snapshot_id'],
            freeze_sha256=compute_content_sha256(freeze_path), verified_train_sample=reproduced,
            source_train_sha256=digest.hexdigest(), publications=Counter(parts.values()), entry_counts=counts,
            status_counts=totals, publications_without_pending=complete, scope='frozen automatic rule output before review',
            review_commit='09dee6e0a18f785a4fee1bcdd192d5baa74fe439',
            files_sha256={p.name:compute_content_sha256(p) for p in stage.iterdir()}))
        # Only the archive and its receipt are delivered.
        for name in ('automatic_labels.jsonl','heldout_diagnostics.jsonl'):
            (stage/name).unlink()
        stage.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('handoff','locked','source','output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    release(args.handoff, args.locked, args.source, args.output)
