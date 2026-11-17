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
            stage_submission_dataset(staging, source, pred_file)

            for t in ('papers', 'references', 'elements', 'hierarchy', 'bibtex', 'predictions'):
                parquet_files = list((staging / 'data' / t).glob('*.parquet'))
                self.assertGreaterEqual(len(parquet_files), 1, f'Missing parquet for table {t}')

            readme = staging / 'README.md'
            self.assertTrue(readme.is_file())
            content = readme.read_text('utf-8')
            self.assertIn('configs:', content)
            self.assertIn('config_name: predictions', content)


def import_json_dumps(obj):
    import json
    return json.dumps(obj)


if __name__ == '__main__':
    unittest.main()
