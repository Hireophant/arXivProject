"""Verify the M3 handoff and materialize label-independent pair features per paper."""
from __future__ import annotations

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from scripts.m3_manual_packets import MEMBERS, check
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import FEATURE_COLUMNS
from src.matching.features import build_features
from src.matching.inputs import (
    _read_table, _safe_file, _snapshot, compute_content_sha256 as digest, read_annotation_csv,
)
from src.matching.labelling import validate_labels
from src.matching.splitting import load_selection, validate_selection

ROOT = Path(__file__).resolve().parents[1]
LOCKED = ROOT / 'data-M3/handoff/khang-20261120/locked'
RELEASE = ROOT / 'data-M3/handoff/khanh-20261121'
MANUAL = ROOT / 'data-M3/workspace/khanh-20261121/manual'
READY_LOCKED = ROOT / 'data-M3/handoff/m3-submission-20261130/locked_selection'


def read_json(path):
    return json.loads(path.read_bytes())


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(payload)
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_ready_inputs(corpus, locked):
    root = corpus.parent
    expected = read_json(locked.parent / 'ready_inputs.json')
    manifest = read_json(corpus / 'manifest.json')
    selection = read_json(locked / 'selection_manifest.json')
    pubs, keys = load_selection(locked)
    require(not manifest['synthetic'] and _snapshot(manifest) == manifest['snapshot_id']
            == selection['metadata']['snapshot_id'] == expected['input_snapshot_id']
            and selection['selection_hash'] == expected['selection_hash'],
            'The READY corpus and locked selection belong to different runs')
    require(digest(root / 'common_inventory.csv') == manifest['inventory_sha256']
            == selection['metadata']['inventory_sha256'] == expected['inventory_sha256'],
            'READY inventory checksum mismatch')
    manual_path = locked.parent / 'labels/manual_labels.jsonl'
    label_dir = root / 'labels'
    combined = (label_dir / 'labels.jsonl').read_bytes()
    require(digest(manual_path) == expected['manual_labels_sha256']
            and digest(label_dir / 'automatic_labels.jsonl') == expected['automatic_labels_sha256']
            and hashlib.sha256(combined).hexdigest() == expected['labels_hash'],
            'READY labels checksum mismatch')
    labels = [json.loads(line) for line in combined.splitlines()]
    require({(r['arxiv_id'], r['citation_key']) for r in labels if r['label_source'] == 'manual'}
            == {(r['arxiv_id'], r['citation_key']) for r in keys}, 'READY manual keys differ from selection')
    for shard in manifest['files']:
        require(digest(_safe_file(corpus, shard['path'])) == shard['sha256'],
                'Changed input: ' + shard['path'])
    parts = {p['arxiv_id']: p['partition'] for p in pubs}
    entries = _read_table(corpus, manifest, 'bibtex', filter_pids=set(parts))
    refs = _read_table(corpus, manifest, 'references', filter_pids=set(parts))
    ready = manifest['m1_readiness']
    validate_labels(labels, entries, refs)
    validate_selection(pubs, labels, manifest['publication_count'], entries=entries, registry=ready)
    candidate_counts = Counter(r['arxiv_id'] for r in refs)
    require(all(ready[pid] == ('READY' if candidate_counts[pid] else 'READY_EMPTY') for pid in parts),
            'Missing or inconsistent candidate pool readiness')
    return entries, refs, labels, parts, expected, combined


def read_inputs(corpus, locked=LOCKED, release=RELEASE, manual=MANUAL, *, replay=False, ready=False):
    if ready:
        return read_ready_inputs(corpus, locked)
    manifest = read_json(corpus / 'manifest.json')
    selection = read_json(locked / 'selection_manifest.json')
    freeze = read_json(release / 'automatic-v3-final-manifest.json')
    pubs, _ = load_selection(locked)
    snapshot = manifest['snapshot_id']
    require(manifest['synthetic'] is False and _snapshot(manifest) == snapshot
            and snapshot == freeze['snapshot_id'] == selection['metadata']['snapshot_id'],
            'Real corpus snapshot mismatch')
    historical = read_json(ROOT / 'data-M3/handoff/khang-model/run_manifest.json')['inputs'] if replay else None
    require(freeze['selection_hash'] == selection['selection_hash'] and
            (replay or (freeze['status'] == 'READY' and freeze['approval_status'] == 'FROZEN')),
            'Selection or automatic rule freeze mismatch')
    inventory_hash = digest(corpus.parent / 'common_inventory.csv')
    require(inventory_hash == manifest['inventory_sha256'] == selection['metadata']['inventory_sha256'],
            'Inventory checksum mismatch')
    bundle = release / 'automatic-v3-final.zip'
    require(digest(bundle) == freeze['files_sha256'][bundle.name], 'Automatic archive checksum mismatch')
    with ZipFile(bundle) as archive:
        raw = archive.read('automatic_labels.jsonl')
    require(hashlib.sha256(raw).hexdigest() == freeze['files_sha256']['automatic_labels.jsonl'],
            'Automatic labels checksum mismatch')
    auto = [json.loads(line) for line in raw.splitlines()]
    # The v3 release deliberately retains already-finalized v1 decisions.
    require(all(r['rule_version'] in ('khanh-cascade-m3-v1', freeze['rule_version']) and r['label_source'] == 'automatic'
                and r['status'] != 'PENDING' for r in auto), 'Automatic label provenance mismatch')
    labels, manual_hashes = [], {}
    with TemporaryDirectory() as tmp:
        for slug, _ in MEMBERS:
            name = slug + '.csv'
            path = manual / slug / name
            if not path.is_file():
                path = manual / name
            payload = path.read_bytes()
            (Path(tmp) / name).write_bytes(payload)
            manual_hashes[name] = hashlib.sha256(payload.replace(b'\r\n', b'\n')).hexdigest()
            labels.extend(read_annotation_csv(path))
        check(locked, Path(tmp))
    labels.extend(auto)
    parts = {p['arxiv_id']: p['partition'] for p in pubs}
    require(dict(Counter(parts[r['arxiv_id']] for r in auto)) == freeze['entry_counts'],
            'Automatic split counts differ from freeze')
    for shard in manifest['files']:
        if shard['table'] in ('bibtex', 'references'):
            require(digest(corpus / shard['path']) == shard['sha256'], 'Changed input: ' + shard['path'])
    entries = _read_table(corpus, manifest, 'bibtex', filter_pids=set(parts))
    refs = _read_table(corpus, manifest, 'references', filter_pids=set(parts))
    validate_labels(labels, entries, refs)
    validate_selection(pubs, labels, manifest['publication_count'], entries=entries,
                       registry=manifest['m1_readiness'])
    ready = manifest['m1_readiness']
    candidate_counts = Counter(r['arxiv_id'] for r in refs)
    require(all(ready[pid] == ('READY' if candidate_counts[pid] else 'READY_EMPTY') for pid in parts),
            'Missing or inconsistent candidate pool readiness')
    combined = b''.join((json.dumps(r, ensure_ascii=False) + '\n').encode() for r in labels)
    hashes = dict(input_snapshot_id=snapshot, selection_hash=selection['selection_hash'],
                  labels_hash=hashlib.sha256(combined).hexdigest(), manual_sha256_lf=manual_hashes,
                  inventory_sha256=inventory_hash, rule_version=freeze['rule_version'],
                  automatic_labels_sha256=freeze['files_sha256']['automatic_labels.jsonl'],
                  automatic_archive_sha256=freeze['files_sha256'][bundle.name],
                  rule_freeze_sha256=hashlib.sha256(json.dumps(freeze, sort_keys=True).encode()).hexdigest())
    if historical is not None:
        # The old release manifest was relabelled after the published run.
        # All data hashes must still match that specific run.
        require(all(historical.get(key) == value for key, value in hashes.items()
                    if key != 'rule_freeze_sha256'), 'Inputs differ from the published replay')
        hashes['historical_replay'] = True
    return entries, refs, labels, parts, hashes, combined


def prepare(corpus, dest, cache, **paths):
    entries, refs, labels, parts, hashes, combined = read_inputs(corpus, **paths)
    cache.mkdir(parents=True, exist_ok=True)
    dest.mkdir(parents=True, exist_ok=True)
    (dest / 'labels.jsonl.gz').write_bytes(gzip.compress(combined, compresslevel=6, mtime=0))
    by_pid, pools = defaultdict(list), defaultdict(list)
    for row in entries:
        by_pid[row['arxiv_id']].append(row)
    for row in refs:
        pools[row['arxiv_id']].append(row)
    registry = {}
    for part in ('train', 'valid', 'test'):
        blocks = []
        for pid in sorted(p for p in parts if parts[p] == part):
            bib = sorted(by_pid[pid], key=lambda r: r['citation_key'])
            candidates = sorted(pools[pid], key=lambda r: r['ref_arxiv_id'])
            keys = [r['citation_key'] for r in bib]
            ids = [r['ref_arxiv_id'] for r in candidates]
            registry[pid] = dict(partition=part, keys=keys, candidates=ids)
            clean_bib = [clean_entry(r, version='v2') for r in bib]
            clean_refs = [clean_reference(r, version='v2') for r in candidates]
            # build_features sorts entries and candidates exactly as the registry above.
            features = build_features(clean_bib, clean_refs)
            require(len(features) == len(keys) * len(ids), 'Pair coverage mismatch: ' + pid)
            if features:
                blocks.append(np.asarray([[r[c] for c in FEATURE_COLUMNS] for r in features],
                                         dtype=np.float32))
            if len(registry) % 250 == 0:
                print('Prepared', len(registry), 'papers', flush=True)
        matrix = np.concatenate(blocks) if blocks else np.empty((0, len(FEATURE_COLUMNS)), np.float32)
        np.save(cache / (part + '.npy'), matrix)
    write_json(cache / 'registry.json', registry)
    return hashes
