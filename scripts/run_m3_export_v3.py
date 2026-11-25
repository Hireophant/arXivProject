"""Build or independently verify a local M3 v3 review package."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import pyarrow as pa
import pyarrow.parquet as pq

from scripts.adjudicate_v3 import CONFIG as ADJUDICATION_CONFIG, DISPUTED_RULES, adjudicate_publication, summarize_disputed
from scripts.prepare_m3_train_rule_review import write_json
from scripts.review_m3_v3_train import _index, _key, _load_overlays, _load_published, _read_jsonl
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import normalize_arxiv_id, parquet_schema, validate_records
from src.matching.evaluation import rank_candidates
from src.matching.export import check_parquet_schema, export_predictions
from src.matching.features import build_features
from src.matching.inputs import _read_table, _safe_file, _snapshot, compute_content_sha256, read_annotation_csv
from src.matching.labelling import validate_labels
from src.matching.modeling import baseline_scores
from src.matching.splitting import load_selection, validate_selection

SOURCE_TABLES = ('papers', 'references', 'elements', 'hierarchy', 'bibtex')
SELECTION_FILES = ('publications.csv', 'manual_entries.csv', 'selection_manifest.json')
REVIEW_STATUS = 'REVIEW_REQUIRED'


def _pending_evidence(label, entries, partitions, queue):
    key = _key(label)
    if partitions[key[0]] != 'train' or not queue:
        return None
    if key in queue:
        return queue[key]
    entry = entries[key]
    evidence = json.loads(label['evidence'])
    return dict(
        arxiv_id=label['arxiv_id'], citation_key=label['citation_key'],
        reason=evidence['rule'], published_rule=evidence.get('published_rule'),
        title=entry['title'], authors=entry['authors'],
        doi=entry['doi'], url=entry['url'], year=entry['year'],
        candidate_evidence=evidence,
    )


def _write_jsonl(path, rows):
    with path.open('w', encoding='utf-8', newline='\n') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')


def validate_prediction_coverage(predictions, labels, partitions):
    """Require precisely one prediction per combined label row, including pending keys."""
    predictions, labels = _index(predictions), _index(labels)
    missing, extra = labels.keys() - predictions.keys(), predictions.keys() - labels.keys()
    if missing or extra:
        raise ValueError(f'Prediction key mismatch: {len(missing)} missing; {len(extra)} without labels')
    for key, row in predictions.items():
        if row['partition'] != partitions.get(key[0]):
            raise ValueError(f'Prediction partition mismatch for {key!r}')
        if row['groundtruth_arxiv_id'] != labels[key]['groundtruth_arxiv_id']:
            raise ValueError(f'Prediction ground truth differs from label for {key!r}')


def build_review_predictions(entries, references, labels, partitions):
    entries, labels = _index(entries), _index(labels)
    if labels.keys() - entries.keys():
        raise ValueError('Label keys are missing from BibTeX')
    by_pub, pools = defaultdict(list), defaultdict(list)
    for key in sorted(labels):
        by_pub[key[0]].append(entries[key])
    for ref in references:
        pools[ref['arxiv_id']].append(ref)
    predictions = []
    for pid, labeled_entries in by_pub.items():
        features = build_features([clean_entry(row) for row in labeled_entries],
                                  [clean_reference(row) for row in pools[pid]])
        scores = baseline_scores(features)
        ranked = rank_candidates(scores, labeled_entries, partitions)
        for row in ranked:
            row['groundtruth_arxiv_id'] = labels[_key(row)]['groundtruth_arxiv_id']
        predictions.extend(ranked)
    validate_prediction_coverage(predictions, labels.values(), partitions)
    return predictions


def _file_info(path):
    return dict(sha256=compute_content_sha256(path), bytes=path.stat().st_size)


def _reference_key(row):
    return row['arxiv_id'], row['ref_arxiv_id']


def _correct_references(references, corrections):
    originals = {_reference_key(row): row for row in references}
    changes = {}
    for row in corrections:
        key = _reference_key(row)
        original = originals.get(key)
        if (key in changes or original is None or row['expected_ref_title'] != original['ref_title']
                or ('expected_ref_authors' in row and row['expected_ref_authors'] != original['ref_authors'])
                or normalize_arxiv_id(row['source_url']) != key[1]):
            raise ValueError(f'Reference correction does not match archived row or source: {key!r}')
        changes[key] = dict(original, ref_title=row['ref_title'], ref_authors=row['ref_authors'])
    validate_records('references', list(changes.values()))
    return changes


def _copy_source_tables(corpus, manifest, output, overlays, reference_patches):
    updated = set()
    updates_by_table = {'bibtex': (_key, overlays), 'references': (_reference_key, reference_patches)}
    for source in manifest['files']:
        table = source['table']
        if table not in SOURCE_TABLES:
            continue
        path = _safe_file(corpus, source['path'])
        output_path = output / 'data' / table / path.name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if output_path.exists() or path.suffix != '.parquet':
            raise ValueError(f'Unexpected corpus shard: {path}')
        parquet = pq.ParquetFile(path)
        if (compute_content_sha256(path) != source['sha256']
                or parquet.metadata.num_rows != source['rows']):
            raise ValueError(f'Corpus shard differs from pinned manifest: {path}')
        if table in updates_by_table and updates_by_table[table][1]:
            get_key, patches = updates_by_table[table]
            pids = {key[0] for key in patches}
            ids = parquet.read(columns=['arxiv_id']).column('arxiv_id').unique().to_pylist()
            if pids.intersection(ids):
                rows = parquet.read().to_pylist()
                changed = {_key_value for row in rows if (_key_value := get_key(row)) in patches}
                if changed:
                    if table == 'references':
                        origin = output / 'review_inputs' / 'original_reference_shards' / path.name
                        origin.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(path, origin)
                    replacements = [patches.get(get_key(row), row) for row in rows]
                    pq.write_table(pa.Table.from_pylist(replacements, schema=parquet_schema(table)), output_path)
                    updated.update((table, key) for key in changed)
                    continue
        shutil.copyfile(path, output_path)
    expected = {(table, key) for table, (_, patches) in updates_by_table.items() for key in patches}
    if updated != expected:
        raise ValueError('Staged tables do not contain every requested source correction')


def _table_inventory(root):
    tables = {}
    for table in (*SOURCE_TABLES, 'predictions'):
        files = {}
        for path in sorted((root / 'data' / table).glob('*.parquet')):
            parquet = pq.ParquetFile(path)
            check_parquet_schema(parquet.schema_arrow, parquet_schema(table), table, path.name)
            files[path.relative_to(root).as_posix()] = dict(rows=parquet.metadata.num_rows, **_file_info(path))
        if not files:
            raise ValueError(f'Missing Parquet shards for {table}')
        tables[table] = dict(rows=sum(item['rows'] for item in files.values()), files=files)
    return tables


def _check_label_registry(publications, manual, labels, entries, references):
    validate_labels(labels, entries, references)
    selected_pools = {row['arxiv_id']: row['pool'] for row in publications}
    expected_auto = {_key(row) for row in entries if selected_pools[row['arxiv_id']] == 'automatic'}
    keys_by_source = defaultdict(set)
    for row in labels:
        keys_by_source[row['label_source']].add(_key(row))
    if keys_by_source['automatic'] != expected_auto or keys_by_source['manual'] != set(_index(manual)):
        raise ValueError('Combined labels differ from locked automatic or manual keys')


def _package_labels(root, labels, selection, source_snapshot, *, final_arbitration_policy=None, heldout_protocol=None):
    labels_path = root / 'automatic_labels.jsonl'
    _write_jsonl(labels_path, labels)
    archive = root / 'automatic-v3-review.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED) as bundle:
        bundle.write(labels_path, labels_path.name)
    counts = Counter(row['status'] for row in labels)
    package_status = REVIEW_STATUS if counts.get('PENDING', 0) else 'AWAITING_APPROVAL'
    payload = dict(
        status=package_status, selection_hash=selection['selection_hash'], source_snapshot=source_snapshot,
        counts=counts, files={
            archive.name: _file_info(archive), labels_path.name: _file_info(labels_path),
        },
    )
    if final_arbitration_policy is not None:
        payload['final_arbitration_policy'] = final_arbitration_policy
    if heldout_protocol is not None:
        payload['heldout_protocol'] = heldout_protocol
    write_json(root / 'automatic-v3-review-manifest.json', payload)


def _write_package_zip(output):
    zip_path = output.with_name(f'{output.name}.zip')
    sha_path = zip_path.with_name(f'{zip_path.name}.sha256')
    with ZipFile(zip_path, 'w', ZIP_DEFLATED) as bundle:
        for file_path in sorted(output.rglob('*')):
            if file_path.is_file():
                bundle.write(file_path, f'{output.name}/{file_path.relative_to(output).as_posix()}')
    digest = compute_content_sha256(zip_path)
    sha_path.write_text(f'{digest}  {zip_path.name}\n', encoding='utf-8')
    return zip_path, sha_path


def build_package(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temporary:
        temporary = Path(temporary)
        root = temporary / 'review'
        locked = root / 'locked_selection'
        locked.mkdir(parents=True)
        for name in SELECTION_FILES:
            shutil.copyfile(args.locked / name, locked / name)

        inputs = root / 'review_inputs'
        inputs.mkdir()
        source_approval = args.published.with_name(args.published.stem + '-manifest.json')
        shutil.copyfile(args.published, inputs / args.published.name)
        shutil.copyfile(source_approval, inputs / source_approval.name)
        for source, name in (
            (args.source_reviews, 'source_reviews.jsonl'),
            (args.historical_reviews, 'historical_reviews.jsonl'),
            (args.trace, 'citation_trace.jsonl'),
            (args.archive_reviews, 'archive_reviews.jsonl'),
            (args.reference_corrections, 'reference_corrections.jsonl'),
        ):
            if source is not None:
                shutil.copyfile(source, inputs / name)
        queue_path = args.review_queue
        for evidence in args.source_evidence:
            target = inputs / evidence.name
            if target.exists():
                raise ValueError(f'Duplicate evidence artifact: {evidence.name}')
            if evidence.is_dir():
                shutil.copytree(evidence, target)
            else:
                shutil.copyfile(evidence, target)
                if evidence == queue_path:
                    queue_path = target

        overlay_dir = root / 'm2_overlays'
        overlay_dir.mkdir()
        for path in args.m2_bibtex:
            name = path.parent.name if path.name == 'bibtex.jsonl' else path.stem
            target = overlay_dir / f'{name}.jsonl'
            if target.exists():
                raise ValueError(f'Duplicate M2 overlay file: {target.name}')
            shutil.copyfile(path, target)
        manual_labels = [row for path in args.manual_labels for row in read_annotation_csv(path)]
        queue = _read_jsonl(queue_path) if queue_path else {}
        if getattr(args, 'finalize_pending', False):
            _build_staged_package(args.source, root, args.published.name, manual_labels, queue, final_arbitration=True)
        else:
            _build_staged_package(args.source, root, args.published.name, manual_labels, queue)
        verify_package(root)
        root.rename(args.output)
    if getattr(args, 'zip', False):
        _write_package_zip(args.output)


def _build_staged_package(source, root, archive_name, manual_labels, queue, *, final_arbitration=False):
    locked = root / 'locked_selection'
    inputs = root / 'review_inputs'
    selection = json.loads((locked / 'selection_manifest.json').read_bytes())
    publications, manual_keys = load_selection(locked)
    if selection['metadata']['status'] != 'locked' or any(pub['status'] != 'locked' for pub in publications):
        raise ValueError('Expected locked M3 selection')
    corpus = source / 'corpus'
    inventory = root / 'common_inventory.csv'
    shutil.copyfile(source / inventory.name, inventory)
    shutil.copyfile(corpus / 'manifest.json', root / 'source_manifest.json')
    manifest = json.loads((root / 'source_manifest.json').read_bytes())
    if (manifest['snapshot_id'] != selection['metadata']['snapshot_id']
            or manifest['snapshot_id'] != _snapshot(manifest)
            or compute_content_sha256(inventory) != selection['metadata']['inventory_sha256']):
        raise ValueError('Corpus provenance differs from locked selection')
    partitions = {row['arxiv_id']: row['partition'] for row in publications}
    automatic = {row['arxiv_id'] for row in publications if row['pool'] == 'automatic'}
    published = _load_published(inputs / archive_name, automatic, selection)
    entries = _index(_read_table(corpus, manifest, 'bibtex', filter_pids=set(partitions)))
    overlays = _load_overlays(sorted((root / 'm2_overlays').glob('*.jsonl')), entries)
    entries.update(overlays)
    if published.keys() != {key for key in entries if key[0] in automatic}:
        raise ValueError('Published automatic labels differ from locked registry')
    references = _read_table(corpus, manifest, 'references', filter_pids=set(partitions))
    corrections = []
    correction_file = inputs / 'reference_corrections.jsonl'
    if correction_file.exists():
        corrections = [json.loads(line) for line in correction_file.read_text('utf-8').splitlines() if line]
    if any(partitions.get(row['arxiv_id']) != 'train' for row in corrections):
        raise ValueError('Source corrections in a train review must refer to train publications')
    reference_patches = _correct_references(references, corrections)
    references = [reference_patches.get(_reference_key(row), row) for row in references]
    pools, by_pub = defaultdict(list), defaultdict(list)
    for row in references:
        pools[row['arxiv_id']].append(row)
    for key in sorted(entries):
        by_pub[key[0]].append(entries[key])
    reviews = _read_jsonl(inputs / 'historical_reviews.jsonl')
    archive_reviews = inputs / 'archive_reviews.jsonl'
    if archive_reviews.exists():
        reviews.update(_read_jsonl(archive_reviews))
    reviews.update(_read_jsonl(inputs / 'source_reviews.jsonl'))
    trace = _read_jsonl(inputs / 'citation_trace.jsonl')
    train = {key for key in published if partitions[key[0]] == 'train'}
    if (reviews.keys() | trace.keys()) - train:
        raise ValueError('Source decisions and development trace must be automatic train keys')
    labels, checks = [], []
    for pid in sorted(automatic):
        if final_arbitration:
            pub_labels, pub_checks = adjudicate_publication(
                pid, by_pub[pid], pools[pid], published, reviews, trace, manifest['m1_readiness'][pid],
                final_arbitration=True,
            )
        else:
            pub_labels, pub_checks = adjudicate_publication(
                pid, by_pub[pid], pools[pid], published, reviews, trace, manifest['m1_readiness'][pid],
            )
        labels.extend(pub_labels)
        checks.extend(pub_checks)
    combined = manual_labels + labels
    _check_label_registry(publications, manual_keys, combined, entries.values(), references)
    print(f'Reviewed {len(checks)} disputed keys; {len(combined)} combined labels', flush=True)
    predictions = build_review_predictions(entries.values(), references, combined, partitions)
    print(f'Ranked {len(predictions)} keys with the feature baseline', flush=True)

    resolved_by_partition = {'train': {}, 'valid': {}, 'test': {}}
    arbitrated_by_partition = {'train': 0, 'valid': 0, 'test': 0}
    for row in labels:
        part = partitions[row['arxiv_id']]
        ev = json.loads(row['evidence'])
        if ev.get('prior_status') == 'PENDING':
            rule_name = ev.get('rule', 'unknown')
            key_str = f"{row['status']}:{rule_name}"
            resolved_by_partition[part][key_str] = resolved_by_partition[part].get(key_str, 0) + 1
            if rule_name.startswith('final_arbitration_'):
                arbitrated_by_partition[part] += 1

    final_arbitration_policy = dict(
        enabled=bool(final_arbitration),
        rule_version=ADJUDICATION_CONFIG.rule_version,
        unresolved_default_status='NO_MATCH',
        groundtruth_arxiv_id=None,
        reviewer=None,
        policy=(
            'Maximize deterministic local M1/M2/TeX/cached-metadata reconciliation on train '
            'and generalizable local matching/pool-exclusion first; finalize any remaining '
            'evidence-lacking or unexcluded conflicting cases conservatively to NO_MATCH '
            'with prior evidence preserved and reviewer=null (never guess an unverified MATCH).'
        ),
        resolved_from_pending_by_partition=resolved_by_partition,
        final_arbitrated_counts_by_partition=arbitrated_by_partition,
    )
    heldout_protocol = dict(
        strict_blind=True,
        manual_heldout_inspected=False,
        per_paper_heldout_tuning=False,
        train_only_review_artifacts=[
            'archive_reviews', 'source_reviews', 'historical_reviews',
            'citation_trace', 'reference_corrections', 'm2_overlays',
        ],
        heldout_resolution_basis=(
            'Generalizable matcher and final arbitration policy validated on train '
            'over locked corpus bibtex/references tables only.'
        ),
    )

    auto_status = Counter(row['status'] for row in labels)
    package_status = REVIEW_STATUS if auto_status.get('PENDING', 0) else 'AWAITING_APPROVAL'

    _copy_source_tables(corpus, manifest, root, overlays, reference_patches)
    _package_labels(
        root, labels, selection, manifest['snapshot_id'],
        final_arbitration_policy=final_arbitration_policy,
        heldout_protocol=heldout_protocol,
    )
    _write_jsonl(root / 'combined_labels.jsonl', combined)
    _write_jsonl(root / 'disputed_case_review.jsonl', checks)
    _write_jsonl(root / 'pending_reviews.jsonl', (
        dict(arxiv_id=label['arxiv_id'], citation_key=label['citation_key'],
             partition=partitions[label['arxiv_id']],
             evidence=_pending_evidence(label, entries, partitions, queue))
        for label in labels if label['status'] == 'PENDING'
    ))
    pred_path = root / 'data' / 'predictions' / 'part-00000.parquet'
    pred_path.parent.mkdir()
    export_predictions(predictions, pred_path, candidate_pool={
        (row['arxiv_id'], row['ref_arxiv_id']) for row in references
    })
    write_json(root / 'staging_manifest.json', dict(
        status=package_status, final_acceptance=False, selection_hash=selection['selection_hash'],
        source_snapshot=manifest['snapshot_id'], published_archive=archive_name,
        ranking='m3-feature-baseline', prediction_scope='combined_label_keys',
        label_rows=len(combined), automatic_status=auto_status,
        disputed_groups=summarize_disputed(checks), m2_overlay_rows=len(overlays),
        reference_correction_rows=len(reference_patches),
        final_arbitration_policy=final_arbitration_policy,
        heldout_protocol=heldout_protocol,
        tables=_table_inventory(root), artifacts={
            path.relative_to(root).as_posix(): _file_info(path)
            for path in sorted(root.rglob('*')) if path.is_file()
            and not path.relative_to(root).as_posix().startswith('data/')
        },
    ))


def verify_package(root, *, verify_ranking=False):
    manifest = json.loads((root / 'staging_manifest.json').read_bytes())
    expected_status = REVIEW_STATUS if manifest.get('automatic_status', {}).get('PENDING', 0) else 'AWAITING_APPROVAL'
    if (manifest['status'] not in {'REVIEW_REQUIRED', 'AWAITING_APPROVAL'}
            or manifest['status'] != expected_status
            or manifest['final_acceptance'] is not False
            or manifest['prediction_scope'] != 'combined_label_keys'):
        raise ValueError('Package is outside the v3 review protocol')
    if _table_inventory(root) != manifest['tables']:
        raise ValueError('Parquet tables differ from staging manifest')
    for name, expected in manifest['artifacts'].items():
        if _file_info(_safe_file(root, name)) != expected:
            raise ValueError(f'Artifact differs from staging manifest: {name}')
    locked = root / 'locked_selection'
    publications, manual_keys = load_selection(locked)
    selection = json.loads((locked / 'selection_manifest.json').read_bytes())
    source = json.loads((root / 'source_manifest.json').read_bytes())
    if (selection['selection_hash'] != manifest['selection_hash']
            or selection['metadata']['snapshot_id'] != manifest['source_snapshot']
            or _snapshot(source) != manifest['source_snapshot']
            or compute_content_sha256(root / 'common_inventory.csv') != selection['metadata']['inventory_sha256']):
        raise ValueError('Lock, corpus or inventory differs from staging provenance')
    labels = list(_read_jsonl(root / 'combined_labels.jsonl').values())
    auto = _read_jsonl(root / 'automatic_labels.jsonl')
    label_manifest = json.loads((root / 'automatic-v3-review-manifest.json').read_bytes())
    archive = root / 'automatic-v3-review.zip'
    with ZipFile(archive) as bundle, bundle.open('automatic_labels.jsonl') as stream:
        embedded = sha256(stream.read()).hexdigest()
    if (auto != _index(row for row in labels if row['label_source'] == 'automatic')
            or label_manifest['status'] != manifest['status']
            or embedded != label_manifest['files']['automatic_labels.jsonl']['sha256']
            or label_manifest['files'][archive.name] != _file_info(archive)
            or embedded != compute_content_sha256(root / 'automatic_labels.jsonl')
            or len(labels) != manifest['label_rows']
            or Counter(row['status'] for row in auto.values()) != manifest['automatic_status']):
        raise ValueError('Combined and packaged labels differ')
    if manifest['status'] == 'AWAITING_APPROVAL':
        for required_key in ('final_arbitration_policy', 'heldout_protocol'):
            if required_key not in manifest or required_key not in label_manifest:
                raise ValueError(f'Missing {required_key} in AWAITING_APPROVAL manifest')
    partitions = {row['arxiv_id']: row['partition'] for row in publications}
    queue_file = root / 'pending_reviews.jsonl'
    if queue_file.exists():
        queue = _read_jsonl(queue_file)
        if (queue.keys() != {key for key, row in auto.items() if row['status'] == 'PENDING'}
                or any(row['partition'] != partitions[key[0]] for key, row in queue.items())):
            raise ValueError('Review queue differs from the unfinished automatic labels')
        if manifest['status'] == 'AWAITING_APPROVAL' and queue:
            raise ValueError('pending_reviews.jsonl must have 0 rows when status is AWAITING_APPROVAL')
    elif manifest['status'] == 'AWAITING_APPROVAL':
        raise ValueError('Missing pending_reviews.jsonl')
    filters = [('arxiv_id', 'in', list(partitions))]
    entries = pq.read_table(root / 'data' / 'bibtex', filters=filters).to_pylist()
    references = pq.read_table(root / 'data' / 'references', filters=filters).to_pylist()
    _check_label_registry(publications, manual_keys, labels, entries, references)
    entries_by_key = _index(entries)
    overlays = _load_overlays(sorted((root / 'm2_overlays').glob('*.jsonl')), entries_by_key)
    if len(overlays) != manifest['m2_overlay_rows'] or any(entries_by_key[key] != row for key, row in overlays.items()):
        raise ValueError('Staged BibTeX does not include the supplied M2 overlays')
    staged_source = {name: info for table in SOURCE_TABLES
                     for name, info in manifest['tables'][table]['files'].items()}
    expected_source = {f"data/{item['table']}/{Path(item['path']).name}": item
                       for item in source['files'] if item['table'] in SOURCE_TABLES}
    if staged_source.keys() != expected_source.keys():
        raise ValueError('Staged source shard names differ from the original corpus')
    overlay_pids = sorted({key[0] for key in overlays})
    correction_file = root / 'review_inputs' / 'reference_corrections.jsonl'
    corrections = [json.loads(line) for line in correction_file.read_text('utf-8').splitlines() if line] if correction_file.exists() else []
    verified_corrections = set()
    for name, expected in expected_source.items():
        actual = staged_source[name]
        if actual['rows'] != expected['rows']:
            raise ValueError(f'Staged shard row count differs from corpus: {name}')
        if actual['sha256'] != expected['sha256']:
            if expected['table'] == 'references' and corrections:
                original = root / 'review_inputs' / 'original_reference_shards' / Path(name).name
                if compute_content_sha256(original) != expected['sha256']:
                    raise ValueError(f'Original reference shard hash mismatch: {name}')
                original_rows = pq.read_table(original).to_pylist()
                keys = {_reference_key(row) for row in original_rows}
                patch = _correct_references(original_rows, [row for row in corrections if _reference_key(row) in keys])
                if not patch or pq.read_table(root / name).to_pylist() != [patch.get(_reference_key(row), row) for row in original_rows]:
                    raise ValueError(f'Reference shard differs beyond verified corrections: {name}')
                verified_corrections.update(patch)
                continue
            if (expected['table'] != 'bibtex' or not overlay_pids or not pq.read_table(
                    root / name, columns=['arxiv_id'], filters=[('arxiv_id', 'in', overlay_pids)]).num_rows):
                raise ValueError(f'Staged content differs from corpus outside the M2 overlays: {name}')
    if len(verified_corrections) != len(corrections) or len(corrections) != manifest.get('reference_correction_rows', 0):
        raise ValueError('Could not verify every reference correction')
    published = _load_published(_safe_file(root / 'review_inputs', manifest['published_archive']),
                                {row['arxiv_id'] for row in publications if row['pool'] == 'automatic'}, selection)
    disputed = {}
    for key, label in published.items():
        rule = json.loads(label['evidence']).get('rule')
        if label['status'] == 'NO_MATCH' and rule in DISPUTED_RULES:
            disputed[key] = rule
    checks = _read_jsonl(root / 'disputed_case_review.jsonl')
    if (checks.keys() != disputed.keys() or summarize_disputed(checks.values()) != manifest['disputed_groups']
            or any(row['published_rule'] != disputed[key] or row['status'] != auto[key]['status']
                   or row['groundtruth_arxiv_id'] != auto[key]['groundtruth_arxiv_id']
                   or row['doi'] != entries_by_key[key]['doi'] for key, row in checks.items())):
        raise ValueError('Disputed case ledger differs from published cohorts or reviewed labels')
    predictions = pq.read_table(root / 'data' / 'predictions').to_pylist()
    validate_records('predictions', predictions)
    validate_prediction_coverage(predictions, labels, partitions)
    pool = {(row['arxiv_id'], row['ref_arxiv_id']) for row in references}
    for row in predictions:
        for position in range(1, 6):
            candidate = row[f'cand_{position}']
            if candidate is not None and (row['arxiv_id'], candidate) not in pool:
                raise ValueError(f'Prediction candidate outside pool for {_key(row)!r}')
    if verify_ranking and _index(predictions) != _index(build_review_predictions(entries, references, labels, partitions)):
        raise ValueError('Predictions differ from independent feature-based rankings')
    return manifest


def freeze_preflight(root):
    manifest = verify_package(root)
    publications, _ = load_selection(root / 'locked_selection')
    partitions = {row['arxiv_id']: row['partition'] for row in publications if row['pool'] == 'automatic'}
    expected = {'train': 1990, 'valid': 4, 'test': 4}
    labels = _read_jsonl(root / 'automatic_labels.jsonl')
    counts = {part: Counter() for part in expected}
    blocked_publications = defaultdict(set)
    if Counter(partitions.values()) != expected or len(labels) != 90000:
        raise ValueError('Freeze requires the full locked automatic selection and 90,000 citation records')
    for (pid, _), label in labels.items():
        part = partitions[pid]
        counts[part][label['status']] += 1
        if label['status'] == 'PENDING':
            blocked_publications[part].add(pid)
    blockers = {part: dict(pending=counts[part]['PENDING'],
                           affected_publications=len(blocked_publications[part]))
                for part in counts if counts[part]['PENDING']}
    if not blockers:
        all_pids = {row['arxiv_id'] for row in publications}
        paper_ids = pq.read_table(root / 'data' / 'papers', columns=['arxiv_id']).column('arxiv_id').to_pylist()
        entries = pq.read_table(root / 'data' / 'bibtex', filters=[('arxiv_id', 'in', sorted(all_pids))]).to_pylist()
        combined_labels = list(_read_jsonl(root / 'combined_labels.jsonl').values())
        validate_selection(
            publications, combined_labels, corpus_count=len(paper_ids),
            allow_pilot=False, registry=paper_ids, entries=entries,
        )
    return dict(status='REVIEW_REQUIRED' if blockers else 'AWAITING_APPROVAL',
                selection_hash=manifest['selection_hash'], source_snapshot=manifest['source_snapshot'],
                labels_sha256=manifest['artifacts']['automatic_labels.jsonl']['sha256'],
                by_partition=counts, blockers=blockers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    build = commands.add_parser('build')
    for name in ('locked', 'source', 'published', 'trace', 'historical_reviews', 'source_reviews', 'output'):
        build.add_argument(name, type=Path)
    build.add_argument('--manual-labels', type=Path, nargs='+', required=True)
    build.add_argument('--archive-reviews', type=Path)
    build.add_argument('--reference-corrections', type=Path)
    build.add_argument('--review-queue', type=Path)
    build.add_argument('--source-evidence', type=Path, action='append', default=[])
    build.add_argument('--m2-bibtex', type=Path, action='append', default=[])
    build.add_argument('--finalize-pending', action='store_true')
    build.add_argument('--zip', action='store_true')
    verify = commands.add_parser('verify')
    verify.add_argument('output', type=Path)
    verify.add_argument('--verify-ranking', action='store_true')
    preflight = commands.add_parser('freeze-preflight')
    preflight.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.command == 'build':
        build_package(args)
    elif args.command == 'freeze-preflight':
        print(json.dumps(freeze_preflight(args.output), indent=2))
    else:
        manifest = verify_package(args.output, verify_ranking=args.verify_ranking)
        print(f"Verified {manifest['label_rows']} label/prediction keys and all six tables ({manifest['status']})")


if __name__ == '__main__':
    main()
