"""Tests for the end-to-end M3 reference matching pipeline."""
import json
from pathlib import Path
import tempfile
import unittest

import pyarrow.parquet as pq

from src.matching.contracts import (
    FEATURE_COLUMNS_V2,
    MatcherConfig,
    ModelConfig,
    RunConfig,
    validate_records,
)
from src.matching.inputs import write_exchange_pack
from src.matching.pipeline import run_matching
from src.matching.samples import make_development_cases
from src.matching.splitting import save_selection


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)

        self.cases = make_development_cases()
        # For pipeline matching tests, all included pubs must be READY or READY_EMPTY
        self.readiness = {
            '2606.10001': 'READY',
            '2606.10002': 'READY_EMPTY',
            '2606.10004': 'READY',
            '2606.10005': 'READY',
        }
        # Filter out missing M1 publication '2606.10003' for matching
        tables = {}
        for tname, rows in self.cases['tables'].items():
            tables[tname] = [r for r in rows if r['arxiv_id'] in self.readiness]

        self.input_pack = write_exchange_pack(
            self.root / 'input_pack',
            tables,
            readiness=self.readiness,
            synthetic=True,
            provenance={'kind': 'pipeline-test'},
        )

        # Create selection
        self.publications = [
            {'arxiv_id': '2606.10001', 'pool': 'manual', 'partition': 'train',
             'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
            {'arxiv_id': '2606.10002', 'pool': 'automatic', 'partition': 'test',
             'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
            {'arxiv_id': '2606.10004', 'pool': 'manual', 'partition': 'valid',
             'annotator': 'Danh', 'reviewer': 'Khánh', 'status': 'locked'},
            {'arxiv_id': '2606.10005', 'pool': 'automatic', 'partition': 'test',
             'annotator': 'matcher', 'reviewer': None, 'status': 'locked'},
        ]
        self.selection_dir = save_selection(self.root / 'selection', self.publications)

        # Labels file: match pool types (automatic for 10002/10005)
        self.labels_path = self.root / 'labels.jsonl'
        labels_list = []
        for r in tables['labels']:
            r_copy = dict(r)
            if r_copy['arxiv_id'] in ('2606.10002', '2606.10005'):
                r_copy['label_source'] = 'automatic'
                r_copy['rule_version'] = 'khanh-cascade-trial-v1'
                r_copy['annotator'] = 'khanh-cascade-trial-v1'
                r_copy['reviewer'] = None
            labels_list.append(r_copy)
        labels_data = ''.join(
            json.dumps(r, ensure_ascii=False) + '\n' for r in labels_list
        )
        self.labels_path.write_text(labels_data, encoding='utf-8')

        # Config
        self.matcher_config = MatcherConfig(
            rule_version='khanh-cascade-trial-v1',
            title_threshold=0.90,
            year_policy='ignore',
            no_match_policy='automatic',
        )
        self.model_config = ModelConfig(
            kind='logistic_regression',
            class_weight='balanced',
        )
        self.run_config = RunConfig(
            matcher=self.matcher_config,
            model=self.model_config,
            random_state=42,
        )

    def test_end_to_end_pipeline_runs_and_produces_valid_artifacts(self):
        output_dir = self.root / 'run_output'
        res = run_matching(
            input_root=self.input_pack,
            selection_root=self.selection_dir,
            labels_path=self.labels_path,
            output_root=output_dir,
            config=self.run_config,
        )
        self.assertEqual(res, output_dir)
        self.assertTrue((output_dir / 'run_manifest.json').is_file())
        self.assertTrue((output_dir / 'metrics.json').is_file())
        self.assertTrue((output_dir / 'models' / 'model.joblib').is_file())

        pred_file = output_dir / 'predictions' / 'predictions.parquet'
        self.assertTrue(pred_file.is_file())
        pq_preds = pq.read_table(pred_file)
        preds = pq_preds.to_pylist()
        validate_records('predictions', preds)

        # Check coverage: every entry in the 4 selected publications must have a prediction row
        selected_entries = [r for r in self.cases['tables']['bibtex'] if r['arxiv_id'] in self.readiness]
        self.assertEqual(len(preds), len(selected_entries))

        # Check that empty candidate pool publication '2606.10002' has a prediction row with all None candidates
        empty_pred = next(p for p in preds if p['arxiv_id'] == '2606.10002')
        self.assertIsNone(empty_pred['cand_1'])
        self.assertIsNone(empty_pred['cand_5'])

        # Check that metrics.json contains test and validation metrics
        metrics = json.loads((output_dir / 'metrics.json').read_text('utf-8'))
        self.assertIn('test', metrics)
        self.assertIn('validation', metrics)
        self.assertIn('baseline_test', metrics)
        self.assertIn('baseline_validation', metrics)
        self.assertIn('mrr_at_5', metrics['test'])

    def test_import_annotation_files_to_runner(self):
        import csv
        from scripts.run_m3_pilot import run_pilot

        labels = [json.loads(line) for line in self.labels_path.read_text().splitlines()]
        manual = [r for r in labels if r["label_source"] == "manual"]
        automatic = [r for r in labels if r["label_source"] == "automatic"]
        keys = [{k: r[k] for k in ("arxiv_id", "citation_key")} for r in manual]
        snapshot = json.loads((self.input_pack / "manifest.json").read_text())["snapshot_id"]
        save_selection(self.selection_dir, self.publications, keys, metadata={"snapshot_id": snapshot})
        manifest = self.selection_dir / "selection_manifest.json"
        original = manifest.read_bytes()
        manual_path = self.root / "filled.csv"
        auto_path = self.root / "rules.jsonl"
        auto_path.write_text("\n".join(map(json.dumps, automatic)), encoding="utf-8")
        def save_manual():
            with manual_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(manual[0]))
                writer.writeheader()
                writer.writerows(manual)
        save_manual()
        options = dict(input_pack=self.input_pack, output_root=self.root / "result",
                       selection_dir=self.selection_dir, staging_dir=self.root / "staged",
                       manual_files=[manual_path], automatic_file=auto_path, annotation_manifest=manifest)
        result = run_pilot(**options)
        self.assertGreater(result["metrics"]["counts"]["training_pairs"], 0)
        self.assertGreater(result["metrics"]["validation"]["manual"]["labeled_entries"], 0)
        self.assertEqual(manifest.read_bytes(), original)
        combined = next((self.root / "combined_labels").glob("*/labels.jsonl"))
        imported = [json.loads(line) for line in combined.read_text().splitlines()]
        self.assertCountEqual([r["evidence"] for r in labels], [r["evidence"] for r in imported])
        next(r for r in manual if r["status"] == "MATCH")["groundtruth_arxiv_id"] = "9999.99999"
        save_manual()
        with self.assertRaisesRegex(ValueError, "outside publication candidate pool"):
            run_pilot(**options)

    def test_missing_m1_blocks_pipeline(self):
        # Create pack with MISSING_M1 and select it
        bad_readiness = dict(self.readiness, **{'2606.10003': 'MISSING_M1'})
        bad_pack = write_exchange_pack(
            self.root / 'bad_pack',
            self.cases['tables'],
            readiness=bad_readiness,
            synthetic=True,
            provenance={'kind': 'test'},
        )
        bad_pubs = self.publications + [{
            'arxiv_id': '2606.10003', 'pool': 'automatic', 'partition': 'test',
            'annotator': 'matcher', 'reviewer': None, 'status': 'locked',
        }]
        bad_sel = save_selection(self.root / 'bad_selection', bad_pubs)
        with self.assertRaisesRegex(ValueError, 'MISSING_M1'):
            run_matching(
                input_root=bad_pack,
                selection_root=bad_sel,
                labels_path=self.labels_path,
                output_root=self.root / 'bad_out',
                config=self.run_config,
            )

    def test_checkpoint_resumes_without_recalculation(self):
        output_dir = self.root / 'checkpoint_output'
        run_matching(
            input_root=self.input_pack,
            selection_root=self.selection_dir,
            labels_path=self.labels_path,
            output_root=output_dir,
            config=self.run_config,
        )
        mtime_before = (output_dir / 'run_manifest.json').stat().st_mtime

        # Running again with same inputs should return immediately (mtime unchanged)
        run_matching(
            input_root=self.input_pack,
            selection_root=self.selection_dir,
            labels_path=self.labels_path,
            output_root=output_dir,
            config=self.run_config,
        )
        mtime_after = (output_dir / 'run_manifest.json').stat().st_mtime
        self.assertEqual(mtime_before, mtime_after)

    def test_pipeline_v2_features_and_extra_trees_end_to_end(self):
        output_dir = self.root / 'run_v2_output'
        cfg_v2 = RunConfig(
            matcher=MatcherConfig(
                rule_version='khanh-cascade-m3-v3',
                title_threshold=0.90,
                year_policy='ignore',
                no_match_policy='automatic',
            ),
            model=ModelConfig(
                kind='extra_trees',
                feature_columns=FEATURE_COLUMNS_V2,
                class_weight='balanced',
            ),
            random_state=42,
            feature_version='v2',
        )
        run_matching(
            input_root=self.input_pack,
            selection_root=self.selection_dir,
            labels_path=self.labels_path,
            output_root=output_dir,
            config=cfg_v2,
        )
        feat_tbl = pq.read_table(output_dir / 'features' / 'features.parquet')
        self.assertEqual(feat_tbl.column_names, ['arxiv_id', 'citation_key', 'ref_arxiv_id', *FEATURE_COLUMNS_V2])
        manifest = json.loads((output_dir / 'run_manifest.json').read_text('utf-8'))
        self.assertIn('rapidfuzz', manifest['dependencies'])
        self.assertEqual(manifest['config']['model']['feature_columns'], list(FEATURE_COLUMNS_V2))


if __name__ == '__main__':
    unittest.main()
