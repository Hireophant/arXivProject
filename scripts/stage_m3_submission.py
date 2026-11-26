"""Stage the six-table M3 release from frozen inputs and Khang's predictions.

The command validates provenance and data contracts. It does not create labels,
rank candidates, or upload to Hugging Face.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow as pa
import pyarrow.parquet as pq

from src.matching.contracts import normalize_arxiv_id, parquet_schema
from src.matching.export import TABLE_PRIMARY_KEYS, create_dataset_card, stage_submission_dataset
from src.matching.inputs import compute_content_sha256
from src.matching.splitting import _selection_hash, load_selection


def verify_prediction_handoff(
    predictions_path: Path,
    manifest_path: Path,
    *,
    snapshot_id: str,
    selection_hash: str,
    labels_sha256: str,
) -> str:
    """Bind a ranked Parquet file to Khang's run and the exact release inputs."""
    predictions_path = Path(predictions_path)
    manifest_path = Path(manifest_path)
    if not predictions_path.is_file():
        raise FileNotFoundError(predictions_path)
    if not manifest_path.is_file():
        raise FileNotFoundError(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    inputs = manifest.get('inputs', {})
    for name, actual, expected in (
        ('snapshot', snapshot_id, inputs.get('input_snapshot_id')),
        ('selection', selection_hash, inputs.get('selection_hash')),
        ('labels', labels_sha256, inputs.get('labels_hash')),
    ):
        if actual != expected:
            raise ValueError(f'Prediction run {name} hash does not match release input')
    declared = [row for row in manifest.get('files', [])
                if row.get('path') == 'predictions/predictions.parquet'
                and row.get('table') == 'predictions']
    if len(declared) != 1:
        raise ValueError('Prediction run manifest must declare exactly one predictions file')
    if predictions_path.resolve() != (manifest_path.parent / declared[0]['path']).resolve():
        raise ValueError('Prediction file is outside its run manifest')
    digest = compute_content_sha256(predictions_path)
    if digest != declared[0].get('sha256'):
        raise ValueError('Prediction run predictions hash does not match file bytes')
    if pq.ParquetFile(predictions_path).metadata.num_rows != declared[0].get('rows'):
        raise ValueError('Prediction run row count does not match file')
    return digest


def stage_release(
    *,
    source_dir: Path,
    selection_dir: Path,
    labels_path: Path,
    inventory_path: Path,
    predictions_path: Path,
    prediction_run_manifest: Path,
    staging_dir: Path,
    predict_all_selected_entries: bool = False,
) -> Path:
    source_dir = Path(source_dir)
    selection_dir = Path(selection_dir)
    labels_path = Path(labels_path)
    inventory_path = Path(inventory_path)
    source_manifest = json.loads((source_dir / 'manifest.json').read_text(encoding='utf-8'))
    selection_manifest = json.loads((selection_dir / 'selection_manifest.json').read_text(encoding='utf-8'))
    selection, manual_entries = load_selection(selection_dir)
    selection_hash = _selection_hash(selection, manual_entries)
    if selection_hash != selection_manifest.get('selection_hash'):
        raise ValueError('Locked selection hash does not match its manifest')
    snapshot_id = source_manifest.get('snapshot_id')
    if snapshot_id != selection_manifest.get('metadata', {}).get('snapshot_id'):
        raise ValueError('Locked selection snapshot does not match source manifest')
    labels_sha256 = compute_content_sha256(labels_path)
    predictions_sha256 = verify_prediction_handoff(
        predictions_path, prediction_run_manifest,
        snapshot_id=snapshot_id, selection_hash=selection_hash,
        labels_sha256=labels_sha256,
    )
    inventory_sha256 = compute_content_sha256(inventory_path)
    if inventory_sha256 != selection_manifest.get('metadata', {}).get('inventory_sha256'):
        raise ValueError('Locked selection inventory hash does not match inventory file')
    inventory_manifest = {
        'snapshot_id': snapshot_id,
        'selection_hash': selection_hash,
        'labels_sha256': labels_sha256,
        'predictions_sha256': predictions_sha256,
        'inventory_sha256': inventory_sha256,
        'account_count': 12,
        'assigned_count': 20000,
    }
    return stage_submission_dataset(
        staging_dir=staging_dir,
        source_snapshot_dir=source_dir,
        predictions_path=predictions_path,
        selection_dir=selection_dir,
        labels_path=labels_path,
        allow_pilot=False,
        expected_corpus_scope=20000,
        inventory_manifest=inventory_manifest,
        inventory_path=inventory_path,
        predict_all_selected_entries=predict_all_selected_entries,
        allow_missing_source_tables=False,
        metadata={'title': 'arXiv Milestone 3 Reference Matching Dataset',
                  'dataset_mode': 'production', 'license': 'cc-by-4.0'},
    )


def split_release_by_owner(
    staged: Path, inventory_path: Path, prediction_run_manifest: Path, output_dir: Path,
) -> Path:
    """Partition the verified release by the inventory owner of each citing paper."""
    release = json.loads((staged / 'staging_manifest.json').read_text(encoding='utf-8'))
    if not release['acceptance']['final_acceptance'] or release['acceptance']['status'] != 'READY':
        raise ValueError('Verify the group release before splitting it')
    inventory_hash = compute_content_sha256(inventory_path)
    if inventory_hash != release['inventory_sha256']:
        raise ValueError('Owner inventory differs from the verified release')
    run = json.loads(prediction_run_manifest.read_text(encoding='utf-8'))
    if any(run['inputs'][key] != release[field] for key, field in (
        ('input_snapshot_id', 'snapshot_id'), ('selection_hash', 'selection_hash'),
        ('labels_hash', 'labels_sha256'),
    )):
        raise ValueError('Model run inputs differ from the verified release')
    if release['predictions_sha256'] != verify_prediction_handoff(
        prediction_run_manifest.parent / 'predictions/predictions.parquet', prediction_run_manifest,
        snapshot_id=release['snapshot_id'], selection_hash=release['selection_hash'],
        labels_sha256=release['labels_sha256'],
    ):
        raise ValueError('Staged predictions differ from the shared model run')

    owners = ('Danh', 'Khang', 'Khanh', 'Nguyen')
    owner_by_paper = {}
    account_counts = Counter()
    with inventory_path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            pid = normalize_arxiv_id(row['arxiv_id'])
            owner, account = row['owner'], row['account']
            if row['assigned'] != '1' or owner not in owners or pid in owner_by_paper:
                raise ValueError(f'Invalid or duplicate owner assignment for {pid}')
            owner_by_paper[pid] = owner
            account_counts[owner, account] += 1
    expected_accounts = {(owner, f'acc{i:02}'): count for owner in owners
                         for i, count in enumerate((1667, 1667, 1666), 1)}
    if account_counts != expected_accounts:
        raise ValueError('Inventory must cover all three assigned ranges for each of the four owners')

    output_dir.parent.mkdir(parents=True, exist_ok=True)
    if output_dir.exists():
        raise FileExistsError(output_dir)
    with TemporaryDirectory(prefix='.m3-owner-', dir=output_dir.parent) as temp:
        pending = Path(temp) / 'datasets'
        counts = {owner: dict.fromkeys(TABLE_PRIMARY_KEYS, 0) for owner in owners}
        seen_papers = set()
        for table in TABLE_PRIMARY_KEYS:
            schema = parquet_schema(table)
            folders = {owner: pending / owner / 'data' / table for owner in owners}
            for folder in folders.values():
                folder.mkdir(parents=True)
            shards = sorted((staged / 'data' / table).glob('*.parquet'))
            expected_shards = {entry['file']: entry['sha256']
                               for entry in release['tables'][table]['files']}
            if not shards or {shard.name for shard in shards} != expected_shards.keys():
                raise ValueError(f'{table}: staged shards differ from the verified release')
            for shard in shards:
                if compute_content_sha256(shard) != expected_shards[shard.name]:
                    raise ValueError(f'{table}: changed staged shard {shard.name}')
                with pq.ParquetFile(shard) as source, ExitStack() as writers:
                    by_owner = {}
                    for batch in source.iter_batches(batch_size=4096, use_threads=False):
                        indices = defaultdict(list)
                        for index, pid in enumerate(batch.column('arxiv_id').to_pylist()):
                            if pid not in owner_by_paper:
                                raise ValueError(f'{table}: no assigned owner for {pid}')
                            if table == 'papers':
                                if pid in seen_papers:
                                    raise ValueError(f'Duplicate paper in the staged release: {pid}')
                                seen_papers.add(pid)
                            indices[owner_by_paper[pid]].append(index)
                        for owner, rows in indices.items():
                            if owner not in by_owner:
                                by_owner[owner] = writers.enter_context(
                                    pq.ParquetWriter(folders[owner] / shard.name, schema)
                                )
                            by_owner[owner].write_batch(batch.take(pa.array(rows, type=pa.int32())))
                            counts[owner][table] += len(rows)
            if sum(counts[owner][table] for owner in owners) != release['tables'][table]['rows']:
                raise ValueError(f'{table}: exported row count differs from the verified release')
            for owner, folder in folders.items():
                if counts[owner][table] == 0:
                    pq.write_table(schema.empty_table(), folder / 'part-00000.parquet')
            print(f'Split {table}: {release["tables"][table]["rows"]:,} rows', flush=True)

        if seen_papers != owner_by_paper.keys():
            raise ValueError('The staged papers do not cover the four assigned ranges')
        shared = {
            'winner': run['winner'],
            'model_sha256': run['model_sha256'],
            'run_manifest_sha256': compute_content_sha256(prediction_run_manifest),
            'inventory_sha256': inventory_hash,
            'selection_hash': release['selection_hash'],
            'snapshot_id': release['snapshot_id'],
            'group_predictions_sha256': release['predictions_sha256'],
            'scope': run['scope'],
        }
        for owner in owners:
            folder = pending / owner
            create_dataset_card(folder, metadata={
                'title': f'arXiv Milestone 3 Reference Matching Dataset — {owner}',
                'description': (
                    f'The 5,000 publications assigned to {owner} across acc01–acc03. '
                    'Predictions use the shared group model for publications in the locked matching '
                    f'selection. Shared model: `{run["winner"]}`.'
                ),
            })
            (folder / 'owner-manifest.json').write_text(
                json.dumps({**shared, 'owner': owner, 'table_rows': counts[owner]}, indent=2) + '\n',
                encoding='utf-8',
            )
        (pending / 'split-manifest.json').write_text(
            json.dumps({**shared, 'owners': counts}, indent=2) + '\n', encoding='utf-8',
        )
        pending.rename(output_dir)
    return output_dir


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source-dir', 'selection-dir', 'labels-path', 'inventory-path',
                 'predictions-path', 'prediction-run-manifest', 'staging-dir'):
        parser.add_argument(f'--{name}', required=True, type=Path)
    parser.add_argument('--owner-output-dir', type=Path,
                        help='Also stage four datasets using the locked inventory ranges')
    parser.add_argument('--predict-all-selected-entries', action='store_true',
                        help='Require predictions for every BibTeX entry of the locked selection')
    args = vars(parser.parse_args())
    owner_output = args.pop('owner_output_dir')
    print('Validating and staging the six group tables', flush=True)
    staged = stage_release(**args)
    acceptance = json.loads((staged / 'staging_manifest.json').read_text(encoding='utf-8'))['acceptance']
    if acceptance['status'] != 'READY' or not acceptance['final_acceptance']:
        raise RuntimeError(f"Submission is not READY: {acceptance['blockers']}")
    if owner_output is not None:
        print(split_release_by_owner(staged, args['inventory_path'],
                                     args['prediction_run_manifest'], owner_output))
    else:
        print(staged)


if __name__ == '__main__':
    main()
