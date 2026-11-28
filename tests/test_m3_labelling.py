"""Label validation uses synthetic fixtures; no inferred real ground truth."""
from copy import deepcopy
import csv
import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest

from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import MatcherConfig, TABLE_SPECS
from src.matching.inputs import iter_publications, read_annotation_csv, read_pack_table
from src.matching.labelling import (
    _audit_metrics, _finish_audit, _prepare_audit,
    suggest_label, validate_labels,
)


ROOT = Path(__file__).resolve().parents[1] / 'data-M3/khanh'


class LabellingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = read_pack_table(ROOT / 'F0_raw', 'bibtex')
        cls.references = read_pack_table(ROOT / 'F0_raw', 'references')
        cls.labels = read_pack_table(ROOT / 'F0_raw', 'labels')

    def label(self, **updates):
        return {**deepcopy(self.labels[0]), **updates}

    def validate(self, labels):
        return validate_labels(labels, self.entries, self.references)

    def test_valid_match_no_match_pending_and_same_citation_across_publications(self):
        before = deepcopy((self.labels, self.entries, self.references))
        self.assertIsNone(self.validate(self.labels))
        self.assertEqual((self.labels, self.entries, self.references), before)

    def test_match_outside_pool_reports_entry_key(self):
        with self.assertRaisesRegex(ValueError, '2606.10001.*shared.*outside publication'):
            self.validate([self.label(groundtruth_arxiv_id='9999.00001')])

    def test_candidate_from_another_publication_is_not_accepted(self):
        with self.assertRaisesRegex(ValueError, '2606.10002.*outside publication'):
            self.validate([self.label(arxiv_id='2606.10002')])

    def test_status_groundtruth_consistency(self):
        for status, groundtruth in [('MATCH', None), ('NO_MATCH', '2101.00027'), ('PENDING', '2101.00027')]:
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, 'shared.*inconsistent'):
                self.validate([self.label(status=status, groundtruth_arxiv_id=groundtruth)])

    def test_pending_unchanged_no_negative_or_completion_created(self):
        pending = self.label(status='PENDING', groundtruth_arxiv_id=None, evidence='Need independent review')
        before = deepcopy(pending)
        self.assertIsNone(self.validate([pending]))
        self.assertEqual(pending, before)
        self.assertNotIn('label', pending)

    def test_unknown_entry_and_case_sensitive_citation_key(self):
        for key in ['not_in_registry', 'Shared']:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'entry is outside registry'):
                self.validate([self.label(citation_key=key)])

    def test_duplicate_labels_and_registries_rejected(self):
        cases = [(self.labels + self.labels[:1], self.entries, self.references),
                 (self.labels, self.entries + self.entries[:1], self.references),
                 (self.labels, self.entries, self.references + self.references[:1])]
        for labels, entries, refs in cases:
            with self.subTest(size=(len(labels), len(entries), len(refs))), self.assertRaisesRegex(ValueError, 'key=.*duplicate'):
                validate_labels(labels, entries, refs)

    def test_status_source_evidence_and_provenance_checks(self):
        invalid = [dict(status='UNKNOWN'), dict(label_source='model'), dict(evidence='  '),
                   dict(annotator=''), dict(reviewer=' '), dict(rule_version=''),
                   dict(label_source='automatic', rule_version=None)]
        for updates in invalid:
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, 'shared'):
                self.validate([self.label(**updates)])

    def test_automatic_review_keeps_source_and_rule_version(self):
        row = self.label(label_source='automatic', rule_version='synthetic-rule-v1', reviewer='Khanh')
        before = deepcopy(row)
        self.validate([row])
        self.assertEqual(row, before)

    def test_partial_manual_selection_allowed(self):
        self.validate(self.labels[:1])
        self.validate([])

    def test_csv_to_jsonl_roundtrip_keeps_nulls_status_and_evidence(self):
        rows = deepcopy(self.labels[:3])
        rows[0]['evidence'] = 'Synthetic: title, authors\nreviewed independently'
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'annotations.csv'
            with path.open('w', encoding='utf-8-sig', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(TABLE_SPECS['labels']))
                writer.writeheader()
                writer.writerows(rows)
            imported = read_annotation_csv(path)
            self.validate(imported)
            output = Path(directory) / 'labels.jsonl'
            output.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in imported), encoding='utf-8')
            restored = [json.loads(line) for line in output.read_text('utf-8').splitlines()]
            self.validate(restored)
            self.assertEqual(restored, rows)

    def test_literal_none_is_not_a_groundtruth_id(self):
        with self.assertRaisesRegex(ValueError, 'shared.*Invalid arxiv_id'):
            self.validate([self.label(groundtruth_arxiv_id='None')])

    def test_missing_m1_blocked_by_adapter_before_validator(self):
        with self.assertRaisesRegex(ValueError, 'MISSING_M1'):
            for publication in iter_publications(ROOT / 'F0_raw'):
                self.fail('adapter must reject before yielding any matching input')

    def test_real_train_labels_stay_pending(self):
        publication, = iter_publications(ROOT / 'real_train')
        labels = read_pack_table(ROOT / 'real_train', 'labels')
        validate_labels(labels, publication['entries'], publication['references'])
        self.assertEqual(len(labels), 20)
        self.assertEqual({row['status'] for row in labels}, {'PENDING'})


class CascadeTests(unittest.TestCase):
    """Synthetic expectations for Khánh's confirmed policy, not quality metrics."""

    @classmethod
    def setUpClass(cls):
        cls.raw_entry = read_pack_table(ROOT / 'F0_raw', 'bibtex')[0]
        cls.raw_reference = read_pack_table(ROOT / 'F0_raw', 'references')[0]
        cls.config = MatcherConfig(rule_version='khanh-cascade-trial-v1', title_threshold=0.90,
                                   year_policy='ignore', no_match_policy='automatic')

    def entry(self, **updates):
        return clean_entry({**deepcopy(self.raw_entry), **updates})

    def reference(self, **updates):
        return clean_reference({**deepcopy(self.raw_reference), **updates})

    def suggest(self, entry=None, candidates=None):
        return suggest_label(self.entry() if entry is None else entry,
                             [self.reference()] if candidates is None else candidates, self.config)

    def rule(self, label):
        return json.loads(label['evidence'])['rule']

    def test_id_gate_precedes_text_even_with_missing_title_authors(self):
        label = self.suggest(self.entry(url='https://arxiv.org/abs/2101.00027v2', title=None, authors=None))
        self.assertEqual((label['status'], label['groundtruth_arxiv_id'], self.rule(label)),
                         ('MATCH', '2101.00027', 'arxiv_id'))
        self.assertEqual((label['label_source'], label['annotator'], label['reviewer']),
                         ('automatic', self.config.rule_version, None))

    def test_multiple_cited_ids_never_choose_first(self):
        entry = self.entry(url='https://arxiv.org/abs/2101.00027', journal='arXiv:2201.00001')
        result = self.suggest(entry)
        self.assertEqual((result['status'], self.rule(result)), ('PENDING', 'conflicting_cited_ids'))
        self.assertIsNone(result['groundtruth_arxiv_id'])

    def test_cited_id_outside_pool_cannot_be_overruled_by_text(self):
        result = self.suggest(self.entry(journal='arXiv:2201.00001'))
        self.assertEqual((result['status'], self.rule(result)), ('PENDING', 'cited_id_disagrees_with_text'))

    def test_exact_uses_first_author_surname_not_sorted_key_or_initials(self):
        entry = self.entry(authors=['Alice Zed', 'Bob Alpha'])
        reference = self.reference(ref_authors=['Carol Zed', 'Dan Beta'])
        self.assertEqual(entry['author_keys'][0], 'alpha b')
        result = self.suggest(entry, [reference])
        self.assertEqual((result['status'], self.rule(result)), ('MATCH', 'exact'))

    def test_exact_supports_approved_organization_and_compound_surnames(self):
        for authors in [('OpenAI', 'OpenAI'), ('Cynthia Van Hee', 'C. Van Hee'),
                        ("Artur d'Avila Garcez", "A. S. d'Avila Garcez")]:
            with self.subTest(authors=authors):
                result = self.suggest(self.entry(authors=[authors[0]]),
                                      [self.reference(ref_authors=[authors[1]])])
                self.assertEqual((result['status'], self.rule(result)), ('MATCH', 'exact'))

    def test_year_missing_suspect_or_different_does_not_change_decision(self):
        for year in [None, 1900, 2049]:
            with self.subTest(year=year):
                result = self.suggest(self.entry(year=year),
                                      [self.reference(ref_submission_date='2020-01-01')])
                self.assertEqual((result['status'], self.rule(result)), ('MATCH', 'exact'))
                self.assertEqual(json.loads(result['evidence'])['year_policy'], 'ignore')

    def test_fuzzy_jaccard_boundary_and_repeated_words(self):
        # Nine common tokens / ten union tokens = 0.90, independent of repetition.
        title = 'alpha beta gamma delta epsilon zeta eta theta iota'
        for extra, expected in [(' kappa', 'MATCH'), (' kappa lambda', 'NO_MATCH')]:
            with self.subTest(extra=extra):
                result = self.suggest(self.entry(title=title + ' alpha'),
                                      [self.reference(ref_title=title + extra)])
                self.assertEqual(result['status'], expected)
                if expected == 'MATCH':
                    self.assertEqual(self.rule(result), 'fuzzy')
                    self.assertEqual(json.loads(result['evidence'])['match_evidence']['title_jaccard'], 0.9)

    def test_fuzzy_requires_a_common_author_key(self):
        result = self.suggest(self.entry(title='Alpha Beta Gamma'),
                              [self.reference(ref_title='Beta Alpha Gamma', ref_authors=['B. Le'])])
        self.assertEqual((result['status'], self.rule(result)), ('NO_MATCH', 'no_candidate_passed'))

    def test_fuzzy_can_match_coauthor_when_first_surnames_differ(self):
        result = self.suggest(self.entry(title='Alpha Beta', authors=['Alice Smith', 'Bob Jones']),
                              [self.reference(ref_title='Beta Alpha', ref_authors=['Cathy Brown', 'B. Jones'])])
        self.assertEqual((result['status'], self.rule(result)), ('MATCH', 'fuzzy'))

    def test_two_eligible_candidates_are_pending_independent_of_order(self):
        refs = [self.reference(), self.reference(ref_arxiv_id='2201.00001', ref_title='Beta Alpha')]
        result = self.suggest(candidates=refs)
        self.assertEqual((result['status'], self.rule(result)), ('PENDING', 'ambiguous_candidates'))
        self.assertEqual(result, self.suggest(candidates=list(reversed(refs))))

    def test_long_titles_with_conflicting_parts_are_not_fuzzy_matches(self):
        common = 'a b c d e f g h i j k l m n o p q r s t'
        result = self.suggest(self.entry(title=common + ' Part II'),
                              [self.reference(ref_title=common + ' Part I')])
        self.assertEqual(result['status'], 'PENDING')
        self.assertIn('conflicting_parts', result['evidence'])

    def test_missing_metadata_routes_to_review_without_false_negative(self):
        for entry, refs in [
            (self.entry(title=None), [self.reference()]),
            (self.entry(authors=None), [self.reference()]),
            (self.entry(), [self.reference(ref_title=None)]),
            (self.entry(), [self.reference(ref_authors=None)]),
            (self.entry(), [self.reference(), self.reference(ref_arxiv_id='2201.00001', ref_title=None)]),
        ]:
            with self.subTest(entry=entry, refs=refs):
                self.assertEqual(self.suggest(entry, refs)['status'], 'PENDING')

    def test_verified_empty_pool_and_full_no_match(self):
        self.assertEqual((self.suggest(candidates=[])['status'], self.rule(self.suggest(candidates=[]))),
                         ('NO_MATCH', 'verified_empty_pool'))
        result = self.suggest(self.entry(title='Unrelated Book', authors=['Other Person']))
        self.assertEqual((result['status'], self.rule(result)), ('NO_MATCH', 'no_candidate_passed'))
        self.assertIsNone(result['groundtruth_arxiv_id'])
        self.assertTrue(json.loads(result['evidence'])['audit_required'])

    def test_invalid_config_does_not_silently_select_a_policy(self):
        settings = vars(self.config)
        for updates in [dict(title_threshold=0), dict(title_threshold=1.1), dict(title_threshold=float('nan')),
                        dict(title_threshold=True), dict(rule_version=''), dict(year_policy='submission_year'),
                        dict(no_match_policy='guess')]:
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, 'matcher config'):
                suggest_label(self.entry(), [], MatcherConfig(**{**settings, **updates}))

    def test_duplicate_cross_publication_and_inconsistent_clean_records_fail(self):
        for refs in [[self.reference(), self.reference()], [self.reference(arxiv_id='2606.10002')]]:
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                self.suggest(candidates=refs)
        invalid = {**self.entry(), 'title_missing': True}
        with self.assertRaisesRegex(ValueError, 'inconsistent clean fields'):
            self.suggest(invalid)

    def test_no_mutation_and_output_satisfies_label_validator(self):
        entry, ref = self.entry(), self.reference()
        before = deepcopy((entry, ref))
        result = self.suggest(entry, [ref])
        validate_labels([result], [self.raw_entry], [self.raw_reference])
        self.assertEqual((entry, ref), before)

    def test_real_train_dry_run_covers_every_entry_without_changing_manual_labels(self):
        publication, = iter_publications(ROOT / 'real_train')
        manual_labels = read_pack_table(ROOT / 'real_train', 'labels')
        before = deepcopy((publication, manual_labels))
        references = [clean_reference(row) for row in publication['references']]
        suggestions = [suggest_label(clean_entry(row), references, self.config) for row in publication['entries']]
        validate_labels(suggestions, publication['entries'], publication['references'])
        self.assertEqual(len(suggestions), len(publication['entries']))
        self.assertEqual((publication, manual_labels), before)
        self.assertTrue(all(row['label_source'] == 'automatic' for row in suggestions))
        self.assertEqual({row['status'] for row in manual_labels}, {'PENDING'})


class AuditTests(unittest.TestCase):
    """All completed review labels here are synthetic test expectations."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.audit = self.root / 'audit'
        self.config = MatcherConfig('synthetic-audit-test-v1', 0.90, 'ignore', 'automatic')
        _prepare_audit(ROOT / 'real_train', self.audit, self.config, sample_size=30, seed=42)

    def rows(self, name='reviews.jsonl', root=None):
        return [json.loads(line) for line in ((root or self.audit) / name).read_text('utf-8').splitlines()]

    def save_reviews(self, rows):
        (self.audit / 'reviews.jsonl').write_text(''.join(json.dumps(row) + '\n' for row in rows), encoding='utf-8')

    def test_blind_template_has_no_suggested_answers_and_full_pool(self):
        rows = self.rows()
        self.assertEqual(len(rows), 30)
        self.assertEqual({r['status'] for r in rows}, {'PENDING'})
        self.assertTrue(all(r['groundtruth_arxiv_id'] is None and r['reviewer'] is None for r in rows))
        contexts = self.rows('audit-context.jsonl')
        self.assertEqual(len(contexts), 30)
        self.assertTrue(all(len(row['candidates']) == 15 for row in contexts))
        self.assertTrue(all(set(row) == {'entry', 'candidates'} for row in contexts))

    def test_sampling_deterministic_and_existing_output_not_overwritten(self):
        other = self.root / 'second'
        _prepare_audit(ROOT / 'real_train', other, self.config, sample_size=30, seed=42)
        self.assertEqual(self.rows(), self.rows(root=other))
        original = (self.audit / 'reviews.jsonl').read_bytes()
        with self.assertRaises(FileExistsError):
            _prepare_audit(ROOT / 'real_train', self.audit, self.config, sample_size=10, seed=0)
        self.assertEqual((self.audit / 'reviews.jsonl').read_bytes(), original)

    def test_unreviewed_template_reports_null_quality_and_keeps_labels(self):
        destination = self.root / 'finished'
        _finish_audit(self.audit, destination)
        report = json.loads((destination / 'audit-report.json').read_text('utf-8'))
        self.assertEqual((report['completed_reviews'], report['remaining_reviews']), (0, 30))
        self.assertIsNone(report['reviewed_subset']['precision'])
        self.assertIsNone(report['reviewed_subset']['false_negatives_on_decided'])
        self.assertFalse(report['production_ready'])
        self.assertEqual(self.rows('labels-after-review.jsonl', destination), self.rows('suggestions.jsonl'))

    def test_metrics_have_hand_calculated_denominators_and_wrong_id_fp_fn(self):
        base = self.rows('suggestions.jsonl')[0]
        predictions, reviews = [], []
        cases = [
            ('MATCH', '2101.00027', 'MATCH', '2101.00027'),
            ('MATCH', '2101.00027', 'MATCH', '2201.00001'),
            ('MATCH', '2101.00027', 'NO_MATCH', None),
            ('NO_MATCH', None, 'MATCH', '2101.00027'),
            ('NO_MATCH', None, 'NO_MATCH', None),
            ('PENDING', None, 'MATCH', '2101.00027'),
            ('MATCH', '2101.00027', 'PENDING', None),
        ]
        for index, (ps, pi, rs, ri) in enumerate(cases):
            predictions.append({**base, 'citation_key': str(index), 'status': ps, 'groundtruth_arxiv_id': pi})
            reviews.append({**base, 'citation_key': str(index), 'status': rs, 'groundtruth_arxiv_id': ri,
                            'reviewer': 'SYNTHETIC_REVIEWER', 'evidence': 'Synthetic test expectation'})
        metrics = _audit_metrics(predictions, reviews)
        self.assertEqual((metrics['reviewed'], metrics['reviewed_decided'], metrics['reviewed_abstentions']), (6, 5, 1))
        self.assertEqual((metrics['precision_numerator'], metrics['precision_denominator'], metrics['precision']), (1, 3, 1/3))
        self.assertEqual((metrics['false_positives'], metrics['false_negatives_on_decided']), (2, 2))
        self.assertEqual(metrics['decision_accuracy'], 2/5)

    def test_completed_review_merges_a_copy_preserving_automatic_provenance(self):
        reviews = self.rows()
        predictions = {r['citation_key']: r for r in self.rows('suggestions.jsonl')}
        review = next(r for r in reviews if predictions[r['citation_key']]['status'] == 'MATCH')
        # Synthetic negative correction tests the mechanism; not a real judgment.
        review.update(status='NO_MATCH', groundtruth_arxiv_id=None, reviewer='SYNTHETIC_REVIEWER',
                      evidence='Synthetic correction in unit test only')
        self.save_reviews(reviews)
        destination = self.root / 'finished'
        _finish_audit(self.audit, destination)
        merged = next(r for r in self.rows('labels-after-review.jsonl', destination) if r['citation_key'] == review['citation_key'])
        self.assertEqual((merged['status'], merged['label_source'], merged['rule_version']),
                         ('NO_MATCH', 'automatic', self.config.rule_version))
        self.assertIn('original_rule_evidence', json.loads(merged['evidence']))
        self.assertEqual(len(self.rows('disagreements.jsonl', destination)), 1)
        report = json.loads((destination / 'audit-report.json').read_text('utf-8'))
        self.assertEqual((report['completed_reviews'], report['remaining_reviews']), (1, 29))
        self.assertEqual(report['reviewed_subset']['precision'], 0.0)
        self.assertEqual(predictions[review['citation_key']]['status'], 'MATCH')

    def test_completed_review_requires_person_and_new_evidence(self):
        original = self.rows()
        for updates in [dict(status='NO_MATCH'), dict(status='NO_MATCH', reviewer='SYNTHETIC_REVIEWER')]:
            reviews = deepcopy(original)
            reviews[0].update(updates)
            self.save_reviews(reviews)
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, 'reviewer and independent evidence'):
                _finish_audit(self.audit, self.root / 'bad')
        self.assertFalse((self.root / 'bad').exists())

    def test_all_completed_reviews_count_and_leave_no_remaining_queue(self):
        reviews = self.rows()
        predictions = {r['citation_key']: r for r in self.rows('suggestions.jsonl')}
        for review in reviews:
            prediction = predictions[review['citation_key']]
            review.update(status=prediction['status'], groundtruth_arxiv_id=prediction['groundtruth_arxiv_id'],
                          reviewer='SYNTHETIC_REVIEWER', evidence='Synthetic completed review in unit test')
        self.save_reviews(reviews)
        destination = self.root / 'completed-result'
        _finish_audit(self.audit, destination)
        report = json.loads((destination / 'audit-report.json').read_text('utf-8'))
        self.assertEqual((report['completed_reviews'], report['remaining_reviews']), (30, 0))
        self.assertEqual(report['reviewed_subset']['reviewed'], 30)
        self.assertEqual(report['reviewed_subset']['precision'], 1.0)
        self.assertEqual(report['reviewers'], ['SYNTHETIC_REVIEWER'])
        self.assertEqual(self.rows('remaining-review.jsonl', destination), [])
        self.assertEqual(self.rows('reviews-used.jsonl', destination), reviews)
        self.assertEqual(len(self.rows('labels-after-review.jsonl', destination)), len(predictions))
        self.assertEqual(self.rows('disagreements.jsonl', destination), [])

    def test_multiple_reviewers_contribute_to_metric_denominators(self):
        predictions = self.rows('suggestions.jsonl')
        reviews = [{**row, 'reviewer': f'SYNTHETIC_REVIEWER_{i}', 'evidence': 'Synthetic completed review'}
                   for i, row in enumerate(predictions[:2])]
        metrics = _audit_metrics(predictions, reviews)
        self.assertEqual(metrics['reviewed'], 2)
        self.assertEqual(metrics['precision_denominator'], sum(row['status'] == 'MATCH' for row in reviews))

    def test_missing_extra_duplicate_and_foreign_pool_reviews_rejected(self):
        original = self.rows()
        cases = [original[:-1], original + original[:1],
                 [{**original[0], 'status': 'MATCH', 'groundtruth_arxiv_id': '9999.00001'}] + original[1:]]
        for rows in cases:
            self.save_reviews(rows)
            with self.subTest(count=len(rows)), self.assertRaises(ValueError):
                _finish_audit(self.audit, self.root / 'bad')

    def test_source_cannot_be_changed_to_manual_to_inflate_quota(self):
        rows = self.rows()
        rows[0]['label_source'] = 'manual'
        self.save_reviews(rows)
        with self.assertRaisesRegex(ValueError, 'must stay unchanged'):
            _finish_audit(self.audit, self.root / 'bad')

    def test_tampered_suggestions_rejected_before_review(self):
        with (self.audit / 'suggestions.jsonl').open('a', encoding='utf-8') as stream:
            stream.write('\n')
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            _finish_audit(self.audit, self.root / 'bad')

    def test_trial_cli_rejects_missing_m1_and_outputs_inside_pack(self):
        with self.assertRaisesRegex(ValueError, 'MISSING_M1'):
            _prepare_audit(ROOT / 'F0_raw', self.root / 'missing', self.config, sample_size=30, seed=42)
        with self.assertRaisesRegex(ValueError, 'outside the immutable'):
            _prepare_audit(ROOT / 'real_train', ROOT / 'real_train' / 'do-not-create', self.config, sample_size=30, seed=42)
        with self.assertRaisesRegex(ValueError, 'outside the original'):
            _finish_audit(self.audit, self.audit / 'do-not-create')

    def test_missing_train_partition_cannot_silently_use_validation_or_test(self):
        from unittest.mock import patch
        from src.matching.inputs import load_input_manifest
        manifest = load_input_manifest(ROOT / 'real_train')
        manifest['metadata']['partition_by_id'] = {'2606.16845': 'test'}
        with patch('src.matching.inputs.load_input_manifest', return_value=manifest):
            with self.assertRaisesRegex(ValueError, 'explicit train partition'):
                _prepare_audit(ROOT / 'real_train', self.root / 'test', self.config, sample_size=30, seed=42)

    def test_all_pending_are_required_even_outside_random_sample(self):
        from src.matching.inputs import write_exchange_pack
        entries = read_pack_table(ROOT / 'F0_raw', 'bibtex')[:7]
        refs = read_pack_table(ROOT / 'F0_raw', 'references')[:3]
        pack = self.root / 'synthetic-ready'
        write_exchange_pack(pack, {'bibtex': entries, 'references': refs},
                            readiness={'2606.10001': 'READY'}, synthetic=True, provenance={'kind': 'synthetic-test'})
        destination = self.root / 'small-sample'
        _prepare_audit(pack, destination, self.config, sample_size=1, seed=42)
        manifest = json.loads((destination / 'audit-manifest.json').read_text('utf-8'))
        self.assertEqual(len(manifest['sample_keys']), 1)
        self.assertGreater(len(manifest['pending_keys']), 1)
        self.assertTrue(set(map(tuple, manifest['pending_keys'])) <= set(map(tuple, manifest['review_keys'])))

    def test_cli_finish_command_runs_from_repo_root(self):
        output = self.root / 'cli-result'
        result = subprocess.run([sys.executable, '-m', 'src.matching.labelling', 'finish-audit',
                                 '--audit', str(self.audit), '--output', str(output)],
                                cwd=ROOT.parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((output / 'audit-report.json').is_file())

    def test_v2_bad_candidate_does_not_block_valid_citation(self):
        """In v2, a candidate with unclosed braces/missing metadata must not block valid citations."""
        from src.matching.labelling import label_publication_entries
        config_v2 = MatcherConfig('khanh-cascade-m3-v2', 0.90, 'ignore', 'automatic')

        good_entry = {
            'arxiv_id': '2606.10001', 'citation_key': 'vaswani2017', 'entry_type': 'article',
            'title': 'Attention is all you need', 'authors': ['Ashish Vaswani'],
            'year': 2017, 'doi': None, 'journal': None, 'url': None,
        }
        good_cand = {
            'arxiv_id': '2606.10001', 'ref_arxiv_id': '1706.03762',
            'ref_title': 'Attention is all you need', 'ref_authors': ['Ashish Vaswani'],
            'ref_submission_date': '2017-06-12', 'ref_s2_id': None,
        }
        # Candidate with unclosed braces or completely different title
        corrupt_cand = {
            'arxiv_id': '2606.10001', 'ref_arxiv_id': '1405.1709',
            'ref_title': 'Chiral symmetry bulk{boundary in 1d systems', 'ref_authors': ['J. Asboth'],
            'ref_submission_date': '2014-05-01', 'ref_s2_id': None,
        }
        labels, diags = label_publication_entries('2606.10001', [good_entry], [good_cand, corrupt_cand], config_v2)
        self.assertEqual(len(labels), 1)
        self.assertEqual(labels[0]['status'], 'MATCH')
        self.assertEqual(labels[0]['groundtruth_arxiv_id'], '1706.03762')

    def test_v2_candidate_order_invariance(self):
        """Reversing candidate input order must produce identical output."""
        from src.matching.labelling import label_publication_entries
        config_v2 = MatcherConfig('khanh-cascade-m3-v2', 0.90, 'ignore', 'automatic')

        entry = {
            'arxiv_id': '2606.10001', 'citation_key': 'testkey', 'entry_type': 'article',
            'title': 'Quantum gravity in two dimensions', 'authors': ['Edward Witten'],
            'year': 2020, 'doi': None, 'journal': None, 'url': None,
        }
        cand1 = {
            'arxiv_id': '2606.10001', 'ref_arxiv_id': '1101.0001',
            'ref_title': 'Quantum gravity in two dimensions', 'ref_authors': ['Edward Witten'],
            'ref_submission_date': '2011-01-01', 'ref_s2_id': None,
        }
        cand2 = {
            'arxiv_id': '2606.10001', 'ref_arxiv_id': '1101.0002',
            'ref_title': 'Something completely different', 'ref_authors': ['John Doe'],
            'ref_submission_date': '2011-01-02', 'ref_s2_id': None,
        }
        labels1, _ = label_publication_entries('2606.10001', [entry], [cand1, cand2], config_v2)
        labels2, _ = label_publication_entries('2606.10001', [entry], [cand2, cand1], config_v2)
        self.assertEqual(labels1, labels2)

    def test_v2_unreadable_competitor_blocks_match_in_either_order(self):
        """An unreadable candidate with the same title may be the true target."""
        from src.matching.labelling import label_publication_entries
        config = MatcherConfig('khanh-cascade-m3-v2', 0.90, 'ignore', 'automatic')
        entry = {
            'arxiv_id': '2606.10001', 'citation_key': 'same-title', 'entry_type': 'article',
            'title': 'Attention is all you need', 'authors': ['Ashish Vaswani'],
            'year': 2017, 'doi': None, 'journal': None, 'url': None,
        }
        good = {
            'arxiv_id': '2606.10001', 'ref_arxiv_id': '1706.03762',
            'ref_title': 'Attention is all you need', 'ref_authors': ['Ashish Vaswani'],
            'ref_submission_date': '2017-06-12', 'ref_s2_id': None,
        }
        unreadable = {**good, 'ref_arxiv_id': '1706.03763', 'ref_authors': 'Ashish Vaswani'}
        for candidates in ([good, unreadable], [unreadable, good]):
            with self.subTest(order=[r['ref_arxiv_id'] for r in candidates]):
                labels, diagnostics = label_publication_entries('2606.10001', [entry], candidates, config)
                self.assertEqual(labels[0]['status'], 'PENDING')
                self.assertIsNone(labels[0]['groundtruth_arxiv_id'])
                self.assertTrue(any(d['rule'] == 'candidate_cleaning_error' for d in diagnostics))


class CascadeV3Tests(unittest.TestCase):
    def setUp(self):
        self.config_v3 = MatcherConfig('khanh-cascade-m3-v3', 0.90, 'ignore', 'automatic')

    def _entry(self, **updates):
        base = {
            'arxiv_id': '2602.00251', 'citation_key': 'k1', 'entry_type': 'article',
            'title': 'Default Paper Title Here', 'authors': ['Liang Fu'],
            'year': 2009, 'doi': None, 'journal': None, 'url': None,
        }
        return clean_entry({**base, **updates})

    def _ref(self, ref_id='0908.1418', **updates):
        base = {
            'arxiv_id': '2602.00251', 'ref_arxiv_id': ref_id,
            'ref_title': 'Default Paper Title Here', 'ref_authors': ['L. Fu'],
            'ref_submission_date': '2009-08-10', 'ref_s2_id': None,
        }
        return clean_reference({**base, **updates})

    def test_v3_handles_formula_underscores_diacritics_and_multi_initials(self):
        e1 = self._entry(
            title='Hexagonal warping effects in the surface states of the topological insulator Bi_2Te_3',
            authors=['Liang Fu'],
        )
        r1 = self._ref(
            ref_title='Hexagonal warping effects in the surface states of the topological insulator Bi2Te3.',
            ref_authors=['L. Fu'],
        )
        res1 = suggest_label(e1, [r1], self.config_v3)
        self.assertEqual((res1['status'], res1['groundtruth_arxiv_id']), ('MATCH', '0908.1418'))

        e2 = self._entry(
            title='Continuous-Variable Quantum Error Correction',
            authors=['T. A. Brun', 'J. Harrington', 'M. M. Wilde'],
            year=2009,
        )
        r2 = self._ref(
            ref_id='0909.00001',
            ref_title='Continuous-Variable Quantum Error Correction.',
            ref_authors=['T. Brun', 'Jim W. Harrington', 'M. Wilde'],
            ref_submission_date='2009-09-01',
        )
        res2 = suggest_label(e2, [r2], self.config_v3)
        self.assertEqual((res2['status'], res2['groundtruth_arxiv_id']), ('MATCH', '0909.00001'))

        e3 = self._entry(title='On Søren Kierkegaard and Łukasiewicz Logic', authors=['José García'])
        r3 = self._ref(ref_id='1001.00001', ref_title='On Soren Kierkegaard and Lukasiewicz Logic', ref_authors=['Jose Garcia'])
        res3 = suggest_label(e3, [r3], self.config_v3)
        self.assertEqual((res3['status'], res3['groundtruth_arxiv_id']), ('MATCH', '1001.00001'))

    def test_v3_short_title_author_guard_and_ambiguity_margin(self):
        # Short title (<3 words) without author overlap must NOT match
        short_e = self._entry(title='Graph Theory', authors=['Alice Smith'])
        short_r = self._ref(ref_id='1101.00001', ref_title='Graph Theory', ref_authors=['Bob Jones'])
        res_short = suggest_label(short_e, [short_r], self.config_v3)
        self.assertEqual(res_short['status'], 'NO_MATCH')

        # Top-1 vs Top-2 close margin (< 0.035) triggers PENDING ('ambiguous_margin')
        base_words = 'alpha beta gamma delta epsilon zeta eta theta iota'
        e_amb = self._entry(
            title=base_words + ' mu',
            authors=['Alice Smith'],
            year=2020,
        )
        r_best = self._ref(
            ref_id='2001.00001',
            ref_title=base_words,
            ref_authors=['A. Smith'],
            ref_submission_date='2015-01-01',
        )
        r_close = self._ref(
            ref_id='2002.00002',
            ref_title=base_words + ' nu',
            ref_authors=['A. Smith'],
            ref_submission_date='2020-02-01',
        )
        res_amb = suggest_label(e_amb, [r_best, r_close], self.config_v3)
        self.assertEqual(res_amb['status'], 'PENDING')
        self.assertEqual(json.loads(res_amb['evidence'])['rule'], 'ambiguous_margin')


if __name__ == '__main__':
    unittest.main()
