"""Ranking and MRR contract checks for Khang's M3 module."""
from pathlib import Path
import unittest

from src.matching.evaluation import evaluate_mrr, rank_candidates
from src.matching.inputs import load_input_manifest, read_pack_table

PACK = Path('data-M3/khang/F2_model')


class EvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.partitions = load_input_manifest(PACK)['metadata']['partition_by_id']
        cls.entries = [row for row in read_pack_table(PACK, 'bibtex')
                       if row['arxiv_id'] in cls.partitions]
        cls.scores = read_pack_table(PACK, 'scores')
        cls.labels = read_pack_table(PACK, 'labels')

    def test_fixture_ranks_within_each_entry_and_preserves_empty_registry(self):
        predictions = rank_candidates(list(reversed(self.scores)), self.entries, self.partitions)
        self.assertEqual(predictions, rank_candidates(self.scores, self.entries, self.partitions))
        self.assertEqual(len(predictions), 10)
        by_key = {(row['arxiv_id'], row['citation_key']): row for row in predictions}
        test = by_key['2606.10005', 'shared']
        self.assertEqual([test[f'cand_{n}'] for n in range(1, 6)],
                         ['2101.00027', None, None, None, None])
        self.assertEqual(by_key['2606.10001', 'shared']['cand_2'], '2101.00027')
        self.assertIsNone(test['groundtruth_arxiv_id'])
        self.assertEqual(by_key['2606.10004', 'shared']['cand_1'], '2101.00027')
        self.assertEqual([by_key['2606.10002', 'shared'][f'cand_{n}'] for n in range(1, 6)],
                         [None] * 5)
        self.assertEqual(evaluate_mrr(predictions, self.labels, {'2606.10002', '2606.10005'}), {
            'mrr_at_5': 0.5, 'labeled_entries': 2, 'reciprocal_rank_sum': 1.0,
            'manual': {'mrr_at_5': 0.5, 'labeled_entries': 2, 'reciprocal_rank_sum': 1.0},
            'automatic': {'mrr_at_5': None, 'labeled_entries': 0, 'reciprocal_rank_sum': 0.0},
        })

    def test_rank_cap_mrr_by_entry_source_and_pending(self):
        rank_two = ('2606.10001', 'shared')
        rank_six = ('2606.10001', 'outside_top_five')
        no_match = ('2606.10002', 'shared')
        entries = [row for row in self.entries if (row['arxiv_id'], row['citation_key'])
                   in (rank_two, no_match)]
        entries.append({**next(row for row in entries if row['arxiv_id'] == rank_six[0]),
                        'citation_key': rank_six[1]})
        scores = [row for row in self.scores if (row['arxiv_id'], row['citation_key']) == rank_two]
        scores.extend(dict(arxiv_id=rank_six[0], citation_key=rank_six[1],
                           ref_arxiv_id=f'2201.{number:05}', score=1.0)
                      for number in range(6, 0, -1))
        labels = [row for row in self.labels if (row['arxiv_id'], row['citation_key'])
                  in (rank_two, no_match)]
        labels.append({**next(row for row in labels if row['status'] == 'MATCH'),
                       'citation_key': rank_six[1], 'groundtruth_arxiv_id': '2201.00006',
                       'label_source': 'automatic'})
        test_ids = {rank_two[0], no_match[0]}
        predictions = rank_candidates(scores, entries, dict.fromkeys(test_ids, 'test'))
        sixth = next(row for row in predictions if row['citation_key'] == rank_six[1])
        self.assertEqual([sixth[f'cand_{n}'] for n in range(1, 6)],
                         [f'2201.{number:05}' for number in range(1, 6)])
        metric = evaluate_mrr(predictions, labels, test_ids)
        self.assertEqual(metric['mrr_at_5'], 1 / 6)
        self.assertEqual(metric['labeled_entries'], 3)
        self.assertEqual(metric['manual'], {
            'mrr_at_5': 0.25, 'labeled_entries': 2, 'reciprocal_rank_sum': 0.5})
        self.assertEqual(metric['automatic'], {
            'mrr_at_5': 0.0, 'labeled_entries': 1, 'reciprocal_rank_sum': 0.0})
        pending = {**labels[-1], 'citation_key': 'awaiting_review', 'status': 'PENDING',
                   'groundtruth_arxiv_id': None}
        self.assertEqual(evaluate_mrr(predictions, [*labels, pending], test_ids), metric)

    def test_rank_rejects_bad_scores_registry_and_partitions(self):
        row = self.scores[0]
        for scores, error in (
            ([row, dict(row)], 'duplicate key'),
            ([dict(row, score=float('nan'))], 'finite'),
            ([dict(row, ref_arxiv_id='2101.00027v2')], 'canonical'),
            ([dict(row, citation_key='unknown')], 'no registered entry'),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                rank_candidates(scores, self.entries, self.partitions)
        with self.assertRaisesRegex(ValueError, '2606.10003.*outside the split'):
            rank_candidates([], read_pack_table(PACK, 'bibtex'), self.partitions)

    def test_missing_prediction_is_an_error_and_empty_evaluation_is_null(self):
        with self.assertRaisesRegex(ValueError, 'Missing prediction.*2606.10002'):
            evaluate_mrr([], self.labels, {'2606.10002'})
        metric = evaluate_mrr([], self.labels, {'2606.10003'})
        self.assertEqual(metric['labeled_entries'], 0)
        self.assertIsNone(metric['mrr_at_5'])
        self.assertEqual(metric['reciprocal_rank_sum'], 0.0)


if __name__ == '__main__':
    unittest.main()
