"""Behavior checks for Nguyên's seven contract features."""
from copy import deepcopy
from pathlib import Path
import unittest

from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import FEATURE_COLUMNS, FEATURE_COLUMNS_V2, validate_records
from src.matching.features import (
    _pure_python_normalized_levenshtein,
    build_features,
    normalized_levenshtein,
)
from src.matching.inputs import read_pack_table


PACK = Path('data-M3/nguyen/F1_clean')


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = read_pack_table(PACK, 'clean_entries')
        cls.references = read_pack_table(PACK, 'clean_references')

    def test_seven_features_follow_hand_calculation(self):
        entry = deepcopy(self.entries[0])
        reference = deepcopy(self.references[0])
        entry['author_keys'] = ['nguyen a', 'le b', 'nguyen a']
        entry['cited_arxiv_ids'] = ['2101.00027']
        reference['title_clean'] = 'beta alpha'

        row, = build_features([entry], [reference])
        self.assertEqual(list(row), ['arxiv_id', 'citation_key', 'ref_arxiv_id', *FEATURE_COLUMNS])
        self.assertEqual(
            [row[column] for column in FEATURE_COLUMNS],
            [1.0, 0.5, 1.0, 0, 0, 5 / 9, 1.0],
        )
        validate_records('features', [row])

    def test_id_absent_different_and_conflicting(self):
        entry = deepcopy(self.entries[0])
        references = self.references[:3]
        self.assertEqual([row['arxiv_id_signal'] for row in build_features([entry], references)], [0, 0, 0])

        entry['cited_arxiv_ids'] = ['2101.00027']
        self.assertEqual([row['arxiv_id_signal'] for row in build_features([entry], references)], [1, -1, -1])

        entry['cited_arxiv_ids'] = ['2101.00027', '2201.00001']
        self.assertEqual([row['arxiv_id_signal'] for row in build_features([entry], references)], [0, 0, 0])

    def test_missing_is_distinct_from_present_but_different(self):
        missing = deepcopy(self.entries[3])
        missing['author_keys'] = []
        missing['authors_missing'] = True
        different = deepcopy(self.entries[0])
        different['citation_key'] = 'different'
        different['title_clean'] = 'gamma'
        different['author_keys'] = ['other x']

        rows = build_features([missing, different], [self.references[0]])
        by_key = {row['citation_key']: row for row in rows}
        self.assertEqual(
            [by_key['missing_title'][key] for key in ('title_jaccard', 'author_jaccard', 'title_char_3gram', 'author_coverage', 'title_missing', 'authors_missing')],
            [0, 0, 0, 0, 1, 1],
        )
        self.assertEqual((by_key['different']['title_missing'], by_key['different']['authors_missing']), (0, 0))
        self.assertEqual((by_key['different']['title_jaccard'], by_key['different']['author_jaccard']), (0, 0))

    def test_grams_use_unicode_letters_and_numbers_and_short_titles_have_zero_grams(self):
        entry = deepcopy(self.entries[0])
        reference = deepcopy(self.references[0])
        entry['title_clean'] = 'café a-b'
        reference['title_clean'] = 'caféab'
        row, = build_features([entry], [reference])
        self.assertEqual((row['title_jaccard'], row['title_char_3gram']), (0, 1))

        entry['title_clean'] = reference['title_clean'] = 'ab'
        row, = build_features([entry], [reference])
        self.assertEqual((row['title_jaccard'], row['title_char_3gram']), (1, 0))

    def test_f1_pairs_only_within_publication_and_does_not_mutate_inputs(self):
        entries = deepcopy(self.entries)
        references = deepcopy(self.references)
        original = (deepcopy(entries), deepcopy(references))
        rows = build_features(entries, references)

        self.assertEqual(len(rows), 23)
        self.assertEqual(len({(r['arxiv_id'], r['citation_key'], r['ref_arxiv_id']) for r in rows}), 23)
        self.assertEqual(
            [(r['arxiv_id'], r['citation_key'], r['ref_arxiv_id']) for r in rows],
            sorted((r['arxiv_id'], r['citation_key'], r['ref_arxiv_id']) for r in rows),
        )
        self.assertEqual({r['ref_arxiv_id'] for r in rows if r['arxiv_id'] == '2606.10004'}, {'2101.00027'})
        self.assertFalse(any(r['arxiv_id'] in ('2606.10002', '2606.10003') for r in rows))
        self.assertEqual((entries, references), original)
        validate_records('features', rows)

    def test_feature_columns_v2_backward_compatible_on_f1_clean_and_ranges(self):
        self.assertEqual(FEATURE_COLUMNS_V2[:len(FEATURE_COLUMNS)], FEATURE_COLUMNS)
        self.assertEqual(len(FEATURE_COLUMNS_V2), 23)
        rows = build_features(self.entries, self.references, feature_version='v2')
        self.assertEqual(len(rows), 23)
        self.assertEqual(list(rows[0]), ['arxiv_id', 'citation_key', 'ref_arxiv_id', *FEATURE_COLUMNS_V2])
        validate_records('features', rows)
        validate_records('features_v2', rows)

        bad_extra = {**rows[0], 'label': 1}
        with self.assertRaisesRegex(ValueError, 'columns'):
            validate_records('features', [bad_extra])
        bad_range = {**rows[0], 'year_abs_diff': -2.0}
        with self.assertRaisesRegex(ValueError, 'invalid range'):
            validate_records('features_v2', [bad_range])

    def test_pure_python_levenshtein_year_compact_and_buyukcolaka_v2_signals(self):
        self.assertEqual(_pure_python_normalized_levenshtein('abc', 'abc'), 1.0)
        self.assertEqual(_pure_python_normalized_levenshtein('', 'abc'), 0.0)
        self.assertAlmostEqual(_pure_python_normalized_levenshtein('buyukcolaka', 'buyukcolak'), 10 / 11)
        self.assertAlmostEqual(normalized_levenshtein('bi2te3', 'bi2te3'), 1.0)

        buyuk_entry = clean_entry({
            'arxiv_id': '2606.18172',
            'citation_key': 'Buyukcolaka',
            'entry_type': 'misc',
            'title': None,
            'authors': ['Y. Büyükçolaka', 'On Well-VE-Dominated Graphs. Preprint. Arxiv. 2512.12231'],
            'year': 2025,
            'doi': None,
            'journal': None,
            'url': None,
        })
        buyuk_ref = clean_reference({
            'arxiv_id': '2606.18172',
            'ref_arxiv_id': '2512.12231',
            'ref_title': 'Well-VE-Dominated Graphs',
            'ref_authors': ['Yasemin Büyükçolak'],
            'ref_submission_date': '2025-12-13',
            'ref_s2_id': None,
        })
        other_ref = clean_reference({
            'arxiv_id': '2606.18172',
            'ref_arxiv_id': '2001.00001',
            'ref_title': 'Unrelated Graph Paper',
            'ref_authors': ['John Doe'],
            'ref_submission_date': '2020-01-01',
            'ref_s2_id': None,
        })
        v2_rows = build_features([buyuk_entry], [buyuk_ref, other_ref], feature_version='v2')
        by_ref = {r['ref_arxiv_id']: r for r in v2_rows}
        match_row = by_ref['2512.12231']
        other_row = by_ref['2001.00001']
        self.assertEqual(match_row['arxiv_id_signal'], 1.0)
        self.assertEqual(match_row['year_abs_diff'], 0.0)
        self.assertEqual(match_row['year_close_flag'], 1)
        self.assertEqual(match_row['year_missing'], 0)
        self.assertGreater(match_row['author_surname_levenshtein'], 0.9)
        self.assertEqual(other_row['arxiv_id_signal'], -1.0)
        self.assertEqual(other_row['year_abs_diff'], 5.0)
        self.assertEqual(other_row['year_close_flag'], 0)
        self.assertEqual(other_row['author_disjoint_flag'], 1)

        # Compact formula title similarity & short-title no-author flag
        f_entry = clean_entry({
            'arxiv_id': '2602.00251', 'citation_key': 'fu', 'entry_type': 'article',
            'title': 'Bi_2Te_3', 'authors': ['Other Person'], 'year': None,
            'doi': None, 'journal': None, 'url': None,
        })
        f_ref = clean_reference({
            'arxiv_id': '2602.00251', 'ref_arxiv_id': '0908.1418',
            'ref_title': 'Bi2Te3.', 'ref_authors': ['L. Fu'],
            'ref_submission_date': None, 'ref_s2_id': None,
        })
        f_row, = build_features([f_entry], [f_ref], feature_version='v2')
        self.assertEqual(f_row['title_compact_levenshtein'], 1.0)
        self.assertEqual(f_row['title_short_no_author_flag'], 1)
        self.assertEqual(f_row['year_abs_diff'], -1.0)
        self.assertEqual(f_row['year_missing'], 1)


if __name__ == '__main__':
    unittest.main()
