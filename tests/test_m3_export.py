"""Tests for prediction export and 6-table staging in M3."""
from pathlib import Path
import tempfile
import unittest

import pyarrow.parquet as pq

from src.matching.contracts import PredictionRow, validate_records
from src.matching.export import create_dataset_card, export_predictions, stage_submission_dataset


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.predictions = [
            {
                'arxiv_id': '2606.10001',
                'citation_key': 'shared',
                'partition': 'train',
                'groundtruth_arxiv_id': '2101.00027',
                'cand_1': '2101.00027',
                'cand_2': '2201.00001',
                'cand_3': 'hep-th/9901001',
                'cand_4': None,
                'cand_5': None,
            },
            {
                'arxiv_id': '2606.10001',
                'citation_key': 'no_match',
                'partition': 'train',
                'groundtruth_arxiv_id': None,
                'cand_1': '2201.00001',
                'cand_2': None,
                'cand_3': None,
                'cand_4': None,
                'cand_5': None,
            },
            {
                'arxiv_id': '2606.10002',
                'citation_key': 'empty_pub_entry',
                'partition': 'test',
                'groundtruth_arxiv_id': None,
                'cand_1': None,
                'cand_2': None,
                'cand_3': None,
                'cand_4': None,
                'cand_5': None,
            },
            {
                'arxiv_id': '2606.10004',
                'citation_key': 'pending_entry',
                'partition': 'valid',
                'groundtruth_arxiv_id': None,
                'cand_1': '2101.00027',
                'cand_2': None,
                'cand_3': None,
                'cand_4': None,
                'cand_5': None,
            },
        ]

    def test_export_predictions_writes_valid_parquet_and_reads_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'predictions.parquet'
            result_path = export_predictions(self.predictions, dest)
            self.assertEqual(result_path, dest)
            self.assertTrue(dest.is_file())

            table = pq.read_table(dest)
            self.assertEqual(table.num_rows, 4)
            self.assertEqual(len(table.column_names), 9)
            rows = table.to_pylist()
            validate_records('predictions', rows)
            self.assertEqual(rows[0]['cand_1'], '2101.00027')
            self.assertIsNone(rows[0]['cand_4'])

    def test_export_predictions_rejects_gaps_in_ranking(self):
        broken = list(self.predictions)
        broken[0] = dict(broken[0], cand_2=None, cand_3='2201.00001')  # gap: cand_2 None but cand_3 present
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'gaps in ranking'):
                export_predictions(broken, Path(tmp) / 'predictions.parquet')

    def test_export_predictions_rejects_duplicate_candidates(self):
        broken = list(self.predictions)
        broken[0] = dict(broken[0], cand_2='2101.00027')  # cand_1 and cand_2 duplicate
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'duplicate candidates'):
                export_predictions(broken, Path(tmp) / 'predictions.parquet')

    def test_export_predictions_rejects_invalid_partition(self):
        broken = list(self.predictions)
        broken[0] = dict(broken[0], partition='holdout')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'invalid partition'):
                export_predictions(broken, Path(tmp) / 'predictions.parquet')

    def test_stage_submission_dataset_and_dataset_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            staging = Path(tmp) / 'staging'
            source = Path(tmp) / 'source'
            source.mkdir(parents=True)

            # Create dummy source tables as jsonl covering all publications in self.predictions
            papers_rows = [
                {'arxiv_id': '2606.10001', 'title': 'T1', 'authors': ['A1'], 'submission_date': '2026-06-01', 'revised_dates': [], 'venue': None},
                {'arxiv_id': '2606.10002', 'title': 'T2', 'authors': ['A2'], 'submission_date': '2026-06-02', 'revised_dates': [], 'venue': None},
                {'arxiv_id': '2606.10004', 'title': 'T4', 'authors': ['A4'], 'submission_date': '2026-06-04', 'revised_dates': [], 'venue': None},
            ]
            references_rows = [
                {'arxiv_id': '2606.10001', 'ref_arxiv_id': '2101.00027', 'ref_title': 'R1', 'ref_authors': ['RA1'], 'ref_submission_date': None, 'ref_s2_id': None},
                {'arxiv_id': '2606.10001', 'ref_arxiv_id': '2201.00001', 'ref_title': 'R2', 'ref_authors': ['RA2'], 'ref_submission_date': None, 'ref_s2_id': None},
                {'arxiv_id': '2606.10001', 'ref_arxiv_id': 'hep-th/9901001', 'ref_title': 'R3', 'ref_authors': ['RA3'], 'ref_submission_date': None, 'ref_s2_id': None},
                {'arxiv_id': '2606.10004', 'ref_arxiv_id': '2101.00027', 'ref_title': 'R4', 'ref_authors': ['RA4'], 'ref_submission_date': None, 'ref_s2_id': None},
            ]
            elements_rows = [
                {'element_id': 'e1', 'arxiv_id': '2606.10001', 'kind': 'section', 'content': 'C1'},
                {'element_id': 'e2', 'arxiv_id': '2606.10002', 'kind': 'section', 'content': 'C2'},
                {'element_id': 'e4', 'arxiv_id': '2606.10004', 'kind': 'section', 'content': 'C4'},
            ]
            hierarchy_rows = [
                {'arxiv_id': '2606.10001', 'version': 1, 'element_id': 'e1', 'parent_id': 'root'},
                {'arxiv_id': '2606.10002', 'version': 1, 'element_id': 'e2', 'parent_id': 'root'},
                {'arxiv_id': '2606.10004', 'version': 1, 'element_id': 'e4', 'parent_id': 'root'},
            ]
            bibtex_rows = [
                {'arxiv_id': '2606.10001', 'citation_key': 'shared', 'entry_type': 'article', 'title': 'T1', 'authors': ['A1'], 'year': 2020, 'doi': None, 'journal': None, 'url': None},
                {'arxiv_id': '2606.10001', 'citation_key': 'no_match', 'entry_type': 'article', 'title': 'T2', 'authors': ['A2'], 'year': 2021, 'doi': None, 'journal': None, 'url': None},
                {'arxiv_id': '2606.10002', 'citation_key': 'empty_pub_entry', 'entry_type': 'article', 'title': 'T3', 'authors': ['A3'], 'year': 2022, 'doi': None, 'journal': None, 'url': None},
                {'arxiv_id': '2606.10004', 'citation_key': 'pending_entry', 'entry_type': 'article', 'title': 'T4', 'authors': ['A4'], 'year': 2023, 'doi': None, 'journal': None, 'url': None},
            ]

            (source / 'papers.jsonl').write_text(''.join(import_json_dumps(r) + '\n' for r in papers_rows), encoding='utf-8')
            (source / 'references.jsonl').write_text(''.join(import_json_dumps(r) + '\n' for r in references_rows), encoding='utf-8')
            (source / 'elements.jsonl').write_text(''.join(import_json_dumps(r) + '\n' for r in elements_rows), encoding='utf-8')
            (source / 'hierarchy.jsonl').write_text(''.join(import_json_dumps(r) + '\n' for r in hierarchy_rows), encoding='utf-8')
            (source / 'bibtex.jsonl').write_text(''.join(import_json_dumps(r) + '\n' for r in bibtex_rows), encoding='utf-8')

            pred_file = export_predictions(self.predictions, Path(tmp) / 'predictions.parquet')
            stage_submission_dataset(staging, source, pred_file, allow_pilot=True)

            for t in ('papers', 'references', 'elements', 'hierarchy', 'bibtex', 'predictions'):
                parquet_files = list((staging / 'data' / t).glob('*.parquet'))
                self.assertGreaterEqual(len(parquet_files), 1, f'Missing parquet for table {t}')

            readme = staging / 'README.md'
            self.assertTrue(readme.is_file())
            content = readme.read_text('utf-8')
            self.assertIn('configs:', content)
            self.assertIn('config_name: predictions', content)

    def test_verify_submission_dataset_production_quota_and_label_integrity(self):
        """Test that production export checks labels and rejects missing/pending labels."""
        from src.matching.export import verify_submission_dataset
        import csv
        import pyarrow as pa
        import pyarrow.parquet as pq

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'data'
            # Setup tables
            for tbl in ('papers', 'references', 'elements', 'hierarchy', 'bibtex', 'predictions'):
                (data_dir / tbl).mkdir(parents=True)

            paper_row = {'arxiv_id': '2606.10001', 'title': 'T1', 'authors': ['A1'], 'submission_date': '2026-06-01', 'revised_dates': [], 'venue': None}
            ref_row = {'arxiv_id': '2606.10001', 'ref_arxiv_id': '2101.00027', 'ref_title': 'R1', 'ref_authors': ['RA1'], 'ref_submission_date': None, 'ref_s2_id': None}
            elem_row = {'element_id': 'e1', 'arxiv_id': '2606.10001', 'kind': 'section', 'content': 'C1'}
            hier_row = {'arxiv_id': '2606.10001', 'version': 1, 'element_id': 'e1', 'parent_id': 'root'}
            bib_row = {'arxiv_id': '2606.10001', 'citation_key': 'k1', 'entry_type': 'article', 'title': 'T1', 'authors': ['A1'], 'year': 2020, 'doi': None, 'journal': None, 'url': None}
            pred_row = {
                'arxiv_id': '2606.10001', 'citation_key': 'k1', 'partition': 'train',
                'groundtruth_arxiv_id': '2101.00027', 'cand_1': '2101.00027',
                'cand_2': None, 'cand_3': None, 'cand_4': None, 'cand_5': None,
            }

            from src.matching.contracts import parquet_schema
            for name, rows in [
                ('papers', [paper_row]), ('references', [ref_row]), ('elements', [elem_row]),
                ('hierarchy', [hier_row]), ('bibtex', [bib_row]), ('predictions', [pred_row]),
            ]:
                tbl_file = data_dir / name / 'part-00000.parquet'
                pq.write_table(pa.Table.from_pylist(rows, schema=parquet_schema(name)), tbl_file)

            selection = [{
                'arxiv_id': '2606.10001', 'pool': 'automatic', 'partition': 'train',
                'annotator': 'auto', 'reviewer': 'auto', 'status': 'locked',
            }]

            # 1. Pilot mode allows preview even without full corpus/quota
            pilot_res = verify_submission_dataset(
                data_dir, selection=selection, allow_pilot=True, expected_corpus_scope=1
            )
            self.assertTrue(pilot_res['pilot_preview'])
            self.assertEqual(pilot_res['status'], 'PILOT_PREVIEW')

            # 2. Production mode without labels: quota_valid is False with clear error
            prod_no_labels = verify_submission_dataset(
                data_dir, selection=selection, allow_pilot=False, expected_corpus_scope=1
            )
            self.assertFalse(prod_no_labels['quota_valid'])
            self.assertFalse(prod_no_labels['final_acceptance'])
            self.assertTrue(any('labels missing or empty' in b for b in prod_no_labels['blockers']))

            # 3. Label with candidate outside candidate pool raises ValueError
            bad_label = [{
                'arxiv_id': '2606.10001', 'citation_key': 'k1', 'status': 'MATCH',
                'groundtruth_arxiv_id': '9999.99999', 'label_source': 'automatic',
                'annotator': 'rule', 'reviewer': None, 'evidence': 'fixture', 'rule_version': 'v1',
            }]
            with self.assertRaisesRegex(ValueError, 'outside publication candidate pool'):
                verify_submission_dataset(
                    data_dir, selection=selection, labels=bad_label, allow_pilot=False, expected_corpus_scope=1
                )

            mismatched_label = [dict(bad_label[0], status='NO_MATCH', groundtruth_arxiv_id=None)]
            with self.assertRaisesRegex(ValueError, 'differs from label'):
                verify_submission_dataset(
                    data_dir, selection=selection, labels=mismatched_label,
                    allow_pilot=False, expected_corpus_scope=1
                )

            # An extra prediction for an unlabelled key must never pass coverage.
            good_label = [dict(bad_label[0], groundtruth_arxiv_id='2101.00027')]
            extra_bib = dict(bib_row, citation_key='k2')
            extra_pred = dict(pred_row, citation_key='k2', groundtruth_arxiv_id=None)
            pq.write_table(pa.Table.from_pylist([bib_row, extra_bib], schema=parquet_schema('bibtex')),
                           data_dir / 'bibtex' / 'part-00000.parquet')
            pq.write_table(pa.Table.from_pylist([pred_row, extra_pred], schema=parquet_schema('predictions')),
                           data_dir / 'predictions' / 'part-00000.parquet')
            with self.assertRaisesRegex(ValueError, 'prediction .*missing label'):
                verify_submission_dataset(
                    data_dir, selection=selection, labels=good_label,
                    allow_pilot=True, expected_corpus_scope=1,
                )

            full_selection = verify_submission_dataset(
                data_dir, selection=selection, labels=good_label,
                allow_pilot=True, expected_corpus_scope=1, predict_all_selected_entries=True,
            )
            self.assertTrue(full_selection['predictions_coverage_valid'])
            pq.write_table(
                pa.Table.from_pylist([pred_row, dict(extra_pred, groundtruth_arxiv_id='2101.00027')],
                                     schema=parquet_schema('predictions')),
                data_dir / 'predictions' / 'part-00000.parquet',
            )
            with self.assertRaisesRegex(ValueError, 'must have null ground truth'):
                verify_submission_dataset(
                    data_dir, selection=selection, labels=good_label, allow_pilot=True,
                    expected_corpus_scope=1, predict_all_selected_entries=True,
                )

            pq.write_table(pa.Table.from_pylist([pred_row], schema=parquet_schema('predictions')),
                           data_dir / 'predictions' / 'part-00000.parquet')
            selected_only = verify_submission_dataset(
                data_dir, selection=selection, labels=good_label,
                allow_pilot=True, expected_corpus_scope=1,
            )
            self.assertTrue(selected_only['predictions_coverage_valid'])

            pq.write_table(pa.Table.from_pylist([bib_row], schema=parquet_schema('bibtex')),
                           data_dir / 'bibtex' / 'part-00000.parquet')
            empty_prediction = dict(pred_row, groundtruth_arxiv_id=None)
            pq.write_table(pa.Table.from_pylist([], schema=parquet_schema('references')), data_dir / 'references' / 'part-00000.parquet')
            pq.write_table(pa.Table.from_pylist([empty_prediction], schema=parquet_schema('predictions')), data_dir / 'predictions' / 'part-00000.parquet')
            with self.assertRaisesRegex(ValueError, 'candidate .*not found in references'):
                verify_submission_dataset(data_dir, selection=selection, allow_pilot=True, expected_corpus_scope=1)

    def test_production_fixture_requires_verified_provenance(self):
        """A quota-complete fixture reaches READY only with matching release hashes."""
        from src.matching.export import verify_submission_dataset
        from src.matching.splitting import _selection_hash
        import csv
        import hashlib
        import json
        import pyarrow as pa
        from src.matching.contracts import parquet_schema

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'data'
            ids = [f'2601.{i:05d}' for i in range(20000)]
            selected = ids[:2018]
            selection = []
            for i, pid in enumerate(selected):
                manual = i < 20
                partition = 'valid' if i in (0, 1, 2, 3, 20, 21, 22, 23) else ('test' if i in (4, 5, 6, 7, 24, 25, 26, 27) else 'train')
                selection.append(dict(arxiv_id=pid, pool='manual' if manual else 'automatic', partition=partition,
                                      annotator='fixture', reviewer='fixture', status='locked'))
            papers = [dict(arxiv_id=pid, title=None, authors=None, submission_date=None, revised_dates=None, venue=None) for pid in ids]
            bibtex, refs, labels, predictions = [], [], [], []
            for i, pub in enumerate(selection):
                keys = [f'k{n}' for n in range(20)] if pub['pool'] == 'manual' else ['k0']
                for key in keys:
                    bibtex.append(dict(arxiv_id=pub['arxiv_id'], citation_key=key, entry_type=None, title=None, authors=None, year=None, doi=None, journal=None, url=None))
                    labels.append(dict(arxiv_id=pub['arxiv_id'], citation_key=key, status='MATCH',
                                       groundtruth_arxiv_id='2101.00027', label_source='manual' if pub['pool'] == 'manual' else 'automatic',
                                       annotator='fixture', reviewer='fixture', evidence='fixture', rule_version=None if pub['pool'] == 'manual' else 'v1'))
                    predictions.append(dict(arxiv_id=pub['arxiv_id'], citation_key=key, partition=pub['partition'],
                                            groundtruth_arxiv_id='2101.00027', cand_1='2101.00027', cand_2=None, cand_3=None, cand_4=None, cand_5=None))
                refs.append(dict(arxiv_id=pub['arxiv_id'], ref_arxiv_id='2101.00027', ref_title=None, ref_authors=None, ref_submission_date=None, ref_s2_id=None))
            elem_rows = [dict(element_id=f'el_{pub["arxiv_id"]}', arxiv_id=pub['arxiv_id'], kind='section', content='Intro') for pub in selection]
            hier_rows = [dict(arxiv_id=pub['arxiv_id'], version=1, element_id=f'el_{pub["arxiv_id"]}', parent_id='root') for pub in selection]
            for name, rows in [('papers', papers), ('references', refs), ('elements', elem_rows), ('hierarchy', hier_rows), ('bibtex', bibtex), ('predictions', predictions)]:
                target = root / name / 'part-00000.parquet'
                target.parent.mkdir(parents=True)
                pq.write_table(pa.Table.from_pylist(rows, schema=parquet_schema(name)), target)
            ref_pubs = {r['arxiv_id'] for r in refs}
            m1_readiness = {pid: ('READY' if pid in ref_pubs else 'READY_EMPTY') for pid in ids}
            source_manifest = {
                'contract_version': 'm3-contract-1.0',
                'pack_format': 'm3-parquet-pack-1.0',
                'synthetic': False,
                'publication_count': len(ids),
                'm1_readiness': m1_readiness,
                'created_at': '2026-01-01T00:00:00Z',
                'files': [
                    {
                        'path': f'{name}/part-00000.parquet',
                        'table': name,
                        'rows': len(rows),
                        'sha256': hashlib.sha256((root / name / 'part-00000.parquet').read_bytes()).hexdigest(),
                    }
                    for name, rows in [('papers', papers), ('references', refs), ('elements', elem_rows), ('hierarchy', hier_rows), ('bibtex', bibtex)]
                ],
            }
            from src.matching.inputs import _snapshot
            snap_id = _snapshot(source_manifest)
            source_manifest['snapshot_id'] = snap_id
            (root / 'manifest.json').write_text(json.dumps(source_manifest), encoding='utf-8')
            inventory = Path(tmp) / 'inventory.csv'
            with inventory.open('w', encoding='utf-8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=('owner', 'account', 'arxiv_id'))
                writer.writeheader()
                for index, pid in enumerate(ids):
                    writer.writerow({'owner': f'owner{index % 4}', 'account': f'acc{index % 12}', 'arxiv_id': pid})
            pred_hash = hashlib.sha256((root / 'predictions' / 'part-00000.parquet').read_bytes()).hexdigest()
            selection_hash = _selection_hash(selection, None)
            labels_hash = hashlib.sha256(json.dumps(labels, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            manifest = dict(
                snapshot_id=snap_id,
                selection_hash=selection_hash,
                labels_sha256=labels_hash,
                predictions_sha256=pred_hash,
                account_count=12, assigned_count=20000,
                inventory_sha256=hashlib.sha256(inventory.read_bytes()).hexdigest(),
            )
            result = verify_submission_dataset(root, selection=selection, labels=labels, inventory_manifest=manifest,
                                               labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                                               source_manifest=json.loads((root / 'manifest.json').read_text()), inventory_path=inventory)
            self.assertEqual(result['status'], 'READY')

            # Row totals cannot authenticate a manifest that invents two shards per table.
            fake_files = []
            for item in source_manifest['files']:
                first_rows = item['rows'] // 2
                for index, shard_rows in enumerate((first_rows, item['rows'] - first_rows)):
                    fake_files.append(dict(path=f"{item['table']}/part-{index:05d}.parquet",
                                           rows=shard_rows, sha256='0' * 64))
            forged_m2 = dict(schema_version='m2-published-tables-2.0', snapshot_id=snap_id,
                             tables={item['table']: {'rows': item['rows']} for item in source_manifest['files']},
                             files=fake_files)
            forged_result = verify_submission_dataset(
                root, selection=selection, labels=labels, inventory_manifest=manifest,
                source_manifest=forged_m2, inventory_path=inventory,
            )
            self.assertEqual(forged_result['status'], 'BLOCKED')
            self.assertTrue(any('shard' in blocker for blocker in forged_result['blockers']))

            # Counter-example: dummy/self-assigned snapshot_id -> MUST be BLOCKED
            bad_snap_manifest = dict(source_manifest, snapshot_id='c' * 64)
            blocked_self_assigned = verify_submission_dataset(
                root, selection=selection, labels=labels,
                inventory_manifest=dict(manifest, snapshot_id='c' * 64),
                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                source_manifest=bad_snap_manifest, inventory_path=inventory,
            )
            self.assertEqual(blocked_self_assigned['status'], 'BLOCKED')
            self.assertTrue(any('snapshot digest mismatch' in b for b in blocked_self_assigned['blockers']))

            # Counter-example: unsupported/dummy manifest format -> MUST be BLOCKED
            dummy_manifest = {'snapshot_id': 'a' * 64}
            blocked_dummy = verify_submission_dataset(
                root, selection=selection, labels=labels, inventory_manifest=manifest,
                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                source_manifest=dummy_manifest, inventory_path=inventory,
            )
            self.assertEqual(blocked_dummy['status'], 'BLOCKED')
            self.assertTrue(any('unsupported source manifest format' in b for b in blocked_dummy['blockers']))

            # Counter-example: labels object differs from verified labels file -> MUST be BLOCKED
            labels_file = Path(tmp) / 'labels_canonical.jsonl'
            labels_file.write_text(''.join(json.dumps(r) + '\n' for r in labels), encoding='utf-8')
            mutated_labels = [dict(r) for r in labels]
            mutated_labels[0]['evidence'] = 'tampered_evidence'
            blocked_tampered_obj = verify_submission_dataset(
                root, selection=selection, labels=mutated_labels, labels_path=labels_file,
                inventory_manifest=manifest, labels_sha256=manifest['labels_sha256'],
                selection_sha256=manifest['selection_hash'],
                source_manifest=source_manifest, inventory_path=inventory,
            )
            self.assertEqual(blocked_tampered_obj['status'], 'BLOCKED')
            self.assertTrue(any('in-memory labels object differs' in b for b in blocked_tampered_obj['blockers']))

            # Counter-example 1: Omit inventory_path -> MUST be BLOCKED
            blocked_no_inv = verify_submission_dataset(
                root, selection=selection, labels=labels, inventory_manifest=manifest,
                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                source_manifest=json.loads((root / 'manifest.json').read_text()), inventory_path=None
            )
            self.assertEqual(blocked_no_inv['status'], 'BLOCKED')
            self.assertTrue(any('INVENTORY_PENDING' in b for b in blocked_no_inv['blockers']))

            # Counter-example 2: Omit source_manifest -> MUST be BLOCKED
            blocked_no_src = verify_submission_dataset(
                root, selection=selection, labels=labels, inventory_manifest=manifest,
                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                source_manifest=None, inventory_path=inventory
            )
            self.assertEqual(blocked_no_src['status'], 'BLOCKED')
            self.assertTrue(any('PROVENANCE_PENDING' in b for b in blocked_no_src['blockers']))

            # Counter-example 3: Set both caller and manifest predictions_sha256 to '0'*64 -> MUST be BLOCKED
            bad_pred_manifest = dict(manifest, predictions_sha256='0' * 64)
            blocked_fake_pred = verify_submission_dataset(
                root, selection=selection, labels=labels, inventory_manifest=bad_pred_manifest,
                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                predictions_sha256='0' * 64,
                source_manifest=json.loads((root / 'manifest.json').read_text()), inventory_path=inventory
            )
            self.assertEqual(blocked_fake_pred['status'], 'BLOCKED')
            self.assertTrue(any('predictions hash' in b for b in blocked_fake_pred['blockers']))

            bad_manifest = dict(manifest, labels_sha256='0' * 64)
            blocked = verify_submission_dataset(root, selection=selection, labels=labels, inventory_manifest=bad_manifest,
                                                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                                                source_manifest=json.loads((root / 'manifest.json').read_text()), inventory_path=inventory)
            self.assertEqual(blocked['status'], 'BLOCKED')
            self.assertTrue(any('labels hash' in message for message in blocked['blockers']))
            mutated_labels = [dict(row) for row in labels]
            mutated_labels[0]['evidence'] = 'tampered'
            blocked = verify_submission_dataset(root, selection=selection, labels=mutated_labels, inventory_manifest=manifest,
                                                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                                                source_manifest=json.loads((root / 'manifest.json').read_text()), inventory_path=inventory)
            self.assertTrue(any('supplied labels hash' in message for message in blocked['blockers']))
            mutated_selection = [dict(row) for row in selection]
            mutated_selection[0]['reviewer'] = 'tampered'
            blocked = verify_submission_dataset(root, selection=mutated_selection, labels=labels, inventory_manifest=manifest,
                                                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                                                source_manifest=json.loads((root / 'manifest.json').read_text()), inventory_path=inventory)
            self.assertTrue(any('supplied selection hash' in message for message in blocked['blockers']))
            missing_inventory = Path(tmp) / 'inventory-missing.csv'
            lines = inventory.read_text('utf-8').splitlines()
            missing_inventory.write_text('\n'.join(lines[:-1]) + '\n', encoding='utf-8')
            missing_manifest = dict(manifest, inventory_sha256=hashlib.sha256(missing_inventory.read_bytes()).hexdigest())
            blocked = verify_submission_dataset(root, selection=selection, labels=labels, inventory_manifest=missing_manifest,
                                                labels_sha256=manifest['labels_sha256'], selection_sha256=manifest['selection_hash'],
                                                source_manifest=json.loads((root / 'manifest.json').read_text()), inventory_path=missing_inventory)
            self.assertTrue(any('20000 unique papers' in message for message in blocked['blockers']))

            # A genuine two-shard table remains verifiable by path, row count, and hash.
            split_at = len(refs) // 2
            ref_files = []
            for index, shard_rows in enumerate((refs[:split_at], refs[split_at:])):
                path = root / 'references' / f'part-{index:05d}.parquet'
                pq.write_table(pa.Table.from_pylist(shard_rows, schema=parquet_schema('references')), path)
                ref_files.append(dict(path=f'references/{path.name}', table='references',
                                      rows=len(shard_rows), sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
            split_source = dict(source_manifest, files=[item for item in source_manifest['files']
                                                        if item['table'] != 'references'] + ref_files)
            split_source['snapshot_id'] = _snapshot(split_source)
            split_inventory = dict(manifest, snapshot_id=split_source['snapshot_id'])
            split_result = verify_submission_dataset(root, selection=selection, labels=labels,
                                                     inventory_manifest=split_inventory,
                                                     source_manifest=split_source, inventory_path=inventory)
            self.assertEqual(split_result['status'], 'READY')

    def test_stage_submission_dataset_production_integration(self):
        """Integration test: stage_submission_dataset reaches READY in production and enforces all gates."""
        from src.matching.export import stage_submission_dataset, verify_submission_dataset
        from src.matching.splitting import save_selection, load_selection, _selection_hash
        import csv
        import hashlib
        import json
        import pyarrow as pa
        import pyarrow.parquet as pq
        from src.matching.contracts import parquet_schema

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source_dir = tmp_path / 'source_snapshot'
            source_tables = source_dir / 'tables'
            for tbl in ('papers', 'references', 'elements', 'hierarchy', 'bibtex'):
                (source_tables / tbl).mkdir(parents=True)

            ids = [f'2601.{i:05d}' for i in range(20000)]
            selected_ids = ids[:2018]
            selection_pubs = []
            for i, pid in enumerate(selected_ids):
                manual = i < 20
                partition = 'valid' if i in (0, 1, 2, 3, 20, 21, 22, 23) else ('test' if i in (4, 5, 6, 7, 24, 25, 26, 27) else 'train')
                selection_pubs.append(dict(arxiv_id=pid, pool='manual' if manual else 'automatic', partition=partition,
                                           annotator='fixture', reviewer='fixture', status='locked'))

            # Save selection to selection_dir using standard save_selection
            selection_dir = tmp_path / 'selection'
            save_selection(selection_dir, selection_pubs, None)

            # Generate table rows
            papers_rows = [dict(arxiv_id=pid, title=f'Title {pid}', authors=['Author A'], submission_date='2026-01-01', revised_dates=[], venue=None) for pid in ids]
            bibtex_rows, ref_rows, labels_rows, pred_rows = [], [], [], []

            for i, pub in enumerate(selection_pubs):
                keys = [f'k{n}' for n in range(20)] if pub['pool'] == 'manual' else ['k0']
                for key in keys:
                    bibtex_rows.append(dict(arxiv_id=pub['arxiv_id'], citation_key=key, entry_type='article', title=f'Entry {key}', authors=['Ref Auth'], year=2021, doi=None, journal='J', url=None))
                    labels_rows.append(dict(arxiv_id=pub['arxiv_id'], citation_key=key, status='MATCH',
                                            groundtruth_arxiv_id='2101.00027', label_source='manual' if pub['pool'] == 'manual' else 'automatic',
                                            annotator='fixture', reviewer='fixture', evidence='fixture', rule_version=None if pub['pool'] == 'manual' else 'v1'))
                    pred_rows.append(dict(arxiv_id=pub['arxiv_id'], citation_key=key, partition=pub['partition'],
                                          groundtruth_arxiv_id='2101.00027', cand_1='2101.00027', cand_2=None, cand_3=None, cand_4=None, cand_5=None))
                ref_rows.append(dict(arxiv_id=pub['arxiv_id'], ref_arxiv_id='2101.00027', ref_title='Ref Paper', ref_authors=['RA'], ref_submission_date=None, ref_s2_id=None))

            elem_rows = [dict(element_id=f'el_{pub["arxiv_id"]}', arxiv_id=pub['arxiv_id'], kind='section', content='Intro') for pub in selection_pubs]
            hier_rows = [dict(arxiv_id=pub['arxiv_id'], version=1, element_id=f'el_{pub["arxiv_id"]}', parent_id='root') for pub in selection_pubs]

            # Write source tables
            for name, rows in [('papers', papers_rows), ('references', ref_rows), ('elements', elem_rows), ('hierarchy', hier_rows), ('bibtex', bibtex_rows)]:
                pq.write_table(pa.Table.from_pylist(rows, schema=parquet_schema(name)), source_tables / name / 'part-00000.parquet')

            from src.matching.inputs import _snapshot, load_input_manifest
            ref_pubs = {r['arxiv_id'] for r in ref_rows}
            m1_readiness = {pid: ('READY' if pid in ref_pubs else 'READY_EMPTY') for pid in ids}
            source_manifest = {
                'contract_version': 'm3-contract-1.0',
                'pack_format': 'm3-parquet-pack-1.0',
                'synthetic': False,
                'publication_count': len(ids),
                'm1_readiness': m1_readiness,
                'created_at': '2026-01-01T00:00:00Z',
                'files': [
                    {
                        'path': f'tables/{name}/part-00000.parquet',
                        'table': name,
                        'rows': len(rows),
                        'sha256': hashlib.sha256((source_tables / name / 'part-00000.parquet').read_bytes()).hexdigest(),
                    }
                    for name, rows in [('papers', papers_rows), ('references', ref_rows), ('elements', elem_rows), ('hierarchy', hier_rows), ('bibtex', bibtex_rows)]
                ],
            }
            source_snap_id = _snapshot(source_manifest)
            source_manifest['snapshot_id'] = source_snap_id
            (source_dir / 'manifest.json').write_text(json.dumps(source_manifest), encoding='utf-8')

            # Verify source pack is fully accepted by the repo's standard loader
            loaded_pack = load_input_manifest(source_dir)
            self.assertEqual(loaded_pack['snapshot_id'], source_snap_id)

            # Write predictions file
            predictions_file = tmp_path / 'predictions.parquet'
            pq.write_table(pa.Table.from_pylist(pred_rows, schema=parquet_schema('predictions')), predictions_file)
            pred_file_hash = hashlib.sha256(predictions_file.read_bytes()).hexdigest()

            # Write labels.jsonl file
            labels_file = tmp_path / 'labels.jsonl'
            labels_file.write_text(''.join(json.dumps(r) + '\n' for r in labels_rows), encoding='utf-8')
            labels_file_hash = hashlib.sha256(labels_file.read_bytes()).hexdigest()

            # Write inventory CSV
            inventory_file = tmp_path / 'inventory.csv'
            with inventory_file.open('w', encoding='utf-8', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=('owner', 'account', 'arxiv_id'))
                writer.writeheader()
                for index, pid in enumerate(ids):
                    writer.writerow({'owner': f'owner{index % 4}', 'account': f'acc{index % 12}', 'arxiv_id': pid})
            inventory_file_hash = hashlib.sha256(inventory_file.read_bytes()).hexdigest()

            selection_manifest = json.loads((selection_dir / 'selection_manifest.json').read_text('utf-8'))
            sel_hash = selection_manifest['selection_hash']

            inv_manifest = dict(
                snapshot_id=source_snap_id,
                selection_hash=sel_hash,
                labels_sha256=labels_file_hash,
                predictions_sha256=pred_file_hash,
                inventory_sha256=inventory_file_hash,
                account_count=12,
                assigned_count=20000,
            )

            staging_dir = tmp_path / 'staged_output'

            # 1. Full production staging -> reaches READY
            stage_submission_dataset(
                staging_dir,
                source_dir,
                predictions_file,
                selection_dir=selection_dir,
                labels_path=labels_file,
                allow_pilot=False,
                expected_corpus_scope=20000,
                inventory_manifest=inv_manifest,
                inventory_path=inventory_file,
            )

            # Check README dataset card has all 6 configs
            readme = staging_dir / 'README.md'
            self.assertTrue(readme.is_file())
            content = readme.read_text('utf-8')
            for cfg in ('papers', 'references', 'elements', 'hierarchy', 'bibtex', 'predictions'):
                self.assertIn(f'config_name: {cfg}', content)

            # Check staging manifest matches files on disk
            staging_manifest_file = staging_dir / 'staging_manifest.json'
            self.assertTrue(staging_manifest_file.is_file())
            staged_manifest = json.loads(staging_manifest_file.read_text('utf-8'))
            self.assertEqual(staged_manifest['acceptance']['status'], 'READY')
            self.assertEqual(staged_manifest['snapshot_id'], source_snap_id)
            self.assertEqual(staged_manifest['inventory_sha256'], inventory_file_hash)
            self.assertEqual(staged_manifest['selection_hash'], sel_hash)
            self.assertEqual(staged_manifest['labels_sha256'], labels_file_hash)
            self.assertEqual(staged_manifest['predictions_sha256'], pred_file_hash)

            for tbl_name, tbl_info in staged_manifest['tables'].items():
                shards = list((staging_dir / 'data' / tbl_name).glob('*.parquet'))
                self.assertEqual(len(shards), tbl_info['shards'])
                total_rows = sum(pq.read_table(s).num_rows for s in shards)
                self.assertEqual(total_rows, tbl_info['rows'])
                for f_info in tbl_info['files']:
                    shard_path = staging_dir / 'data' / tbl_name / f_info['file']
                    self.assertEqual(hashlib.sha256(shard_path.read_bytes()).hexdigest(), f_info['sha256'])

            # JSONL packs are converted to Parquet, so compare their decoded rows as well as source bytes.
            jsonl_source = tmp_path / 'jsonl_source'
            (jsonl_source / 'tables').mkdir(parents=True)
            jsonl_files = []
            for name, rows in [('papers', papers_rows), ('references', ref_rows), ('elements', []),
                               ('hierarchy', []), ('bibtex', bibtex_rows)]:
                source_file = jsonl_source / 'tables' / f'{name}.jsonl'
                source_file.write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')
                jsonl_files.append(dict(path=f'tables/{name}.jsonl', table=name, rows=len(rows),
                                        sha256=hashlib.sha256(source_file.read_bytes()).hexdigest()))
            jsonl_manifest = dict(source_manifest, pack_format='m3-jsonl-pack-1.0', files=jsonl_files)
            jsonl_manifest['snapshot_id'] = _snapshot(jsonl_manifest)
            (jsonl_source / 'manifest.json').write_text(json.dumps(jsonl_manifest), encoding='utf-8')
            self.assertEqual(load_input_manifest(jsonl_source)['snapshot_id'], jsonl_manifest['snapshot_id'])
            jsonl_staging = tmp_path / 'jsonl_staged'
            stage_submission_dataset(jsonl_staging, jsonl_source, predictions_file,
                                     selection_dir=selection_dir, labels_path=labels_file, allow_pilot=False,
                                     inventory_manifest=dict(inv_manifest, snapshot_id=jsonl_manifest['snapshot_id']),
                                     inventory_path=inventory_file)
            self.assertEqual(json.loads((jsonl_staging / 'staging_manifest.json').read_text('utf-8'))
                             ['acceptance']['status'], 'READY')

            # Negative test: modified snapshot ID in source manifest -> raises ValueError
            bad_snap_manifest = dict(source_manifest, snapshot_id='d' * 64)
            (source_dir / 'manifest.json').write_text(json.dumps(bad_snap_manifest), encoding='utf-8')
            with self.assertRaises(ValueError) as ctx:
                stage_submission_dataset(
                    staging_dir, source_dir, predictions_file, selection_dir=selection_dir,
                    labels_path=labels_file, allow_pilot=False, expected_corpus_scope=20000,
                    inventory_manifest=dict(inv_manifest, snapshot_id='d' * 64), inventory_path=inventory_file,
                )
            self.assertIn('Invalid source manifest', str(ctx.exception))
            # Restore valid manifest
            (source_dir / 'manifest.json').write_text(json.dumps(source_manifest), encoding='utf-8')

            # Negative test: object labels differing from file -> raises ValueError
            tampered_labels = [dict(r) for r in labels_rows]
            tampered_labels[0]['evidence'] = 'tampered'
            with self.assertRaises(ValueError) as ctx:
                stage_submission_dataset(
                    staging_dir, source_dir, predictions_file, selection_dir=selection_dir,
                    labels=tampered_labels, labels_path=labels_file, allow_pilot=False,
                    expected_corpus_scope=20000, inventory_manifest=inv_manifest, inventory_path=inventory_file,
                )
            self.assertIn('Labels object content differs from labels file content', str(ctx.exception))

            # Negative test: corrupted shard bytes on disk -> raises ValueError
            paper_shard = source_tables / 'papers' / 'part-00000.parquet'
            orig_bytes = paper_shard.read_bytes()
            try:
                paper_shard.write_bytes(orig_bytes + b'\x00')
                with self.assertRaises(ValueError) as ctx:
                    stage_submission_dataset(
                        staging_dir, source_dir, predictions_file, selection_dir=selection_dir,
                        labels_path=labels_file, allow_pilot=False, expected_corpus_scope=20000,
                        inventory_manifest=inv_manifest, inventory_path=inventory_file,
                    )
                self.assertIn('checksum mismatch', str(ctx.exception).lower())
            finally:
                paper_shard.write_bytes(orig_bytes)

            # Negative test: missing required table in manifest -> raises ValueError
            bad_files_manifest = dict(source_manifest)
            bad_files_manifest['files'] = [f for f in source_manifest['files'] if f['table'] != 'bibtex']
            bad_files_manifest['snapshot_id'] = _snapshot(bad_files_manifest)
            (source_dir / 'manifest.json').write_text(json.dumps(bad_files_manifest), encoding='utf-8')
            with self.assertRaises(ValueError) as ctx:
                stage_submission_dataset(
                    staging_dir, source_dir, predictions_file, selection_dir=selection_dir,
                    labels_path=labels_file, allow_pilot=False, expected_corpus_scope=20000,
                    inventory_manifest=dict(inv_manifest, snapshot_id=bad_files_manifest['snapshot_id']),
                    inventory_path=inventory_file,
                )
            self.assertIn('Invalid source manifest', str(ctx.exception))
            # Restore valid manifest
            (source_dir / 'manifest.json').write_text(json.dumps(source_manifest), encoding='utf-8')

            # 2. Pilot mode -> returns PILOT_PREVIEW
            pilot_staging = tmp_path / 'staged_pilot'
            stage_submission_dataset(
                pilot_staging,
                source_dir,
                predictions_file,
                selection_dir=selection_dir,
                labels_path=labels_file,
                allow_pilot=True,
                expected_corpus_scope=20000,
            )
            pilot_manifest = json.loads((pilot_staging / 'staging_manifest.json').read_text('utf-8'))
            self.assertEqual(pilot_manifest['acceptance']['status'], 'PILOT_PREVIEW')
            self.assertTrue(pilot_manifest['acceptance']['pilot_preview'])

    def test_fake_m2_manifest_rejected_in_staging_and_verify(self):
        """A fake M2 manifest with only schema_version, snapshot_id and empty tables must be blocked."""
        from src.matching.export import stage_submission_dataset, verify_submission_dataset, validate_source_pack_manifest
        import json
        import pyarrow as pa
        from src.matching.contracts import parquet_schema

        fake_m2_manifest = {
            'schema_version': 'm2-published-tables-2.0',
            'snapshot_id': 'a' * 64,
            'tables': {
                'papers': {'rows': 0},
                'references': {'rows': 0},
                'bibtex': {'rows': 0},
            },
        }
        # 1. Direct validation reports errors
        errors = validate_source_pack_manifest(fake_m2_manifest, inventory_snapshot_id='a' * 64)
        self.assertTrue(any('elements' in e for e in errors))
        self.assertTrue(any('hierarchy' in e for e in errors))
        self.assertTrue(any('files inventory' in e for e in errors))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source_dir = tmp_path / 'fake_m2_source'
            source_dir.mkdir(parents=True)
            (source_dir / 'manifest.json').write_text(json.dumps(fake_m2_manifest), encoding='utf-8')
            pred_file = export_predictions(self.predictions, tmp_path / 'predictions.parquet')

            # 2. stage_submission_dataset in production mode must raise ValueError
            with self.assertRaises(ValueError) as ctx:
                stage_submission_dataset(
                    tmp_path / 'staging',
                    source_dir,
                    pred_file,
                    allow_pilot=False,
                    inventory_manifest={'snapshot_id': 'a' * 64},
                )
            self.assertIn('Invalid source manifest', str(ctx.exception))

            # 3. verify_submission_dataset with fake manifest returns BLOCKED, never READY
            data_dir = tmp_path / 'staged_data'
            for tbl in ('papers', 'references', 'elements', 'hierarchy', 'bibtex', 'predictions'):
                (data_dir / tbl).mkdir(parents=True)
                pq.write_table(pa.Table.from_pylist([], schema=parquet_schema(tbl)), data_dir / tbl / 'part-00000.parquet')
            acceptance = verify_submission_dataset(
                data_dir,
                allow_pilot=False,
                source_manifest=fake_m2_manifest,
                inventory_manifest={'snapshot_id': 'a' * 64, 'selection_hash': '0'*64, 'labels_sha256': '0'*64, 'predictions_sha256': '0'*64},
            )
            self.assertEqual(acceptance['status'], 'BLOCKED')
            self.assertFalse(acceptance['final_acceptance'])
            self.assertTrue(any('PROVENANCE_PENDING' in b for b in acceptance['blockers']))

    def test_m3_manifest_missing_fields_and_tables_rejected(self):
        """M3 manifest missing synthetic, publication_count, elements, or hierarchy is blocked."""
        from src.matching.export import verify_submission_dataset, validate_source_pack_manifest
        import pyarrow as pa
        from src.matching.contracts import parquet_schema

        # 1. Missing synthetic flag
        missing_synth = {
            'contract_version': 'm3-contract-1.0',
            'pack_format': 'm3-parquet-pack-1.0',
            'publication_count': 1,
            'm1_readiness': {'2606.10001': 'READY'},
            'files': [
                {'path': 'tables/papers/part-00000.parquet', 'table': 'papers', 'rows': 1, 'sha256': '0'*64},
                {'path': 'tables/references/part-00000.parquet', 'table': 'references', 'rows': 1, 'sha256': '0'*64},
                {'path': 'tables/elements/part-00000.parquet', 'table': 'elements', 'rows': 1, 'sha256': '0'*64},
                {'path': 'tables/hierarchy/part-00000.parquet', 'table': 'hierarchy', 'rows': 1, 'sha256': '0'*64},
                {'path': 'tables/bibtex/part-00000.parquet', 'table': 'bibtex', 'rows': 1, 'sha256': '0'*64},
            ],
            'snapshot_id': '0'*64,
        }
        errors = validate_source_pack_manifest(missing_synth)
        self.assertTrue(any('synthetic' in e for e in errors))

        # 2. Missing publication_count / readiness
        missing_pub_count = dict(missing_synth, synthetic=False)
        del missing_pub_count['publication_count']
        errors = validate_source_pack_manifest(missing_pub_count)
        self.assertTrue(any('publication_count' in e for e in errors))

        # 3. Missing elements and hierarchy tables
        missing_tables = dict(missing_synth, synthetic=False)
        missing_tables['files'] = [f for f in missing_synth['files'] if f['table'] not in ('elements', 'hierarchy')]
        errors = validate_source_pack_manifest(missing_tables)
        self.assertTrue(any('elements' in e for e in errors))
        self.assertTrue(any('hierarchy' in e for e in errors))

        # 4. Direct verify_submission_dataset with missing elements/hierarchy returns BLOCKED
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp) / 'data'
            for tbl in ('papers', 'references', 'elements', 'hierarchy', 'bibtex', 'predictions'):
                (data_dir / tbl).mkdir(parents=True)
                pq.write_table(pa.Table.from_pylist([], schema=parquet_schema(tbl)), data_dir / tbl / 'part-00000.parquet')
            acceptance = verify_submission_dataset(
                data_dir,
                allow_pilot=False,
                source_manifest=missing_tables,
            )
            self.assertEqual(acceptance['status'], 'BLOCKED')
            self.assertFalse(acceptance['final_acceptance'])
            self.assertTrue(any('elements' in b for b in acceptance['blockers']))


def import_json_dumps(obj):
    import json
    return json.dumps(obj)


if __name__ == '__main__':
    unittest.main()
