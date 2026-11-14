"""Behavior checks for Nguyên's seven contract features."""
from copy import deepcopy
from pathlib import Path
import unittest

from src.matching.contracts import FEATURE_COLUMNS, validate_records
from src.matching.features import build_features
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


if __name__ == '__main__':
    unittest.main()
