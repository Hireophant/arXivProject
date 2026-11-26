"""Export predictions and staging of the 6-table Hugging Face submission dataset."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
from contextlib import closing
import csv
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import time
from typing import Any

from .contracts import (
    CONTRACT_VERSION,
    PredictionRow,
    TABLE_SPECS,
    normalize_arxiv_id,
    parquet_schema,
    validate_records,
)
from .splitting import _selection_hash, load_selection, validate_selection
from .labelling import validate_labels
from .inputs import _safe_file, _snapshot, compute_content_sha256

LOGGER = logging.getLogger(__name__)

PREDICTION_COLUMNS = (
    'arxiv_id', 'citation_key', 'partition', 'groundtruth_arxiv_id',
    'cand_1', 'cand_2', 'cand_3', 'cand_4', 'cand_5',
)

TABLE_PRIMARY_KEYS = {
    'papers': ('arxiv_id',),
    'references': ('arxiv_id', 'ref_arxiv_id'),
    'elements': ('element_id',),
    'hierarchy': ('arxiv_id', 'version', 'element_id', 'parent_id'),
    'bibtex': ('arxiv_id', 'citation_key'),
    'predictions': ('arxiv_id', 'citation_key'),
}

SUPPORTED_SOURCE_PACK_FORMATS = ('m3-contract-1.0', 'm2-published-tables-2.0')


def _sha256(path: Path) -> str:
    return compute_content_sha256(path)


def _rows_sha256(rows: Sequence[dict]) -> str:
    return hashlib.sha256(json.dumps(list(rows), ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode('utf-8')).hexdigest()


def validate_source_pack_manifest(
    source_manifest: dict | None,
    inventory_snapshot_id: str | None = None,
) -> list[str]:
    """Validate source manifest format, structure, and cryptographic snapshot digest.

    Supported formats:
    - M3 Exchange Pack: contract_version == 'm3-contract-1.0', pack_format in ('m3-parquet-pack-1.0', 'm3-jsonl-pack-1.0')
    - M2 Published Tables: schema_version == 'm2-published-tables-2.0'
    """
    if source_manifest is None or not isinstance(source_manifest, dict):
        return ['PROVENANCE_PENDING: verified source manifest is required for production']
    errors = []

    contract_ver = source_manifest.get('contract_version')
    schema_ver = source_manifest.get('schema_version')
    required_source_tables = {'papers', 'references', 'elements', 'hierarchy', 'bibtex'}

    if contract_ver == CONTRACT_VERSION:
        pack_format = source_manifest.get('pack_format')
        if pack_format not in ('m3-parquet-pack-1.0', 'm3-jsonl-pack-1.0'):
            errors.append(f'PROVENANCE_PENDING: unsupported M3 pack_format: {pack_format}')
        if type(source_manifest.get('synthetic')) is not bool:
            errors.append('PROVENANCE_PENDING: M3 pack manifest missing or non-boolean synthetic flag')

        pub_count = source_manifest.get('publication_count')
        m1_readiness = source_manifest.get('m1_readiness')
        if pub_count is None or not isinstance(pub_count, int):
            errors.append('PROVENANCE_PENDING: M3 pack manifest missing integer publication_count')
        if m1_readiness is None or not isinstance(m1_readiness, dict):
            errors.append('PROVENANCE_PENDING: M3 pack manifest missing m1_readiness dictionary')
        elif isinstance(pub_count, int) and pub_count != len(m1_readiness):
            errors.append(
                f'PROVENANCE_PENDING: M3 pack publication_count ({pub_count}) does not match len(m1_readiness) ({len(m1_readiness)})'
            )

        files = source_manifest.get('files')
        if not isinstance(files, list) or not files:
            errors.append('PROVENANCE_PENDING: M3 pack manifest must contain non-empty files list')
        else:
            seen_tables = set()
            for idx, f in enumerate(files):
                if not isinstance(f, dict):
                    errors.append(f'PROVENANCE_PENDING: file entry {idx} in manifest must be a dict')
                    continue
                for req_key in ('path', 'table', 'rows', 'sha256'):
                    if req_key not in f:
                        errors.append(f'PROVENANCE_PENDING: file entry {idx} missing required key {req_key}')
                if not isinstance(f.get('rows'), int) or f['rows'] < 0:
                    errors.append(f'PROVENANCE_PENDING: file entry {idx} rows must be a non-negative integer')
                if not isinstance(f.get('sha256'), str) or len(f['sha256']) != 64:
                    errors.append(f'PROVENANCE_PENDING: file entry {idx} sha256 must be a 64-character hex string')
                tbl = f.get('table') or (f.get('path', '').split('/')[1] if f.get('path', '').startswith('tables/') else f.get('path', '').split('/')[0])
                if tbl:
                    seen_tables.add(tbl)
            missing_tables = required_source_tables - seen_tables
            if missing_tables:
                errors.append(f'PROVENANCE_PENDING: M3 pack manifest missing required tables: {sorted(missing_tables)}')

        expected_snap = _snapshot(source_manifest)
        src_snap = source_manifest.get('snapshot_id')
        if not src_snap or not isinstance(src_snap, str) or len(src_snap) != 64:
            errors.append('PROVENANCE_PENDING: source manifest missing valid 64-character snapshot_id')
        elif src_snap != expected_snap:
            errors.append('PROVENANCE_PENDING: source manifest snapshot digest mismatch (self-assigned snapshot_id rejected)')
        elif inventory_snapshot_id and src_snap != inventory_snapshot_id:
            errors.append('PROVENANCE_PENDING: source manifest snapshot_id does not match inventory manifest')

    elif schema_ver == 'm2-published-tables-2.0':
        tables = source_manifest.get('tables')
        if not isinstance(tables, dict) or not tables:
            errors.append('PROVENANCE_PENDING: M2 manifest must contain non-empty tables dictionary')
        else:
            missing_tables = required_source_tables - set(tables.keys())
            if missing_tables:
                errors.append(f'PROVENANCE_PENDING: M2 manifest missing required tables: {sorted(missing_tables)}')
            for t_name, t_meta in tables.items():
                if not isinstance(t_meta, dict) or 'rows' not in t_meta or not isinstance(t_meta['rows'], int):
                    errors.append(f'PROVENANCE_PENDING: M2 manifest table {t_name} missing integer rows metadata')

        files = source_manifest.get('files')
        if not isinstance(files, list) or not files:
            errors.append('PROVENANCE_PENDING: M2 manifest must contain non-empty files inventory with shard hashes and row counts')
        else:
            seen_tables = set()
            file_rows_by_table: dict[str, int] = defaultdict(int)
            for idx, f in enumerate(files):
                if not isinstance(f, dict):
                    errors.append(f'PROVENANCE_PENDING: file entry {idx} in manifest must be a dict')
                    continue
                for req_key in ('path', 'rows', 'sha256'):
                    if req_key not in f:
                        errors.append(f'PROVENANCE_PENDING: file entry {idx} missing required key {req_key}')
                if not isinstance(f.get('rows'), int) or f['rows'] < 0:
                    errors.append(f'PROVENANCE_PENDING: file entry {idx} rows must be a non-negative integer')
                if not isinstance(f.get('sha256'), str) or len(f['sha256']) != 64:
                    errors.append(f'PROVENANCE_PENDING: file entry {idx} sha256 must be a 64-character hex string')
                tbl = f.get('table') or (f.get('path', '').split('/')[1] if f.get('path', '').startswith('tables/') else f.get('path', '').split('/')[0])
                if tbl:
                    seen_tables.add(tbl)
                    if isinstance(f.get('rows'), int):
                        file_rows_by_table[tbl] += f['rows']
            missing_tables = required_source_tables - seen_tables
            if missing_tables:
                errors.append(f'PROVENANCE_PENDING: M2 manifest missing required tables in files inventory: {sorted(missing_tables)}')
            if isinstance(tables, dict):
                for tbl in required_source_tables & set(tables.keys()):
                    expected_rows = tables[tbl].get('rows')
                    if isinstance(expected_rows, int) and tbl in file_rows_by_table:
                        if file_rows_by_table[tbl] != expected_rows:
                            errors.append(
                                f'PROVENANCE_PENDING: M2 manifest table {tbl} rows mismatch: tables specifies {expected_rows}, files sum to {file_rows_by_table[tbl]}'
                            )

        src_snap = source_manifest.get('snapshot_id')
        if not src_snap or not isinstance(src_snap, str) or len(src_snap) != 64:
            errors.append('PROVENANCE_PENDING: source manifest missing valid 64-character snapshot_id')
        elif inventory_snapshot_id and src_snap != inventory_snapshot_id:
            errors.append('PROVENANCE_PENDING: source manifest snapshot_id does not match inventory manifest')
    else:
        errors.append(
            'PROVENANCE_PENDING: unsupported source manifest format; must be M3 (m3-contract-1.0) or M2 (m2-published-tables-2.0)'
        )
    return errors


def _validate_release_provenance(
    inventory_manifest: dict | None,
    *,
    paper_ids: set[str],
    selection: Sequence[dict] | None,
    labels_sha256: str | None,
    predictions_sha256: str | None,
    selection_sha256: str | None,
    source_manifest: dict | None = None,
    inventory_path: Path | None = None,
) -> list[str]:
    """Return production blockers; a pilot intentionally has no release provenance."""
    if not isinstance(inventory_manifest, dict):
        return ['PROVENANCE_PENDING: inventory manifest is required for production']
    errors = []
    required = ('snapshot_id', 'selection_hash', 'labels_sha256', 'predictions_sha256')
    missing = [key for key in required if not isinstance(inventory_manifest.get(key), str)
               or len(inventory_manifest[key]) != 64]
    if missing:
        errors.append(f'PROVENANCE_PENDING: manifest missing valid {missing}')

    if inventory_path is None or not Path(inventory_path).is_file():
        errors.append('INVENTORY_PENDING: verified inventory CSV is required for production')
    else:
        inv_path = Path(inventory_path)
        actual_inv_hash = _sha256(inv_path)
        if not inventory_manifest.get('inventory_sha256') or inventory_manifest.get('inventory_sha256') != actual_inv_hash:
            errors.append('INVENTORY_PENDING: inventory CSV hash does not match manifest')
        else:
            try:
                with inv_path.open('r', encoding='utf-8-sig', newline='') as source:
                    rows = list(csv.DictReader(source))
                inventory_ids = {normalize_arxiv_id(row['arxiv_id']) for row in rows}
                accounts = {(row['owner'], row['account']) for row in rows if 'owner' in row and 'account' in row}
                if not accounts:
                    accounts = {row['account'] for row in rows if 'account' in row}
            except (KeyError, TypeError, ValueError, csv.Error):
                errors.append('INVENTORY_PENDING: inventory CSV must contain valid owner, account, arxiv_id values')
            else:
                if len(rows) != 20000 or len(inventory_ids) != 20000 or len(accounts) != 12:
                    errors.append('INVENTORY_PENDING: inventory_rows must contain exactly 20000 unique papers across 12 accounts')
                if inventory_ids != paper_ids:
                    errors.append('INVENTORY_PENDING: staged papers differ from inventory account membership')

    errors.extend(validate_source_pack_manifest(
        source_manifest,
        inventory_manifest.get('snapshot_id') if inventory_manifest else None,
    ))

    if selection is None:
        errors.append('PROVENANCE_PENDING: explicit selection is required for production')
    elif inventory_manifest.get('selection_hash') != selection_sha256:
        errors.append('PROVENANCE_PENDING: selection hash does not match manifest')
    if inventory_manifest.get('labels_sha256') != labels_sha256:
        errors.append('PROVENANCE_PENDING: labels hash does not match manifest')
    if inventory_manifest.get('predictions_sha256') != predictions_sha256:
        errors.append('PROVENANCE_PENDING: predictions hash does not match manifest')
    return errors


def check_parquet_schema(actual_schema: Any, expected_schema: Any, table_name: str, shard_name: str = '') -> None:
    """Validate exact PyArrow schema, data types, column order, and nullability."""
    if actual_schema.equals(expected_schema, check_metadata=False):
        return
    actual_names = actual_schema.names
    expected_names = expected_schema.names
    if actual_names != expected_names:
        missing = [c for c in expected_names if c not in actual_names]
        extra = [c for c in actual_names if c not in expected_names]
        if missing or extra:
            raise ValueError(f'{table_name} schema mismatch in {shard_name}: missing {missing}, extra {extra}')
        raise ValueError(
            f'{table_name} schema column order mismatch in {shard_name}: expected {expected_names}, got {actual_names}'
        )
    for name in expected_names:
        f_act = actual_schema.field(name)
        f_exp = expected_schema.field(name)
        if f_act.type != f_exp.type:
            raise ValueError(
                f'{table_name}.{name} type mismatch in {shard_name}: expected {f_exp.type}, got {f_act.type}'
            )
        if f_act.nullable != f_exp.nullable:
            raise ValueError(
                f'{table_name}.{name} nullability mismatch in {shard_name}: expected nullable={f_exp.nullable}, got {f_act.nullable}'
            )
    raise ValueError(f'{table_name} schema mismatch in {shard_name}')


def export_predictions(
    rows: Sequence[PredictionRow],
    destination: Path,
    *,
    candidate_pool: set[tuple[str, str]] | None = None,
) -> Path:
    """Export prediction rows to a validated Parquet table.

    Enforces:
    - Exact 9 columns and types specified in the contract.
    - Canonical arxiv_id and unique entry keys.
    - Candidates from the same publication candidate pool (if pool provided).
    - No candidate duplicates, max 5, no gaps.
    - Atomic write and read-back verification.
    """
    rows_list = list(rows)
    validate_records('predictions', rows_list)

    seen_keys = set()
    for row in rows_list:
        key = (row['arxiv_id'], row['citation_key'])
        if key in seen_keys:
            raise ValueError(f'Duplicate prediction entry key: {key}')
        seen_keys.add(key)

        pid = row['arxiv_id']
        cands = [row[f'cand_{i}'] for i in range(1, 6)]
        non_null_cands = [c for c in cands if c is not None]

        if len(non_null_cands) != len(set(non_null_cands)):
            raise ValueError(f'Duplicate candidate in top 5 for {key}: {non_null_cands}')

        # Gap detection
        seen_null = False
        for c in cands:
            if c is None:
                seen_null = True
            elif seen_null:
                raise ValueError(f'Gap in top-5 candidate rankings for {key}')

        if candidate_pool is not None:
            for c in non_null_cands:
                if (pid, c) not in candidate_pool:
                    raise ValueError(f'Candidate {c!r} is outside publication candidate pool for {key}')
            gt = row.get('groundtruth_arxiv_id')
            if gt is not None and (pid, gt) not in candidate_pool:
                raise ValueError(f'Groundtruth {gt!r} is outside publication candidate pool for {key}')

    destination = Path(destination)
    if destination.is_dir() or destination.suffix != '.parquet':
        target_file = destination / 'predictions.parquet'
    else:
        target_file = destination

    target_file.parent.mkdir(parents=True, exist_ok=True)

    import io
    import time
    import pyarrow as pa
    import pyarrow.parquet as pq

    schema = parquet_schema('predictions')
    table = pa.Table.from_pylist(rows_list, schema=schema)

    # Serialize to buffer
    buf = io.BytesIO()
    pq.write_table(table, buf, compression='snappy')
    data_bytes = buf.getvalue()

    # Read-back verification in memory
    read_back = pq.read_table(io.BytesIO(data_bytes))
    if read_back.num_rows != len(rows_list):
        raise ValueError(f'Read-back row count mismatch: expected {len(rows_list)}, got {read_back.num_rows}')
    if read_back.schema != schema:
        raise ValueError(f'Read-back schema mismatch: expected {schema}, got {read_back.schema}')
    restored_rows = read_back.to_pylist()
    validate_records('predictions', restored_rows)

    # Atomic write to disk
    tmp_path = target_file.parent / f'.tmp_{target_file.stem}_{int(time.time() * 1000)}.parquet'
    try:
        tmp_path.write_bytes(data_bytes)
        if target_file.exists():
            target_file.unlink()
        tmp_path.replace(target_file)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    return target_file


def verify_submission_dataset(
    data_dir: Path,
    *,
    selection: Sequence[dict] | None = None,
    manual_entries: Sequence[dict] | None = None,
    labels: Sequence[dict] | None = None,
    labels_path: Path | None = None,
    allow_missing_source_tables: bool = False,
    allow_pilot: bool = False,
    expected_corpus_scope: int | None = None,
    inventory_manifest: dict | None = None,
    labels_sha256: str | None = None,
    selection_sha256: str | None = None,
    predictions_sha256: str | None = None,
    source_manifest: dict | None = None,
    inventory_path: Path | None = None,
    source_snapshot_dir: Path | None = None,
    check_source_readiness: bool = False,
    predict_all_selected_entries: bool = False,
) -> dict:
    """Verify 6-table submission dataset integrity across all shards.

    Enforces:
    - Exact PyArrow schema, types, nullability on all shards (including empty tables).
    - Primary key uniqueness across all shards per table.
    - Row-level record validation (canonical IDs, partition, top-5 ranking rules).
    - Cross-table Foreign Keys (references, elements, hierarchy, bibtex, predictions).
    - Predictions coverage:
      * Exactly one row for each entry of selected publications (none missing, none extra).
      * No predictions for publications outside selection.
      * Predictions partition matches selection.
      * Top-5 candidates and groundtruth from publication's reference pool.
      * Verified-empty publications (0 references) have top-5 all null.
    - Separate gates: schema_valid, foreign_keys_valid, predictions_coverage_valid,
      corpus_scope_complete, quota_valid, final_acceptance, blockers.
    """
    import pyarrow.parquet as pq

    data_dir = Path(data_dir)
    tables_to_check = ('papers', 'references', 'elements', 'hierarchy', 'bibtex', 'predictions')

    # 0. Labels loading and parity check
    file_labels = None
    file_labels_sha256 = None
    if labels_path is not None:
        lpath = Path(labels_path)
        if not lpath.is_file():
            raise FileNotFoundError(f'Labels file not found: {lpath}')
        if lpath.suffix == '.parquet':
            file_labels = pq.read_table(lpath).to_pylist()
        elif lpath.suffix in ('.jsonl', '.txt'):
            file_labels = [json.loads(line) for line in lpath.read_text('utf-8').splitlines() if line.strip()]
        else:
            raise ValueError(f'Unsupported labels format: {lpath}')
        file_labels_sha256 = _sha256(lpath)

    labels_parity_error = False
    if labels_path is not None:
        active_labels = file_labels
        if labels is not None and _rows_sha256(labels) != _rows_sha256(file_labels):
            labels_parity_error = True
    elif labels is not None:
        active_labels = list(labels)
    else:
        active_labels = None

    table_rows = {}
    table_hashes = {}
    table_shards = {}
    paper_ids = set()
    reference_publications = set()
    retained_publications = None
    if selection is not None:
        retained_publications = {normalize_arxiv_id(row['arxiv_id']) for row in selection}
        retained_publications.update(row['arxiv_id'] for row in active_labels or ())
    readiness = source_manifest['m1_readiness'] if check_source_readiness else None
    if readiness is not None:
        if any(status not in ('READY', 'READY_EMPTY', 'MISSING_M1') for status in readiness.values()):
            raise ValueError('Invalid m1_readiness status')
        if any(normalize_arxiv_id(pid) != pid for pid in readiness):
            raise ValueError('Readiness requires canonical publication IDs')

    # The document tables can contain millions of elements and long TeX strings.
    # Keep their primary keys on local disk, and release each batch after validation.
    with tempfile.TemporaryDirectory(prefix='.m3-keys-', dir=data_dir.parent) as tmp, \
            closing(sqlite3.connect(Path(tmp) / 'keys.sqlite')) as keys:
        keys.executescript("""
            PRAGMA journal_mode = OFF;
            CREATE TABLE elements (id TEXT PRIMARY KEY) WITHOUT ROWID;
            CREATE TABLE hierarchy (
                paper TEXT, version TEXT, element TEXT, parent TEXT,
                PRIMARY KEY (paper, version, element, parent)
            ) WITHOUT ROWID;
            CREATE TEMP TABLE batch_element_ids (id TEXT PRIMARY KEY) WITHOUT ROWID;
        """)
        has_elements = False
        for table_name in tables_to_check:
            LOGGER.info('Checking staged table %s', table_name)
            shards = sorted((data_dir / table_name).glob('*.parquet'))
            if not shards and not allow_missing_source_tables:
                raise FileNotFoundError(f'Missing parquet shards for table: {table_name}')
            document_table = table_name in ('elements', 'hierarchy')
            rows = []
            seen_keys = set()
            pk_cols = TABLE_PRIMARY_KEYS[table_name]
            table_hashes[table_name] = []
            table_shards[table_name] = {}
            for shard in shards:
                shard_hash = _sha256(shard)
                with pq.ParquetFile(shard) as parquet:
                    table_hashes[table_name].append(shard_hash)
                    table_shards[table_name][shard.name] = (parquet.metadata.num_rows, shard_hash)
                    check_parquet_schema(parquet.schema_arrow, parquet_schema(table_name), table_name, shard.name)
                    for batch in parquet.iter_batches(batch_size=4096, use_threads=False):
                        batch_rows = batch.to_pylist()
                        validate_records(table_name, batch_rows)
                        for row in batch_rows:
                            pid = row['arxiv_id']
                            if readiness is not None and table_name != 'predictions' and pid not in readiness:
                                raise ValueError(f'{table_name}: publication missing from readiness registry')
                            if paper_ids and table_name not in ('papers', 'predictions') and pid not in paper_ids:
                                raise ValueError(f'Foreign key violation: {table_name} publication {pid} not found in papers table')
                        if table_name == 'elements':
                            try:
                                keys.executemany('INSERT INTO elements VALUES (?)',
                                                 ((row['element_id'],) for row in batch_rows))
                            except sqlite3.IntegrityError as exc:
                                raise ValueError('Duplicate primary key across shards in table elements') from exc
                            has_elements |= bool(batch_rows)
                        elif table_name == 'hierarchy' and has_elements:
                            keys.execute('DELETE FROM batch_element_ids')
                            keys.executemany('INSERT OR IGNORE INTO batch_element_ids VALUES (?)',
                                             ((row['element_id'],) for row in batch_rows))
                            missing = keys.execute("""
                                SELECT batch.id FROM batch_element_ids AS batch
                                LEFT JOIN elements USING (id) WHERE elements.id IS NULL LIMIT 1
                            """).fetchone()
                            if missing:
                                raise ValueError(f'Foreign key violation: hierarchy element_id {missing[0]} not found in elements table')
                        if table_name == 'hierarchy':
                            try:
                                keys.executemany('INSERT INTO hierarchy VALUES (?, ?, ?, ?)', (
                                    (r['arxiv_id'], str(r['version']), r['element_id'], r['parent_id'])
                                    for r in batch_rows
                                ))
                            except sqlite3.IntegrityError as exc:
                                raise ValueError('Duplicate primary key across shards in table hierarchy') from exc
                        elif not document_table:
                            for row in batch_rows:
                                pk = tuple(row[k] for k in pk_cols)
                                if pk in seen_keys:
                                    raise ValueError(f'Duplicate primary key across shards in table {table_name}: {pk}')
                                seen_keys.add(pk)
                            if table_name == 'references':
                                reference_publications.update(row['arxiv_id'] for row in batch_rows)
                            if retained_publications is not None and table_name in ('references', 'bibtex'):
                                rows.extend(row for row in batch_rows if row['arxiv_id'] in retained_publications)
                            else:
                                rows.extend(batch_rows)
            if table_name == 'papers':
                paper_ids = {row['arxiv_id'] for row in rows}
            if not document_table:
                table_rows[table_name] = rows
        keys.commit()

    ref_pairs = {(r['arxiv_id'], r['ref_arxiv_id']) for r in table_rows['references']}
    if readiness is not None:
        for publication, status in readiness.items():
            if (publication in reference_publications) != (status == 'READY'):
                raise ValueError(f'{publication}: {status} disagrees with the reference candidate count')
    bibtex_entries_by_pub = defaultdict(set)
    for r in table_rows['bibtex']:
        bibtex_entries_by_pub[r['arxiv_id']].add(r['citation_key'])

    # 5. Predictions FK and candidate pool
    pred_rows = table_rows.get('predictions', [])
    pred_by_pub = defaultdict(list)
    for r in pred_rows:
        pid = r['arxiv_id']
        ckey = r['citation_key']
        gt = r.get('groundtruth_arxiv_id')
        cands = [r[f'cand_{i}'] for i in range(1, 6) if r.get(f'cand_{i}') is not None]

        if paper_ids and pid not in paper_ids:
            raise ValueError(f'Foreign key violation: prediction publication {pid} not found in papers table')
        if bibtex_entries_by_pub and ckey not in bibtex_entries_by_pub.get(pid, set()):
            raise ValueError(f'Foreign key violation: prediction entry ({pid}, {ckey}) not found in bibtex table')
        if gt is not None and (pid, gt) not in ref_pairs:
            raise ValueError(f'Foreign key violation: ground truth {gt} not found in references for {pid}')
        for c in cands:
            if (pid, c) not in ref_pairs:
                raise ValueError(f'Foreign key violation: candidate {c} not found in references for {pid}')

        # Verified empty publication: paper with 0 references in references table must have top 5 all null
        if pid in paper_ids and pid not in reference_publications and cands:
            raise ValueError(
                f'Candidate pool violation: publication {pid} has 0 references, but prediction has candidates {cands}'
            )

        pred_by_pub[pid].append(r)

    # 5b. Labels validation against Foreign Keys and Candidate Pool (if provided)
    label_by_key = {}
    label_keys_by_pub = defaultdict(set)
    if active_labels is not None:
        validate_labels(active_labels, table_rows.get('bibtex', []), table_rows.get('references', []))
        for l in active_labels:
            l_pid = normalize_arxiv_id(l['arxiv_id'])
            l_key = l['citation_key']
            if paper_ids and l_pid not in paper_ids:
                raise ValueError(f'Foreign key violation: label publication {l_pid} not found in papers table')
            label_by_key[l_pid, l_key] = l
            label_keys_by_pub[l_pid].add(l_key)

    # 6. Predictions Coverage Validation
    predictions_coverage_valid = True
    coverage_issues = []

    if selection is not None:
        selected_pubs = {normalize_arxiv_id(p['arxiv_id']): p['partition'] for p in selection}
        pred_pubs = set(pred_by_pub.keys())
        extra_pubs = pred_pubs - set(selected_pubs.keys())
        if extra_pubs:
            raise ValueError(
                f'Prediction coverage violation: predictions contain publications outside selection: {sorted(extra_pubs)[:5]}'
            )
        extra_label_pubs = set(label_keys_by_pub) - set(selected_pubs)
        if extra_label_pubs:
            raise ValueError(
                f'Label coverage violation: labels contain publications outside selection: {sorted(extra_label_pubs)[:5]}'
            )

        for pid, sel_part in selected_pubs.items():
            if paper_ids and pid not in paper_ids:
                raise ValueError(f'Selected publication {pid} not found in papers table')
            expected_keys = (label_keys_by_pub.get(pid, set()) if active_labels is not None and not predict_all_selected_entries
                             else bibtex_entries_by_pub.get(pid, set()))
            actual_rows = pred_by_pub.get(pid, [])
            actual_keys = {r['citation_key'] for r in actual_rows}

            if len(actual_rows) != len(actual_keys):
                raise ValueError(f'Duplicate prediction rows for publication {pid}')

            if actual_keys != expected_keys:
                missing = expected_keys - actual_keys
                extra = actual_keys - expected_keys
                if extra and active_labels is not None and not predict_all_selected_entries:
                    raise ValueError(
                        f'Prediction coverage violation: prediction {(pid, sorted(extra)[0])} missing label'
                    )
                msg = f'Publication {pid}: expected {len(expected_keys)} entries, got {len(actual_keys)}'
                coverage_issues.append(msg)
                predictions_coverage_valid = False
                if not allow_missing_source_tables:
                    raise ValueError(
                        f'Incomplete predictions for selected publication {pid}: missing {len(missing)} entries: {sorted(missing)[:5]}'
                    )

            for r in actual_rows:
                if r['partition'] != sel_part:
                    raise ValueError(
                        f'Partition mismatch for publication {pid}, entry {r["citation_key"]}: expected {sel_part}, got {r["partition"]}'
                    )
                label = label_by_key.get((pid, r['citation_key']))
                if active_labels is not None and label is None:
                    if not predict_all_selected_entries:
                        raise ValueError(f'Prediction coverage violation: prediction {(pid, r["citation_key"])} missing label')
                    if r['groundtruth_arxiv_id'] is not None:
                        raise ValueError(f'Unlabelled prediction {(pid, r["citation_key"])} must have null ground truth')
                if label is not None and r['groundtruth_arxiv_id'] != label['groundtruth_arxiv_id']:
                    raise ValueError(f'Prediction ground truth differs from label for {(pid, r["citation_key"])}')
    else:
        # No explicit selection provided: each publication in predictions must have complete entries
        for pid, actual_rows in pred_by_pub.items():
            expected_keys = (label_keys_by_pub.get(pid, set()) if active_labels is not None and not predict_all_selected_entries
                             else bibtex_entries_by_pub.get(pid, set()))
            actual_keys = {r['citation_key'] for r in actual_rows}
            if actual_keys != expected_keys:
                missing = expected_keys - actual_keys
                extra = actual_keys - expected_keys
                if extra and active_labels is not None and not predict_all_selected_entries:
                    raise ValueError(
                        f'Prediction coverage violation: prediction {(pid, sorted(extra)[0])} missing label'
                    )
                msg = f'Publication {pid}: expected {len(expected_keys)} entries, got {len(actual_keys)}'
                coverage_issues.append(msg)
                predictions_coverage_valid = False
                if not allow_missing_source_tables:
                    raise ValueError(
                        f'Incomplete predictions for publication {pid}: missing {len(missing)} entries: {sorted(missing)[:5]}'
                    )

    # 7. Multi-gate acceptance separation
    target_scope = expected_corpus_scope or 20000
    paper_count = len(paper_ids)
    corpus_scope_complete = (paper_count >= target_scope) and (not allow_missing_source_tables)

    quota_valid = False
    quota_error = None
    if selection is not None and not allow_pilot and corpus_scope_complete:
        if active_labels is None or len(active_labels) == 0:
            quota_valid = False
            quota_error = 'labels missing or empty for production quota validation'
        else:
            try:
                validate_selection(
                    list(selection),
                    list(active_labels),
                    corpus_count=target_scope,
                    allow_pilot=False,
                    registry=paper_ids,
                    entries=table_rows.get('bibtex', []),
                )
                quota_valid = True
            except Exception as e:
                quota_valid = False
                quota_error = str(e)

    blockers = []
    if allow_missing_source_tables:
        blockers.append('PILOT_MODE: allow_missing_source_tables=True')
    if allow_pilot:
        blockers.append('PILOT_MODE: allow_pilot=True (pilot development execution, not final evaluation)')
    if not corpus_scope_complete:
        blockers.append(
            f'FULL_CORPUS_PENDING: corpus contains {paper_count} publications; required {target_scope} (12 accounts)'
        )
    if not quota_valid:
        msg = 'QUOTA_PENDING: production quotas not met (manual >= 20 pubs, >= 400 entries; automatic >= 1998 pubs; valid/test 4+4)'
        if quota_error:
            msg += f': {quota_error}'
        blockers.append(msg)
    if coverage_issues:
        blockers.extend([f'COVERAGE_PENDING: {issue}' for issue in coverage_issues[:5]])

    pred_hashes = table_hashes.get('predictions', [])
    if len(pred_hashes) == 1:
        actual_pred_hash = pred_hashes[0]
    elif len(pred_hashes) > 1:
        actual_pred_hash = hashlib.sha256(''.join(pred_hashes).encode('ascii')).hexdigest()
    else:
        actual_pred_hash = None

    actual_selection_hash = _selection_hash(list(selection), list(manual_entries) if manual_entries else None) if selection is not None else None
    actual_labels_sha256 = None
    if labels_path is not None:
        actual_labels_sha256 = file_labels_sha256
    elif labels is not None:
        actual_labels_sha256 = _rows_sha256(labels)

    if labels_parity_error:
        blockers.append('PROVENANCE_PENDING: in-memory labels object differs from verified labels_path file content')

    if not allow_pilot:
        if labels_sha256 is not None and labels_sha256 != actual_labels_sha256:
            blockers.append('PROVENANCE_PENDING: supplied labels hash does not match label content')
        if selection_sha256 is not None and selection_sha256 != actual_selection_hash:
            blockers.append('PROVENANCE_PENDING: supplied selection hash does not match selection content')
        if predictions_sha256 is not None and predictions_sha256 != actual_pred_hash:
            blockers.append('PROVENANCE_PENDING: supplied predictions hash does not match predictions shard bytes')

        if source_manifest is not None:
            source_errors = validate_source_pack_manifest(
                source_manifest,
                inventory_manifest.get('snapshot_id') if inventory_manifest else None,
            )
            blockers.extend(source_errors)

            files = source_manifest.get('files')
            if isinstance(files, list):
                source_files_by_table = defaultdict(list)
                for f in files:
                    if isinstance(f, dict):
                        tbl = f.get('table') or (f.get('path', '').split('/')[1] if f.get('path', '').startswith('tables/') else f.get('path', '').split('/')[0])
                        if tbl:
                            source_files_by_table[tbl].append(f)
                for tbl_name, shards in table_shards.items():
                    if tbl_name == 'predictions':
                        continue
                    if tbl_name not in source_files_by_table and not allow_missing_source_tables:
                        blockers.append(f'PROVENANCE_PENDING: source manifest missing files for table {tbl_name}')
                    elif tbl_name in source_files_by_table:
                        flist = source_files_by_table[tbl_name]
                        exp_rows = sum(f.get('rows', 0) for f in flist if isinstance(f.get('rows'), int))
                        staged_rows = sum(count for count, _ in shards.values())
                        if exp_rows != staged_rows:
                            blockers.append(
                                f'PROVENANCE_PENDING: staged table {tbl_name} row count ({staged_rows}) '
                                f'differs from source manifest ({exp_rows})'
                            )
                        expected_shards = {}
                        jsonl_files = []
                        for f in flist:
                            source_path = f.get('path')
                            if not isinstance(source_path, str):
                                blockers.append(f'PROVENANCE_PENDING: invalid shard path for {tbl_name}')
                                continue
                            if source_path.endswith('.jsonl'):
                                jsonl_files.append(f)
                                continue
                            if not source_path.endswith('.parquet'):
                                blockers.append(f'PROVENANCE_PENDING: unsupported shard path {source_path}')
                                continue
                            name = Path(source_path).name
                            if name == f'{tbl_name}.parquet':
                                name = 'part-00000.parquet'
                            if name in expected_shards:
                                blockers.append(f'PROVENANCE_PENDING: duplicate source shard {tbl_name}/{name}')
                            expected_shards[name] = f

                        actual_shards = table_shards[tbl_name]
                        if jsonl_files:
                            if expected_shards or len(jsonl_files) != 1 or set(actual_shards) != {'part-00000.parquet'}:
                                blockers.append(f'PROVENANCE_PENDING: staged {tbl_name} shards differ from source manifest')
                            elif source_snapshot_dir is None:
                                blockers.append(f'PROVENANCE_PENDING: source JSONL shard for {tbl_name} needs source_snapshot_dir')
                            else:
                                source_file = _safe_file(Path(source_snapshot_dir), jsonl_files[0]['path'])
                                if not source_file.is_file() or _sha256(source_file) != jsonl_files[0].get('sha256'):
                                    blockers.append(f'PROVENANCE_PENDING: source JSONL shard hash differs for {tbl_name}')
                                else:
                                    import pyarrow as pa
                                    source_rows = [json.loads(line) for line in source_file.read_text('utf-8').splitlines() if line.strip()]
                                    converted = pa.Table.from_pylist(source_rows, schema=parquet_schema(tbl_name)).to_pylist()
                                    staged_data = pq.read_table(data_dir / tbl_name / 'part-00000.parquet').to_pylist()
                                    if len(source_rows) != jsonl_files[0].get('rows') or converted != staged_data:
                                        blockers.append(f'PROVENANCE_PENDING: staged {tbl_name} rows differ from source JSONL shard')
                        elif set(expected_shards) != set(actual_shards):
                            blockers.append(f'PROVENANCE_PENDING: staged {tbl_name} shard paths differ from source manifest')
                        else:
                            for name, f in expected_shards.items():
                                if actual_shards[name] != (f.get('rows'), f.get('sha256')):
                                    blockers.append(f'PROVENANCE_PENDING: staged {tbl_name}/{name} shard rows or sha256 differ from source manifest')

        blockers.extend(_validate_release_provenance(
            inventory_manifest, paper_ids=paper_ids, selection=selection,
            labels_sha256=actual_labels_sha256, predictions_sha256=actual_pred_hash,
            selection_sha256=actual_selection_hash,
            source_manifest=source_manifest, inventory_path=inventory_path,
        ))

    final_acceptance = bool(
        not allow_missing_source_tables
        and not allow_pilot
        and predictions_coverage_valid
        and corpus_scope_complete
        and quota_valid
        and len(blockers) == 0
    )

    status = 'READY' if final_acceptance else ('PILOT_PREVIEW' if (allow_missing_source_tables or allow_pilot) else 'BLOCKED')

    return {
        'pilot_preview': bool(allow_missing_source_tables or allow_pilot),
        'schema_valid': True,
        'foreign_keys_valid': True,
        'predictions_coverage_valid': predictions_coverage_valid,
        'corpus_scope_complete': corpus_scope_complete,
        'quota_valid': quota_valid,
        'final_acceptance': final_acceptance,
        'status': status,
        'blockers': blockers,
        'provenance': {
            'snapshot_id': source_manifest.get('snapshot_id') if source_manifest else (inventory_manifest.get('snapshot_id') if inventory_manifest else None),
            'inventory_sha256': _sha256(Path(inventory_path)) if inventory_path and Path(inventory_path).is_file() else (inventory_manifest.get('inventory_sha256') if inventory_manifest else None),
            'selection_hash': actual_selection_hash,
            'labels_sha256': actual_labels_sha256,
            'predictions_sha256': actual_pred_hash,
            'tables': table_hashes,
        },
    }


def stage_submission_dataset(
    staging_dir: Path,
    source_snapshot_dir: Path,
    predictions_path: Path,
    *,
    metadata: dict | None = None,
    allow_missing_source_tables: bool = False,
    selection_dir: Path | None = None,
    selection: Sequence[dict] | None = None,
    manual_entries: Sequence[dict] | None = None,
    labels: Sequence[dict] | None = None,
    labels_path: Path | None = None,
    allow_pilot: bool | None = None,
    expected_corpus_scope: int | None = None,
    inventory_manifest: dict | None = None,
    labels_sha256: str | None = None,
    selection_sha256: str | None = None,
    inventory_path: Path | None = None,
    predict_all_selected_entries: bool = False,
) -> Path:
    """Stage the final 6-table Hugging Face dataset (papers, references, elements, hierarchy, bibtex, predictions)."""
    staging_dir = Path(staging_dir)
    staging_dir.parent.mkdir(parents=True, exist_ok=True)

    source_dir = Path(source_snapshot_dir)
    tables_source = source_dir / 'tables' if (source_dir / 'tables').is_dir() else source_dir
    source_manifest_path = source_dir / 'manifest.json'
    source_manifest = json.loads(source_manifest_path.read_text('utf-8')) if source_manifest_path.is_file() else None

    import pyarrow as pa
    import pyarrow.parquet as pq

    is_pilot = bool(allow_pilot if allow_pilot is not None else allow_missing_source_tables)

    check_source_readiness = False

    # Validate source manifest and shards early in production mode
    if not is_pilot:
        if source_manifest is not None or inventory_manifest is not None:
            source_errors = validate_source_pack_manifest(
                source_manifest,
                inventory_manifest.get('snapshot_id') if inventory_manifest else None,
            )
            if source_errors:
                raise ValueError(f'Invalid source manifest: {source_errors}')

        if source_manifest is not None:
            from .inputs import load_input_manifest
            files = source_manifest.get('files')
            if not isinstance(files, list) or not files:
                raise ValueError('Source manifest missing required files inventory')

            # The staged Parquet verifier scans these exact bytes, including record
            # schemas, keys and readiness. Avoid the eager exchange-pack loader.
            source_tables = set(TABLE_PRIMARY_KEYS) - {'predictions'}
            check_source_readiness = (
                source_manifest.get('pack_format') == 'm3-parquet-pack-1.0'
                and {f['table'] for f in files} == source_tables
                and all(Path(f['path']).parent == Path('tables') / f['table']
                        and f['path'].endswith('.parquet') for f in files)
            )
            if check_source_readiness:
                listed_paths = {f['path'] for f in files}
                actual_paths = {path.relative_to(source_dir).as_posix()
                                for path in (source_dir / 'tables').rglob('*') if path.is_file()}
                if len(listed_paths) != len(files) or listed_paths != actual_paths:
                    raise ValueError('Table inventory differs from manifest')
            else:
                try:
                    load_input_manifest(source_dir)
                except Exception as exc:
                    raise ValueError(f'Invalid source pack according to standard loader: {exc}') from exc

            source_files_by_table = {
                (f.get('table') or (f.get('path', '').split('/')[1] if f.get('path', '').startswith('tables/') else f.get('path', '').split('/')[0])): f
                for f in files if isinstance(f, dict)
            }
            for tbl_name in ('papers', 'references', 'elements', 'hierarchy', 'bibtex'):
                if tbl_name not in source_files_by_table and not allow_missing_source_tables:
                    raise ValueError(f'Missing required table in source manifest: {tbl_name}')
            for f_info in files:
                if not isinstance(f_info, dict):
                    continue
                shard_rel = f_info.get('path')
                if shard_rel:
                    shard_file = _safe_file(source_dir, shard_rel)
                    if not shard_file.is_file():
                        raise FileNotFoundError(f'Missing source shard file: {shard_rel}')
                    computed_sha = _sha256(shard_file)
                    if f_info.get('sha256') and computed_sha != f_info['sha256']:
                        raise ValueError(
                            f'Source shard checksum mismatch for {shard_rel}: expected {f_info["sha256"]}, got {computed_sha}'
                        )
                    if shard_file.suffix == '.parquet':
                        r_count = pq.read_metadata(shard_file).num_rows
                        if f_info.get('rows') is not None and r_count != f_info['rows']:
                            raise ValueError(
                                f'Source shard row count mismatch for {shard_rel}: expected {f_info["rows"]}, got {r_count}'
                            )

    # A production selection is an explicit caller input or a named directory.
    resolved_selection = list(selection) if selection is not None else None
    resolved_manual_entries = list(manual_entries) if manual_entries is not None else None
    if resolved_selection is None and selection_dir is not None:
        sdir = Path(selection_dir)
        if (sdir / 'publications.csv').is_file():
            resolved_selection, resolved_manual_entries = load_selection(sdir)
            manifest_path = sdir / 'selection_manifest.json'
            if selection_sha256 is None and manifest_path.is_file():
                s_manifest = json.loads(manifest_path.read_text('utf-8'))
                selection_sha256 = s_manifest.get('selection_hash')

    if resolved_selection is not None and selection_sha256 is None:
        selection_sha256 = _selection_hash(resolved_selection, resolved_manual_entries)

    # Resolve labels if not explicitly provided, and enforce parity with file
    resolved_labels = list(labels) if labels is not None else None
    if labels_path is not None:
        lpath = Path(labels_path)
        if not lpath.is_file():
            raise FileNotFoundError(f'Labels file not found: {lpath}')
        if lpath.suffix == '.parquet':
            file_labels = pq.read_table(lpath).to_pylist()
        elif lpath.suffix in ('.jsonl', '.txt'):
            file_labels = [json.loads(line) for line in lpath.read_text('utf-8').splitlines() if line.strip()]
        else:
            raise ValueError(f'Unsupported labels format: {lpath}')
        file_labels_sha256 = _sha256(lpath)
        if labels_sha256 is not None and labels_sha256 != file_labels_sha256:
            raise ValueError(f'Labels hash mismatch for {lpath}')
        labels_sha256 = file_labels_sha256

        if resolved_labels is not None:
            if _rows_sha256(resolved_labels) != _rows_sha256(file_labels):
                raise ValueError(
                    f'Labels object content differs from labels file content at {lpath}: '
                    'cannot verify labels object against another file hash'
                )
        resolved_labels = file_labels

    with tempfile.TemporaryDirectory(prefix='.tmp_staging_', dir=staging_dir.parent, ignore_cleanup_errors=True) as tmp_dir_str:
        temp_staging = Path(tmp_dir_str) / 'staging'
        data_dir = temp_staging / 'data'
        data_dir.mkdir(parents=True, exist_ok=True)

        manifest_tables = {}

        for table_name in ('papers', 'references', 'elements', 'hierarchy', 'bibtex'):
            dest_table_dir = data_dir / table_name
            dest_table_dir.mkdir(parents=True, exist_ok=True)

            src_table_dir = tables_source / table_name
            single_parquet = tables_source / f'{table_name}.parquet'
            single_jsonl = tables_source / f'{table_name}.jsonl'

            staged_shards = []
            if src_table_dir.is_dir():
                shards = sorted(src_table_dir.glob('*.parquet'))
                if not shards and not allow_missing_source_tables:
                    raise FileNotFoundError(f'No parquet shards in source table directory: {table_name}')
                for pfile in shards:
                    dest_file = dest_table_dir / pfile.name
                    shutil.copy2(pfile, dest_file)
                    staged_shards.append(dest_file)
            elif single_parquet.is_file():
                dest_file = dest_table_dir / 'part-00000.parquet'
                shutil.copy2(single_parquet, dest_file)
                staged_shards.append(dest_file)
            elif single_jsonl.is_file():
                rows = [json.loads(line) for line in single_jsonl.read_text('utf-8').splitlines() if line.strip()]
                schema = parquet_schema(table_name)
                t = pa.Table.from_pylist(rows, schema=schema)
                dest_file = dest_table_dir / 'part-00000.parquet'
                pq.write_table(t, dest_file, compression='snappy')
                staged_shards.append(dest_file)
            elif allow_missing_source_tables:
                schema = parquet_schema(table_name)
                empty_table = pa.Table.from_pylist([], schema=schema)
                dest_file = dest_table_dir / 'part-00000.parquet'
                pq.write_table(empty_table, dest_file, compression='snappy')
                staged_shards.append(dest_file)
            else:
                raise FileNotFoundError(f'Source table not found for production staging: {table_name}')

            total_rows = 0
            shard_manifest = []
            for s in staged_shards:
                count = pq.read_metadata(s).num_rows
                total_rows += count
                shard_manifest.append({
                    'file': s.name,
                    'rows': count,
                    'sha256': _sha256(s),
                })
            manifest_tables[table_name] = {
                'shards': len(staged_shards),
                'rows': total_rows,
                'files': shard_manifest,
            }

        # Stage predictions table
        pred_dest_dir = data_dir / 'predictions'
        pred_dest_dir.mkdir(parents=True, exist_ok=True)
        predictions_file = Path(predictions_path)
        pred_staged_shards = []

        if predictions_file.is_file():
            dest_file = pred_dest_dir / 'part-00000.parquet'
            shutil.copy2(predictions_file, dest_file)
            pred_staged_shards.append(dest_file)
        elif predictions_file.is_dir():
            pred_shards = sorted(predictions_file.glob('*.parquet'))
            if not pred_shards:
                raise FileNotFoundError(f'No parquet shards found in predictions directory: {predictions_file}')
            for pfile in pred_shards:
                dest_file = pred_dest_dir / pfile.name
                shutil.copy2(pfile, dest_file)
                pred_staged_shards.append(dest_file)
        else:
            raise FileNotFoundError(f'Predictions file not found: {predictions_file}')

        pred_total_rows = 0
        pred_shard_manifest = []
        for s in pred_staged_shards:
            count = pq.read_metadata(s).num_rows
            pred_total_rows += count
            pred_shard_manifest.append({
                'file': s.name,
                'rows': count,
                'sha256': _sha256(s),
            })
        manifest_tables['predictions'] = {
            'shards': len(pred_staged_shards),
            'rows': pred_total_rows,
            'files': pred_shard_manifest,
        }

        if len(pred_shard_manifest) == 1:
            pred_dataset_hash = pred_shard_manifest[0]['sha256']
        elif len(pred_shard_manifest) > 1:
            pred_dataset_hash = hashlib.sha256(
                ''.join(item['sha256'] for item in pred_shard_manifest).encode('ascii')).hexdigest()
        else:
            pred_dataset_hash = None

        if not is_pilot and (resolved_selection is None or resolved_labels is None):
            raise ValueError('Production staging requires explicit selection and labels input')

        # Verify staged dataset across all 6 tables
        acceptance = verify_submission_dataset(
            data_dir,
            selection=resolved_selection,
            manual_entries=resolved_manual_entries,
            labels=resolved_labels,
            labels_path=labels_path,
            allow_missing_source_tables=allow_missing_source_tables,
            allow_pilot=is_pilot,
            expected_corpus_scope=expected_corpus_scope,
            inventory_manifest=inventory_manifest,
            labels_sha256=labels_sha256,
            selection_sha256=selection_sha256,
            predictions_sha256=pred_dataset_hash,
            source_manifest=source_manifest,
            inventory_path=inventory_path,
            source_snapshot_dir=source_dir,
            check_source_readiness=check_source_readiness,
            predict_all_selected_entries=predict_all_selected_entries,
        )

        # Create staging manifest and README dataset card
        staging_manifest = {
            'contract_version': CONTRACT_VERSION,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'snapshot_id': source_manifest.get('snapshot_id') if source_manifest else (inventory_manifest.get('snapshot_id') if inventory_manifest else None),
            'inventory_sha256': _sha256(Path(inventory_path)) if inventory_path and Path(inventory_path).is_file() else (inventory_manifest.get('inventory_sha256') if inventory_manifest else None),
            'selection_hash': selection_sha256 or acceptance['provenance'].get('selection_hash'),
            'labels_sha256': labels_sha256 or acceptance['provenance'].get('labels_sha256'),
            'predictions_sha256': pred_dataset_hash,
            'tables': manifest_tables,
            'metadata': metadata or {},
            'provenance': acceptance['provenance'],
            'acceptance': acceptance,
        }
        (temp_staging / 'staging_manifest.json').write_text(
            json.dumps(staging_manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
        )

        create_dataset_card(temp_staging, metadata=metadata)

        # Atomic replacement: remove old staging dir and rename temp staging with rollback
        import gc
        gc.collect()
        if staging_dir.exists():
            trash = staging_dir.parent / f'.trash_staging_{os.getpid()}_{int(time.time() * 1000)}'
            staging_dir.rename(trash)
            try:
                temp_staging.rename(staging_dir)
                shutil.rmtree(trash, ignore_errors=True)
            except Exception:
                if trash.exists() and not staging_dir.exists():
                    trash.rename(staging_dir)
                raise
        else:
            temp_staging.rename(staging_dir)

    return staging_dir


def create_dataset_card(staging_dir: Path, metadata: dict | None = None) -> Path:
    """Create README.md dataset card with Hugging Face YAML configurations."""
    staging_dir = Path(staging_dir)
    readme_path = staging_dir / 'README.md'

    meta = metadata or {}
    title = meta.get('title', 'arXiv Milestone 3 Reference Matching Dataset')
    description = meta.get('description', 'Comprehensive 6-table dataset from Milestone 1-3 of the arXivProject.')
    license_type = meta.get('license', 'cc-by-4.0')

    card_content = f"""---
configs:
- config_name: papers
  data_files:
  - split: train
    path: data/papers/*.parquet
- config_name: references
  data_files:
  - split: train
    path: data/references/*.parquet
- config_name: elements
  data_files:
  - split: train
    path: data/elements/*.parquet
- config_name: hierarchy
  data_files:
  - split: train
    path: data/hierarchy/*.parquet
- config_name: bibtex
  data_files:
  - split: train
    path: data/bibtex/*.parquet
- config_name: predictions
  data_files:
  - split: train
    path: data/predictions/*.parquet
license: {license_type}
tags:
- arxiv
- document-parsing
- reference-matching
- information-retrieval
pretty_name: {title}
---

# {title}

## Dataset Summary
{description}

## Structure & Tables
This dataset bundles the 6 standardized tables produced across Milestone 1 to 3:
1. **papers**: Scraped metadata for arXiv publications (title, authors, submission/revised dates, venue).
2. **references**: Candidate reference pool fetched from Semantic Scholar / arXiv for each publication.
3. **elements**: Parsed TeX elements (abstracts, sections, equations, tables, figures, bibliography items).
4. **hierarchy**: Document tree structure mapping child elements to parent elements across TeX versions.
5. **bibtex**: Raw BibTeX entries extracted from TeX bibliographies.
6. **predictions**: Reference matching predictions for each BibTeX entry, formatted with top-5 candidates, split partition, and ground truth.

## Reproduction & Verification
To load and verify this dataset using the Hugging Face `datasets` library:
```python
from datasets import load_dataset

# Stream papers table
papers = load_dataset("{staging_dir.name}", "papers", split="train", streaming=True)
print(next(iter(papers)))

# Stream predictions table
predictions = load_dataset("{staging_dir.name}", "predictions", split="train", streaming=True)
print(next(iter(predictions)))
```
"""
    readme_path.write_text(card_content, encoding='utf-8')
    return readme_path
