"""The export handoff must use Khang's ranked predictions unchanged."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

from src.matching.contracts import parquet_schema


class PredictionHandoffTests(unittest.TestCase):
    def test_prediction_handoff_binds_run_to_inputs_and_file(self):
        from scripts.stage_m3_submission import verify_prediction_handoff

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pred = root / 'predictions' / 'predictions.parquet'
            pred.parent.mkdir()
            row = dict(arxiv_id='2606.10001', citation_key='k1', partition='train',
                       groundtruth_arxiv_id='2101.00027', cand_1='2101.00001',
                       cand_2='2101.00027', cand_3=None, cand_4=None, cand_5=None)
            pq.write_table(pa.Table.from_pylist([row], schema=parquet_schema('predictions')), pred)
            manifest = {
                'inputs': {'input_snapshot_id': 'a' * 64, 'selection_hash': 'b' * 64,
                           'labels_hash': 'c' * 64},
                'files': [{'path': 'predictions/predictions.parquet', 'table': 'predictions',
                           'rows': 1, 'sha256': hashlib.sha256(pred.read_bytes()).hexdigest()}],
            }
            manifest_path = root / 'run_manifest.json'
            manifest_path.write_text(json.dumps(manifest), encoding='utf-8')

            digest = verify_prediction_handoff(
                pred, manifest_path, snapshot_id='a' * 64,
                selection_hash='b' * 64, labels_sha256='c' * 64,
            )
            self.assertEqual(digest, manifest['files'][0]['sha256'])
            self.assertEqual(pq.read_table(pred).to_pylist()[0]['cand_1'], '2101.00001')

            with self.assertRaisesRegex(ValueError, 'labels hash'):
                verify_prediction_handoff(
                    pred, manifest_path, snapshot_id='a' * 64,
                    selection_hash='b' * 64, labels_sha256='d' * 64,
                )

            manifest['files'][0]['rows'] = 2
            manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'row count'):
                verify_prediction_handoff(
                    pred, manifest_path, snapshot_id='a' * 64,
                    selection_hash='b' * 64, labels_sha256='c' * 64,
                )

            manifest['files'][0]['rows'] = 1
            manifest['files'][0]['sha256'] = '0' * 64
            manifest_path.write_text(json.dumps(manifest), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'predictions hash'):
                verify_prediction_handoff(
                    pred, manifest_path, snapshot_id='a' * 64,
                    selection_hash='b' * 64, labels_sha256='c' * 64,
                )
