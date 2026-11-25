"""Stage the six-table M3 release from frozen inputs and Khang's predictions.

The command validates provenance and data contracts. It does not create labels,
rank candidates, or upload to Hugging Face.
"""

import argparse
import json
from pathlib import Path

import pyarrow.parquet as pq

from src.matching.export import stage_submission_dataset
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
        allow_missing_source_tables=False,
        metadata={'title': 'arXiv Milestone 3 Reference Matching Dataset',
                  'dataset_mode': 'production', 'license': 'cc-by-4.0'},
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source-dir', 'selection-dir', 'labels-path', 'inventory-path',
                 'predictions-path', 'prediction-run-manifest', 'staging-dir'):
        parser.add_argument(f'--{name}', required=True, type=Path)
    args = parser.parse_args()
    staged = stage_release(**vars(args))
    acceptance = json.loads((staged / 'staging_manifest.json').read_text(encoding='utf-8'))['acceptance']
    if acceptance['status'] != 'READY' or not acceptance['final_acceptance']:
        raise RuntimeError(f"Submission is not READY: {acceptance['blockers']}")
    print(staged)


if __name__ == '__main__':
    main()
