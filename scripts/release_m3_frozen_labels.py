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
from src.matching.labelling import label_publication_entries, suggest_label, validate_labels
from src.matching.pipeline import _clean_entry_robust, _clean_reference_robust
from src.matching.splitting import load_selection


def sha(data):
    return hashlib.sha256(data).hexdigest()


def verify_source(path, expected):
    # Git may check out the same Python source with LF or CRLF.
    lf = path.read_bytes().replace(b'\r\n', b'\n')
    if expected not in {sha(lf), sha(lf.replace(b'\n', b'\r\n'))}:
        raise ValueError(f'Frozen source mismatch: {path}')


def load_approved_freeze(path: Path) -> dict:
    freeze = json.loads(path.read_bytes())
    approval_fields = ('approved_on', 'khang_approval_source', 'khanh_approval_commit')
    if freeze.get('status') != 'FROZEN' or not all(
        isinstance(freeze.get(field), str) and freeze[field].strip()
        for field in approval_fields
    ):
        raise ValueError('Held-out release requires a jointly approved freeze')
    return freeze


def label_entries(pid, entries, references, config):
    return label_publication_entries(pid, entries, references, config)


def _read_archive_entry(target: Path, inner_path: str) -> bytes:
    if target.is_dir():
        p = target / inner_path
        if not p.exists():
            # Try without prefix
            p = target / Path(inner_path).name
        return p.read_bytes()
    with ZipFile(target) as z:
        try:
            return z.read(inner_path)
        except KeyError:
            return z.read(Path(inner_path).name)


def release(
    handoff: Path,
    locked: Path,
    source: Path,
    output: Path,
    freeze_filename: str = 'rule_freeze_v1.json',
    review_archive_name: str = 'Khang-rule-review.zip',
    train_archive_name: str = 'automatic-train.zip',
    version_name: str = 'v1',
):
    if output.exists():
        raise FileExistsError(output)
    freeze_path = handoff / freeze_filename if not Path(freeze_filename).is_absolute() else Path(freeze_filename)
    if not freeze_path.exists():
        freeze_path = handoff / freeze_filename
    freeze = load_approved_freeze(freeze_path)
    pubs, _ = load_selection(locked)
    selection = json.loads((locked / 'selection_manifest.json').read_bytes())
    corpus = source / 'corpus'
    manifest = json.loads((corpus / 'manifest.json').read_bytes())
    inventory_file = source / 'common_inventory.csv'

    rev_target = Path(review_archive_name) if Path(review_archive_name).exists() else handoff / review_archive_name
    run = json.loads(_read_archive_entry(rev_target, 'train-rule-review/rule_review_manifest.json'))
    config_bytes = _read_archive_entry(rev_target, 'train-rule-review/rule_config.json')
    config = MatcherConfig(**json.loads(config_bytes))
    if (selection['metadata']['status'] != 'locked'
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
    if config.rule_version != 'khanh-cascade-m3-v1':
        for name in ('release_m3_frozen_labels.py', 'adjudicate_and_freeze_v2.py'):
            verify_source(repo / 'scripts' / name, freeze['release_code_sha256'][name])
    for item in manifest['files']:
        if item['table'] in ('bibtex', 'references') and compute_content_sha256(_safe_file(corpus, item['path'])) != item['sha256']:
            raise ValueError(f"Corrupt shard: {item['path']}")
    with inventory_file.open(encoding='utf-8-sig', newline='') as f:
        inventory = {r['arxiv_id']: r for r in csv.DictReader(f)}
    parts = {p['arxiv_id']: p['partition'] for p in pubs if p['pool'] == 'automatic'}
    if Counter(parts.values()) != {'train': 1990, 'valid': 4, 'test': 4}:
        raise ValueError('Unexpected automatic split')
    tables = {}
    for table in ('bibtex', 'references'):
        groups = defaultdict(list)
        for r in _read_table(corpus, manifest, table, filter_pids=set(parts)):
            groups[r['arxiv_id']].append(r)
        tables[table] = groups
    train = defaultdict(list)
    train_target = Path(train_archive_name) if Path(train_archive_name).exists() else handoff / train_archive_name
    train_data = _read_archive_entry(train_target, 'train-rule-review/train_suggestions.jsonl')
    digest = hashlib.sha256(train_data)
    for line in train_data.splitlines():
        if line.strip():
            r = json.loads(line)
            train[r['arxiv_id']].append(r)
    if digest.hexdigest() != run['files_sha256']['train_suggestions.jsonl'] or set(train) != {p for p in parts if parts[p] == 'train'}:
        raise ValueError('Train artifact or membership mismatch')

    # Check every originally sampled decision, including the error branches, before held-out inference.
    context = _read_archive_entry(rev_target, 'train-rule-review/audit_context.jsonl')
    if sha(context) != run['files_sha256']['audit_context.jsonl']:
        raise ValueError('Changed parity check input')
    reproduced = 0
    for line in context.splitlines():
        ctx = json.loads(line)
        pid = ctx['arxiv_id']
        expected = {r['citation_key']: r for r in train[pid]}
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
        stage = Path(tmp) / 'release'
        stage.mkdir()
        with (stage / 'automatic_labels.jsonl').open('w', encoding='utf-8', newline='\n') as f, (
            stage / 'heldout_diagnostics.jsonl'
        ).open('w', encoding='utf-8', newline='\n') as issues:
            for pid, part in sorted(parts.items()):
                entries, refs = tables['bibtex'][pid], tables['references'].get(pid, [])
                inv = inventory[pid]
                if (inv['m2_status'] != 'EXPORT_READY' or inv['m1_status'] not in ('READY', 'READY_EMPTY')
                        or (inv['m1_status'] == 'READY_EMPTY' and refs) or not entries
                        or len(entries) != int(inv['bibtex_entries']) or len(refs) != int(inv['arxiv_reference_candidates'])):
                    raise ValueError(f'Incomplete source: {pid}')
                if part == 'train':
                    labels = train[pid]
                else:
                    labels, diagnostics = label_entries(pid, entries, refs, config)
                    for diag in diagnostics:
                        issues.write(json.dumps(diag, ensure_ascii=False) + '\n')
                validate_labels(labels, entries, refs)
                if ({r['citation_key'] for r in labels} != {e['citation_key'] for e in entries}
                        or any(r['rule_version'] != config.rule_version or r['label_source'] != 'automatic' for r in labels)):
                    raise ValueError(f'Label coverage or provenance mismatch: {pid}')
                counts[part] += len(labels)
                totals[part].update(r['status'] for r in labels)
                complete[part] += int(all(r['status'] != 'PENDING' for r in labels))
                for row in labels:
                    f.write(json.dumps(row, ensure_ascii=False) + '\n')
        archive = stage / f'automatic-{version_name}.zip'
        with ZipFile(archive, 'x', ZIP_DEFLATED) as z:
            for name in ('automatic_labels.jsonl', 'heldout_diagnostics.jsonl'):
                z.write(stage / name, name)
        write_json(stage / 'manifest.json', dict(
            rule_version=config.rule_version, config_sha256=sha(config_bytes),
            selection_hash=selection['selection_hash'], snapshot_id=manifest['snapshot_id'],
            freeze_sha256=compute_content_sha256(freeze_path), verified_train_sample=reproduced,
            source_train_sha256=digest.hexdigest(), publications=Counter(parts.values()), entry_counts=counts,
            status_counts=totals, publications_without_pending=complete, scope='frozen automatic rule output before review',
            review_commit=freeze['khanh_approval_commit'],
            files_sha256={p.name: compute_content_sha256(p) for p in stage.iterdir()}
        ))
        # Only the archive and its receipt are delivered.
        for name in ('automatic_labels.jsonl', 'heldout_diagnostics.jsonl'):
            (stage / name).unlink()
        stage.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('handoff', 'locked', 'source', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--freeze-file', default='rule_freeze_v1.json')
    parser.add_argument('--review-archive', default='Khang-rule-review.zip')
    parser.add_argument('--train-archive', default='automatic-train.zip')
    parser.add_argument('--version-name', default='v1')
    args = parser.parse_args()
    release(
        args.handoff, args.locked, args.source, args.output,
        freeze_filename=args.freeze_file,
        review_archive_name=args.review_archive,
        train_archive_name=args.train_archive,
        version_name=args.version_name,
    )
