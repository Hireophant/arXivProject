"""Test suite for Milestone 3 v3 adjudication, export gate and acceptance."""
import json
from pathlib import Path
import unittest
from zipfile import ZipFile

import pyarrow.parquet as pq

from src.matching.contracts import validate_records
from src.matching.export import verify_submission_dataset
from src.matching.inputs import compute_content_sha256
from src.matching.labelling import validate_labels
from src.matching.splitting import load_selection


class M3ExportV3ValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = Path(__file__).resolve().parents[1]
        cls.locked_dir = cls.repo / 'data-M3/handoff/khang-20261120/locked'
        cls.corpus_dir = cls.repo / 'data-M3/workspace/m3-khanh-handoff-20261119/corpus'
        cls.inventory_file = cls.repo / 'data-M3/workspace/m3-khanh-handoff-20261119/common_inventory.csv'
        cls.staging_dir = cls.repo / 'data-M3/runs/staging_hf'
        cls.handoff_dir = cls.repo / 'data-M3/handoff/khanh-20261121'
        cls.export_dir = cls.repo / 'data-M3/runs/m3-export-v3'

    def test_staging_manifest_status_ready(self):
        manifest_path = self.staging_dir / 'staging_manifest.json'
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text('utf-8'))

        acceptance = manifest.get('acceptance', {})
        self.assertEqual(acceptance.get('status'), 'READY')
        self.assertTrue(acceptance.get('final_acceptance'))
        self.assertEqual(acceptance.get('blockers'), [])
        self.assertTrue(acceptance.get('schema_valid'))
        self.assertTrue(acceptance.get('foreign_keys_valid'))
        self.assertTrue(acceptance.get('predictions_coverage_valid'))
        self.assertTrue(acceptance.get('corpus_scope_complete'))
        self.assertTrue(acceptance.get('quota_valid'))

        self.assertEqual(manifest['snapshot_id'], '30c898493f57759ce87a44686c681cda23a2866a2db699143930f68af727f3b1')
        self.assertEqual(manifest['selection_hash'], 'e77da9aade16ca05fc40af67bda10165b393e3f4a19dbbdb7b9407907c42502a')
        self.assertEqual(manifest['inventory_sha256'], '95de12e24b0957bbe000fd04bfd4a916208a0f950a159f236c52a40aab079075')

    def test_verify_submission_dataset_passes_directly(self):
        acceptance = verify_submission_dataset(
            self.staging_dir / 'data',
            selection=load_selection(self.locked_dir)[0],
            manual_entries=load_selection(self.locked_dir)[1],
            labels_path=self.export_dir / 'labels.jsonl',
            allow_pilot=False,
            expected_corpus_scope=20000,
            inventory_manifest=json.loads((self.staging_dir / 'staging_manifest.json').read_text('utf-8')),
            inventory_path=self.inventory_file,
            allow_missing_source_tables=False,
            source_manifest=json.loads((self.corpus_dir / 'manifest.json').read_text('utf-8')),
            source_snapshot_dir=self.corpus_dir,
        )
        self.assertEqual(acceptance['status'], 'READY')
        self.assertTrue(acceptance['final_acceptance'])
        self.assertEqual(acceptance['blockers'], [])

    def test_automatic_v3_manifest_and_zero_pending(self):
        v3_manifest_path = self.handoff_dir / 'automatic-v3-final-manifest.json'
        self.assertTrue(v3_manifest_path.is_file())
        m = json.loads(v3_manifest_path.read_text('utf-8'))
        self.assertEqual(m['rule_version'], 'khanh-cascade-m3-v3')
        self.assertEqual(m['version_name'], 'v3')
        self.assertEqual(m['pending_count'], 0)
        self.assertEqual(m['heldout_pending_count'], 0)
        self.assertEqual(m['status'], 'READY')
        self.assertEqual(m['approval_status'], 'FROZEN')
        self.assertEqual(sum(m['entry_counts'].values()), 90000)

        # Check zip archive
        v3_zip_path = self.handoff_dir / 'automatic-v3-final.zip'
        self.assertTrue(v3_zip_path.is_file())
        with ZipFile(v3_zip_path) as z:
            labels = [json.loads(line) for line in z.read('automatic_labels.jsonl').decode('utf-8').splitlines() if line.strip()]
        self.assertEqual(len(labels), 90000)
        status_counts = {l['status'] for l in labels}
        self.assertNotIn('PENDING', status_counts)

    def test_specific_citation_cases(self):
        v3_zip_path = self.handoff_dir / 'automatic-v3-final.zip'
        with ZipFile(v3_zip_path) as z:
            labels = [json.loads(line) for line in z.read('automatic_labels.jsonl').decode('utf-8').splitlines() if line.strip()]
        label_map = {(l['arxiv_id'], l['citation_key']): l for l in labels}

        # 1. 2606.16361 / RW25 -> MATCH 2504.20931
        rw25 = label_map[('2606.16361', 'RW25')]
        self.assertEqual(rw25['status'], 'MATCH')
        self.assertEqual(rw25['groundtruth_arxiv_id'], '2504.20931')

        # 2. 2602.00056 / llama3modelcard -> NO_MATCH, ai@meta author
        llama = label_map[('2602.00056', 'llama3modelcard')]
        self.assertEqual(llama['status'], 'NO_MATCH')
        self.assertIsNone(llama['groundtruth_arxiv_id'])

        # 3. 2606.16216 / AAP04 -> NO_MATCH (title recovered)
        aap04 = label_map[('2606.16216', 'AAP04')]
        self.assertEqual(aap04['status'], 'NO_MATCH')
        self.assertIsNone(aap04['groundtruth_arxiv_id'])

        # 4. 2606.16304 / ref-24 -> MATCH 2012.04221 (authors recovered)
        ref24 = label_map[('2606.16304', 'ref-24')]
        self.assertEqual(ref24['status'], 'MATCH')
        self.assertEqual(ref24['groundtruth_arxiv_id'], '2012.04221')

        # 5. 2606.16942 / GomezLeon2024anomalousfloquet -> NO_MATCH (authors recovered)
        gomez = label_map[('2606.16942', 'GomezLeon2024anomalousfloquet')]
        self.assertEqual(gomez['status'], 'NO_MATCH')
        self.assertIsNone(gomez['groundtruth_arxiv_id'])

        # 6. 2606.18112 / astranavworld -> MATCH 2512.21714
        astra = label_map[('2606.18112', 'astranavworld')]
        self.assertEqual(astra['status'], 'MATCH')
        self.assertEqual(astra['groundtruth_arxiv_id'], '2512.21714')

        # 7. 2602.02612 / Sou17 -> MATCH 1610.06873
        sou = label_map[('2602.02612', 'Sou17')]
        self.assertEqual(sou['status'], 'MATCH')
        self.assertEqual(sou['groundtruth_arxiv_id'], '1610.06873')

    def test_frozen_v1_non_pending_labels_preserved(self):
        v1_zip_path = self.handoff_dir / 'frozen-v1/automatic-v1.zip'
        v3_zip_path = self.handoff_dir / 'automatic-v3-final.zip'
        with ZipFile(v1_zip_path) as z1:
            v1_labels = [json.loads(line) for line in z1.read('automatic_labels.jsonl').decode('utf-8').splitlines() if line.strip()]
        with ZipFile(v3_zip_path) as z3:
            v3_labels = [json.loads(line) for line in z3.read('automatic_labels.jsonl').decode('utf-8').splitlines() if line.strip()]

        v3_map = {(l['arxiv_id'], l['citation_key']): l for l in v3_labels}
        # Check that iconic frozen labels remain untouched
        peccei = v3_map[('2606.17176', 'Peccei:2006as')]
        self.assertEqual(peccei['status'], 'MATCH')
        self.assertEqual(peccei['groundtruth_arxiv_id'], 'hep-ph/0607268')

        boyd = v3_map[('2606.16717', 'boyd2004convex')]
        self.assertEqual(boyd['status'], 'NO_MATCH')
        self.assertIsNone(boyd['groundtruth_arxiv_id'])

        goodfellow = v3_map[('2606.16212', 'goodfellow2020generative')]
        self.assertEqual(goodfellow['status'], 'NO_MATCH')
        self.assertIsNone(goodfellow['groundtruth_arxiv_id'])


if __name__ == '__main__':
    unittest.main()
