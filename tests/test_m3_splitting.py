"""Tests for selection validation, quota enforcement and anti-leakage in M3."""
import copy
from pathlib import Path
import tempfile
import unittest

from src.matching.splitting import (
    compose_labels,
    create_manual_annotation_template,
    create_selection,
    load_label_file,
    load_selection,
    save_selection,
    validate_selection,
)


class SplittingTests(unittest.TestCase):
    def setUp(self):
        # Build 20 manual and 1998 automatic publications for N=20000
        # Valid: 4 manual, 4 auto; Test: 4 manual, 4 auto; Train: 12 manual, 1990 auto
        self.manual_ids = [f'2606.{10000 + i}' for i in range(20)]
        self.auto_ids = [f'2606.{20000 + i}' for i in range(1998)]

        self.partitions = {}
        for idx, pid in enumerate(self.manual_ids):
            if idx < 4:
                self.partitions[pid] = 'valid'
            elif idx < 8:
                self.partitions[pid] = 'test'
            else:
                self.partitions[pid] = 'train'

        for idx, pid in enumerate(self.auto_ids):
            if idx < 4:
                self.partitions[pid] = 'valid'
            elif idx < 8:
                self.partitions[pid] = 'test'
            else:
                self.partitions[pid] = 'train'

        self.publications = create_selection(self.manual_ids, self.auto_ids, self.partitions)

        # Build valid labels: 20 entries per manual pub, 5 entries per auto pub (all non-pending)
        self.labels = []
        for pid in self.manual_ids:
            for e_idx in range(20):
                self.labels.append({
                    'arxiv_id': pid,
                    'citation_key': f'key_{e_idx}',
                    'status': 'MATCH',
                    'groundtruth_arxiv_id': '2101.00027',
                    'label_source': 'manual',
                    'annotator': 'Danh',
                    'reviewer': 'Khánh',
                    'evidence': 'Manual verified test evidence',
                    'rule_version': None,
                })

        for pid in self.auto_ids:
            for e_idx in range(5):
                self.labels.append({
                    'arxiv_id': pid,
                    'citation_key': f'key_{e_idx}',
                    'status': 'NO_MATCH',
                    'groundtruth_arxiv_id': None,
                    'label_source': 'automatic',
                    'annotator': 'khanh-cascade-trial-v1',
                    'reviewer': None,
                    'evidence': 'Auto verified rule evidence',
                    'rule_version': 'khanh-cascade-trial-v1',
                })

    def test_production_selection_passes_full_quota(self):
        # 20 manual + 1998 auto for N=20000
        validate_selection(self.publications, self.labels, corpus_count=20000)

    def test_insufficient_manual_count_rejected(self):
        fewer_manual = [p for p in self.publications if p['arxiv_id'] != self.manual_ids[0]]
        with self.assertRaisesRegex(ValueError, 'Manual publications count'):
            validate_selection(fewer_manual, self.labels, corpus_count=20000)

    def test_insufficient_automatic_count_rejected(self):
        # Required is max(8, ceil(0.10 * (20000 - 20))) = 1998
        fewer_auto = self.publications[:-1]
        with self.assertRaisesRegex(ValueError, 'Automatic publications count'):
            validate_selection(fewer_auto, self.labels, corpus_count=20000)

    def test_wrong_validation_partition_count_rejected(self):
        # Change one manual valid to train
        broken = copy.deepcopy(self.publications)
        for p in broken:
            if p['arxiv_id'] == self.manual_ids[0]:
                p['partition'] = 'train'
                break
        with self.assertRaisesRegex(ValueError, 'Validation set must have exactly 4 manual'):
            validate_selection(broken, self.labels, corpus_count=20000)

    def test_wrong_test_partition_count_rejected(self):
        # Change one auto test to train
        broken = copy.deepcopy(self.publications)
        for p in broken:
            if p['arxiv_id'] == self.auto_ids[4]:
                p['partition'] = 'train'
                break
        with self.assertRaisesRegex(ValueError, 'Test set must have exactly 4 manual and 4 automatic'):
            validate_selection(broken, self.labels, corpus_count=20000)

    def test_manual_and_automatic_overlap_rejected(self):
        broken = copy.deepcopy(self.publications)
        # Duplicate an ID as both manual and automatic
        broken.append({
            'arxiv_id': self.manual_ids[0],
            'pool': 'automatic',
            'partition': 'train',
            'annotator': 'matcher',
            'reviewer': None,
            'status': 'locked',
        })
        with self.assertRaisesRegex(ValueError, 'duplicate publication ID'):
            validate_selection(broken, self.labels, corpus_count=20000)

    def test_version_leakage_across_partitions_rejected(self):
        broken = copy.deepcopy(self.publications)
        # Add a versioned paper in a different partition
        broken.append({
            'arxiv_id': '2606.10000v2',
            'pool': 'manual',
            'partition': 'test',  # 2606.10000 is in valid!
            'annotator': 'annotator',
            'reviewer': None,
            'status': 'locked',
        })
        with self.assertRaisesRegex(ValueError, 'not canonical'):
            validate_selection(broken, self.labels, corpus_count=20000)

    def test_manual_entry_count_under_floor_rejected(self):
        # Remove entries of one manual pub so it has only 19
        broken_labels = [l for l in self.labels if not (l['arxiv_id'] == self.manual_ids[0] and l['citation_key'] == 'key_19')]
        with self.assertRaisesRegex(ValueError, 'minimum required is 20'):
            validate_selection(self.publications, broken_labels, corpus_count=20000)

    def test_automatic_with_pending_entry_rejected(self):
        broken_labels = copy.deepcopy(self.labels)
        for l in broken_labels:
            if l['arxiv_id'] == self.auto_ids[0]:
                l['status'] = 'PENDING'
                break
        with self.assertRaisesRegex(ValueError, 'contains PENDING entry'):
            validate_selection(self.publications, broken_labels, corpus_count=20000)

    def test_label_outside_selection_rejected(self):
        bad_labels = copy.deepcopy(self.labels)
        bad_labels.append({
            'arxiv_id': '2606.99999',
            'citation_key': 'key_x',
            'status': 'MATCH',
            'groundtruth_arxiv_id': '2101.00027',
            'label_source': 'manual',
            'annotator': 'annotator',
            'reviewer': None,
            'evidence': 'evidence',
            'rule_version': None,
        })
        with self.assertRaisesRegex(ValueError, 'outside selection'):
            validate_selection(self.publications, bad_labels, corpus_count=20000)

    def test_pilot_mode_allows_small_sample(self):
        pilot_manual = ['2606.10001']
        pilot_auto = ['2606.10004', '2606.10005']
        parts = {'2606.10001': 'train', '2606.10004': 'valid', '2606.10005': 'test'}
        pubs = create_selection(pilot_manual, pilot_auto, parts)
        labels = [
            {'arxiv_id': '2606.10001', 'citation_key': 'k1', 'status': 'MATCH',
             'groundtruth_arxiv_id': '2101.00027', 'label_source': 'manual',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': None},
            {'arxiv_id': '2606.10004', 'citation_key': 'k2', 'status': 'MATCH',
             'groundtruth_arxiv_id': '2101.00027', 'label_source': 'automatic',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': 'v1'},
            {'arxiv_id': '2606.10005', 'citation_key': 'k3', 'status': 'NO_MATCH',
             'groundtruth_arxiv_id': None, 'label_source': 'automatic',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': 'v1'},
        ]
        validate_selection(pubs, labels, corpus_count=3, allow_pilot=True)

    def test_save_and_load_selection_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'selection'
            manual_entries = [{'arxiv_id': '2606.10001', 'citation_key': 'k1'}]
            save_selection(dest, self.publications[:10], manual_entries, metadata={'seed': 42})

            loaded_pubs, loaded_entries = load_selection(dest)
            self.assertEqual(len(loaded_pubs), 10)
            self.assertEqual(len(loaded_entries), 1)
            self.assertEqual(loaded_entries[0]['citation_key'], 'k1')
            self.assertTrue((dest / 'selection_manifest.json').is_file())

    def test_create_manual_annotation_template_csv_and_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            entries = [
                {'arxiv_id': self.manual_ids[0], 'citation_key': 'k1'},
                {'arxiv_id': self.manual_ids[0], 'citation_key': 'k2'},
                {'arxiv_id': self.auto_ids[0], 'citation_key': 'k_auto'},
            ]
            csv_path = tmp_path / 'manual_template.csv'
            create_manual_annotation_template(self.publications, entries, csv_path)
            self.assertTrue(csv_path.is_file())
            loaded_csv = load_label_file(csv_path)
            self.assertEqual(len(loaded_csv), 2)
            self.assertEqual({r['citation_key'] for r in loaded_csv}, {'k1', 'k2'})
            self.assertTrue(all(r['status'] == 'PENDING' for r in loaded_csv))
            self.assertTrue(all(r['label_source'] == 'manual' for r in loaded_csv))

            jsonl_path = tmp_path / 'manual_template.jsonl'
            create_manual_annotation_template(self.publications, entries, jsonl_path)
            self.assertTrue(jsonl_path.is_file())
            loaded_jsonl = load_label_file(jsonl_path)
            self.assertEqual(len(loaded_jsonl), 2)

    def test_create_manual_annotation_template_overwrite_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            csv_path = tmp_path / 'manual_template.csv'
            csv_path.write_text('custom content\n', encoding='utf-8')

            # With overwrite=False, content should not change
            create_manual_annotation_template(self.publications, [], csv_path, overwrite=False)
            self.assertEqual(csv_path.read_text('utf-8'), 'custom content\n')

            # With overwrite=True, content should be overwritten
            entries = [{'arxiv_id': self.manual_ids[0], 'citation_key': 'k1'}]
            create_manual_annotation_template(self.publications, entries, csv_path, overwrite=True)
            self.assertNotEqual(csv_path.read_text('utf-8'), 'custom content\n')
            loaded = load_label_file(csv_path)
            self.assertEqual(len(loaded), 1)

    def test_load_label_file_missing_raises(self):
        with self.assertRaises(FileNotFoundError):
            load_label_file(Path('non_existent_file.jsonl'))

    def test_compose_labels_success(self):
        auto_labels = [
            {'arxiv_id': self.auto_ids[0], 'citation_key': 'k_auto', 'status': 'MATCH',
             'groundtruth_arxiv_id': '2101.00027', 'label_source': 'automatic',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': 'v1'}
        ]
        manual_labels = [
            {'arxiv_id': self.manual_ids[0], 'citation_key': 'k_man', 'status': 'NO_MATCH',
             'groundtruth_arxiv_id': None, 'label_source': 'manual',
             'annotator': 'Danh', 'reviewer': 'Khanh', 'evidence': 'E', 'rule_version': None}
        ]
        composed = compose_labels(self.publications, auto_labels, manual_labels)
        self.assertEqual(len(composed), 2)
        self.assertEqual({r['citation_key'] for r in composed}, {'k_auto', 'k_man'})

    def test_compose_labels_generates_pending_when_manual_absent_with_entries(self):
        auto_labels = [
            {'arxiv_id': self.auto_ids[0], 'citation_key': 'k_auto', 'status': 'MATCH',
             'groundtruth_arxiv_id': '2101.00027', 'label_source': 'automatic',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': 'v1'}
        ]
        entries = [{'arxiv_id': self.manual_ids[0], 'citation_key': 'k_man'}]
        composed = compose_labels(self.publications, auto_labels, manual_labels=None, entries=entries)
        self.assertEqual(len(composed), 2)
        man_row = next(r for r in composed if r['citation_key'] == 'k_man')
        self.assertEqual(man_row['status'], 'PENDING')
        self.assertEqual(man_row['label_source'], 'manual')

    def test_compose_labels_cross_pool_auto_on_manual_rejected(self):
        bad_auto_labels = [
            {'arxiv_id': self.manual_ids[0], 'citation_key': 'k_bad', 'status': 'MATCH',
             'groundtruth_arxiv_id': '2101.00027', 'label_source': 'automatic',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': 'v1'}
        ]
        with self.assertRaisesRegex(ValueError, 'Cross-pool conflict: automatic label provided for manual pool'):
            compose_labels(self.publications, bad_auto_labels)

    def test_compose_labels_cross_pool_manual_on_auto_rejected(self):
        bad_manual_labels = [
            {'arxiv_id': self.auto_ids[0], 'citation_key': 'k_bad', 'status': 'MATCH',
             'groundtruth_arxiv_id': '2101.00027', 'label_source': 'manual',
             'annotator': 'Danh', 'reviewer': None, 'evidence': 'E', 'rule_version': None}
        ]
        with self.assertRaisesRegex(ValueError, 'Cross-pool conflict: manual label provided for automatic pool'):
            compose_labels(self.publications, [], bad_manual_labels)

    def test_compose_labels_duplicate_key_rejected(self):
        dup_labels = [
            {'arxiv_id': self.auto_ids[0], 'citation_key': 'k1', 'status': 'MATCH',
             'groundtruth_arxiv_id': '2101.00027', 'label_source': 'automatic',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': 'v1'},
            {'arxiv_id': self.auto_ids[0], 'citation_key': 'k1', 'status': 'NO_MATCH',
             'groundtruth_arxiv_id': None, 'label_source': 'automatic',
             'annotator': 'A', 'reviewer': None, 'evidence': 'E', 'rule_version': 'v1'},
        ]
        with self.assertRaisesRegex(ValueError, 'Duplicate label key'):
            compose_labels(self.publications, dup_labels)


if __name__ == '__main__':
    unittest.main()
