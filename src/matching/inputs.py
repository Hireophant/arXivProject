"""Portable, immutable JSONL exchange packs for independent M3 development.

This adapter deliberately refuses missing M1 for matching. It does not infer labels.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
from typing import Iterable

from .contracts import CONTRACT_VERSION, PublicationInput, validate_records


def _bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')


def _snapshot(manifest: dict) -> str:
    return hashlib.sha256(_bytes({k: v for k, v in manifest.items()
                                 if k not in ('created_at', 'snapshot_id')})).hexdigest()


def _safe_file(root: Path, relative: str) -> Path:
    # Accept portable relative POSIX paths only, including on Windows.
    if not isinstance(relative, str) or '\\' in relative or ':' in relative:
        raise ValueError(f'Unsafe path: {relative!r}')
    path = root/relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f'Unsafe path: {relative!r}')
    return path


def _validate_relations(tables: dict[str, list[dict]], readiness: dict[str, str]) -> None:
    if any(s not in ('READY', 'READY_EMPTY', 'MISSING_M1') for s in readiness.values()):
        raise ValueError('Invalid m1_readiness status')
    from .contracts import normalize_arxiv_id
    if any(normalize_arxiv_id(p) != p for p in readiness):
        raise ValueError('Readiness requires canonical publication IDs')
    for table, rows in tables.items():
        validate_records(table, rows)
        if any(r['arxiv_id'] not in readiness for r in rows):
            raise ValueError(f'{table}: publication missing from readiness registry')
    refs = {(r['arxiv_id'], r['ref_arxiv_id']) for r in tables.get('references', [])}
    counts = Counter(publication for publication, _ in refs)
    for publication, status in readiness.items():
        count = counts[publication]
        if status == 'READY_EMPTY' and count:
            raise ValueError(f'{publication}: READY_EMPTY cannot contain candidates')
        if status == 'MISSING_M1' and count:
            raise ValueError(f'{publication}: MISSING_M1 cannot contain candidates')
        if status in ('READY', 'READY_EMPTY') and 'references' not in tables:
            raise ValueError(f'{publication}: verified status requires a references table')
        if status == 'READY' and not count:
            raise ValueError(f'{publication}: READY without candidates; use READY_EMPTY if verified')
    entries = {(r['arxiv_id'], r['citation_key']) for r in tables.get('bibtex', [])}
    if not entries:
        entries = {(r['arxiv_id'], r['citation_key']) for r in tables.get('clean_entries', [])}
    for row in tables.get('clean_entries', []):
        if (row['arxiv_id'], row['citation_key']) not in entries:
            raise ValueError('clean_entries: key outside raw entry registry')
    for row in tables.get('clean_references', []):
        if (row['arxiv_id'], row['ref_arxiv_id']) not in refs:
            raise ValueError('clean_references: key outside raw candidate registry')
    labels = {(r['arxiv_id'], r['citation_key']): r for r in tables.get('labels', [])}
    for row in tables.get('labels', []):
        if (row['arxiv_id'], row['citation_key']) not in entries:
            raise ValueError('labels: entry missing from registry')
        if row['status'] != 'PENDING' and readiness[row['arxiv_id']] == 'MISSING_M1':
            raise ValueError('labels: cannot finalize labels with MISSING_M1')
        if row['status'] == 'MATCH' and (row['arxiv_id'], row['groundtruth_arxiv_id']) not in refs:
            raise ValueError('labels: groundtruth outside publication candidate pool')
    for table in ('features', 'training', 'scores'):
        for row in tables.get(table, []):
            if ((row['arxiv_id'], row['citation_key']) not in entries or
                    (row['arxiv_id'], row['ref_arxiv_id']) not in refs):
                raise ValueError(f'{table}: pair outside entry/candidate registry')
            if table == 'training':
                label = labels.get((row['arxiv_id'], row['citation_key']))
                if label is None or label['status'] == 'PENDING':
                    raise ValueError('training: missing label or PENDING entry')
                expected = int(label['status'] == 'MATCH' and row['ref_arxiv_id'] == label['groundtruth_arxiv_id'])
                if row['label'] != expected:
                    raise ValueError('training: target disagrees with entry label')
    for row in tables.get('predictions', []):
        key = row['arxiv_id'], row['citation_key']
        if key not in entries:
            raise ValueError('predictions: key outside entry registry')
        for candidate in [row['groundtruth_arxiv_id']]+[row[f'cand_{i}'] for i in range(1, 6)]:
            if candidate is not None and (row['arxiv_id'], candidate) not in refs:
                raise ValueError('predictions: candidate outside publication registry')


def write_exchange_pack(destination: Path, tables: dict[str, list[dict]], *,
                        readiness: dict[str, str], synthetic: bool,
                        provenance: dict, metadata: dict | None = None) -> Path:
    """Validate then publish once. Existing packs are never overwritten."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    _validate_relations(tables, readiness)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.m3-pack-', dir=destination.parent) as tmp:
        staging = Path(tmp)/'pack'
        (staging/'tables').mkdir(parents=True)
        files = []
        for table, rows in sorted(tables.items()):
            relative = f'tables/{table}.jsonl'
            data = b''.join(_bytes(row)+b'\n' for row in rows)
            (staging/relative).write_bytes(data)
            files.append(dict(path=relative, table=table, rows=len(rows),
                              sha256=hashlib.sha256(data).hexdigest()))
        manifest = dict(contract_version=CONTRACT_VERSION, pack_format='m3-jsonl-pack-1.0',
                        synthetic=synthetic, source_datasets=provenance,
                        publication_count=len(readiness), m1_readiness=readiness,
                        metadata=metadata or {}, files=files)
        manifest['snapshot_id'] = _snapshot(manifest)
        manifest['created_at'] = datetime.now(timezone.utc).isoformat()
        (staging/'manifest.json').write_bytes(_bytes(manifest)+b'\n')
        load_input_manifest(staging)
        staging.rename(destination)
    return destination


def load_input_manifest(root: Path) -> dict:
    """Check hashes, exact records and cross-table relationships before use."""
    root = Path(root)
    manifest = json.loads((root/'manifest.json').read_text('utf-8'))
    if (manifest.get('contract_version') != CONTRACT_VERSION or
            manifest.get('pack_format') != 'm3-jsonl-pack-1.0' or
            type(manifest.get('synthetic')) is not bool):
        raise ValueError('Unsupported contract/pack format or synthetic flag')
    tables, paths = {}, set()
    for item in manifest['files']:
        path = _safe_file(root, item['path'])
        if item['path'] in paths or item['table'] in tables:
            raise ValueError('Duplicate manifest path/table')
        paths.add(item['path'])
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != item['sha256']:
            raise ValueError(f'checksum mismatch: {item["path"]}')
        rows = [json.loads(line) for line in data.decode('utf-8').splitlines() if line.strip()]
        if len(rows) != item['rows']:
            raise ValueError(f'row count mismatch: {item["path"]}')
        tables[item['table']] = rows
    actual = {p.relative_to(root).as_posix() for p in (root/'tables').rglob('*') if p.is_file()}
    if actual != paths:
        raise ValueError('Table inventory differs from manifest')
    if _snapshot(manifest) != manifest['snapshot_id']:
        raise ValueError('snapshot_id mismatch')
    if manifest['publication_count'] != len(manifest['m1_readiness']):
        raise ValueError('publication_count mismatch')
    _validate_relations(tables, manifest['m1_readiness'])
    return manifest


def _read_table(root: Path, manifest: dict, table: str) -> list[dict]:
    for item in manifest['files']:
        if item['table'] == table:
            return [json.loads(line) for line in _safe_file(root, item['path']).read_text('utf-8').splitlines()
                    if line.strip()]
    raise ValueError(f'Table not present: {table}')


def read_pack_table(root: Path, table: str) -> list[dict]:
    root = Path(root)
    return _read_table(root, load_input_manifest(root), table)


def read_annotation_csv(path: Path) -> list[dict]:
    """CSV exchange only: empty nullable cells become None, status stays explicit.

    Validates record shape; the labelling owner must still validate evidence and
    candidate membership against the matching snapshot before accepting labels.
    """
    from .contracts import TABLE_SPECS
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or set(reader.fieldnames) != set(TABLE_SPECS['labels']):
            raise ValueError('Annotation CSV columns differ from LabelRow')
        rows = list(reader)
    for row in rows:
        for column in ('groundtruth_arxiv_id', 'reviewer', 'rule_version'):
            if row[column] == '':
                row[column] = None
    validate_records('labels', rows)
    return rows


def iter_publications(root: Path, *, allow_missing_m1: bool = False) -> Iterable[PublicationInput]:
    """Missing M1 is opt-in for cleaning only; matching must use the default."""
    root = Path(root)
    manifest = load_input_manifest(root)
    if not allow_missing_m1 and 'MISSING_M1' in manifest['m1_readiness'].values():
        raise ValueError('MISSING_M1: matching is blocked; use cleaning-only mode explicitly')
    entries, references = defaultdict(list), defaultdict(list)
    for row in _read_table(root, manifest, 'bibtex'):
        entries[row['arxiv_id']].append(row)
    names = {item['table'] for item in manifest['files']}
    if 'references' in names:
        for row in _read_table(root, manifest, 'references'):
            references[row['arxiv_id']].append(row)
    for identifier, status in sorted(manifest['m1_readiness'].items()):
        yield dict(arxiv_id=identifier, entries=entries[identifier],
                   references=references[identifier], m1_status=status)
