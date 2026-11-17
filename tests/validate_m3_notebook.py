"""Execute actual M3 notebook in a fresh Jupyter kernel to smoke test integration.

Run from repo root:
python tests/validate_m3_notebook.py [--mode auto|real|synthetic]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile


def smoke_test_notebook(mode: str = 'auto'):
    repo = Path(__file__).resolve().parents[1]
    nb_path = repo / 'src' / 'notebooks' / 'milestone3.ipynb'
    if not nb_path.is_file():
        raise FileNotFoundError(f'Missing notebook: {nb_path}')

    import nbformat
    from nbconvert.preprocessors import ExecutePreprocessor

    notebook = nbformat.read(nb_path, as_version=4)

    with tempfile.TemporaryDirectory() as tmp:
        work_dir = Path(tmp)
        ws_dir = work_dir / 'workspace'
        out_dir = work_dir / 'output'
        staging_dir = work_dir / 'staging'

        ws_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)
        staging_dir.mkdir(parents=True, exist_ok=True)

        # Check real sources availability
        m2_drive = Path(r"G:\My Drive\arXivProject\Milestone2\Danh\f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9\full\full.tar.gz")
        m1_drive = Path(r"G:\My Drive\arXivProject\preparationM2\transport\Danh-f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9-e4ff93e7.zip")
        has_real_sources = m2_drive.is_file() and m1_drive.is_file()

        if mode == 'real':
            if not has_real_sources:
                raise FileNotFoundError(f'Real sources not found on G:\\My Drive; aborting mode=real.')
            use_synthetic = False
        elif mode == 'synthetic':
            use_synthetic = True
        else:  # auto
            use_synthetic = not has_real_sources

        execution_mode = 'SYNTHETIC_PORTABLE' if use_synthetic else 'REAL_DATA_PILOT'
        print(f'[VALIDATE_NOTEBOOK] Selected mode: {execution_mode} (input mode parameter: {mode})')

        for cell in notebook['cells']:
            if cell['cell_type'] == 'code' and 'tags' in cell.get('metadata', {}) and 'parameters' in cell['metadata']['tags']:
                overrides = (
                    f"\n# Automated Smoke Test Path Overrides\n"
                    f"WORKSPACE_DIR = Path(r'{ws_dir}')\n"
                    f"PACK_DIR = WORKSPACE_DIR / 'staged_m1_m2_pack'\n"
                    f"SELECTION_DIR = WORKSPACE_DIR / 'selection'\n"
                    f"LABELS_PATH = WORKSPACE_DIR / 'labels.jsonl'\n"
                    f"OUTPUT_ROOT = Path(r'{out_dir}')\n"
                    f"STAGING_DIR = Path(r'{staging_dir}')\n"
                    f"ALLOW_PILOT = True\n"
                    f"PILOT_AUTO_ONLY = True\n"
                    f"USE_SYNTHETIC = {use_synthetic}\n"
                    f"PILOT_PUBLICATIONS_COUNT = 10\n"
                )
                if isinstance(cell['source'], list):
                    cell['source'] = ''.join(cell['source']) + overrides
                else:
                    cell['source'] += overrides
                break

        # Execute in fresh kernel via ExecutePreprocessor
        ep = ExecutePreprocessor(timeout=600, kernel_name='python3')
        ep.preprocess(notebook, {'metadata': {'path': str(repo)}})

        # Assertions
        metrics_file = out_dir / 'metrics.json'
        if not metrics_file.is_file():
            raise AssertionError('Notebook execution did not produce metrics.json')
        metrics = json.loads(metrics_file.read_text('utf-8'))
        if 'test' not in metrics or 'validation' not in metrics:
            raise AssertionError('metrics.json missing test or validation metrics')

        predictions_file = out_dir / 'predictions' / 'predictions.parquet'
        if not predictions_file.is_file():
            raise AssertionError('Notebook execution did not produce predictions.parquet')

        if not (staging_dir / 'README.md').is_file():
            raise AssertionError('Notebook execution did not produce staging dataset card')

        result = {
            'status': 'SUCCESS',
            'notebook': str(nb_path),
            'execution_mode': execution_mode,
            'metrics_summary': metrics['test'],
            'predictions_parquet': str(predictions_file),
            'staging_dataset_card': str(staging_dir / 'README.md'),
        }
        print(json.dumps(result, indent=2))
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Smoke test Milestone 3 notebook in fresh kernel.')
    parser.add_argument('--mode', choices=['auto', 'real', 'synthetic'], default='auto',
                        help='Execution mode: auto (default), real, or synthetic.')
    args = parser.parse_args()
    smoke_test_notebook(mode=args.mode)
