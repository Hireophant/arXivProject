"""Portable M3 interfaces: records, immutable packs and honest missing M1 state."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from src.matching.contracts import (
    CONTRACT_VERSION, FEATURE_COLUMNS, normalize_arxiv_id, validate_records,
)
from src.matching.inputs import (
    iter_publications, load_input_manifest, read_pack_table, write_exchange_pack,
    read_annotation_csv,
)
from src.matching.samples import make_development_cases, prepare_team_inputs


class M3ContractTests(unittest.TestCase):
    def setUp(self):
        self.cases = make_development_cases()

    def test_id_normalization_preserves_old_identifiers(self):
        for raw, expected in [
            ('2606-15734', '2606.15734'),
            ('https://arxiv.org/abs/2101.00027v2', '2101.00027'),
            ('arXiv:hep-th/9901001v3', 'hep-th/9901001'),
        ]:
            self.assertEqual(normalize_arxiv_id(raw), expected)
        with self.assertRaises(ValueError):
            normalize_arxiv_id('unknown')

    def test_all_stage_samples_conform_and_are_independent(self):
        self.assertEqual(len(FEATURE_COLUMNS), 7)
        for name, rows in self.cases['tables'].items():
            validate_records(name, rows)
        self.cases['tables']['bibtex'][0]['authors'].append('changed')
        self.assertNotIn('changed', make_development_cases()['tables']['bibtex'][0]['authors'])

    def test_records_reject_label_leakage_and_nonfinite_features(self):
        row = copy.deepcopy(self.cases['tables']['features'][0])
        row['label'] = 1
        with self.assertRaisesRegex(ValueError, 'columns'):
            validate_records('features', [row])
        row.pop('label')
        row['title_jaccard'] = float('nan')
        with self.assertRaisesRegex(ValueError, 'finite'):
            validate_records('features', [row])
        row['title_jaccard'] = 1.1
        with self.assertRaisesRegex(ValueError, 'range'):
            validate_records('features', [row])

    def test_schema_duplicate_keys_types_and_label_states(self):
        row = self.cases['tables']['bibtex'][0]
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            validate_records('bibtex', [row, row])
        broken = dict(row, authors='A. Nguyen')
        with self.assertRaisesRegex(ValueError, 'authors'):
            validate_records('bibtex', [broken])
        label = dict(self.cases['tables']['labels'][0], status='NO_MATCH')
        with self.assertRaisesRegex(ValueError, 'groundtruth'):
            validate_records('labels', [label])
        changed = dict(row, arxiv_id='2606-15734')
        with self.assertRaisesRegex(ValueError, 'canonical'):
            validate_records('bibtex', [changed])

    def test_match_outside_publication_pool_is_rejected(self):
        cases = self.cases
        labels = copy.deepcopy(cases['tables']['labels'])
        labels[0]['groundtruth_arxiv_id'] = '9999.12345'
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, 'candidate'):
                write_exchange_pack(Path(tmp)/'bad',
                    {**cases['tables'], 'labels': labels},
                    readiness=cases['readiness'], synthetic=True,
                    provenance={'kind': 'unit-test'})


class M3PackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cases = make_development_cases()

    def write(self, name='pack', cases=None):
        cases = cases or self.cases
        return write_exchange_pack(self.root/name, cases['tables'],
            readiness=cases['readiness'], synthetic=True,
            provenance={'kind': 'synthetic-contract-cases'})

    def test_roundtrip_immutable_and_empty_pool_is_distinct_from_missing(self):
        pack = self.write()
        manifest = load_input_manifest(pack)
        self.assertEqual(manifest['contract_version'], CONTRACT_VERSION)
        self.assertTrue(manifest['synthetic'])
        self.assertEqual(read_pack_table(pack, 'features'), self.cases['tables']['features'])
        with self.assertRaisesRegex(ValueError, 'MISSING_M1'):
            list(iter_publications(pack))
        publications = list(iter_publications(pack, allow_missing_m1=True))
        by_id = {p['arxiv_id']: p for p in publications}
        self.assertEqual(by_id['2606.10002']['m1_status'], 'READY_EMPTY')
        self.assertEqual(by_id['2606.10003']['m1_status'], 'MISSING_M1')
        self.assertEqual(by_id['2606.10002']['references'], [])
        self.assertEqual(by_id['2606.10003']['references'], [])
        with self.assertRaises(FileExistsError):
            self.write()

    def test_tamper_and_path_traversal_are_rejected(self):
        pack = self.write()
        file = pack/'tables/bibtex.jsonl'
        file.write_text(file.read_text('utf-8')+'\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            load_input_manifest(pack)
        pack = self.write('traversal')
        manifest = json.loads((pack/'manifest.json').read_text('utf-8'))
        manifest['files'][0]['path'] = '../outside.jsonl'
        (pack/'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'path'):
            load_input_manifest(pack)

    def test_ready_empty_cannot_contain_candidates(self):
        readiness = dict(self.cases['readiness'])
        readiness['2606.10001'] = 'READY_EMPTY'
        with self.assertRaisesRegex(ValueError, 'READY_EMPTY'):
            write_exchange_pack(self.root/'bad', self.cases['tables'],
                readiness=readiness, synthetic=True, provenance={})

    def test_ready_status_requires_actual_reference_table(self):
        tables = {'bibtex': [self.cases['tables']['bibtex'][0]]}
        with self.assertRaisesRegex(ValueError, 'references'):
            write_exchange_pack(self.root/'bad', tables,
                readiness={'2606.10001': 'READY'}, synthetic=True, provenance={})

    def test_team_bundle_creates_three_named_stages_and_real_pending_data(self):
        entries = [dict(self.cases['tables']['bibtex'][0], arxiv_id='2606-15734')]
        ownership = {('2606.15734', entries[0]['citation_key']): 'Khánh'}
        destination = prepare_team_inputs(self.root/'team', real_entries=entries,
            provenance={'kind': 'test-source'}, manual_owners=ownership)
        for name in ('F0_raw', 'F1_clean', 'F2_model'):
            manifest = load_input_manifest(destination/name)
            self.assertTrue(manifest['synthetic'])
        model_manifest = load_input_manifest(destination/'F2_model')
        partitions = model_manifest['metadata']['partition_by_id']
        self.assertEqual(set(partitions.values()), {'train', 'valid', 'test'})
        training = read_pack_table(destination/'F2_model', 'training')
        self.assertTrue(all(partitions[r['arxiv_id']] == 'train' for r in training))
        features = read_pack_table(destination/'F2_model', 'features')
        self.assertEqual({partitions[r['arxiv_id']] for r in features}, {'train', 'valid', 'test'})
        actual = destination/'real_m2'
        manifest = load_input_manifest(actual)
        self.assertFalse(manifest['synthetic'])
        self.assertEqual(read_pack_table(actual, 'bibtex')[0]['arxiv_id'], '2606.15734')
        labels = read_pack_table(actual, 'labels')
        self.assertEqual(labels[0]['status'], 'PENDING')
        self.assertEqual(labels[0]['annotator'], 'Khánh')
        self.assertIsNone(labels[0]['groundtruth_arxiv_id'])
        self.assertTrue((destination/'annotations/khanh.csv').is_file())
        self.assertEqual(read_annotation_csv(destination/'annotations/khanh.csv'), labels)
        with self.assertRaisesRegex(ValueError, 'MISSING_M1'):
            list(iter_publications(actual))

    def test_feature_pair_cannot_cross_publications(self):
        cases = copy.deepcopy(self.cases)
        cases['tables']['features'][0]['arxiv_id'] = '2606.10002'
        with self.assertRaisesRegex(ValueError, 'candidate'):
            self.write(cases=cases)

    def test_training_cannot_use_pending_or_disagree_with_ground_truth(self):
        cases = copy.deepcopy(self.cases)
        cases['tables']['training'][0]['citation_key'] = 'pending'
        with self.assertRaisesRegex(ValueError, 'PENDING'):
            self.write(cases=cases)
        cases = copy.deepcopy(self.cases)
        cases['tables']['training'][0]['label'] = 0
        with self.assertRaisesRegex(ValueError, 'label'):
            self.write(cases=cases)

    def test_clean_reference_cannot_move_to_another_publication(self):
        cases = copy.deepcopy(self.cases)
        cases['tables']['clean_references'][0]['arxiv_id'] = '2606.10003'
        with self.assertRaisesRegex(ValueError, 'clean_references'):
            self.write(cases=cases)

    def test_predictions_require_real_entry_and_same_publication_candidate(self):
        cases = copy.deepcopy(self.cases)
        prediction = dict(arxiv_id='2606.10002', citation_key='unknown', partition='test',
                          groundtruth_arxiv_id=None, cand_1='2101.00027',
                          cand_2=None, cand_3=None, cand_4=None, cand_5=None)
        cases['tables']['predictions'] = [prediction]
        with self.assertRaisesRegex(ValueError, 'predictions'):
            self.write(cases=cases)
        prediction['citation_key'] = 'shared'
        with self.assertRaisesRegex(ValueError, 'candidate'):
            self.write(cases=cases)

    def test_snapshot_changes_with_data_and_unknown_tables_fail(self):
        one = self.write()
        cases = copy.deepcopy(self.cases)
        cases['tables']['bibtex'][0]['title'] = 'Updated raw input'
        two = self.write('updated', cases)
        self.assertNotEqual(load_input_manifest(one)['snapshot_id'],
                            load_input_manifest(two)['snapshot_id'])
        with self.assertRaisesRegex(ValueError, 'Unknown table'):
            validate_records('accidental_label_feature', [])


class FixedOwnerSampleTests(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1] / 'data-M3'

    def test_checked_in_owner_packs_validate_and_have_the_right_stage(self):
        stages = {'khanh': ['F0_raw'], 'nguyen': ['F1_clean'],
                  'khang': ['F2_model'], 'danh': ['F0_raw', 'F1_clean', 'F2_model']}
        for owner, names in stages.items():
            with self.subTest(owner=owner):
                folder = self.ROOT / owner
                self.assertTrue((folder / 'README.md').is_file())
                self.assertEqual({p.name for p in folder.iterdir() if p.is_dir()},
                                 set(names + ['real_train']))
                for name in names:
                    manifest = load_input_manifest(folder / name)
                    self.assertTrue(manifest['synthetic'])
                    self.assertTrue(manifest['metadata']['fixed_sample'])
                manifest = load_input_manifest(folder / 'real_train')
                self.assertFalse(manifest['synthetic'])

    def test_real_train_sample_is_identical_complete_and_unlabeled_for_every_owner(self):
        expected = None
        for owner in ('khanh', 'nguyen', 'khang', 'danh'):
            with self.subTest(owner=owner):
                folder = self.ROOT / owner / 'real_train'
                publications = list(iter_publications(folder))
                self.assertEqual(len(publications), 1)
                publication = publications[0]
                self.assertEqual(publication['arxiv_id'], '2606.16845')
                self.assertEqual(publication['m1_status'], 'READY')
                self.assertEqual(len(publication['entries']), 33)
                self.assertEqual(len(publication['references']), 15)
                labels = read_pack_table(folder, 'labels')
                self.assertEqual(len(labels), 20)
                self.assertTrue(all(r['status'] == 'PENDING' and
                                    r['groundtruth_arxiv_id'] is None for r in labels))
                rows = {name: read_pack_table(folder, name)
                        for name in ('bibtex', 'references', 'labels')}
                if expected is None:
                    expected = rows
                self.assertEqual(rows, expected)


if __name__ == '__main__':
    unittest.main()
