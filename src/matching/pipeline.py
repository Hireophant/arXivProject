"""End-to-end M3 reference matching pipeline with checkpointing, atomic output and run manifests."""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any

from .cleaning import clean_entry, clean_reference
from .contracts import (
    CONTRACT_VERSION,
    FEATURE_COLUMNS,
    CleanEntry,
    CleanReference,
    EntryRow,
    FeatureRow,
    LabelRow,
    PredictionRow,
    ReferenceRow,
    RunConfig,
    ScoreRow,
    TrainingRow,
    normalize_arxiv_id,
    parquet_schema,
    validate_records,
)
from .evaluation import evaluate_mrr, rank_candidates
from .export import export_predictions
from .features import build_features
from .inputs import iter_publications, load_input_manifest, read_annotation_csv
from .labelling import validate_labels
from .modeling import baseline_scores, fit_model, save_model_bundle, score_pairs
from .splitting import _selection_hash, load_selection, validate_selection


def _git_revision() -> str:
    try:
        res = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True)
        return res.stdout.strip()
    except Exception:
        return 'unknown'


def compute_code_fingerprint() -> str:
    """Compute code execution fingerprint including Git HEAD, dirty working tree status/diff,
    and SHA-256 hashes of all matching modules."""
    parts = []
    try:
        rev = subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, check=True).stdout.strip()
        parts.append(f'head:{rev}')
        status = subprocess.run(['git', 'status', '--porcelain', 'src/matching/'], capture_output=True, text=True, check=True).stdout.strip()
        parts.append(f'status:{status}')
        diff = subprocess.run(['git', 'diff', 'HEAD', '--', 'src/matching/'], capture_output=True, text=True, check=True).stdout.strip()
        parts.append(f'diff:{diff}')
    except Exception:
        parts.append('git:unavailable')

    matching_dir = Path(__file__).resolve().parent
    if matching_dir.is_dir():
        for pyfile in sorted(matching_dir.glob('*.py')):
            parts.append(f'{pyfile.name}:{hashlib.sha256(pyfile.read_bytes()).hexdigest()}')

    return hashlib.sha256('\n'.join(parts).encode('utf-8')).hexdigest()



def _package_versions() -> dict[str, str]:
    versions = {'python': sys.version.split()[0]}
    for pkg in ('sklearn', 'xgboost', 'rapidfuzz', 'joblib', 'pyarrow', 'numpy', 'pytest'):
        try:
            mod = __import__(pkg)
            versions[pkg] = getattr(mod, '__version__', 'unknown')
        except ImportError:
            versions[pkg] = 'not_installed'
    return versions


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


DIAGNOSTIC_POLICY_VERSION = 'danh-author-mask-v1'


def _clean_entry_robust(e: EntryRow, diagnostics: list[dict] | None = None, version: str = 'v2') -> CleanEntry:
    if version == 'v1':
        try:
            return clean_entry(e, version='v1')
        except ValueError as exc:
            msg = str(exc)
            if 'author' not in msg.lower():
                raise
            e_copy = deepcopy(e)
            e_copy['authors'] = []
            try:
                cleaned = clean_entry(e_copy, version='v1')
            except Exception:
                raise exc
            cleaned['authors'] = deepcopy(e.get('authors'))
            cleaned['author_keys'] = []
            cleaned['authors_missing'] = True
            cleaned['authors_incomplete'] = True
            validate_records('clean_entries', [cleaned])
            if diagnostics is not None:
                diag_key = ('entry', e['arxiv_id'], e['citation_key'])
                if not any((d.get('record_type'), d.get('arxiv_id'), d.get('key_or_ref')) == diag_key for d in diagnostics):
                    diagnostics.append({
                        'arxiv_id': e['arxiv_id'],
                        'key_or_ref': e['citation_key'],
                        'record_type': 'entry',
                        'raw_authors': deepcopy(e.get('authors')),
                        'error_reason': msg,
                        'policy_version': DIAGNOSTIC_POLICY_VERSION,
                        'review_status': 'PENDING_REVIEW',
                    })
            return cleaned

    return clean_entry(e, diagnostics=diagnostics, version='v2')


def _clean_reference_robust(r: ReferenceRow, diagnostics: list[dict] | None = None, version: str = 'v2') -> CleanReference:
    if version == 'v1':
        try:
            return clean_reference(r, version='v1')
        except ValueError as exc:
            msg = str(exc)
            if 'author' not in msg.lower():
                raise
            r_copy = deepcopy(r)
            r_copy['ref_authors'] = []
            try:
                cleaned = clean_reference(r_copy, version='v1')
            except Exception:
                raise exc
            cleaned['ref_authors'] = deepcopy(r.get('ref_authors'))
            cleaned['author_keys'] = []
            cleaned['authors_missing'] = True
            cleaned['authors_incomplete'] = True
            validate_records('clean_references', [cleaned])
            if diagnostics is not None:
                diag_key = ('reference', r['arxiv_id'], r['ref_arxiv_id'])
                if not any((d.get('record_type'), d.get('arxiv_id'), d.get('key_or_ref')) == diag_key for d in diagnostics):
                    diagnostics.append({
                        'arxiv_id': r['arxiv_id'],
                        'key_or_ref': r['ref_arxiv_id'],
                        'record_type': 'reference',
                        'raw_authors': deepcopy(r.get('ref_authors')),
                        'error_reason': msg,
                        'policy_version': DIAGNOSTIC_POLICY_VERSION,
                        'review_status': 'PENDING_REVIEW',
                    })
            return cleaned

    return clean_reference(r, diagnostics=diagnostics, version='v2')


def _build_dedup_review_queue(diagnostics: list[dict]) -> list[dict]:
    by_record = {}
    for d in diagnostics:
        key = (d.get('arxiv_id'), d.get('key_or_ref'), d.get('record_type'))
        if key not in by_record:
            by_record[key] = {
                'arxiv_id': d.get('arxiv_id'),
                'key_or_ref': d.get('key_or_ref'),
                'record_type': d.get('record_type'),
                'raw_authors': d.get('raw_authors'),
                'error_reason': d.get('error_reason'),
                'policy_version': d.get('policy_version'),
                'review_status': 'PENDING_REVIEW',
            }

    by_author_pattern = {}
    for item in by_record.values():
        raw_authors = item.get('raw_authors') or []
        pattern_key = json.dumps(raw_authors, ensure_ascii=False)
        if pattern_key not in by_author_pattern:
            by_author_pattern[pattern_key] = {
                'raw_name': ', '.join(raw_authors) if raw_authors else 'Unknown',
                'raw_author_list': raw_authors,
                'occurrences': 0,
                'record_types': set(),
                'sample_publications': set(),
                'sample_records': [],
                'error_reason': item.get('error_reason'),
                'policy_version': item.get('policy_version'),
                'review_status': 'PENDING_REVIEW',
            }
        group = by_author_pattern[pattern_key]
        group['occurrences'] += 1
        group['record_types'].add(item.get('record_type'))
        group['sample_publications'].add(item.get('arxiv_id'))
        if len(group['sample_records']) < 5:
            group['sample_records'].append(f"{item.get('arxiv_id')} / {item.get('key_or_ref')}")

    return [
        {
            **v,
            'record_types': sorted(v['record_types']),
            'sample_publications': sorted(v['sample_publications']),
        }
        for v in sorted(by_author_pattern.values(), key=lambda x: -x['occurrences'])
    ]


def _save_table_parquet(table_name: str, rows: list[dict], target_path: Path, relative_to: Path | None = None) -> dict:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    import pyarrow as pa
    import pyarrow.parquet as pq

    schema = parquet_schema(table_name)
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, target_path, compression='snappy')
    data = target_path.read_bytes()
    rel_path = target_path.relative_to(relative_to).as_posix() if relative_to else f"{table_name}/{target_path.name}"
    return {
        'path': rel_path,
        'table': table_name,
        'rows': len(rows),
        'sha256': hashlib.sha256(data).hexdigest(),
    }


def run_matching(
    input_root: Path,
    selection_root: Path,
    labels_path: Path,
    output_root: Path,
    config: RunConfig,
    *,
    allow_pilot: bool | None = None,
) -> Path:
    """Execute the full reference matching pipeline with checkpointing, streaming and provenance tracking.

    Flow:
    iter_publications -> stream train pairs -> fit_model (train only)
    -> stream all selection pubs -> clean -> build_features -> score_pairs -> rank_candidates
    -> join groundtruth post-ranking -> evaluate_mrr (valid and test) -> export_predictions -> atomic commit.
    """
    start_time = time.time()
    input_root = Path(input_root)
    selection_root = Path(selection_root)
    labels_path = Path(labels_path)
    output_root = Path(output_root)

    manifest = load_input_manifest(input_root)
    if allow_pilot is not None:
        is_pilot = bool(allow_pilot)
    elif getattr(config, 'allow_pilot', None) is not None:
        is_pilot = bool(config.allow_pilot)
    else:
        is_pilot = bool(manifest.get('synthetic', False))

    if not is_pilot and manifest.get('synthetic', False):
        raise ValueError('Production run cannot use synthetic exchange pack. allow_pilot=True is required for synthetic packs.')
    if not is_pilot:
        raise ValueError('Production evaluation uses python -m scripts.run_m3_khang: '
                         'prepare, select on validation, then final with the frozen model.')

    # 2. Load selection and partition mapping
    publications, manual_entries = load_selection(selection_root)
    partition_by_id = {p['arxiv_id']: p['partition'] for p in publications}
    selected_pub_ids = set(partition_by_id.keys())
    if not selected_pub_ids:
        raise ValueError('No publications found in selection')

    # Verify all selected publications exist in input manifest registry
    manifest_readiness = manifest.get('m1_readiness', {})
    missing_from_manifest = selected_pub_ids - set(manifest_readiness.keys())
    if missing_from_manifest:
        raise ValueError(
            f'Selection contains publications outside input manifest: {sorted(missing_from_manifest)[:5]}'
        )

    # Selected publications must have verified M1 readiness (READY or READY_EMPTY)
    blocked_selected = [
        pid for pid in selected_pub_ids
        if manifest_readiness.get(pid) not in ('READY', 'READY_EMPTY')
    ]
    if blocked_selected:
        raise ValueError(
            f'Selected publications contain unready M1 status (MISSING_M1): {sorted(blocked_selected)[:5]}'
        )

    # 3. Collect entries and references from input_root for selected publications selectively
    selected_pubs_list = list(
        iter_publications(input_root, allow_missing_m1=True, publication_ids=selected_pub_ids)
    )
    selected_entries = []
    selected_references = []
    for pub in selected_pubs_list:
        selected_entries.extend(pub['entries'])
        selected_references.extend(pub['references'])

    # 4. Load labels
    if labels_path.suffix == '.csv':
        raw_labels = read_annotation_csv(labels_path)
    else:
        raw_labels = [json.loads(line) for line in labels_path.read_text('utf-8').splitlines() if line.strip()]
        validate_records('labels', raw_labels)

    selected_labels = [r for r in raw_labels if r['arxiv_id'] in selected_pub_ids]
    labels_by_entry = {(r['arxiv_id'], r['citation_key']): r for r in selected_labels}

    # 5. Validate labels and selection BEFORE any training or cache reuse
    validate_labels(selected_labels, selected_entries, selected_references)
    corpus_scope = (getattr(config, 'corpus_count', 20000) or 20000) if not is_pilot else len(selected_pub_ids)
    validate_selection(
        publications,
        selected_labels,
        corpus_count=corpus_scope,
        allow_pilot=is_pilot,
        entries=selected_entries,
        registry=manifest['m1_readiness'],
    )

    # 6. Fingerprint computation & Checkpoint verification
    selection_hash = _selection_hash(publications, manual_entries)
    labels_hash = _file_sha256(labels_path)
    input_snapshot_id = manifest.get('snapshot_id', '')
    code_fp = compute_code_fingerprint()

    explicit_fv = getattr(config, 'feature_version', None)
    inferred_fv = 'v2' if (set(config.model.feature_columns) - set(FEATURE_COLUMNS)) else 'v1'
    feature_version = explicit_fv or inferred_fv
    if feature_version not in ('v1', 'v2'):
        raise ValueError(f'Unsupported feature_version: {feature_version!r}')

    run_fingerprint_payload = {
        'contract_version': CONTRACT_VERSION,
        'code_fingerprint': code_fp,
        'input_snapshot_id': input_snapshot_id,
        'selection_hash': selection_hash,
        'labels_hash': labels_hash,
        'matcher': asdict(config.matcher),
        'model': asdict(config.model),
        'feature_version': feature_version,
        'random_state': config.random_state,
        'allow_pilot': is_pilot,
    }
    current_fingerprint = hashlib.sha256(
        json.dumps(run_fingerprint_payload, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')
    ).hexdigest()

    manifest_file = output_root / 'run_manifest.json'
    predictions_file = output_root / 'predictions' / 'predictions.parquet'
    model_file = output_root / 'models' / 'model.joblib'
    metrics_file = output_root / 'metrics.json'

    if manifest_file.is_file() and predictions_file.is_file() and model_file.is_file() and metrics_file.is_file():
        try:
            cached_manifest = json.loads(manifest_file.read_text('utf-8'))
            if (
                cached_manifest.get('run_fingerprint') == current_fingerprint
                and cached_manifest.get('code_fingerprint', '') == code_fp
            ):
                cached_files = cached_manifest.get('files', [])
                if not cached_files:
                    raise ValueError('No files declared in manifest')
                # Verify mandatory output artifacts exist and non-empty
                mandatory_paths = [
                    'predictions/predictions.parquet',
                    'models/model.joblib',
                    'metrics.json',
                    'diagnostics/author_diagnostics.json',
                    'diagnostics/dedup_review_queue.json',
                ]
                for mp in mandatory_paths:
                    mpath = output_root / mp
                    if not mpath.is_file() or mpath.stat().st_size == 0:
                        raise ValueError(f'Missing mandatory artifact in cache: {mp}')

                for f in cached_files:
                    fpath = output_root / f['path']
                    if not fpath.is_file() or _file_sha256(fpath) != f['sha256']:
                        raise ValueError(f"Missing or corrupted file in cache: {f['path']}")

                # Verify metrics.json content is valid
                metrics_parsed = json.loads(metrics_file.read_text('utf-8'))
                if not isinstance(metrics_parsed, dict) or 'test' not in metrics_parsed:
                    raise ValueError('Corrupted metrics.json')

                # Read-back verification of cached parquet file
                pred_info = next((f for f in cached_files if f['table'] == 'predictions'), None)
                if not pred_info:
                    raise ValueError('Predictions info missing from manifest')
                import pyarrow.parquet as pq
                tbl = pq.read_table(predictions_file)
                if tbl.num_rows != pred_info['rows']:
                    raise ValueError('Predictions row count mismatch')

                return output_root
        except Exception:
            pass  # Checkpoint corrupted or mismatch, proceed with execution

    # Pre-clean selected publications once to avoid duplicate passes and duplicate diagnostics
    diagnostics: list[dict] = []
    cleaning_start = time.time()
    cleaned_cache: dict[str, tuple[list[CleanEntry], list[CleanReference]]] = {}
    for pub in selected_pubs_list:
        pid = pub['arxiv_id']
        c_e = [_clean_entry_robust(e, diagnostics) for e in pub['entries']]
        c_r = [_clean_reference_robust(r, diagnostics) for r in pub['references']]
        cleaned_cache[pid] = (c_e, c_r)
    cleaning_time = time.time() - cleaning_start

    # 7. Pass 1: Stream train publications only for memory-efficient model fitting
    train_pairs: list[TrainingRow] = []

    for pub in selected_pubs_list:
        pid = pub['arxiv_id']
        if partition_by_id[pid] != 'train':
            continue
        cleaned_e, cleaned_r = cleaned_cache[pid]
        if not cleaned_e or not cleaned_r:
            continue
        feat_rows = build_features(cleaned_e, cleaned_r, feature_version=feature_version)
        for feat in feat_rows:
            key = (feat['arxiv_id'], feat['citation_key'])
            lbl = labels_by_entry.get(key)
            if lbl is None or lbl['status'] == 'PENDING':
                continue
            if lbl['status'] == 'MATCH':
                target = int(feat['ref_arxiv_id'] == lbl['groundtruth_arxiv_id'])
            elif lbl['status'] == 'NO_MATCH':
                target = 0
            else:
                continue
            train_pairs.append({**feat, 'label': target})

    if not train_pairs:
        raise ValueError('No training pairs available in train partition')

    train_labels_counts = Counter(p['label'] for p in train_pairs)
    pos_count = train_labels_counts.get(1, 0)
    neg_count = train_labels_counts.get(0, 0)
    if pos_count == 0 or neg_count == 0:
        raise ValueError(
            f'Train partition has only one class (positives={pos_count}, negatives={neg_count}). '
            f'Logistic regression with class_weight=balanced requires both classes in training pairs. '
            f'Provide at least one positive and one negative trainable pair.'
        )

    fit_start = time.time()
    model_bundle = fit_model(train_pairs, config.model)
    fit_time = time.time() - fit_start

    # 8. Pass 2: Stream all selected publications for scoring, ranking, and predictions
    score_start = time.time()
    all_clean_entries: list[CleanEntry] = []
    all_clean_refs: list[CleanReference] = []
    all_predictions: list[PredictionRow] = []
    all_base_predictions: list[PredictionRow] = []
    all_features_sample: list[FeatureRow] = []
    all_scores_sample: list[ScoreRow] = []

    total_entry_count = 0
    total_candidate_count = 0
    total_feature_count = 0

    for pub in selected_pubs_list:
        pid = pub['arxiv_id']
        part = partition_by_id[pid]
        entries = pub['entries']
        refs = pub['references']

        total_entry_count += len(entries)
        total_candidate_count += len(refs)

        cleaned_e, cleaned_r = cleaned_cache[pid]

        if len(all_clean_entries) < 1000:
            all_clean_entries.extend(cleaned_e[:1000 - len(all_clean_entries)])
        if len(all_clean_refs) < 1000:
            all_clean_refs.extend(cleaned_r[:1000 - len(all_clean_refs)])

        pub_cand_ids = {r['ref_arxiv_id'] for r in refs}

        # Handle publications with 0 candidates gracefully
        if not cleaned_r:
            for entry in entries:
                pred_row: PredictionRow = {
                    'arxiv_id': pid,
                    'citation_key': entry['citation_key'],
                    'partition': part,
                    'groundtruth_arxiv_id': None,
                    'cand_1': None,
                    'cand_2': None,
                    'cand_3': None,
                    'cand_4': None,
                    'cand_5': None,
                }
                lbl = labels_by_entry.get((pid, entry['citation_key']))
                if lbl and lbl['status'] == 'MATCH':
                    gt = lbl['groundtruth_arxiv_id']
                    if gt not in pub_cand_ids:
                        raise ValueError(f'MATCH groundtruth {gt!r} is outside publication candidate pool for {(pid, entry["citation_key"])}')
                    pred_row['groundtruth_arxiv_id'] = gt
                all_predictions.append(pred_row)
                all_base_predictions.append(deepcopy(pred_row))
            continue

        # Build pairwise features without ground truth
        pub_features = build_features(cleaned_e, cleaned_r, feature_version=feature_version)
        total_feature_count += len(pub_features)

        if len(all_features_sample) < 2000:
            all_features_sample.extend(pub_features[:2000 - len(all_features_sample)])

        # Score pairs
        m_scores = score_pairs(model_bundle, pub_features)
        b_scores = baseline_scores(pub_features)

        if len(all_scores_sample) < 2000:
            all_scores_sample.extend(m_scores[:2000 - len(all_scores_sample)])

        # Rank candidates per publication
        pub_preds = rank_candidates(m_scores, entries, partition_by_id)
        pub_base_preds = rank_candidates(b_scores, entries, partition_by_id)

        # Join ground truth strictly AFTER ranking, with candidate pool verification
        for pred in pub_preds:
            key = (pred['arxiv_id'], pred['citation_key'])
            lbl = labels_by_entry.get(key)
            if lbl and lbl['status'] == 'MATCH':
                gt = lbl['groundtruth_arxiv_id']
                if gt not in pub_cand_ids:
                    raise ValueError(f'MATCH groundtruth {gt!r} is outside publication candidate pool for {key}')
                pred['groundtruth_arxiv_id'] = gt
            else:
                pred['groundtruth_arxiv_id'] = None
            all_predictions.append(pred)

        for pred in pub_base_preds:
            key = (pred['arxiv_id'], pred['citation_key'])
            lbl = labels_by_entry.get(key)
            if lbl and lbl['status'] == 'MATCH':
                gt = lbl['groundtruth_arxiv_id']
                if gt not in pub_cand_ids:
                    raise ValueError(f'MATCH groundtruth {gt!r} is outside publication candidate pool for {key}')
                pred['groundtruth_arxiv_id'] = gt
            else:
                pred['groundtruth_arxiv_id'] = None
            all_base_predictions.append(pred)

    score_time = time.time() - score_start
    cleaning_time = time.time() - cleaning_start - fit_time - score_time

    # 9. Evaluation: calculate MRR strictly on finalized labels of validation and test splits
    test_ids = {pid for pid, part in partition_by_id.items() if part == 'test'}
    valid_ids = {pid for pid, part in partition_by_id.items() if part == 'valid'}

    test_metrics = evaluate_mrr(all_predictions, selected_labels, test_ids)
    valid_metrics = evaluate_mrr(all_predictions, selected_labels, valid_ids)
    base_test_metrics = evaluate_mrr(all_base_predictions, selected_labels, test_ids)
    base_valid_metrics = evaluate_mrr(all_base_predictions, selected_labels, valid_ids)

    # 10. Atomic output writing to staging directory
    total_time = time.time() - start_time
    output_root.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix='.m3-run-', dir=output_root.parent) as tmp:
        staging = Path(tmp) / 'run'
        staging.mkdir(parents=True)
        (staging / 'models').mkdir(parents=True)
        (staging / 'predictions').mkdir(parents=True)
        (staging / 'clean_entries').mkdir(parents=True)
        (staging / 'clean_references').mkdir(parents=True)
        (staging / 'features').mkdir(parents=True)
        (staging / 'scores').mkdir(parents=True)
        (staging / 'diagnostics').mkdir(parents=True)

        # Save model bundle
        model_dest = staging / 'models' / 'model.joblib'
        save_model_bundle(model_bundle, model_dest)

        # Export predictions to parquet with read-back verification and pool checking
        all_candidate_pool = {(r['arxiv_id'], r['ref_arxiv_id']) for r in selected_references}
        pred_dest = staging / 'predictions' / 'predictions.parquet'
        export_predictions(all_predictions, pred_dest, candidate_pool=all_candidate_pool)

        # Export sample intermediate tables for diagnostics
        files_manifest = []
        files_manifest.append(_save_table_parquet('clean_entries', all_clean_entries,
                                                  staging / 'clean_entries' / 'clean_entries.parquet', staging))
        files_manifest.append(_save_table_parquet('clean_references', all_clean_refs,
                                                  staging / 'clean_references' / 'clean_references.parquet', staging))
        feat_table_name = 'features_v2' if feature_version == 'v2' else 'features'
        files_manifest.append(_save_table_parquet(feat_table_name, all_features_sample,
                                                  staging / 'features' / 'features.parquet', staging))
        files_manifest.append(_save_table_parquet('scores', all_scores_sample,
                                                  staging / 'scores' / 'scores.parquet', staging))

        pred_bytes = pred_dest.read_bytes()
        files_manifest.append({
            'path': 'predictions/predictions.parquet',
            'table': 'predictions',
            'rows': len(all_predictions),
            'sha256': hashlib.sha256(pred_bytes).hexdigest(),
        })

        model_bytes = model_dest.read_bytes()
        files_manifest.append({
            'path': 'models/model.joblib',
            'table': 'model',
            'rows': 1,
            'sha256': hashlib.sha256(model_bytes).hexdigest(),
        })

        # Calculate coverage summary and warnings
        matched_count = sum(1 for l in selected_labels if l['status'] == 'MATCH')
        no_match_count = sum(1 for l in selected_labels if l['status'] == 'NO_MATCH')
        pending_count = sum(1 for l in selected_labels if l['status'] == 'PENDING')
        finalized_count = matched_count + no_match_count
        manual_labels_count = sum(1 for l in selected_labels if l.get('label_source') in ('manual', 'review'))

        # Save metrics.json
        metrics_summary = {
            'contract_version': CONTRACT_VERSION,
            'test': test_metrics,
            'validation': valid_metrics,
            'baseline_test': base_test_metrics,
            'baseline_validation': base_valid_metrics,
            'counts': {
                'publications': len(selected_pub_ids),
                'entries': total_entry_count,
                'candidates': total_candidate_count,
                'features': total_feature_count,
                'training_pairs': len(train_pairs),
                'train_positives': pos_count,
                'train_negatives': neg_count,
                'predictions': len(all_predictions),
            },
            'coverage': {
                'total_entries': total_entry_count,
                'matched': matched_count,
                'no_match': no_match_count,
                'pending': pending_count,
                'finalized_count': finalized_count,
                'finalized_coverage': f'{finalized_count}/{total_entry_count}',
            },
            'warnings': {
                'automatic_labels_not_independent_ground_truth': any(l.get('label_source') == 'automatic' for l in selected_labels),
                'pilot_not_final_acceptance': is_pilot,
                'manual_labels_absent': manual_labels_count == 0,
            },
        }
        metrics_file_dest = staging / 'metrics.json'
        metrics_file_dest.write_text(
            json.dumps(metrics_summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
        )
        files_manifest.append({
            'path': 'metrics.json',
            'table': 'metrics',
            'rows': 1,
            'sha256': hashlib.sha256(metrics_file_dest.read_bytes()).hexdigest(),
        })

        # Save diagnostics and review queue
        diag_path = staging / 'diagnostics' / 'author_diagnostics.json'
        diag_path.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        files_manifest.append({
            'path': 'diagnostics/author_diagnostics.json',
            'table': 'diagnostics',
            'rows': len(diagnostics),
            'sha256': hashlib.sha256(diag_path.read_bytes()).hexdigest(),
        })

        review_queue = _build_dedup_review_queue(diagnostics)
        queue_path = staging / 'diagnostics' / 'dedup_review_queue.json'
        queue_path.write_text(json.dumps(review_queue, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        files_manifest.append({
            'path': 'diagnostics/dedup_review_queue.json',
            'table': 'review_queue',
            'rows': len(review_queue),
            'sha256': hashlib.sha256(queue_path.read_bytes()).hexdigest(),
        })

        # Save run_manifest.json with resolved config, dependencies and timings
        run_manifest = {
            'contract_version': CONTRACT_VERSION,
            'created_at': datetime.now(timezone.utc).isoformat(),
            'run_fingerprint': current_fingerprint,
            'code_fingerprint': code_fp,
            'git_revision': _git_revision(),
            'random_state': config.random_state,
            'inputs': {
                'input_snapshot_id': input_snapshot_id,
                'selection_hash': selection_hash,
                'labels_hash': labels_hash,
            },
            'dependencies': _package_versions(),
            'config': {
                'contract_version': config.contract_version,
                'random_state': config.random_state,
                'matcher': asdict(config.matcher),
                'model': {
                    'kind': config.model.kind,
                    'feature_columns': list(config.model.feature_columns),
                    'random_state': config.model.random_state,
                    'class_weight': config.model.class_weight,
                    'parameters': config.model.parameters,
                    'resolved_parameters': model_bundle.config.parameters,
                },
            },
            'timings': {
                'cleaning_seconds': cleaning_time,
                'fit_seconds': fit_time,
                'score_seconds': score_time,
                'total_seconds': total_time,
            },
            'files': files_manifest,
        }
        (staging / 'run_manifest.json').write_text(
            json.dumps(run_manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
        )

        # Atomic commit: replace destination directory with rollback protection
        if output_root.exists():
            trash_dir = output_root.parent / f'.trash_run_{os.getpid()}_{int(time.time() * 1000)}'
            output_root.rename(trash_dir)
            try:
                staging.rename(output_root)
                shutil.rmtree(trash_dir, ignore_errors=True)
            except Exception:
                if trash_dir.exists() and not output_root.exists():
                    trash_dir.rename(output_root)
                raise
        else:
            staging.rename(output_root)

    return output_root
