"""Baseline, training, scoring and persistence checks for Khang's module."""
from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
import math
import unittest

from src.matching.contracts import CONTRACT_VERSION, FEATURE_COLUMNS_V2, ModelConfig, validate_records
from src.matching.features import build_features
from src.matching.inputs import load_input_manifest, read_pack_table
from src.matching.modeling import baseline_scores, fit_model, load_model_bundle, save_model_bundle, score_pairs

PACK = Path('data-M3/khang/F2_model')


def pair_key(row):
    return row['arxiv_id'], row['citation_key'], row['ref_arxiv_id']


class ModelingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.features = read_pack_table(PACK, 'features')
        cls.training = read_pack_table(PACK, 'training')

    def test_baseline_prioritizes_id_and_preserves_pair_keys(self):
        rows = [dict(self.features[0], arxiv_id_signal=0.0,
                     title_jaccard=1.0, author_jaccard=1.0),
                dict(self.features[1], arxiv_id_signal=1.0,
                     title_jaccard=0.0, author_jaccard=0.0),
                dict(self.features[2], arxiv_id_signal=-1.0,
                     title_jaccard=0.5, author_jaccard=0.6)]
        scores = baseline_scores(rows)
        self.assertEqual([pair_key(row) for row in scores], [pair_key(row) for row in rows])
        self.assertEqual([row['score'] for row in scores[:2]], [1.0, 2.0])
        self.assertAlmostEqual(scores[2]['score'], 0.53)

    def test_pack_training_keys_and_labels_agree_with_finalized_train_labels(self):
        partitions = load_input_manifest(PACK)['metadata']['partition_by_id']
        finalized = {(row['arxiv_id'], row['citation_key']): row['groundtruth_arxiv_id']
                     for row in read_pack_table(PACK, 'labels')
                     if partitions.get(row['arxiv_id']) == 'train' and row['status'] != 'PENDING'}
        expected = {pair_key(row): int(row['ref_arxiv_id'] == finalized[pair_key(row)[:2]])
                    for row in self.features if pair_key(row)[:2] in finalized}
        self.assertEqual({pair_key(row): row['label'] for row in self.training}, expected)
        self.assertEqual(len(expected), 6)
        self.assertEqual(sum(expected.values()), 1)

    def test_training_rejects_one_class_bad_feature_sets_and_multiple_positives(self):
        with self.assertRaisesRegex(ValueError, 'requires both classes'):
            fit_model([row for row in self.training if row['label'] == 0], ModelConfig())
        for columns in ((), ('label',), ('title_jaccard', 'title_jaccard')):
            with self.subTest(columns=columns), self.assertRaisesRegex(ValueError, 'feature_columns'):
                fit_model(self.training, ModelConfig(feature_columns=columns))
        rows = [dict(row) for row in self.training]
        row = next(row for row in rows if row['citation_key'] == 'shared' and row['label'] == 0)
        row['label'] = 1
        with self.assertRaisesRegex(ValueError, 'more than one positive.*shared'):
            fit_model(rows, ModelConfig())
        with self.assertRaisesRegex(ValueError, 'early_stopping_rounds'):
            fit_model(self.training, ModelConfig(parameters={'early_stopping_rounds': 2}))

    @unittest.skipUnless(find_spec('sklearn'), 'scikit-learn is needed for Logistic Regression')
    def test_logistic_regression_uses_selected_column_order_and_round_trips(self):
        config = ModelConfig(feature_columns=('author_coverage', 'title_jaccard'), class_weight='balanced')
        model = fit_model(self.training, config)
        self.assertEqual(model.estimator.n_features_in_, 2)
        self.assertEqual(model.feature_columns, config.feature_columns)
        self.assertEqual(model.config.parameters, {'solver': 'lbfgs', 'C': 1.0, 'max_iter': 1000})
        self.assertEqual(model.config.class_weight, 'balanced')
        self.assertEqual(model.contract_version, CONTRACT_VERSION)
        rows = list(reversed(self.features))
        scores = score_pairs(model, rows)
        self.assertEqual([pair_key(row) for row in scores], [pair_key(row) for row in rows])
        expected = model.estimator.predict_proba(
            [[row['author_coverage'], row['title_jaccard']] for row in rows])[:, 1]
        self.assertEqual([row['score'] for row in scores], list(expected))
        self.assertTrue(all(0 < row['score'] < 1 for row in scores))
        self.assertEqual(score_pairs(model, []), [])
        with self.assertRaisesRegex(ValueError, 'columns must be'):
            score_pairs(model, self.training)
        self.assert_round_trip(model, rows, scores)

    def assert_round_trip(self, model, rows, scores):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'models' / 'model.joblib'
            self.assertEqual(save_model_bundle(model, path), path)
            restored = load_model_bundle(path)
            self.assertEqual(restored.config, model.config)
            self.assertEqual(score_pairs(restored, rows), scores)

    @unittest.skipUnless(find_spec('xgboost'), 'xgboost is needed for the two tree models')
    def test_xgboost_classifier_and_ranker_fit_score_and_round_trip(self):
        from xgboost import XGBRanker

        # Repeated citation_key across publications with a separate all-negative query.
        extra = [dict(row, arxiv_id='2606.10004', label=0) for row in self.training
                 if row['citation_key'] == 'shared']
        training = [*self.training, *extra]
        rows = list(reversed(self.features))
        for config in (ModelConfig(kind='xgboost_classifier', class_weight='balanced',
                                   parameters={'min_child_weight': 0.0}),
                       ModelConfig(kind='lambdamart', parameters={'min_child_weight': 0.0})):
            with self.subTest(kind=config.kind):
                with patch.object(XGBRanker, 'fit', autospec=True, side_effect=XGBRanker.fit) as ranker_fit:
                    model = fit_model(list(reversed(training)), config)
                if config.kind == 'lambdamart':
                    self.assertEqual(ranker_fit.call_args.kwargs['qid'], [0]*3 + [1]*3 + [2]*3)
                    ranker_params = model.estimator.get_xgb_params()
                    self.assertEqual(ranker_params['objective'], 'rank:ndcg')
                    ordered_scores = score_pairs(fit_model(training, config), rows)
                    self.assertEqual(score_pairs(model, rows), ordered_scores)
                scores = score_pairs(model, rows)
                validate_records('scores', scores)
                self.assertEqual([pair_key(row) for row in scores], [pair_key(row) for row in rows])
                self.assertTrue(all(math.isfinite(row['score']) for row in scores))
                self.assertGreater(len({row['score'] for row in scores}), 1)
                self.assert_round_trip(model, rows, scores)

    @unittest.skipUnless(find_spec('xgboost'), 'xgboost is needed for LambdaMART')
    def test_lambdamart_requires_a_preference_within_a_query(self):
        train = [row for row in self.training if row['label'] == 1 or row['citation_key'] == 'no_match']
        with self.assertRaisesRegex(ValueError, 'requires a query with a positive and a negative'):
            fit_model(train, ModelConfig(kind='lambdamart'))

    @unittest.skipUnless(find_spec('sklearn'), 'scikit-learn is needed for v2 learners')
    def test_v2_features_scaled_lr_extra_trees_hist_gradient_and_categorical_nb(self):
        f1_pack = Path('data-M3/danh/F1_clean')
        v2_features = build_features(
            read_pack_table(f1_pack, 'clean_entries'),
            read_pack_table(f1_pack, 'clean_references'),
            feature_version='v2',
        )
        label_by_pair = {pair_key(r): r['label'] for r in self.training}
        v2_training = [
            {**row, 'label': label_by_pair[pair_key(row)]}
            for row in v2_features if pair_key(row) in label_by_pair
        ]
        for kind in ('logistic_regression', 'extra_trees', 'hist_gradient', 'categorical_nb'):
            with self.subTest(kind=kind):
                cfg = ModelConfig(
                    kind=kind,
                    feature_columns=FEATURE_COLUMNS_V2,
                    class_weight='balanced',
                )
                model = fit_model(v2_training, cfg)
                scores = score_pairs(model, v2_features)
                validate_records('scores', scores)
                self.assertEqual(len(scores), len(v2_features))
                self.assertTrue(all(math.isfinite(s['score']) for s in scores))
                self.assert_round_trip(model, v2_features, scores)

    def test_missing_xgboost_raises_clear_import_error(self):
        with patch.dict(sys.modules, {'xgboost': None}):
            for kind in ('xgboost_classifier', 'lambdamart'):
                with self.subTest(kind=kind), self.assertRaisesRegex(ImportError, 'xgboost is required'):
                    fit_model(self.training, ModelConfig(kind=kind))


if __name__ == '__main__':
    unittest.main()
