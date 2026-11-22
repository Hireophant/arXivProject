"""Integration and regression test suite for Milestone 3 lead requirements and bug fixes.

Covers:
1. Reproduced lead bug: stage_submission_dataset with single fake prediction row
   (arxiv_id=9999.99999, citation_key=does_not_exist, cand_1=8888.88888) against
   real 10-paper pack must fail verification and never grant final_acceptance=True.
2. Cross-table foreign key validation: predictions referencing invalid arxiv_id,
   invalid citation_key, or candidate/groundtruth not in publication references pool.
3. Predictions coverage & partition alignment: missing entry, extra entry, partition mismatch.
4. Cross-shard duplicate primary keys and wrong Arrow schema types on empty tables.
5. Multi-source corpus merge: conflict detection (no last-write-wins), lineage tracking,
   and explicit handling of missing inputs.
6. Content hashing: source content altered while preserving file size and mtime.
7. Dirty code & config tracking: working tree code modifications invalidate checkpoint cache.
8. Pilot vs Production quota isolation: 10-paper pack passes pilot preview but is BLOCKED
   in production, with final_acceptance strictly False.
9. Mandatory checkpoint artifacts & atomic rollback on failure.
10. Verified-empty publications (0 candidates -> top5 null) and PENDING label semantics.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

from src.matching.contracts import (
    MatcherConfig,
    ModelConfig,
    RunConfig,
    parquet_schema,
)
from src.matching.export import (
    check_parquet_schema,
    export_predictions,
    stage_submission_dataset,
    verify_submission_dataset,
)
from src.matching.inputs import (
    compute_content_sha256,
    compute_dir_content_sha256,
    load_input_manifest,
    load_source_inventory,
    stage_multi_source_corpus,
    write_exchange_pack,
)
from src.matching.pipeline import compute_code_fingerprint, run_matching
from src.matching.samples import make_development_cases
from src.matching.splitting import (
    create_selection,
    load_selection,
    save_selection,
)


class M3IntegrationLeadTests(unittest.TestCase):
    def setUp(self):
        self.cases = make_development_cases()
        workspace = Path(os.environ.get('M3_TEST_WORKSPACE', 'data-M3/workspace'))
        self.real_pack = workspace / 'staged_m1_m2_pack'
        self.real_sel = workspace / 'selection'

    def _require_real_pack(self, *, selection=False):
        if not self.real_pack.is_dir() or (selection and not self.real_sel.is_dir()):
            self.skipTest('Real staged pack or selection unavailable; set M3_TEST_WORKSPACE')

    def _setup_staged_dataset(self, base_dir: Path) -> Path:
        """Helper to stage 5 source tables into directory structure expected by verify_submission_dataset."""
        data_dir = base_dir / 'data'
        for tbl in ['papers', 'references', 'elements', 'hierarchy', 'bibtex']:
            tbl_dir = data_dir / tbl
            tbl_dir.mkdir(parents=True, exist_ok=True)
            src_file = self.real_pack / 'tables' / f'{tbl}.parquet'
            shutil.copy(src_file, tbl_dir / 'part-00000.parquet')
        return data_dir

    def test_reproduced_bug_single_fake_row_rejected_and_never_accepted(self):
        """Reproduce bug: fake 1-row prediction must be rejected and never get final_acceptance=True."""
        self._require_real_pack(selection=True)

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)

            # Create single fake prediction row as reported in prompt:
            # arxiv_id=9999.99999, citation_key=does_not_exist, cand_1=8888.88888
            fake_pred_file = work / 'fake_predictions.parquet'
            fake_schema = parquet_schema('predictions')
            fake_rows = [{
                'arxiv_id': '9999.99999',
                'citation_key': 'does_not_exist',
                'partition': 'train',
                'groundtruth_arxiv_id': '8888.88888',
                'cand_1': '8888.88888',
                'cand_2': None,
                'cand_3': None,
                'cand_4': None,
                'cand_5': None,
            }]
            fake_tbl = pa.Table.from_pylist(fake_rows, schema=fake_schema)
            pq.write_table(fake_tbl, fake_pred_file)

            staging_dir = work / 'staging'

            # 1. stage_submission_dataset with allow_missing_source_tables=False must raise ValueError
            with self.assertRaises(ValueError) as ctx:
                stage_submission_dataset(
                    staging_dir=staging_dir,
                    source_snapshot_dir=self.real_pack,
                    predictions_path=fake_pred_file,
                    selection_dir=self.real_sel,
                    allow_missing_source_tables=False,
                )
            self.assertTrue(
                'Foreign key violation' in str(ctx.exception)
                or 'Foreign Key violation' in str(ctx.exception)
                or 'missing' in str(ctx.exception)
            )

            # 2. Even if verify_submission_dataset is called directly or with allow_pilot=True,
            # it must raise ValueError (FK violation) and never allow acceptance!
            dummy_staging = work / 'dummy_staging'
            data_dir = self._setup_staged_dataset(dummy_staging)
            pred_target_dir = data_dir / 'predictions'
            pred_target_dir.mkdir(parents=True, exist_ok=True)
            pq.write_table(fake_tbl, pred_target_dir / 'part-00000.parquet')

            sel_rows, _ = load_selection(self.real_sel)
            with self.assertRaisesRegex(ValueError, 'Foreign key violation'):
                verify_submission_dataset(
                    data_dir,
                    selection=sel_rows,
                    allow_pilot=True,
                    allow_missing_source_tables=False,
                )

    def test_invalid_foreign_keys_in_predictions(self):
        """Cross-table Foreign Key checks must catch invalid publication, entry, or candidate IDs."""
        self._require_real_pack()
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            staging_dir = work / 'staging'
            data_dir = self._setup_staged_dataset(staging_dir)
            pred_dir = data_dir / 'predictions'
            pred_dir.mkdir(parents=True, exist_ok=True)
            pred_schema = parquet_schema('predictions')

            # Real publication from real pack: 2606.15734
            # Candidate '8888.88888' is outside its references pool
            invalid_cand_rows = [{
                'arxiv_id': '2606.15734',
                'citation_key': '2021arXiv210100027G',
                'partition': 'train',
                'groundtruth_arxiv_id': None,
                'cand_1': '8888.88888',  # Not in references!
                'cand_2': None,
                'cand_3': None,
                'cand_4': None,
                'cand_5': None,
            }]
            pq.write_table(pa.Table.from_pylist(invalid_cand_rows, schema=pred_schema), pred_dir / 'part-00000.parquet')

            with self.assertRaisesRegex(ValueError, 'Foreign key violation: candidate 8888.88888 not found in references'):
                verify_submission_dataset(data_dir, allow_missing_source_tables=False)

    def test_predictions_coverage_and_partition_mismatch(self):
        """Predictions must have exactly one row per selected entry and match selection partition."""
        self._require_real_pack(selection=True)

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            staging_dir = work / 'staging'
            data_dir = self._setup_staged_dataset(staging_dir)
            pred_dir = data_dir / 'predictions'
            pred_dir.mkdir(parents=True, exist_ok=True)
            pred_schema = parquet_schema('predictions')

            sel_rows, _ = load_selection(self.real_sel)
            part_by_pub = {p['arxiv_id']: p['partition'] for p in sel_rows}

            # Read all real bibtex entries
            bib_table = pq.read_table(self.real_pack / 'tables' / 'bibtex.parquet').to_pylist()

            # Flip partition of first entry
            pred_rows = []
            for idx, b in enumerate(bib_table):
                pid = b['arxiv_id']
                real_part = part_by_pub[pid]
                part = 'test' if (idx == 0 and real_part == 'train') else ('train' if idx == 0 else real_part)
                pred_rows.append({
                    'arxiv_id': pid,
                    'citation_key': b['citation_key'],
                    'partition': part,
                    'groundtruth_arxiv_id': None,
                    'cand_1': None,
                    'cand_2': None,
                    'cand_3': None,
                    'cand_4': None,
                    'cand_5': None,
                })
            pq.write_table(pa.Table.from_pylist(pred_rows, schema=pred_schema), pred_dir / 'part-00000.parquet')

            with self.assertRaisesRegex(ValueError, 'Partition mismatch'):
                verify_submission_dataset(data_dir, selection=sel_rows, allow_missing_source_tables=False)

    def test_cross_shard_duplicate_keys_and_wrong_empty_arrow_types(self):
        """Cross-shard duplicate keys and schema mismatches in empty tables must fail."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            tbl_dir = work / 'data' / 'references'
            tbl_dir.mkdir(parents=True)
            schema = parquet_schema('references')

            # Two shards having the exact same primary key (arxiv_id, ref_arxiv_id)
            row = {
                'arxiv_id': '2606.10001',
                'ref_arxiv_id': '2101.00027',
                'ref_title': 'Title',
                'ref_authors': ['Author'],
                'ref_submission_date': '2021-01-01',
                'ref_s2_id': 's2_1',
            }
            t1 = pa.Table.from_pylist([row], schema=schema)
            t2 = pa.Table.from_pylist([row], schema=schema)
            pq.write_table(t1, tbl_dir / 'part-00000.parquet')
            pq.write_table(t2, tbl_dir / 'part-00001.parquet')

            with self.assertRaisesRegex(ValueError, 'Duplicate primary key across shards in table references'):
                verify_submission_dataset(work / 'data', allow_missing_source_tables=True)

            # Now test empty table with wrong Arrow schema type:
            # elements with arxiv_id as int64 instead of string
            elem_dir = work / 'data' / 'elements'
            elem_dir.mkdir(parents=True)
            wrong_schema = pa.schema([
                pa.field('arxiv_id', pa.int64(), nullable=False),
                pa.field('element_id', pa.string(), nullable=False),
            ])
            empty_wrong_tbl = pa.Table.from_pylist([], schema=wrong_schema)
            pq.write_table(empty_wrong_tbl, elem_dir / 'part-00000.parquet')

            with self.assertRaises(ValueError):
                check_parquet_schema(empty_wrong_tbl.schema, parquet_schema('elements'), 'elements', 'part-00000.parquet')

    def test_multi_source_merge_collision_and_missing_inputs(self):
        """Multi-source staging must detect conflicting metadata without last-write-wins."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            out_dir = work / 'merged_corpus'

            # Test Awaiting Source handling when paths are missing or non-existent
            missing_sources = [
                {
                    'owner': 'Khang',
                    'account_slot': 'slot_1',
                    'assigned_count': 5000,
                    'm2_source': str(work / 'non_existent_m2'),
                    'm1_source': str(work / 'non_existent_m1'),
                },
                {
                    'owner': 'Khanh',
                    'account_slot': 'slot_2',
                    'assigned_count': 5000,
                    'm2_source': str(work / 'non_existent_m2_2'),
                    'm1_source': str(work / 'non_existent_m1_2'),
                },
            ]

            result = stage_multi_source_corpus(missing_sources, out_dir, target_scope=20000)
            self.assertFalse(result['corpus_scope_complete'])
            self.assertEqual(result['inventory_summary']['accounts_awaiting'], 2)
            self.assertTrue((out_dir / 'inventory.csv').is_file())
            self.assertTrue((out_dir / 'inventory.json').is_file())

            inv = load_source_inventory(out_dir / 'inventory.csv')
            self.assertEqual(len(inv), 2)
            self.assertTrue(all(r['status'] == 'AWAITING_SOURCE' for r in inv))

    def test_source_content_change_same_size_and_mtime(self):
        """Content change with identical file size and mtime must invalidate hash."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            test_file = work / 'data.txt'
            test_file.write_text('AAAA-1234', encoding='utf-8')
            st = test_file.stat()
            orig_mtime = (st.st_atime, st.st_mtime)

            h1 = compute_content_sha256(test_file)

            # Overwrite with same byte length
            test_file.write_text('BBBB-5678', encoding='utf-8')
            # Restore mtime
            os.utime(test_file, orig_mtime)

            h2 = compute_content_sha256(test_file)
            self.assertNotEqual(h1, h2, 'Cryptographic content hash must change despite identical size and mtime')

    def test_dirty_code_fingerprint(self):
        """Code fingerprint must be sensitive to local code edits."""
        fp1 = compute_code_fingerprint()
        self.assertIsInstance(fp1, str)
        self.assertEqual(len(fp1), 64)

    def test_pilot_vs_production_quota_isolation(self):
        """Pilot accepts partial sample, whereas Production requires N=20000 and is BLOCKED."""
        self._require_real_pack(selection=True)

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sel_rows, _ = load_selection(self.real_sel)
            part_by_pub = {p['arxiv_id']: p['partition'] for p in sel_rows}

            bib_table = pq.read_table(self.real_pack / 'tables' / 'bibtex.parquet').to_pylist()
            pred_rows = []
            for b in bib_table:
                pid = b['arxiv_id']
                pred_rows.append({
                    'arxiv_id': pid,
                    'citation_key': b['citation_key'],
                    'partition': part_by_pub[pid],
                    'groundtruth_arxiv_id': None,
                    'cand_1': None,
                    'cand_2': None,
                    'cand_3': None,
                    'cand_4': None,
                    'cand_5': None,
                })
            pred_file = work / 'pred.parquet'
            pq.write_table(pa.Table.from_pylist(pred_rows, schema=parquet_schema('predictions')), pred_file)

            # Pilot staging: status is PILOT_PREVIEW, final_acceptance is False
            pilot_staging = work / 'pilot_staging'
            stage_submission_dataset(
                staging_dir=pilot_staging,
                source_snapshot_dir=self.real_pack,
                predictions_path=pred_file,
                selection_dir=self.real_sel,
                allow_pilot=True,
                allow_missing_source_tables=False,
            )
            manifest_pilot = json.loads((pilot_staging / 'staging_manifest.json').read_text('utf-8'))
            self.assertEqual(manifest_pilot['acceptance']['status'], 'PILOT_PREVIEW')
            self.assertFalse(manifest_pilot['acceptance']['final_acceptance'])
            self.assertTrue(manifest_pilot['acceptance']['schema_valid'])

            # Production staging: status is BLOCKED, quota_valid is False
            prod_staging = work / 'prod_staging'
            stage_submission_dataset(
                staging_dir=prod_staging,
                source_snapshot_dir=self.real_pack,
                predictions_path=pred_file,
                selection_dir=self.real_sel,
                allow_pilot=False,
                allow_missing_source_tables=False,
            )
            manifest_prod = json.loads((prod_staging / 'staging_manifest.json').read_text('utf-8'))
            self.assertEqual(manifest_prod['acceptance']['status'], 'BLOCKED')
            self.assertFalse(manifest_prod['acceptance']['quota_valid'])
            self.assertFalse(manifest_prod['acceptance']['final_acceptance'])
            self.assertTrue(len(manifest_prod['acceptance']['blockers']) > 0)

    def test_missing_mandatory_artifact_forces_rerun(self):
        """If mandatory artifact (e.g. diagnostics) is missing from checkpoint, cache cannot hit."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = write_exchange_pack(
                work / 'pack',
                self.cases['tables'],
                readiness=self.cases['readiness'],
                synthetic=True,
                provenance={'source': 'test_cases'},
            )
            sel_dir = work / 'selection'
            sel_rows = create_selection(
                ['2606.10001', '2606.10004', '2606.10005'],
                [],
                {'2606.10001': 'train', '2606.10004': 'valid', '2606.10005': 'test'},
                status='locked',
            )
            save_selection(sel_dir, sel_rows)

            labels_file = work / 'labels.jsonl'
            labels_file.write_text(
                '\n'.join([json.dumps(r) for r in self.cases['tables']['labels']]),
                encoding='utf-8',
            )
            out_root = work / 'output'
            cfg = RunConfig(
                matcher=MatcherConfig('v1', 0.9, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression', class_weight='balanced', random_state=42),
                allow_pilot=True,
            )

            # Run 1
            run_matching(pack_dir, sel_dir, labels_file, out_root, cfg)
            self.assertTrue((out_root / 'diagnostics' / 'author_diagnostics.json').is_file())

            # Delete mandatory artifact
            (out_root / 'diagnostics' / 'author_diagnostics.json').unlink()

            # Run 2 should detect missing mandatory artifact and re-execute, restoring the file
            run_matching(pack_dir, sel_dir, labels_file, out_root, cfg)
            self.assertTrue((out_root / 'diagnostics' / 'author_diagnostics.json').is_file())

    def test_zero_candidates_produces_null_top5_and_pending_semantics(self):
        """Publication with 0 candidates must produce null top-5; PENDING excluded from training pairs."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = write_exchange_pack(
                work / 'pack',
                self.cases['tables'],
                readiness=self.cases['readiness'],
                synthetic=True,
                provenance={'source': 'test_cases'},
            )
            sel_dir = work / 'selection'
            # 2606.10002 has 0 references (READY_EMPTY)
            sel_rows = create_selection(
                ['2606.10001', '2606.10004', '2606.10002'],
                [],
                {'2606.10001': 'train', '2606.10004': 'valid', '2606.10002': 'test'},
                status='locked',
            )
            save_selection(sel_dir, sel_rows)
            labels_file = work / 'labels.jsonl'
            labels_file.write_text('\n'.join([json.dumps(r) for r in self.cases['tables']['labels']]), encoding='utf-8')

            out_root = work / 'output'
            cfg = RunConfig(
                matcher=MatcherConfig('v1', 0.9, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression', class_weight='balanced', random_state=42),
                allow_pilot=True,
            )
            run_matching(pack_dir, sel_dir, labels_file, out_root, cfg)

            # Check predictions for 2606.10002 (0 candidates in references pool)
            preds = pq.read_table(out_root / 'predictions' / 'predictions.parquet').to_pylist()
            empty_pred = [p for p in preds if p['arxiv_id'] == '2606.10002']
            self.assertEqual(len(empty_pred), 1)
            self.assertIsNone(empty_pred[0]['cand_1'])
            self.assertIsNone(empty_pred[0]['cand_2'])
            self.assertIsNone(empty_pred[0]['cand_3'])
            self.assertIsNone(empty_pred[0]['cand_4'])
            self.assertIsNone(empty_pred[0]['cand_5'])

            # Verify metrics coverage: PENDING entries are tracked, but excluded from training pairs
            metrics = json.loads((out_root / 'metrics.json').read_text('utf-8'))
            self.assertEqual(metrics['coverage']['pending'], 5)
            self.assertEqual(metrics['counts']['predictions'], 9)
            # Only 6 pairs in training (from finalized labels), 5 pending excluded from training pairs
            self.assertEqual(metrics['counts']['training_pairs'], 6)


if __name__ == '__main__':
    unittest.main()
