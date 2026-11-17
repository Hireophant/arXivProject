"""Portable, immutable JSONL/Parquet exchange packs for independent M3 development.

This adapter deliberately refuses missing M1 for matching. It does not infer labels.
Supports staging and verifying real M1-M2 archives with path traversal protection,
canonical ID normalization, candidate pool verification, and multi-shard Parquet tables.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import time
from typing import Iterable
import zipfile

from .contracts import (
    CONTRACT_VERSION,
    PublicationInput,
    TABLE_SPECS,
    normalize_arxiv_id,
    parquet_schema,
    validate_records,
)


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
    path = root / relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f'Unsafe path: {relative!r}')
    return path


def safe_extract_archive(archive_path: Path, dest_dir: Path, *, allowed_prefix: str = '') -> Path:
    """Safely extract tar.gz or zip archive guarding against path traversal and symlinks.

    Raw source archive is strictly read-only and immutable.
    """
    archive_path = Path(archive_path).resolve()
    dest_dir = Path(dest_dir).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    if archive_path.suffix in ('.gz', '.tgz', '.tar') or archive_path.name.endswith('.tar.gz'):
        with tarfile.open(archive_path, 'r:*') as tar:
            for member in tar.getmembers():
                rel = member.name
                if not rel or rel.startswith(('/', '\\')) or '..' in Path(rel).parts or ':' in rel:
                    raise ValueError(f'Unsafe tar member path: {rel!r}')
                if member.issym() or member.islnk() or member.ischr() or member.isblk() or member.isfifo():
                    raise ValueError(f'Unsupported archive member type (symlink/device): {rel!r}')
                target = (dest_dir / rel).resolve()
                if not target.is_relative_to(dest_dir):
                    raise ValueError(f'Path traversal attempt in archive member: {rel!r}')
            # Safe extraction
            tar.extractall(dest_dir)
    elif archive_path.suffix == '.zip':
        with zipfile.ZipFile(archive_path, 'r') as zf:
            for info in zf.infolist():
                rel = info.filename
                if not rel or rel.startswith(('/', '\\')) or '..' in Path(rel).parts or ':' in rel:
                    raise ValueError(f'Unsafe zip entry path: {rel!r}')
                # Check unix symlink flag in external attributes
                if (info.external_attr >> 16) & 0o120000 == 0o120000:
                    raise ValueError(f'Unsupported symlink in zip: {rel!r}')
                target = (dest_dir / rel).resolve()
                if not target.is_relative_to(dest_dir):
                    raise ValueError(f'Path traversal attempt in zip entry: {rel!r}')
            zf.extractall(dest_dir)
    else:
        raise ValueError(f'Unsupported archive format: {archive_path.name}')

    return dest_dir


def _read_file_rows(path: Path, table_name: str) -> list[dict]:
    if path.suffix == '.parquet':
        import pyarrow.parquet as pq
        table = pq.read_table(path)
        return table.to_pylist()
    data = path.read_bytes()
    return [json.loads(line) for line in data.decode('utf-8').splitlines() if line.strip()]


def _validate_relations(tables: dict[str, list[dict]], readiness: dict[str, str]) -> None:
    if any(s not in ('READY', 'READY_EMPTY', 'MISSING_M1') for s in readiness.values()):
        raise ValueError('Invalid m1_readiness status')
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
        for candidate in [row['groundtruth_arxiv_id']] + [row[f'cand_{i}'] for i in range(1, 6)]:
            if candidate is not None and (row['arxiv_id'], candidate) not in refs:
                raise ValueError('predictions: candidate outside publication registry')


def write_exchange_pack(destination: Path, tables: dict[str, list[dict]], *,
                        readiness: dict[str, str], synthetic: bool,
                        provenance: dict, metadata: dict | None = None,
                        pack_format: str = 'm3-jsonl-pack-1.0') -> Path:
    """Validate then publish once. Existing packs are never overwritten."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    _validate_relations(tables, readiness)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.m3-pack-', dir=destination.parent) as tmp:
        staging = Path(tmp) / 'pack'
        (staging / 'tables').mkdir(parents=True)
        files = []
        for table, rows in sorted(tables.items()):
            if pack_format == 'm3-parquet-pack-1.0':
                import pyarrow as pa
                import pyarrow.parquet as pq
                relative = f'tables/{table}.parquet'
                schema = parquet_schema(table)
                table_arrow = pa.Table.from_pylist(rows, schema=schema)
                pq.write_table(table_arrow, staging / relative)
                data = (staging / relative).read_bytes()
            else:
                relative = f'tables/{table}.jsonl'
                data = b''.join(_bytes(row) + b'\n' for row in rows)
                (staging / relative).write_bytes(data)
            files.append(dict(path=relative, table=table, rows=len(rows),
                              sha256=hashlib.sha256(data).hexdigest()))
        manifest = dict(contract_version=CONTRACT_VERSION, pack_format=pack_format,
                        synthetic=synthetic, source_datasets=provenance,
                        publication_count=len(readiness), m1_readiness=readiness,
                        metadata=metadata or {}, files=files)
        manifest['snapshot_id'] = _snapshot(manifest)
        manifest['created_at'] = datetime.now(timezone.utc).isoformat()
        (staging / 'manifest.json').write_bytes(_bytes(manifest) + b'\n')
        load_input_manifest(staging)
        staging.rename(destination)
    return destination


def _load_legacy_m2_manifest(root: Path, manifest: dict) -> dict:
    """Load and adapt a legacy m2-published-tables-2.0 manifest with strict evidence checking."""
    tables_dir = root / 'tables'
    if not tables_dir.is_dir():
        tables_dir = root

    excluded = manifest.get('excluded_publications', [])
    seen_excluded_ids = set()
    raw_excluded_ids = set()
    for item in excluded:
        raw_id = item['arxiv_id']
        canon_id = normalize_arxiv_id(raw_id)
        if canon_id in seen_excluded_ids:
            raise ValueError(f'Duplicate publication after normalize in excluded: {canon_id}')
        seen_excluded_ids.add(canon_id)
        raw_excluded_ids.add(raw_id)

    # Shard inspection and cross-shard validation
    manifest_tables = manifest.get('tables', {})
    files = []
    included_raw_ids = set()

    for table_name in ('bibtex', 'elements', 'hierarchy', 'references', 'papers'):
        table_path = tables_dir / table_name
        single_parquet = tables_dir / f'{table_name}.parquet'
        shards = []
        if table_path.is_dir():
            shards = sorted(table_path.glob('*.parquet'))
            if not shards:
                raise ValueError(f'Missing parquet shards for table: {table_name}')
        elif single_parquet.is_file():
            shards = [single_parquet]

        if not shards:
            continue

        # Check duplicate shard file names
        shard_names = [s.name for s in shards]
        if len(shard_names) != len(set(shard_names)):
            raise ValueError(f'Duplicate shard names in {table_name}: {shard_names}')

        total_rows = 0
        seen_shard_hashes = set()
        for shard in shards:
            rel = shard.relative_to(root).as_posix()
            import pyarrow.parquet as pq
            try:
                pq_table = pq.read_table(shard)
            except Exception as exc:
                raise ValueError(f'Corrupted parquet shard {rel}: {exc}') from exc

            # Schema validation against specification
            spec = TABLE_SPECS.get(table_name)
            if spec:
                missing_cols = [c for c in spec if c not in pq_table.column_names]
                if missing_cols:
                    raise ValueError(
                        f'Corrupted parquet shard {rel}: missing required columns {missing_cols} for table {table_name}'
                    )

            # Duplicate shard content check
            shard_bytes = shard.read_bytes()
            computed_sha = hashlib.sha256(shard_bytes).hexdigest()
            if computed_sha in seen_shard_hashes:
                raise ValueError(f'Duplicate identical shard content detected: {rel}')
            seen_shard_hashes.add(computed_sha)

            row_count = pq_table.num_rows
            total_rows += row_count

            # Collect publication IDs from evidence
            if 'arxiv_id' in pq_table.column_names:
                for val in pq_table['arxiv_id'].to_pylist():
                    included_raw_ids.add(val)

            files.append(dict(
                path=rel,
                table=table_name,
                rows=row_count,
                computed_sha256=computed_sha,
                source_sha256=None,  # Legacy manifest had no shard checksums
                sha256=computed_sha,
            ))

        if table_name in manifest_tables:
            expected_rows = manifest_tables[table_name].get('rows')
            if expected_rows is not None and expected_rows != total_rows:
                raise ValueError(f'Row count mismatch for {table_name}: expected {expected_rows}, got {total_rows}')

    # Validate inventory against manifest
    publications_considered = manifest.get('publications_considered')
    publications_included = manifest.get('publications_included')
    publications_excluded = manifest.get('publications_excluded')

    if publications_included is not None and len(included_raw_ids) != publications_included:
        raise ValueError(
            f'Included publications count mismatch: manifest says {publications_included}, '
            f'evidence in tables has {len(included_raw_ids)}'
        )
    if publications_excluded is not None and len(raw_excluded_ids) != publications_excluded:
        raise ValueError(
            f'Excluded publications count mismatch: manifest says {publications_excluded}, '
            f'excluded list has {len(raw_excluded_ids)}'
        )
    if included_raw_ids & raw_excluded_ids:
        overlap = included_raw_ids & raw_excluded_ids
        raise ValueError(f'Included and excluded publications intersect: {overlap}')

    total_evidence_pubs = len(included_raw_ids | raw_excluded_ids)
    if publications_considered is not None and total_evidence_pubs != publications_considered:
        raise ValueError(
            f'Total publications considered mismatch: manifest says {publications_considered}, '
            f'evidence has {total_evidence_pubs}'
        )

    # Publication ID normalization and collision checking
    raw_to_canonical = {}
    for raw in (included_raw_ids | raw_excluded_ids):
        canon = normalize_arxiv_id(raw)
        if canon in raw_to_canonical.values():
            raise ValueError(f'ID normalization collision: multiple raw IDs map to {canon}')
        raw_to_canonical[raw] = canon

    # Determine M1 readiness with explicit evidence
    readiness = {}
    has_references_table = any(f['table'] == 'references' for f in files)
    receipts = manifest.get('m1_receipts') or manifest.get('m1_readiness')
    if has_references_table:
        ref_rows = []
        for f in files:
            if f['table'] == 'references':
                ref_rows.extend(_read_file_rows(root / f['path'], 'references'))
        ref_pubs = {normalize_arxiv_id(r['arxiv_id']) for r in ref_rows}
        for raw_id in included_raw_ids:
            canon = raw_to_canonical[raw_id]
            if canon in ref_pubs:
                readiness[canon] = 'READY'
            elif receipts and receipts.get(canon) == 'READY_EMPTY':
                readiness[canon] = 'READY_EMPTY'
            else:
                # Without explicit receipt evidence, missing candidates cannot be assumed READY_EMPTY
                readiness[canon] = 'MISSING_M1'
    else:
        # Without references table, M1 is missing for all publications
        for raw_id in included_raw_ids:
            canon = raw_to_canonical[raw_id]
            readiness[canon] = 'MISSING_M1'

    adapted = dict(
        contract_version=CONTRACT_VERSION,
        pack_format='m3-parquet-pack-1.0',
        legacy_schema_version='m2-published-tables-2.0',
        synthetic=False,
        source_datasets=manifest,
        publication_count=len(readiness),
        m1_readiness=readiness,
        metadata={
            'export_mode': manifest.get('export_mode'),
            'source': 'm2-legacy',
            'id_mapping_count': len(raw_to_canonical),
        },
        files=files,
        inventory={
            'considered': publications_considered or total_evidence_pubs,
            'included': len(included_raw_ids),
            'excluded': len(raw_excluded_ids),
        },
        excluded_publications=excluded,
    )
    adapted['snapshot_id'] = _snapshot(adapted)
    return adapted


def load_input_manifest(root: Path) -> dict:
    """Check hashes, exact records and cross-table relationships before use."""
    root = Path(root)
    manifest_path = root / 'manifest.json'
    if not manifest_path.is_file():
        raise FileNotFoundError(f'Missing manifest: {manifest_path}')
    manifest = json.loads(manifest_path.read_text('utf-8'))

    if manifest.get('schema_version') == 'm2-published-tables-2.0':
        return _load_legacy_m2_manifest(root, manifest)

    pack_format = manifest.get('pack_format')
    if (manifest.get('contract_version') != CONTRACT_VERSION or
            pack_format not in ('m3-jsonl-pack-1.0', 'm3-parquet-pack-1.0') or
            type(manifest.get('synthetic')) is not bool):
        raise ValueError('Unsupported contract/pack format or synthetic flag')

    tables, paths = defaultdict(list), set()
    for item in manifest['files']:
        path = _safe_file(root, item['path'])
        if item['path'] in paths:
            raise ValueError(f'Duplicate manifest path: {item["path"]}')
        paths.add(item['path'])
        data = path.read_bytes()
        computed_sha = hashlib.sha256(data).hexdigest()
        if computed_sha != item['sha256']:
            raise ValueError(f'checksum mismatch: {item["path"]}')
        rows = _read_file_rows(path, item['table'])
        if len(rows) != item['rows']:
            raise ValueError(f'row count mismatch: {item["path"]}')
        tables[item['table']].extend(rows)

    actual = {p.relative_to(root).as_posix() for p in (root / 'tables').rglob('*') if p.is_file()}
    if actual != paths:
        raise ValueError('Table inventory differs from manifest')
    if _snapshot(manifest) != manifest['snapshot_id']:
        raise ValueError('snapshot_id mismatch')
    if manifest['publication_count'] != len(manifest['m1_readiness']):
        raise ValueError('publication_count mismatch')
    _validate_relations(tables, manifest['m1_readiness'])
    return manifest


def compute_content_sha256(path: Path) -> str:
    """Compute cryptographic SHA-256 hash of file content in streaming chunks."""
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def compute_dir_content_sha256(dir_path: Path) -> str:
    """Compute deterministic SHA-256 hash of directory content independent of mtime/location."""
    dir_path = Path(dir_path)
    h = hashlib.sha256()
    for child in sorted(dir_path.rglob('*')):
        if child.is_file():
            rel = child.relative_to(dir_path).as_posix()
            file_sha = compute_content_sha256(child)
            h.update(f'{rel}:{file_sha}\n'.encode('utf-8'))
    return h.hexdigest()


def _file_or_dir_meta(p: Path) -> dict:
    stat = p.stat()
    content_sha = compute_content_sha256(p) if p.is_file() else compute_dir_content_sha256(p)
    return {
        'content_sha256': content_sha,
        'fingerprint': content_sha,
        'size': stat.st_size,
        'mtime': int(stat.st_mtime),
        'location': str(p.resolve()),
        'path': str(p.resolve()),
    }


def stage_m1_m2_snapshot(
    m2_source: Path,
    m1_source: Path,
    destination: Path,
    *,
    max_publications: int | None = None,
    pack_format: str = 'm3-parquet-pack-1.0',
) -> dict:
    """Stage real M1-M2 archives into a verified immutable M3 exchange pack.

    Supports:
    - m2_source: Path to full.tar.gz or extracted M2 directory with tables/manifest.json.
    - m1_source: Path to Danh-*.zip or extracted directory containing <arxiv_id>/metadata.json.
    - Path traversal defense: checks member names and types.
    - Canonical ID normalization with collision checking.
    - candidate pool verification: distinguishing READY, READY_EMPTY and MISSING_M1.
    - Writing 5 verified source tables: papers, references, elements, hierarchy, bibtex.
    """
    m2_source = Path(m2_source)
    m1_source = Path(m1_source)
    destination = Path(destination)

    if not m2_source.exists():
        raise FileNotFoundError(f'M2 source does not exist: {m2_source}')
    if not m1_source.exists():
        raise FileNotFoundError(f'M1 source does not exist: {m1_source}')

    m2_meta = _file_or_dir_meta(m2_source)
    m1_meta = _file_or_dir_meta(m1_source)

    if destination.exists():
        manifest_file = destination / 'manifest.json'
        if manifest_file.is_file():
            try:
                existing = load_input_manifest(destination)
                staging_meta = existing.get('staging_metadata') or {}
                m2_prev = staging_meta.get('m2_source') or {}
                m1_prev = staging_meta.get('m1_source') or {}
                m2_match = (
                    m2_prev.get('content_sha256') == m2_meta['content_sha256']
                    or m2_prev.get('fingerprint') == m2_meta['content_sha256']
                )
                m1_match = (
                    m1_prev.get('content_sha256') == m1_meta['content_sha256']
                    or m1_prev.get('fingerprint') == m1_meta['content_sha256']
                )
                can_reuse = (
                    existing.get('contract_version') == CONTRACT_VERSION and
                    existing.get('pack_format') == pack_format and
                    staging_meta.get('max_publications') == max_publications and
                    m2_match and m1_match
                )
                if can_reuse:
                    all_files_ok = True
                    for f in existing.get('files', []):
                        fpath = destination / f['path']
                        if not fpath.is_file() or hashlib.sha256(fpath.read_bytes()).hexdigest() != f['sha256']:
                            all_files_ok = False
                            break
                    if all_files_ok:
                        return existing
            except Exception:
                pass

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.tmp_stage_', dir=destination.parent) as tmp_dir_str:
        temp_work = Path(tmp_dir_str)
        included_raw_ids = set()

        # 1. Locate or safely extract M2 files
        if m2_source.is_file() and (m2_source.name.endswith('.tar.gz') or m2_source.suffix in ('.tgz', '.tar')):
            m2_dir = temp_work / 'm2_extracted'
            m2_dir.mkdir(parents=True, exist_ok=True)
            with tarfile.open(m2_source, 'r:*') as tar:
                for member in tar.getmembers():
                    rel = member.name
                    if not rel or rel.startswith(('/', '\\')) or '..' in Path(rel).parts or ':' in rel:
                        raise ValueError(f'Unsafe tar member path: {rel!r}')
                    if member.issym() or member.islnk() or member.ischr() or member.isblk() or member.isfifo():
                        raise ValueError(f'Unsupported archive member type: {rel!r}')
                    if member.name.endswith('_EXPORT_READY'):
                        parts = member.name.split('/')
                        if len(parts) >= 2:
                            included_raw_ids.add(parts[1])
                    if 'tables' in member.name:
                        target = (m2_dir / rel).resolve()
                        if not target.is_relative_to(m2_dir.resolve()):
                            raise ValueError(f'Path traversal attempt in archive member: {rel!r}')
                        tar.extract(member, m2_dir)
        elif m2_source.is_dir():
            m2_dir = m2_source
        else:
            raise FileNotFoundError(f'Invalid M2 source: {m2_source}')

        # Find tables manifest
        m2_manifest_file = m2_dir / 'full' / 'tables' / 'manifest.json'
        if not m2_manifest_file.is_file():
            m2_manifest_file = m2_dir / 'tables' / 'manifest.json'
        if not m2_manifest_file.is_file():
            m2_manifest_file = m2_dir / 'manifest.json'
        if not m2_manifest_file.is_file():
            raise FileNotFoundError(f'Cannot find M2 tables manifest in {m2_dir}')

        m2_tables_dir = m2_manifest_file.parent
        m2_manifest = json.loads(m2_manifest_file.read_text('utf-8'))

        considered_count = m2_manifest.get('publications_considered')
        included_count = m2_manifest.get('publications_included')
        excluded_count = m2_manifest.get('publications_excluded')
        excluded_list = m2_manifest.get('excluded_publications', [])
        excluded_raw_ids = {item['arxiv_id'] for item in excluded_list}

        # Derive included raw IDs from evidence if not already gathered from tar members
        if not included_raw_ids:
            full_dir = m2_dir / 'full' if (m2_dir / 'full').is_dir() else m2_dir
            for p_dir in full_dir.iterdir():
                if p_dir.is_dir() and (p_dir / '_EXPORT_READY').is_file():
                    included_raw_ids.add(p_dir.name)

        if not included_raw_ids:
            # Fallback: scan elements parquet table
            elem_dir = m2_tables_dir / 'elements'
            if elem_dir.is_dir():
                import pyarrow.parquet as pq
                for sh in elem_dir.glob('*.parquet'):
                    t = pq.read_table(sh)
                    for val in t['arxiv_id'].to_pylist():
                        included_raw_ids.add(val)

        if included_count is not None and len(included_raw_ids) != included_count:
            raise ValueError(
                f'Included publications count mismatch: manifest={included_count}, evidence={len(included_raw_ids)}'
            )
        if excluded_count is not None and len(excluded_raw_ids) != excluded_count:
            raise ValueError(
                f'Excluded publications count mismatch: manifest={excluded_count}, evidence={len(excluded_raw_ids)}'
            )
        if included_raw_ids & excluded_raw_ids:
            raise ValueError('Included and excluded publications intersect')

        all_raw_ids = sorted(included_raw_ids | excluded_raw_ids)
        if considered_count is not None and len(all_raw_ids) != considered_count:
            raise ValueError(f'Total considered mismatch: expected {considered_count}, got {len(all_raw_ids)}')

        # Limit if requested
        if max_publications is not None and max_publications > 0:
            target_included = sorted(included_raw_ids)[:max_publications]
            target_raw_ids = target_included + sorted(excluded_raw_ids)[:max(1, max_publications // 10)]
        else:
            target_included = sorted(included_raw_ids)
            target_raw_ids = all_raw_ids

        # ID Normalization mapping and collision check
        raw_to_canonical = {}
        for raw in target_raw_ids:
            canon = normalize_arxiv_id(raw)
            if canon in raw_to_canonical.values():
                raise ValueError(f'Collision normalizing {raw} -> {canon}')
            raw_to_canonical[raw] = canon

        # 2. Extract or inspect M1 source
        m1_is_zip = m1_source.is_file() and m1_source.suffix == '.zip'
        m1_zf = zipfile.ZipFile(m1_source, 'r') if m1_is_zip else None
        m1_names_set = set(m1_zf.namelist()) if m1_zf else set()

        def _get_m1_json(rel_path: str) -> dict | None:
            if m1_zf:
                if rel_path in m1_names_set:
                    return json.loads(m1_zf.read(rel_path).decode('utf-8'))
                return None
            fpath = m1_source / rel_path
            if fpath.is_file():
                return json.loads(fpath.read_text('utf-8'))
            return None

        # Build papers and references tables, track readiness
        papers_rows = []
        references_rows = []
        readiness = {}
        issues = []

        seen_paper_ids = set()
        seen_ref_pairs = set()

        for raw_id in target_included:
            canon_id = raw_to_canonical[raw_id]
            meta = _get_m1_json(f'{raw_id}/metadata.json') or _get_m1_json(f'{canon_id}/metadata.json')
            ref_result = _get_m1_json(f'{raw_id}/reference_result.json') or _get_m1_json(f'{canon_id}/reference_result.json')

            if not isinstance(meta, dict):
                readiness[canon_id] = 'MISSING_M1'
                issues.append({'arxiv_id': canon_id, 'issue': 'Missing M1 metadata.json'})
                continue

            meta_id = meta.get('arxiv_id') or meta.get('id')
            if not meta_id or normalize_arxiv_id(str(meta_id)) != canon_id:
                readiness[canon_id] = 'MISSING_M1'
                issues.append({'arxiv_id': canon_id, 'issue': f'Metadata ID mismatch: {meta_id!r} != {canon_id!r}'})
                continue

            # Paper row
            paper_row = {
                'arxiv_id': canon_id,
                'title': meta.get('title'),
                'authors': meta.get('authors') or [],
                'submission_date': meta.get('submission_date'),
                'revised_dates': meta.get('revised_dates') or [],
                'venue': meta.get('venue'),
            }
            if not paper_row['title'] or not isinstance(paper_row['title'], str):
                readiness[canon_id] = 'MISSING_M1'
                issues.append({'arxiv_id': canon_id, 'issue': 'Missing valid paper title in metadata'})
                continue

            if canon_id in seen_paper_ids:
                raise ValueError(f'Duplicate paper arxiv_id: {canon_id}')
            seen_paper_ids.add(canon_id)
            papers_rows.append(paper_row)

            # Reference check
            if not isinstance(ref_result, dict):
                readiness[canon_id] = 'MISSING_M1'
                issues.append({'arxiv_id': canon_id, 'issue': 'Missing M1 reference_result.json'})
                continue

            ref_id = ref_result.get('arxiv_id') or ref_result.get('id')
            if not ref_id or normalize_arxiv_id(str(ref_id)) != canon_id:
                readiness[canon_id] = 'MISSING_M1'
                issues.append({'arxiv_id': canon_id, 'issue': f'Reference result ID mismatch: {ref_id!r} != {canon_id!r}'})
                continue

            if 'references' not in ref_result or not isinstance(ref_result['references'], dict):
                readiness[canon_id] = 'MISSING_M1'
                issues.append({'arxiv_id': canon_id, 'issue': 'Missing required references dictionary in reference_result'})
                continue

            ref_status = ref_result.get('status')
            pagination_done = ref_result.get('pagination_complete') is True
            ref_error = ref_result.get('error')

            if ref_status != 'success' or not pagination_done or ref_error is not None:
                readiness[canon_id] = 'MISSING_M1'
                issues.append({'arxiv_id': canon_id, 'issue': f'M1 fetch incomplete/error: {ref_error}'})
                continue

            refs_dict = ref_result['references']
            if len(refs_dict) == 0:
                readiness[canon_id] = 'READY_EMPTY'
            else:
                readiness[canon_id] = 'READY'
                seen_ref_canons = {}
                for ref_raw_id, ref_item in refs_dict.items():
                    ref_canon = normalize_arxiv_id(ref_raw_id)
                    pair = (canon_id, ref_canon)
                    if ref_canon in seen_ref_canons:
                        prev = seen_ref_canons[ref_canon]
                        if prev.get('title') != ref_item.get('title') or prev.get('semantic_scholar_id') != ref_item.get('semantic_scholar_id'):
                            issues.append({'arxiv_id': canon_id, 'issue': f'Conflicting metadata for alias reference {ref_canon}'})
                    else:
                        seen_ref_canons[ref_canon] = ref_item
                    if pair in seen_ref_pairs:
                        continue
                    seen_ref_pairs.add(pair)
                    references_rows.append({
                        'arxiv_id': canon_id,
                        'ref_arxiv_id': ref_canon,
                        'ref_title': ref_item.get('title'),
                        'ref_authors': ref_item.get('authors') or [],
                        'ref_submission_date': ref_item.get('submission_date'),
                        'ref_s2_id': ref_item.get('semantic_scholar_id'),
                    })

        if m1_zf:
            m1_zf.close()

        # 3. Read and normalize M2 tables (bibtex, elements, hierarchy)
        target_included_set = set(target_included)
        bibtex_rows = []
        elements_rows = []
        hierarchy_rows = []

        seen_bib_keys = set()
        seen_elem_ids = set()

        import pyarrow.parquet as pq

        # BibTeX
        bib_dir = m2_tables_dir / 'bibtex'
        for shard in sorted(bib_dir.glob('*.parquet')):
            tbl = pq.read_table(shard)
            for row in tbl.to_pylist():
                raw_pub = row['arxiv_id']
                if raw_pub not in target_included_set:
                    continue
                canon_pub = raw_to_canonical[raw_pub]
                key = (canon_pub, row['citation_key'])
                if key in seen_bib_keys:
                    raise ValueError(f'Cross-shard duplicate bibtex key: {key}')
                seen_bib_keys.add(key)
                bibtex_rows.append({
                    **row,
                    'arxiv_id': canon_pub,
                })

        # Elements
        elem_dir = m2_tables_dir / 'elements'
        for shard in sorted(elem_dir.glob('*.parquet')):
            tbl = pq.read_table(shard)
            for row in tbl.to_pylist():
                raw_pub = row['arxiv_id']
                if raw_pub not in target_included_set:
                    continue
                canon_pub = raw_to_canonical[raw_pub]
                raw_elem_id = row['element_id']
                # Preserve element identity by replacing only prefix
                if '#' in raw_elem_id and raw_elem_id.startswith(f'{raw_pub}#'):
                    canon_elem_id = f"{canon_pub}#{raw_elem_id.split('#', 1)[1]}"
                else:
                    canon_elem_id = raw_elem_id

                if canon_elem_id in seen_elem_ids:
                    raise ValueError(f'Cross-shard duplicate element_id: {canon_elem_id}')
                seen_elem_ids.add(canon_elem_id)
                elements_rows.append({
                    **row,
                    'arxiv_id': canon_pub,
                    'element_id': canon_elem_id,
                })

        # Hierarchy
        hier_dir = m2_tables_dir / 'hierarchy'
        for shard in sorted(hier_dir.glob('*.parquet')):
            tbl = pq.read_table(shard)
            for row in tbl.to_pylist():
                raw_pub = row['arxiv_id']
                if raw_pub not in target_included_set:
                    continue
                canon_pub = raw_to_canonical[raw_pub]
                raw_elem_id = row['element_id']
                raw_parent_id = row['parent_id']

                canon_elem_id = f"{canon_pub}#{raw_elem_id.split('#', 1)[1]}" if '#' in raw_elem_id and raw_elem_id.startswith(f'{raw_pub}#') else raw_elem_id
                canon_parent_id = f"{canon_pub}#{raw_parent_id.split('#', 1)[1]}" if '#' in raw_parent_id and raw_parent_id.startswith(f'{raw_pub}#') else raw_parent_id

                hierarchy_rows.append({
                    **row,
                    'arxiv_id': canon_pub,
                    'element_id': canon_elem_id,
                    'parent_id': canon_parent_id,
                })

        # 4. Write verified pack to staging directory
        staged_tables = {
            'papers': papers_rows,
            'references': references_rows,
            'bibtex': bibtex_rows,
            'elements': elements_rows,
            'hierarchy': hierarchy_rows,
        }

        # Validate relations
        _validate_relations(staged_tables, readiness)

        pack_tables_dir = temp_work / 'pack' / 'tables'
        pack_tables_dir.mkdir(parents=True, exist_ok=True)

        import pyarrow as pa
        files = []
        for tbl_name, rows in staged_tables.items():
            schema = parquet_schema(tbl_name)
            table_arrow = pa.Table.from_pylist(rows, schema=schema)
            out_file = pack_tables_dir / f'{tbl_name}.parquet'
            pq.write_table(table_arrow, out_file, compression='snappy')
            content_bytes = out_file.read_bytes()
            computed_sha = hashlib.sha256(content_bytes).hexdigest()
            files.append({
                'path': f'tables/{tbl_name}.parquet',
                'table': tbl_name,
                'rows': len(rows),
                'computed_sha256': computed_sha,
                'source_sha256': None,
                'sha256': computed_sha,
            })

        # Resolve m2_snapshot_id from manifest, directory name, or sha256
        m2_snapshot_id = m2_manifest.get('snapshot_id')
        if not m2_snapshot_id:
            for part in m2_source.resolve().parts:
                if len(part) == 64 and all(c in '0123456789abcdefABCDEF' for c in part):
                    m2_snapshot_id = part.lower()
                    break
        if not m2_snapshot_id:
            m2_snapshot_id = hashlib.sha256(m2_manifest_file.read_bytes()).hexdigest()

        pack_manifest = {
            'contract_version': CONTRACT_VERSION,
            'pack_format': pack_format,
            'synthetic': False,
            'source_datasets': {
                'm2_snapshot_id': m2_snapshot_id,
                'm2_manifest': 'full/tables/manifest.json' if m2_source.is_file() else m2_manifest_file.as_posix(),
                'm1_source': m1_source.name if m1_source.is_file() else m1_source.as_posix(),
            },
            'staging_metadata': {
                'max_publications': max_publications,
                'm2_source': m2_meta,
                'm1_source': m1_meta,
            },
            'publication_count': len(readiness),
            'm1_readiness': readiness,
            'inventory': {
                'considered': len(target_raw_ids),
                'included': len(target_included),
                'excluded': len(target_raw_ids) - len(target_included),
            },
            'issues': issues,
            'files': files,
            'created_at': datetime.now(timezone.utc).isoformat(),
        }
        pack_manifest['snapshot_id'] = _snapshot(pack_manifest)
        (temp_work / 'pack' / 'manifest.json').write_text(json.dumps(pack_manifest, indent=2), encoding='utf-8')

        # Read back test
        load_input_manifest(temp_work / 'pack')

        # Atomic move to destination with rollback protection
        backup = destination.parent / f'.backup_stage_{os.getpid()}_{int(time.time() * 1000)}'
        try:
            if destination.exists():
                destination.rename(backup)
            shutil.move(str(temp_work / 'pack'), str(destination))
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
        except Exception:
            if backup.exists() and not destination.exists():
                backup.rename(destination)
            raise
        return load_input_manifest(destination)


def _read_table(
    root: Path,
    manifest: dict,
    table: str,
    *,
    filter_pids: set[str] | None = None,
) -> list[dict]:
    matching = [item for item in manifest['files'] if item['table'] == table]
    if not matching:
        raise ValueError(f'Table not present: {table}')
    rows = []
    for item in matching:
        path = _safe_file(root, item['path'])
        if path.suffix == '.parquet' and filter_pids is not None:
            import pyarrow.parquet as pq
            try:
                tbl = pq.read_table(path, filters=[('arxiv_id', 'in', list(filter_pids))])
                rows.extend(tbl.to_pylist())
                continue
            except Exception:
                pass
        file_rows = _read_file_rows(path, table)
        if filter_pids is not None:
            file_rows = [r for r in file_rows if r.get('arxiv_id') in filter_pids]
        rows.extend(file_rows)
    return rows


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


def iter_publications(
    root: Path,
    *,
    allow_missing_m1: bool = False,
    publication_ids: set[str] | Sequence[str] | None = None,
) -> Iterable[PublicationInput]:
    """Missing M1 is opt-in for cleaning only; matching must use the default.

    Optional publication_ids selectively projects only the requested publications,
    avoiding materializing the entire corpus pack into memory.
    """
    root = Path(root)
    manifest = load_input_manifest(root)
    filter_pids = {normalize_arxiv_id(p) for p in publication_ids} if publication_ids is not None else None

    # Check readiness
    target_readiness = (
        {p: manifest['m1_readiness'].get(p, 'MISSING_M1') for p in filter_pids if p in manifest['m1_readiness']}
        if filter_pids is not None
        else manifest['m1_readiness']
    )
    if not allow_missing_m1 and any(s == 'MISSING_M1' for s in target_readiness.values()):
        raise ValueError('MISSING_M1: matching is blocked; use cleaning-only mode explicitly')

    entries: dict[str, list[dict]] = defaultdict(list)
    references: dict[str, list[dict]] = defaultdict(list)

    for row in _read_table(root, manifest, 'bibtex', filter_pids=filter_pids):
        entries[row['arxiv_id']].append(row)

    names = {item['table'] for item in manifest['files']}
    if 'references' in names:
        for row in _read_table(root, manifest, 'references', filter_pids=filter_pids):
            references[row['arxiv_id']].append(row)

    for identifier, status in sorted(target_readiness.items()):
        yield dict(
            arxiv_id=identifier,
            entries=entries[identifier],
            references=references[identifier],
            m1_status=status,
        )


def load_source_inventory(csv_path: Path) -> list[dict]:
    """Load machine-readable source inventory CSV (e.g. NGUON_12_ACC_M3.csv)."""
    csv_path = Path(csv_path)
    if not csv_path.is_file():
        raise FileNotFoundError(f'Inventory CSV not found: {csv_path}')
    with csv_path.open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        return list(reader)


def stage_multi_source_corpus(
    sources: Sequence[dict],
    destination: Path,
    *,
    target_scope: int = 20000,
    pack_format: str = 'm3-parquet-pack-1.0',
) -> dict:
    """Stage and merge multiple M1/M2 sources (e.g., 12 accounts across 4 team members)
    into a unified immutable M3 exchange pack with full provenance and inventory tracking.

    Enforces:
    - Immutable raw sources (does not alter or merge raw ZIPs into a giant archive).
    - Canonical ID normalization with collision checking.
    - Strict cross-source deduplication:
      * Same publication across accounts with identical metadata: merged, lineage recorded.
      * Same publication with conflicting metadata: rejected with ValueError (NO last-write-wins!).
    - Machine-readable inventory with owner, account_slot, content_hashes, assigned/received/included/excluded/missing counts.
    - Non-destructive handling of awaiting/missing sources: records status='AWAITING_SOURCE' without crashing.
    - Corpus scope completeness check against target_scope (default 20,000 for 4 members x 5,000).
    """
    destination = Path(destination)
    if destination.exists() and (destination / 'manifest.json').is_file():
        try:
            return load_input_manifest(destination)
        except Exception:
            pass

    destination.parent.mkdir(parents=True, exist_ok=True)

    combined_papers: dict[str, dict] = {}
    combined_refs: set[tuple[str, str]] = set()
    combined_refs_rows: list[dict] = []
    combined_bibtex: dict[tuple[str, str], dict] = {}
    combined_elements: dict[str, dict] = {}
    combined_hierarchy: list[dict] = []
    combined_readiness: dict[str, str] = {}
    lineage: dict[str, list[str]] = defaultdict(list)
    inventory_records: list[dict] = []
    account_conflicts: list[dict] = []

    with tempfile.TemporaryDirectory(prefix='.tmp_multi_merge_', dir=destination.parent) as tmp_dir:
        temp_dir = Path(tmp_dir)

        for s_idx, src in enumerate(sources):
            owner = src.get('owner', f'owner_{s_idx}')
            slot = src.get('account_slot', f'acc_{s_idx}')
            assigned_raw = src.get('assigned_count')
            assigned_count = int(assigned_raw) if assigned_raw and str(assigned_raw).isdigit() else 0
            m2_src = src.get('m2_source') or src.get('m2_archive_path')
            m1_src = src.get('m1_source') or src.get('m1_transport_path')

            m2_path = Path(m2_src) if m2_src else None
            m1_path = Path(m1_src) if m1_src else None

            if not m2_path or not m1_path or not m2_path.exists() or not m1_path.exists():
                inventory_records.append({
                    'owner': owner,
                    'account_slot': slot,
                    'status': 'AWAITING_SOURCE',
                    'assigned_count': assigned_count,
                    'received_count': 0,
                    'included_count': 0,
                    'excluded_count': 0,
                    'missing_count': assigned_count,
                    'm2_content_sha256': '',
                    'm1_content_sha256': '',
                    'reasons': 'Source archives not provided or inaccessible',
                })
                continue

            m2_hash = compute_content_sha256(m2_path) if m2_path.is_file() else compute_dir_content_sha256(m2_path)
            m1_hash = compute_content_sha256(m1_path) if m1_path.is_file() else compute_dir_content_sha256(m1_path)

            single_dest = temp_dir / f'acc_{owner}_{slot}'
            single_manifest = stage_m1_m2_snapshot(m2_path, m1_path, single_dest, pack_format=pack_format)

            single_papers = read_pack_table(single_dest, 'papers')
            single_refs = read_pack_table(single_dest, 'references')
            single_bib = read_pack_table(single_dest, 'bibtex')
            single_elems = read_pack_table(single_dest, 'elements')
            single_hier = read_pack_table(single_dest, 'hierarchy')

            src_label = f'{owner}/{slot}'

            # Check collisions and conflicts with existing publications
            for p in single_papers:
                pid = p['arxiv_id']
                if pid in combined_papers:
                    existing_p = combined_papers[pid]
                    # Check for conflicting metadata
                    if existing_p['title'] != p['title'] or existing_p['submission_date'] != p['submission_date']:
                        conflict = {
                            'arxiv_id': pid,
                            'source1': lineage[pid],
                            'source2': src_label,
                            'field': 'title/submission_date',
                            'val1': existing_p['title'],
                            'val2': p['title'],
                        }
                        account_conflicts.append(conflict)
                        raise ValueError(
                            f'Multi-source metadata conflict on publication {pid}: conflicting metadata between {lineage[pid]} and {src_label}'
                        )
                    lineage[pid].append(src_label)
                else:
                    combined_papers[pid] = p
                    lineage[pid].append(src_label)
                    combined_readiness[pid] = single_manifest['m1_readiness'].get(pid, 'READY')

            for r in single_refs:
                pair = (r['arxiv_id'], r['ref_arxiv_id'])
                if pair not in combined_refs:
                    combined_refs.add(pair)
                    combined_refs_rows.append(r)

            for b in single_bib:
                key = (b['arxiv_id'], b['citation_key'])
                if key in combined_bibtex:
                    existing_b = combined_bibtex[key]
                    if existing_b['title'] != b['title'] or existing_b['year'] != b['year']:
                        raise ValueError(
                            f'Multi-source bibtex entry conflict on {key}: between {lineage[b["arxiv_id"]]} and {src_label}'
                        )
                else:
                    combined_bibtex[key] = b

            for e in single_elems:
                eid = e['element_id']
                if eid not in combined_elements:
                    combined_elements[eid] = e

            combined_hierarchy.extend(single_hier)

            inventory_records.append({
                'owner': owner,
                'account_slot': slot,
                'status': 'VERIFIED',
                'assigned_count': assigned_count,
                'received_count': len(single_papers),
                'included_count': len(single_papers),
                'excluded_count': single_manifest.get('inventory', {}).get('excluded', 0),
                'missing_count': max(0, assigned_count - len(single_papers)),
                'm2_content_sha256': m2_hash,
                'm1_content_sha256': m1_hash,
                'reasons': 'Successfully verified and merged',
            })

        # Assemble staged pack
        staged_tables = {
            'papers': list(combined_papers.values()),
            'references': combined_refs_rows,
            'bibtex': list(combined_bibtex.values()),
            'elements': list(combined_elements.values()),
            'hierarchy': combined_hierarchy,
        }
        _validate_relations(staged_tables, combined_readiness)

        pack_tables_dir = temp_dir / 'merged_pack' / 'tables'
        pack_tables_dir.mkdir(parents=True, exist_ok=True)

        import pyarrow as pa
        import pyarrow.parquet as pq

        files = []
        for tbl_name, rows in staged_tables.items():
            schema = parquet_schema(tbl_name)
            table_arrow = pa.Table.from_pylist(rows, schema=schema)
            out_file = pack_tables_dir / f'{tbl_name}.parquet'
            pq.write_table(table_arrow, out_file, compression='snappy')
            content_bytes = out_file.read_bytes()
            computed_sha = hashlib.sha256(content_bytes).hexdigest()
            files.append({
                'path': f'tables/{tbl_name}.parquet',
                'table': tbl_name,
                'rows': len(rows),
                'computed_sha256': computed_sha,
                'source_sha256': None,
                'sha256': computed_sha,
            })

        # Save inventory.csv and inventory.json
        inv_csv_path = temp_dir / 'merged_pack' / 'inventory.csv'
        inv_fieldnames = [
            'owner', 'account_slot', 'status', 'assigned_count', 'received_count',
            'included_count', 'excluded_count', 'missing_count', 'm2_content_sha256',
            'm1_content_sha256', 'reasons',
        ]
        with inv_csv_path.open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=inv_fieldnames)
            writer.writeheader()
            for r in inventory_records:
                writer.writerow(r)

        inv_json_path = temp_dir / 'merged_pack' / 'inventory.json'
        inv_json_path.write_text(json.dumps(inventory_records, indent=2, ensure_ascii=False), encoding='utf-8')

        total_included = len(combined_papers)
        awaiting_count = sum(1 for r in inventory_records if r['status'] == 'AWAITING_SOURCE')
        scope_complete = (total_included >= target_scope) and (awaiting_count == 0)

        pack_manifest = {
            'contract_version': CONTRACT_VERSION,
            'pack_format': pack_format,
            'synthetic': False,
            'publication_count': total_included,
            'target_scope': target_scope,
            'corpus_scope_complete': scope_complete,
            'm1_readiness': combined_readiness,
            'inventory_summary': {
                'total_assigned': sum(r['assigned_count'] for r in inventory_records),
                'total_received': sum(r['received_count'] for r in inventory_records),
                'total_included': total_included,
                'total_missing': sum(r['missing_count'] for r in inventory_records),
                'accounts_total': len(sources),
                'accounts_verified': len(sources) - awaiting_count,
                'accounts_awaiting': awaiting_count,
            },
            'source_lineage': dict(lineage),
            'files': files,
            'created_at': datetime.now(timezone.utc).isoformat(),
        }
        pack_manifest['snapshot_id'] = _snapshot(pack_manifest)
        (temp_dir / 'merged_pack' / 'manifest.json').write_text(json.dumps(pack_manifest, indent=2), encoding='utf-8')

        # Atomic commit
        shutil.move(str(temp_dir / 'merged_pack'), str(destination))

    return load_input_manifest(destination)

