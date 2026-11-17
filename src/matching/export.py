"""Export predictions and staging of the 6-table Hugging Face submission dataset."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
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
from .splitting import load_selection, validate_selection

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
    allow_missing_source_tables: bool = False,
    allow_pilot: bool = False,
    expected_corpus_scope: int | None = None,
    inventory_manifest: dict | None = None,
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

    table_rows: dict[str, list[dict]] = {}

    for table_name in tables_to_check:
        t_dir = data_dir / table_name
        shards = sorted(t_dir.glob('*.parquet')) if t_dir.is_dir() else []
        if not shards:
            if not allow_missing_source_tables:
                raise FileNotFoundError(f'Missing parquet shards for table: {table_name}')
            table_rows[table_name] = []
            continue

        expected_schema = parquet_schema(table_name)
        seen_keys = set()
        pk_cols = TABLE_PRIMARY_KEYS[table_name]
        rows: list[dict] = []

        for s in shards:
            tbl = pq.read_table(s)
            check_parquet_schema(tbl.schema, expected_schema, table_name, s.name)
            s_rows = tbl.to_pylist()
            validate_records(table_name, s_rows)
            for r in s_rows:
                pk = tuple(r[k] for k in pk_cols)
                if pk in seen_keys:
                    raise ValueError(f'Duplicate primary key across shards in table {table_name}: {pk}')
                seen_keys.add(pk)
            rows.extend(s_rows)

        table_rows[table_name] = rows

    # Cross-table Foreign Key and relation maps
    from collections import defaultdict

    paper_ids = {r['arxiv_id'] for r in table_rows.get('papers', [])}
    ref_pairs = {(r['arxiv_id'], r['ref_arxiv_id']) for r in table_rows.get('references', [])}
    refs_by_pub = defaultdict(set)
    for r in table_rows.get('references', []):
        refs_by_pub[r['arxiv_id']].add(r['ref_arxiv_id'])
    bibtex_entries_by_pub = defaultdict(set)
    for r in table_rows.get('bibtex', []):
        bibtex_entries_by_pub[r['arxiv_id']].add(r['citation_key'])
    elem_ids = {r['element_id'] for r in table_rows.get('elements', [])}

    # 1. References FK
    for r in table_rows.get('references', []):
        pid = r['arxiv_id']
        if paper_ids and pid not in paper_ids:
            raise ValueError(f'Foreign key violation: reference publication {pid} not found in papers table')

    # 2. Elements FK
    for r in table_rows.get('elements', []):
        pid = r['arxiv_id']
        if paper_ids and pid not in paper_ids:
            raise ValueError(f'Foreign key violation: element publication {pid} not found in papers table')

    # 3. Hierarchy FK (M2 dedup semantics: keep edges as-is, element_id in elements, arxiv_id in papers)
    for r in table_rows.get('hierarchy', []):
        pid = r['arxiv_id']
        if paper_ids and pid not in paper_ids:
            raise ValueError(f'Foreign key violation: hierarchy publication {pid} not found in papers table')
        if elem_ids and r['element_id'] not in elem_ids:
            raise ValueError(
                f'Foreign key violation: hierarchy element_id {r["element_id"]} not found in elements table'
            )

    # 4. BibTeX FK
    for r in table_rows.get('bibtex', []):
        pid = r['arxiv_id']
        if paper_ids and pid not in paper_ids:
            raise ValueError(f'Foreign key violation: bibtex publication {pid} not found in papers table')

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
        if gt is not None and ref_pairs and (pid, gt) not in ref_pairs:
            raise ValueError(f'Foreign key violation: ground truth {gt} not found in references for {pid}')
        for c in cands:
            if ref_pairs and (pid, c) not in ref_pairs:
                raise ValueError(f'Foreign key violation: candidate {c} not found in references for {pid}')

        # Verified empty publication: paper with 0 references in references table must have top 5 all null
        if pid in refs_by_pub and len(refs_by_pub[pid]) == 0 and cands:
            raise ValueError(
                f'Candidate pool violation: publication {pid} has 0 references, but prediction has candidates {cands}'
            )

        pred_by_pub[pid].append(r)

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

        for pid, sel_part in selected_pubs.items():
            if paper_ids and pid not in paper_ids:
                raise ValueError(f'Selected publication {pid} not found in papers table')
            expected_keys = bibtex_entries_by_pub.get(pid, set())
            actual_rows = pred_by_pub.get(pid, [])
            actual_keys = {r['citation_key'] for r in actual_rows}

            if len(actual_rows) != len(actual_keys):
                raise ValueError(f'Duplicate prediction rows for publication {pid}')

            if actual_keys != expected_keys:
                missing = expected_keys - actual_keys
                extra = actual_keys - expected_keys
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
    else:
        # No explicit selection provided: each publication in predictions must have complete entries
        for pid, actual_rows in pred_by_pub.items():
            expected_keys = bibtex_entries_by_pub.get(pid, set())
            actual_keys = {r['citation_key'] for r in actual_rows}
            if actual_keys != expected_keys:
                missing = expected_keys - actual_keys
                extra = actual_keys - expected_keys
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
    if selection is not None and not allow_pilot and corpus_scope_complete:
        try:
            validate_selection(list(selection), [], corpus_count=target_scope, allow_pilot=False)
            quota_valid = True
        except Exception:
            quota_valid = False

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
        blockers.append(
            'QUOTA_PENDING: production quotas not met (manual >= 20 pubs, >= 400 entries; automatic >= 1998 pubs; valid/test 4+4)'
        )
    if coverage_issues:
        blockers.extend([f'COVERAGE_PENDING: {issue}' for issue in coverage_issues[:5]])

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
    allow_pilot: bool | None = None,
    expected_corpus_scope: int | None = None,
    inventory_manifest: dict | None = None,
) -> Path:
    """Stage the final 6-table Hugging Face dataset (papers, references, elements, hierarchy, bibtex, predictions)."""
    staging_dir = Path(staging_dir)
    staging_dir.parent.mkdir(parents=True, exist_ok=True)

    source_dir = Path(source_snapshot_dir)
    tables_source = source_dir / 'tables' if (source_dir / 'tables').is_dir() else source_dir

    # Resolve selection if not explicitly provided
    resolved_selection = list(selection) if selection is not None else None
    if resolved_selection is None and selection_dir is not None:
        sdir = Path(selection_dir)
        if (sdir / 'publications.csv').is_file():
            resolved_selection, _ = load_selection(sdir)
    if resolved_selection is None:
        for candidate_sel in (source_dir.parent / 'selection', Path(predictions_path).parent.parent / 'selection'):
            if (candidate_sel / 'publications.csv').is_file():
                try:
                    resolved_selection, _ = load_selection(candidate_sel)
                    break
                except Exception:
                    pass

    is_pilot = bool(allow_pilot if allow_pilot is not None else allow_missing_source_tables)

    import pyarrow as pa
    import pyarrow.parquet as pq

    with tempfile.TemporaryDirectory(prefix='.tmp_staging_', dir=staging_dir.parent) as tmp_dir_str:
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
                tbl = pq.read_table(s)
                total_rows += tbl.num_rows
                s_bytes = s.read_bytes()
                shard_manifest.append({
                    'file': s.name,
                    'rows': tbl.num_rows,
                    'sha256': hashlib.sha256(s_bytes).hexdigest(),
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
            tbl = pq.read_table(s)
            pred_total_rows += tbl.num_rows
            s_bytes = s.read_bytes()
            pred_shard_manifest.append({
                'file': s.name,
                'rows': tbl.num_rows,
                'sha256': hashlib.sha256(s_bytes).hexdigest(),
            })
        manifest_tables['predictions'] = {
            'shards': len(pred_staged_shards),
            'rows': pred_total_rows,
            'files': pred_shard_manifest,
        }

        # Verify staged dataset across all 6 tables
        acceptance = verify_submission_dataset(
            data_dir,
            selection=resolved_selection,
            allow_missing_source_tables=allow_missing_source_tables,
            allow_pilot=is_pilot,
            expected_corpus_scope=expected_corpus_scope,
            inventory_manifest=inventory_manifest,
        )

        # Create staging manifest and README dataset card
        staging_manifest = {
            'contract_version': CONTRACT_VERSION,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'tables': manifest_tables,
            'metadata': metadata or {},
            'acceptance': acceptance,
        }
        (temp_staging / 'staging_manifest.json').write_text(
            json.dumps(staging_manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
        )

        create_dataset_card(temp_staging, metadata=metadata)

        # Atomic replacement: remove old staging dir and rename temp staging with rollback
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
