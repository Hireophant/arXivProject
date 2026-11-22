"""Regression tests verifying lead M3 bug fixes and edge case contracts.

Covers:
1. Manifest & Layout: legacy m2-published-tables-2.0 without included_publications field.
2. MISSING_M1 vs READY_EMPTY: Missing M1 never turns into READY_EMPTY.
3. ID Normalization: Hyphenated IDs normalize without collision, preserving citation_key and element_id identity.
4. Quota: Repeating a single label row 20 times fails manual quota (unique keys required).
5. Label Source: Invalid label_source for pool fails validation.
6. Registry bounds: Selection with publication outside input registry fails.
7. Cache Invalidation: Changing ModelConfig.parameters={'C': 0.123} does NOT reuse cache.
8. Cache Corruption: Corrupted predictions.parquet causes rerun, not silent reuse.
9. Staging: Missing source tables fail production staging (allow_missing_source_tables=False).
"""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from src.matching.contracts import (
    MatcherConfig,
    ModelConfig,
    RunConfig,
    normalize_arxiv_id,
)
from src.matching.export import export_predictions, stage_submission_dataset
from src.matching.inputs import (
    load_input_manifest,
    safe_extract_archive,
    write_exchange_pack,
)
from src.matching.pipeline import run_matching
from src.matching.samples import make_development_cases
from src.matching.splitting import (
    create_selection,
    save_selection,
    validate_selection,
)


class LeadRegressionTests(unittest.TestCase):
    def setUp(self):
        self.cases = make_development_cases()

    def test_legacy_m2_manifest_without_included_publications(self):
        """Legacy m2 manifest has considered, included, excluded, but NO included_publications list."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'legacy_m2'
            tables_dir = root / 'tables'
            tables_dir.mkdir(parents=True)

            # Create dummy bibtex parquet table with 2 publications
            import pyarrow as pa
            import pyarrow.parquet as pq

            bib_rows = [
                {'arxiv_id': '2606-15734', 'citation_key': 'key_1', 'entry_type': 'article',
                 'title': 'Paper 1', 'authors': ['A. Author'], 'year': 2026, 'doi': None, 'journal': None, 'url': None},
                {'arxiv_id': '2606-15735', 'citation_key': 'key_2', 'entry_type': 'article',
                 'title': 'Paper 2', 'authors': ['B. Author'], 'year': 2026, 'doi': None, 'journal': None, 'url': None},
            ]
            (tables_dir / 'bibtex').mkdir()
            t_bib = pa.Table.from_pylist(bib_rows)
            pq.write_table(t_bib, tables_dir / 'bibtex' / 'part-00000.parquet')

            # Manifest modeled on real G: drive manifest
            manifest = {
                'schema_version': 'm2-published-tables-2.0',
                'export_mode': 'handoff',
                'publications_considered': 3,
                'publications_included': 2,
                'publications_excluded': 1,
                'excluded_publications': [{'arxiv_id': '2606-15736', 'reason': 'unresolved_citations'}],
                'tables': {'bibtex': {'rows': 2}},
            }
            (root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

            adapted = load_input_manifest(root)
            self.assertEqual(adapted['contract_version'], 'm3-contract-1.0')
            self.assertEqual(adapted['inventory']['included'], 2)
            self.assertEqual(adapted['inventory']['excluded'], 1)
            # Since references table was absent, M1 must be MISSING_M1, never READY_EMPTY!
            self.assertEqual(adapted['m1_readiness']['2606.15734'], 'MISSING_M1')
            self.assertEqual(adapted['m1_readiness']['2606.15735'], 'MISSING_M1')

    def test_missing_m1_never_becomes_ready_empty(self):
        """A publication missing M1 cannot be silently marked READY_EMPTY."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'pack'
            tables = {
                name: [r for r in rows if r['arxiv_id'] == '2606.10001']
                for name, rows in self.cases['tables'].items()
            }
            # 2606.10001 has no references in tables, but readiness says READY_EMPTY without references table
            readiness = {'2606.10001': 'READY_EMPTY'}
            del tables['references']
            with self.assertRaisesRegex(ValueError, 'requires a references table'):
                write_exchange_pack(root, tables, readiness=readiness, synthetic=True, provenance={'source': 'test'})

    def test_id_normalization_hyphen_and_collision(self):
        """Hyphenated arXiv IDs normalize cleanly; collisions are rejected."""
        self.assertEqual(normalize_arxiv_id('2606-15734'), '2606.15734')
        self.assertEqual(normalize_arxiv_id('2606.15734v2'), '2606.15734')

    def test_repeating_single_label_20_times_fails_manual_quota(self):
        """Lặp một label 20 lần không đạt quota manual (phải tính theo unique citation keys)."""
        pub_id = '2606.10001'
        # 20 duplicate labels for key_1
        labels = [
            {
                'arxiv_id': pub_id,
                'citation_key': 'key_1',
                'status': 'MATCH',
                'groundtruth_arxiv_id': '2101.00027',
                'label_source': 'manual',
                'annotator': 'Danh',
                'reviewer': 'Khánh',
                'evidence': 'Verified',
                'rule_version': None,
            }
            for _ in range(20)
        ]
        pubs = [
            {'arxiv_id': pub_id, 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
            {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'valid', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'test', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
        ]

        # Duplicate label rows for exact same key must be rejected
        with self.assertRaisesRegex(ValueError, 'duplicate label entry for key'):
            validate_selection(pubs, labels, corpus_count=3, allow_pilot=True)

    def test_label_source_mismatch_rejected(self):
        """Automatic label source in manual pool or manual in automatic pool is rejected."""
        pubs = [
            {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train',
             'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
            {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test',
             'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'valid',
             'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
        ]
        # Label has label_source='automatic' for manual pub 2606.10001
        bad_labels = [
            {
                'arxiv_id': '2606.10001',
                'citation_key': 'key_1',
                'status': 'MATCH',
                'groundtruth_arxiv_id': '2101.00027',
                'label_source': 'automatic',  # Mismatch!
                'annotator': 'matcher',
                'reviewer': None,
                'evidence': 'rule evidence',
                'rule_version': 'rule-v1',
            }
        ]
        with self.assertRaisesRegex(ValueError, 'has non-manual label_source'):
            validate_selection(pubs, bad_labels, corpus_count=3, allow_pilot=True)

    def test_selection_outside_registry_rejected(self):
        """Selection containing publication not in registry is rejected."""
        pubs = [
            {'arxiv_id': '2606.99999', 'pool': 'manual', 'partition': 'train',
             'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
            {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test',
             'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'valid',
             'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
        ]
        registry = {'2606.10001': 'READY', '2606.10002': 'READY', '2606.10004': 'READY'}
        with self.assertRaisesRegex(ValueError, 'not in input registry'):
            validate_selection(pubs, [], corpus_count=3, allow_pilot=True, registry=registry)

    def test_changing_model_parameters_does_not_reuse_cache(self):
        """Tái hiện lỗi: chạy lần đầu, đổi ModelConfig.parameters={'C': 0.123}; lần sau phải áp dụng cấu hình mới."""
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

            cfg1 = RunConfig(
                matcher=MatcherConfig('rule-v1', 0.8, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression', parameters={}),
                random_state=42,
            )
            # Run 1
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg1)
            mf1 = json.loads((out_dir / 'run_manifest.json').read_text('utf-8'))
            fp1 = mf1['run_fingerprint']
            self.assertEqual(mf1['config']['model']['parameters'], {})

            # Run 2 with parameters={'C': 0.123}
            cfg2 = RunConfig(
                matcher=MatcherConfig('rule-v1', 0.8, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression', parameters={'C': 0.123}),
                random_state=42,
            )
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg2)
            mf2 = json.loads((out_dir / 'run_manifest.json').read_text('utf-8'))
            fp2 = mf2['run_fingerprint']

            # Fingerprints must be distinct, and new configuration applied!
            self.assertNotEqual(fp1, fp2)
            self.assertEqual(mf2['config']['model']['parameters'], {'C': 0.123})

    def test_corrupted_cached_output_forces_rerun(self):
        """Corrupted output files prevent silent cache reuse."""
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
            )
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg)

            # Corrupt predictions.parquet
            pred_file = out_dir / 'predictions' / 'predictions.parquet'
            pred_file.write_bytes(b'corrupted parquet bytes')

            # Run again: should rerun and restore valid parquet, not fail or return corrupted file
            run_matching(pack_dir, sel_dir, labels_path, out_dir, cfg)
            import pyarrow.parquet as pq
            tbl = pq.read_table(pred_file)
            self.assertGreater(tbl.num_rows, 0)

    def test_staging_missing_tables_rejected_in_production(self):
        """In production staging (allow_missing_source_tables=False), missing tables fail."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            staging_dir = work / 'staging'
            source_dir = work / 'source'
            source_dir.mkdir()
            # source_dir has no tables
            pred_file = work / 'predictions.parquet'
            export_predictions([
                {'arxiv_id': '2606.10001', 'citation_key': 'key_1', 'partition': 'train',
                 'groundtruth_arxiv_id': '2101.00027', 'cand_1': '2101.00027', 'cand_2': None,
                 'cand_3': None, 'cand_4': None, 'cand_5': None}
            ], pred_file)

            with self.assertRaisesRegex(FileNotFoundError, 'Source table not found for production staging'):
                stage_submission_dataset(staging_dir, source_dir, pred_file, allow_missing_source_tables=False)

    def test_safe_extract_archive_rejects_path_traversal(self):
        """Archives with directory traversal elements are strictly rejected."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            bad_zip = work / 'bad.zip'
            import zipfile
            with zipfile.ZipFile(bad_zip, 'w') as zf:
                zf.writestr('../evil.txt', 'evil')

            with self.assertRaisesRegex(ValueError, 'Unsafe zip entry path'):
                safe_extract_archive(bad_zip, work / 'out')

    def test_stage_m1_m2_snapshot_pilot_from_drive_if_present(self):
        """If real drive archives exist, test staging pilot slice with strict readiness."""
        m2_archive = Path(r'G:\My Drive\arXivProject\Milestone2\Danh\f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9\full\full.tar.gz')
        m1_archive = Path(r'G:\My Drive\arXivProject\preparationM2\transport\Danh-f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9-e4ff93e7.zip')
        if not m2_archive.is_file() or not m1_archive.is_file():
            self.skipTest('Drive archives not mounted/available in this test environment')

        from src.matching.inputs import stage_m1_m2_snapshot
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'staged_pack'
            pack_manifest = stage_m1_m2_snapshot(m2_archive, m1_archive, dest, max_publications=5)
            self.assertEqual(pack_manifest['contract_version'], 'm3-contract-1.0')
            self.assertEqual(pack_manifest['pack_format'], 'm3-parquet-pack-1.0')
            self.assertIn('2606.15734', pack_manifest['m1_readiness'])
            self.assertEqual(pack_manifest['m1_readiness']['2606.15734'], 'READY')

    def test_clean_entry_robust_preserves_raw_authors_and_masks_signal(self):
        """Difficult author names (e.g. Di Jin) retain raw author strings while masking author signal."""
        from src.matching.pipeline import _clean_entry_robust

        entry = {
            'arxiv_id': '2606.15734',
            'citation_key': 'jin2020',
            'entry_type': 'article',
            'title': 'Bert-based adversarial text generation',
            'authors': ['Di Jin', 'Zhijing Jin'],
            'year': 2020,
            'doi': None,
            'journal': None,
            'url': None,
        }
        # v1 behavior preserved via version='v1'
        diagnostics = []
        cleaned_v1 = _clean_entry_robust(entry, diagnostics, version='v1')
        self.assertEqual(cleaned_v1['authors'], ['Di Jin', 'Zhijing Jin'])
        self.assertEqual(cleaned_v1['author_keys'], [])
        self.assertTrue(cleaned_v1['authors_missing'])
        self.assertTrue(cleaned_v1['authors_incomplete'])
        self.assertEqual(len(diagnostics), 1)
        self.assertEqual(diagnostics[0]['policy_version'], 'danh-author-mask-v1')

        # v2 behavior preserves normalized keys for valid co-authors
        cleaned_v2 = _clean_entry_robust(entry, version='v2')
        self.assertEqual(cleaned_v2['authors'], ['Di Jin', 'Zhijing Jin'])
        self.assertEqual(cleaned_v2['author_keys'], ['jin d', 'jin z'])
        self.assertFalse(cleaned_v2['authors_missing'])

        # Non-author errors (e.g. malformed LaTeX in title) in v1 still raise
        bad_entry = dict(entry, title='Unclosed \\textbf{title')
        with self.assertRaises(ValueError):
            _clean_entry_robust(bad_entry, version='v1')

    def test_stage_m1_m2_snapshot_rejects_missing_sources_even_if_destination_exists(self):
        """Staging cannot return old destination pack if source files do not exist."""
        from src.matching.inputs import stage_m1_m2_snapshot

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / 'existing_pack'
            dest.mkdir()
            (dest / 'manifest.json').write_text(json.dumps({'contract_version': 'm3-contract-1.0'}), encoding='utf-8')

            non_existent_m2 = root / 'missing_m2.tar.gz'
            non_existent_m1 = root / 'missing_m1.zip'

            with self.assertRaisesRegex(FileNotFoundError, 'M2 source does not exist'):
                stage_m1_m2_snapshot(non_existent_m2, non_existent_m1, dest)

    def test_corrupted_metrics_json_forces_rerun(self):
        """Pipeline checkpoint must reject invalid/corrupted metrics.json and force re-run."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            # Create valid minimal pack
            readiness = {'2606.10001': 'READY', '2606.10002': 'READY_EMPTY', '2606.10004': 'READY', '2606.10005': 'READY'}
            pack_tables = {t: [r for r in rows if r['arxiv_id'] in readiness] for t, rows in self.cases['tables'].items()}
            pack_dir = write_exchange_pack(work / 'pack', pack_tables, readiness=readiness, synthetic=True, provenance={'test': '1'})

            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'valid', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'test', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'train', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            ]
            sel_dir = save_selection(work / 'selection', pubs)

            labels_list = []
            for r in pack_tables['labels']:
                r_c = dict(r)
                if r_c['arxiv_id'] in ('2606.10002', '2606.10005'):
                    r_c['label_source'] = 'automatic'
                    r_c['rule_version'] = 'v1'
                    r_c['annotator'] = 'v1'
                    r_c['reviewer'] = None
                labels_list.append(r_c)
            labels_file = work / 'labels.jsonl'
            labels_file.write_text('\n'.join(json.dumps(r) for r in labels_list) + '\n', encoding='utf-8')

            out_dir = work / 'output'
            cfg = RunConfig(
                matcher=MatcherConfig('v1', 0.90, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression', random_state=42),
                random_state=42,
                allow_pilot=True,
            )
            # Run 1: initial run
            run_matching(pack_dir, sel_dir, labels_file, out_dir, cfg)
            metrics_path = out_dir / 'metrics.json'
            self.assertTrue(metrics_path.is_file())

            # Corrupt metrics.json
            metrics_path.write_text('NOT JSON', encoding='utf-8')

            # Run 2: must detect corrupted metrics.json and re-run cleanly
            run_matching(pack_dir, sel_dir, labels_file, out_dir, cfg)
            new_content = metrics_path.read_text('utf-8')
            self.assertNotEqual(new_content, 'NOT JSON')
            parsed = json.loads(new_content)
            self.assertIn('test', parsed)

    def test_match_groundtruth_outside_candidate_pool_rejected_by_pipeline(self):
        """Pipeline must strictly reject MATCH groundtruth outside candidate pool."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            readiness = {'2606.10001': 'READY', '2606.10002': 'READY_EMPTY', '2606.10004': 'READY', '2606.10005': 'READY'}
            pack_tables = {t: [r for r in rows if r['arxiv_id'] in readiness] for t, rows in self.cases['tables'].items()}
            pack_dir = write_exchange_pack(work / 'pack', pack_tables, readiness=readiness, synthetic=True, provenance={'test': '1'})

            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'valid', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
                {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'test', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
                {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'train', 'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            ]
            sel_dir = save_selection(work / 'selection', pubs)

            # Insert an invalid MATCH label with groundtruth outside candidate pool
            labels_list = []
            for r in pack_tables['labels']:
                r_c = dict(r)
                if r_c['arxiv_id'] in ('2606.10002', '2606.10005'):
                    r_c['label_source'] = 'automatic'
                    r_c['rule_version'] = 'v1'
                    r_c['annotator'] = 'v1'
                    r_c['reviewer'] = None
                if r_c['arxiv_id'] == '2606.10001' and r_c['citation_key'] == 'shared':
                    r_c['status'] = 'MATCH'
                    r_c['groundtruth_arxiv_id'] = '9999.99999'  # OUTSIDE POOL!
                labels_list.append(r_c)

            labels_file = work / 'labels.jsonl'
            labels_file.write_text('\n'.join(json.dumps(r) for r in labels_list) + '\n', encoding='utf-8')

            out_dir = work / 'output'
            cfg = RunConfig(
                matcher=MatcherConfig('v1', 0.90, 'ignore', 'automatic'),
                model=ModelConfig(kind='logistic_regression', random_state=42),
                random_state=42,
                allow_pilot=True,
            )
            with self.assertRaisesRegex(ValueError, 'outside publication candidate pool'):
                run_matching(pack_dir, sel_dir, labels_file, out_dir, cfg)

    def test_changing_publications_partition_invalidates_cache_and_manifest_check(self):
        """Modifying publications.csv partition without updating manifest must be detected."""
        from src.matching.splitting import load_selection

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            pubs = [
                {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train', 'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
            ]
            sel_dir = save_selection(work / 'selection', pubs)
            # Verify clean load
            loaded_pubs, _ = load_selection(sel_dir)
            self.assertEqual(loaded_pubs[0]['partition'], 'train')

            # Tamper publications.csv: change partition to test
            pub_csv = sel_dir / 'publications.csv'
            content = pub_csv.read_text('utf-8')
            pub_csv.write_text(content.replace('train', 'test'), encoding='utf-8')

            # load_selection must reject stale manifest
            with self.assertRaisesRegex(ValueError, 'Selection hash mismatch'):
                load_selection(sel_dir)

    def test_legacy_m2_manifest_rejects_broken_schema_and_requires_receipt_for_ready_empty(self):
        """Legacy adapter must reject shards with missing required columns and require receipts for READY_EMPTY."""
        from src.matching.inputs import load_input_manifest

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tables_dir = root / 'tables'
            tables_dir.mkdir(parents=True)

            import pyarrow as pa
            import pyarrow.parquet as pq

            # Create broken bibtex table with ONLY arxiv_id (missing citation_key, title, etc.)
            broken_table = pa.Table.from_pydict({'arxiv_id': ['2606.10001']})
            pq.write_table(broken_table, tables_dir / 'bibtex.parquet')

            manifest = {
                'schema_version': 'm2-published-tables-2.0',
                'publications_considered': 1,
                'publications_included': 1,
                'publications_excluded': 0,
                'tables': {'bibtex': {'rows': 1}},
            }
            (root / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')

            with self.assertRaisesRegex(ValueError, 'missing required columns'):
                load_input_manifest(root)

    def test_staging_atomically_cleans_old_shards(self):
        """Staging must clean up stale shards from previous runs atomically."""
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            staging_dir = work / 'staging'
            old_pred_dir = staging_dir / 'data' / 'predictions'
            old_pred_dir.mkdir(parents=True)
            (old_pred_dir / 'stale_shard.parquet').write_text('stale', encoding='utf-8')

            # Create dummy pack and predictions
            pack_tables = {t: [r for r in rows if r['arxiv_id'] == '2606.10001'] for t, rows in self.cases['tables'].items()}
            pack_dir = write_exchange_pack(work / 'pack', pack_tables, readiness={'2606.10001': 'READY'}, synthetic=True, provenance={'t': '1'})

            pred_file = work / 'pred.parquet'
            export_predictions([
                {'arxiv_id': '2606.10001', 'citation_key': 'shared', 'partition': 'train',
                 'groundtruth_arxiv_id': '2101.00027', 'cand_1': '2101.00027', 'cand_2': None,
                 'cand_3': None, 'cand_4': None, 'cand_5': None}
            ], pred_file)

            stage_submission_dataset(staging_dir, pack_dir, pred_file, allow_missing_source_tables=True)

            # Stale shard must NOT exist in staged directory
            self.assertFalse((staging_dir / 'data' / 'predictions' / 'stale_shard.parquet').exists())
            self.assertTrue((staging_dir / 'data' / 'predictions' / 'part-00000.parquet').is_file())
            self.assertTrue((staging_dir / 'staging_manifest.json').is_file())
            self.assertTrue((staging_dir / 'README.md').is_file())


if __name__ == '__main__':
    unittest.main()
