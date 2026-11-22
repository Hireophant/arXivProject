"""Reproduction tests for Milestone 3 automatic pilot and data integrity issues.

This test file reproduces the bugs listed in REVIEW_PROMPT_AUTO_PILOT_TRUOC_MANUAL_SAU_20261116.md:
1. M1 identity/schema: receipts with ID mismatch (e.g. 9999.99999) or missing 'references' key
   must NOT silently become READY_EMPTY.
2. Mode safety: RunConfig(allow_pilot=False) must NOT become pilot when manifest.synthetic=True.
   Production quota must check N=20000, not sample count.
3. Global M1 gate: A publication with MISSING_M1 outside selection must NOT block a run of selected READY publications.
4. Multi-shard pack reader: Multiple shards for the same table must be supported, not rejected as duplicate table.
5. Staging schema/FK: Staging parquet tables with invalid schema/columns must fail, not silently succeed.
6. Cache invalidation: Missing/deleted author_diagnostics.json must invalidate cache and force rerun.
7. Diagnostics double counting: Pass 1 and Pass 2 must not duplicate diagnostics for the same record.
8. Commit rollback: Atomic replacement failure must restore previous valid directory.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from src.matching.contracts import (
    MatcherConfig,
    ModelConfig,
    RunConfig,
    TABLE_SPECS,
    normalize_arxiv_id,
)
from src.matching.export import export_predictions, stage_submission_dataset
from src.matching.inputs import (
    load_input_manifest,
    stage_m1_m2_snapshot,
    write_exchange_pack,
)
from src.matching.pipeline import run_matching
from src.matching.samples import make_development_cases
from src.matching.splitting import (
    create_selection,
    load_selection,
    save_selection,
    validate_selection,
)


class AutoPilotReproductionTests(unittest.TestCase):
    def setUp(self):
        self.cases = make_development_cases()

    def test_reproduce_m1_receipt_mismatched_id_and_missing_references_key(self):
        """P1-1: M1 receipt with mismatched ID or missing 'references' key must NOT be READY_EMPTY."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            m2_dir = work / 'm2'
            m1_dir = work / 'm1'
            pack_dest = work / 'pack'
            m2_dir.mkdir()
            m1_dir.mkdir()

            # Create minimal M2 layout
            tables_dir = m2_dir / 'full' / 'tables'
            tables_dir.mkdir(parents=True)
            m2_manifest = {
                'schema_version': 'm2-published-tables-2.0',
                'publications_considered': 1,
                'publications_included': 1,
                'publications_excluded': 0,
                'excluded_publications': [],
                'tables': {'elements': {'rows': 1}},
            }
            (tables_dir / 'manifest.json').write_text(json.dumps(m2_manifest), encoding='utf-8')

            import pyarrow as pa
            import pyarrow.parquet as pq

            elem_dir = tables_dir / 'elements'
            elem_dir.mkdir()
            t_elem = pa.Table.from_pylist([{'arxiv_id': '2606.15734', 'element_id': '2606.15734#e1', 'kind': 'paragraph', 'content': 'Test element'}])
            pq.write_table(t_elem, elem_dir / 'part-00000.parquet')

            # Publication folder in M1
            pub_m1 = m1_dir / '2606.15734'
            pub_m1.mkdir()

            # Case A: metadata has mismatched ID 9999.99999
            meta_mismatched = {
                'arxiv_id': '9999.99999',  # MISMATCH!
                'title': 'Test Paper',
                'authors': ['Author A'],
                'submission_date': '2026-06-01',
            }
            (pub_m1 / 'metadata.json').write_text(json.dumps(meta_mismatched), encoding='utf-8')

            # Case B: reference_result is missing 'references' key entirely
            ref_missing_key = {
                'arxiv_id': '9999.99999',  # MISMATCH!
                'status': 'success',
                'pagination_complete': True,
                'error': None,
                # 'references' key is MISSING!
            }
            (pub_m1 / 'reference_result.json').write_text(json.dumps(ref_missing_key), encoding='utf-8')

            # Under the buggy behavior, this would stage and mark 2606.15734 as READY_EMPTY!
            # It MUST be treated as MISSING_M1 or raise an issue.
            manifest = stage_m1_m2_snapshot(m2_dir, m1_dir, pack_dest, max_publications=1)
            self.assertNotEqual(
                manifest['m1_readiness'].get('2606.15734'),
                'READY_EMPTY',
                "Bug reproduced: receipt with ID 9999.99999 and missing references key was marked READY_EMPTY!"
            )
            self.assertEqual(manifest['m1_readiness'].get('2606.15734'), 'MISSING_M1')

    def test_reproduce_production_mode_does_not_become_pilot_via_synthetic_flag(self):
        """P1-2: RunConfig(allow_pilot=False) must NOT become pilot just because synthetic=True."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = work / 'pack'
            sel_dir = work / 'selection'
            out_dir = work / 'output'

            ready_tables = {
                name: [r for r in rows if r['arxiv_id'] in ('2606.10001', '2606.10002', '2606.10004', '2606.10005')]
                for name, rows in self.cases['tables'].items()
            }
            ready_tables['labels'] = [
                dict(r, label_source='automatic', annotator='matcher', reviewer=None, rule_version='v1')
                if r['arxiv_id'] in ('2606.10002', '2606.10005') else r
                for r in ready_tables['labels']
            ]
            write_exchange_pack(
                pack_dir,
                ready_tables,
                readiness={'2606.10001': 'READY', '2606.10002': 'READY_EMPTY', '2606.10004': 'READY', '2606.10005': 'READY'},
                synthetic=True,
                provenance={'source': 'test'}
            )
            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'valid', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'test', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            ]
            save_selection(sel_dir, pubs)
            labels_path = pack_dir / 'tables' / 'labels.jsonl'

            cfg = RunConfig(
                matcher=MatcherConfig('rule-v1', 0.8, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression'),
                allow_pilot=False,  # Explicitly production mode!
            )
            # In buggy pipeline: allow_pilot parameter defaults to None, so line 210 evaluates:
            # (getattr(config, 'allow_pilot', False) or manifest.get('synthetic', False))
            # which is (False or True) -> True!
            # So a production configuration RunConfig(allow_pilot=False) silently ran as a pilot!
            # It must fail because allow_pilot is False and synthetic pack / small sample cannot run in production!
            with self.assertRaisesRegex(ValueError, 'Production run cannot use synthetic exchange pack'):
                run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg)

    def test_reproduce_unselected_missing_m1_does_not_block_selected_ready(self):
        """P1-3: A publication with MISSING_M1 outside selection must NOT block pipeline."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = work / 'pack'
            sel_dir = work / 'selection'
            out_dir = work / 'output'

            ready_tables = {
                name: [r for r in rows if r['arxiv_id'] in ('2606.10001', '2606.10002', '2606.10004', '2606.10005')]
                for name, rows in self.cases['tables'].items()
            }
            ready_tables['labels'] = [
                dict(r, label_source='automatic', annotator='matcher', reviewer=None, rule_version='v1')
                if r['arxiv_id'] in ('2606.10002', '2606.10005') else r
                for r in ready_tables['labels']
            ]
            # 2606.10003 is MISSING_M1, but it is NOT in selection!
            readiness = {
                '2606.10001': 'READY',
                '2606.10002': 'READY_EMPTY',
                '2606.10003': 'MISSING_M1',  # NOT selected!
                '2606.10004': 'READY',
                '2606.10005': 'READY',
            }
            write_exchange_pack(
                pack_dir,
                ready_tables,
                readiness=readiness,
                synthetic=True,
                provenance={'source': 'test'}
            )
            # Selection includes ONLY the READY publications
            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'valid', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'train', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            ]
            save_selection(sel_dir, pubs)
            labels_path = pack_dir / 'tables' / 'labels.jsonl'

            cfg = RunConfig(
                matcher=MatcherConfig('rule-v1', 0.8, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression'),
                allow_pilot=True,
            )
            # Selected publications are all READY. 2606.10003 is outside selection.
            # Pipeline MUST succeed, not crash on 2606.10003!
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg, allow_pilot=True)
            self.assertTrue((out_dir / 'metrics.json').is_file())

    def test_reproduce_multi_shard_pack_loading(self):
        """P1-6: Multiple shards for the same table must be supported by load_input_manifest."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = work / 'multi_shard_pack'
            tables_dir = pack_dir / 'tables'
            tables_dir.mkdir(parents=True)

            import pyarrow as pa
            import pyarrow.parquet as pq

            # Two shards for bibtex table
            shard1_rows = [
                {'arxiv_id': '2606.10001', 'citation_key': 'key_1', 'entry_type': 'article',
                 'title': 'Paper 1', 'authors': ['Author A'], 'year': 2026, 'doi': None, 'journal': None, 'url': None}
            ]
            shard2_rows = [
                {'arxiv_id': '2606.10002', 'citation_key': 'key_2', 'entry_type': 'article',
                 'title': 'Paper 2', 'authors': ['Author B'], 'year': 2026, 'doi': None, 'journal': None, 'url': None}
            ]
            t1 = pa.Table.from_pylist(shard1_rows)
            t2 = pa.Table.from_pylist(shard2_rows)
            s1_path = tables_dir / 'bibtex_part1.parquet'
            s2_path = tables_dir / 'bibtex_part2.parquet'
            pq.write_table(t1, s1_path)
            pq.write_table(t2, s2_path)

            ref_rows = [
                {'arxiv_id': '2606.10001', 'ref_arxiv_id': '2101.00001', 'ref_title': 'Ref 1',
                 'ref_authors': ['Ref A'], 'ref_submission_date': '2021-01-01', 'ref_s2_id': 's2_1'}
            ]
            ref_path = tables_dir / 'references.parquet'
            pq.write_table(pa.Table.from_pylist(ref_rows), ref_path)

            manifest = {
                'contract_version': 'm3-contract-1.0',
                'pack_format': 'm3-parquet-pack-1.0',
                'synthetic': True,
                'source_datasets': {'source': 'multi_shard_test'},
                'publication_count': 2,
                'm1_readiness': {'2606.10001': 'READY', '2606.10002': 'READY_EMPTY'},
                'files': [
                    {
                        'path': 'tables/bibtex_part1.parquet',
                        'table': 'bibtex',
                        'rows': 1,
                        'sha256': hashlib.sha256(s1_path.read_bytes()).hexdigest(),
                    },
                    {
                        'path': 'tables/bibtex_part2.parquet',
                        'table': 'bibtex',
                        'rows': 1,
                        'sha256': hashlib.sha256(s2_path.read_bytes()).hexdigest(),
                    },
                    {
                        'path': 'tables/references.parquet',
                        'table': 'references',
                        'rows': 1,
                        'sha256': hashlib.sha256(ref_path.read_bytes()).hexdigest(),
                    },
                ],
            }
            from src.matching.inputs import _snapshot
            manifest['snapshot_id'] = _snapshot(manifest)
            (pack_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

            # Buggy implementation raises ValueError('Duplicate manifest path/table')!
            loaded = load_input_manifest(pack_dir)
            self.assertEqual(loaded['publication_count'], 2)

    def test_reproduce_staging_rejects_wrong_columns_and_validates_schema(self):
        """P1-5: stage_submission_dataset must reject parquet tables with wrong columns."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            staging_dir = work / 'staging'
            source_dir = work / 'source'
            tables_dir = source_dir / 'tables'
            tables_dir.mkdir(parents=True)

            import pyarrow as pa
            import pyarrow.parquet as pq

            # Create tables where bibtex has completely wrong columns!
            bad_bibtex = pa.Table.from_pydict({'wrong_col_1': [1, 2], 'wrong_col_2': ['x', 'y']})
            pq.write_table(bad_bibtex, tables_dir / 'bibtex.parquet')

            for t in ('papers', 'references', 'elements', 'hierarchy'):
                schema = pa.schema([(c, pa.string()) for c in TABLE_SPECS[t]])
                pq.write_table(pa.Table.from_pylist([], schema=schema), tables_dir / f'{t}.parquet')

            pred_file = work / 'pred.parquet'
            export_predictions([
                {'arxiv_id': '2606.10001', 'citation_key': 'k1', 'partition': 'train',
                 'groundtruth_arxiv_id': None, 'cand_1': None, 'cand_2': None,
                 'cand_3': None, 'cand_4': None, 'cand_5': None}
            ], pred_file)

            # Must FAIL due to invalid bibtex columns, not silently stage!
            with self.assertRaises(ValueError):
                stage_submission_dataset(staging_dir, source_dir, pred_file, allow_missing_source_tables=True)

    def test_reproduce_deleted_diagnostics_invalidates_cache(self):
        """P1-8: Deleting author_diagnostics.json must invalidate cache and force rerun."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = work / 'pack'
            sel_dir = work / 'selection'
            out_dir = work / 'output'

            ready_tables = {
                name: [r for r in rows if r['arxiv_id'] in ('2606.10001', '2606.10002', '2606.10004', '2606.10005')]
                for name, rows in self.cases['tables'].items()
            }
            ready_tables['labels'] = [
                dict(r, label_source='automatic', annotator='matcher', reviewer=None, rule_version='v1')
                if r['arxiv_id'] in ('2606.10002', '2606.10005') else r
                for r in ready_tables['labels']
            ]
            write_exchange_pack(
                pack_dir,
                ready_tables,
                readiness={'2606.10001': 'READY', '2606.10002': 'READY_EMPTY', '2606.10004': 'READY', '2606.10005': 'READY'},
                synthetic=True,
                provenance={'source': 'test'}
            )
            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'valid', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'train', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            ]
            save_selection(sel_dir, pubs)
            labels_path = pack_dir / 'tables' / 'labels.jsonl'

            cfg = RunConfig(
                matcher=MatcherConfig('rule-v1', 0.8, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression'),
                allow_pilot=True,
            )
            # Run 1
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg)
            diag_file = out_dir / 'diagnostics' / 'author_diagnostics.json'
            self.assertTrue(diag_file.is_file())

            # Delete author_diagnostics.json
            diag_file.unlink()

            # Run 2: must rerun and restore author_diagnostics.json, not report cache hit while file is missing!
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg)
            self.assertTrue(diag_file.is_file(), "Bug reproduced: cache hit returned while author_diagnostics.json was missing!")

    def test_reproduce_diagnostics_no_double_counting(self):
        """P2-12: Diagnostics must deduplicate unique record keys and not double-count across passes."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = work / 'pack'
            sel_dir = work / 'selection'
            out_dir = work / 'output'

            ready_tables = {
                name: [r for r in rows if r['arxiv_id'] in ('2606.10001', '2606.10002', '2606.10004', '2606.10005')]
                for name, rows in self.cases['tables'].items()
            }
            # Put an unparseable author in train publication 2606.10001
            for e in ready_tables['bibtex']:
                if e['arxiv_id'] == '2606.10001' and e['citation_key'] == 'shared':
                    e['authors'] = ['Invalid \\bad', 'Zhijing Jin']

            ready_tables['labels'] = [
                dict(r, label_source='automatic', annotator='matcher', reviewer=None, rule_version='v1')
                if r['arxiv_id'] in ('2606.10002', '2606.10005') else r
                for r in ready_tables['labels']
            ]
            write_exchange_pack(
                pack_dir,
                ready_tables,
                readiness={'2606.10001': 'READY', '2606.10002': 'READY_EMPTY', '2606.10004': 'READY', '2606.10005': 'READY'},
                synthetic=True,
                provenance={'source': 'test'}
            )
            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'valid', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'train', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            ]
            save_selection(sel_dir, pubs)
            labels_path = pack_dir / 'tables' / 'labels.jsonl'

            cfg = RunConfig(
                matcher=MatcherConfig('rule-v1', 0.8, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression'),
                allow_pilot=True,
            )
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg)
            diag_file = out_dir / 'diagnostics' / 'author_diagnostics.json'
            diags = json.loads(diag_file.read_text('utf-8'))
            # Filter diags for 2606.10001 / shared: must be exactly 1 occurrence, not 2!
            jin_diags = [d for d in diags if d.get('arxiv_id') == '2606.10001' and d.get('key_or_ref') == 'shared']
            self.assertEqual(len(jin_diags), 1, f"Bug reproduced: train record was cleaned and logged {len(jin_diags)} times in diagnostics!")

    def test_reproduce_preflight_train_single_class_fails_gracefully(self):
        """P2-9: Train partition with only one class (all NO_MATCH) must fail in preflight before fit."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pack_dir = work / 'pack'
            sel_dir = work / 'selection'
            out_dir = work / 'output'

            ready_tables = {
                name: [r for r in rows if r['arxiv_id'] in ('2606.10001', '2606.10002', '2606.10004', '2606.10005')]
                for name, rows in self.cases['tables'].items()
            }
            # Set all labels to NO_MATCH so train has class 0 only
            ready_tables['labels'] = [
                dict(r, status='NO_MATCH', groundtruth_arxiv_id=None, label_source='automatic', annotator='matcher', reviewer=None, rule_version='v1')
                for r in ready_tables['labels']
            ]
            if 'training' in ready_tables:
                ready_tables['training'] = [dict(r, label=0) for r in ready_tables['training']]
            write_exchange_pack(
                pack_dir,
                ready_tables,
                readiness={'2606.10001': 'READY', '2606.10002': 'READY_EMPTY', '2606.10004': 'READY', '2606.10005': 'READY'},
                synthetic=True,
                provenance={'source': 'test'}
            )
            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'automatic', 'partition': 'train', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10004', 'pool': 'automatic', 'partition': 'valid', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'train', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            ]
            save_selection(sel_dir, pubs)
            labels_path = pack_dir / 'tables' / 'labels.jsonl'

            cfg = RunConfig(
                matcher=MatcherConfig('rule-v1', 0.8, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression'),
                allow_pilot=True,
            )
            with self.assertRaisesRegex(ValueError, 'Train partition has only one class'):
                run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg)


if __name__ == '__main__':
    unittest.main()
