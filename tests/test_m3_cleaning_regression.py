"""Regression tests for M3 cleaning and per-author isolation."""
from copy import deepcopy
from pathlib import Path
import unittest

from src.matching.cleaning import clean_entry, clean_reference, _author_key, _first_author_surname
from src.matching.contracts import validate_records
from src.matching.inputs import read_pack_table

PACK = Path(__file__).resolve().parents[1] / 'data-M3/khanh/F0_raw'


class CleaningRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = read_pack_table(PACK, 'bibtex')
        cls.references = read_pack_table(PACK, 'references')

    def entry(self, **updates):
        return {**deepcopy(self.entries[0]), **updates}

    def reference(self, **updates):
        return {**deepcopy(self.references[0]), **updates}

    def test_truncated_latex_author_keeps_coauthors_and_diagnostic(self):
        names = [r"Robert Mart\'", "Jane Smith"]
        issues = []
        row = clean_entry(self.entry(authors=names), diagnostics=issues)
        self.assertEqual(row['authors'], names)
        self.assertTrue(row['authors_incomplete'])
        self.assertEqual(row['author_keys'], clean_entry(self.entry(authors=names[1:]))['author_keys'])
        self.assertEqual([(d['author_index'], d['raw_author']) for d in issues], [(0, names[0])])
        self.assertIsNone(_first_author_surname(names))
        with self.assertRaises(ValueError):
            clean_entry(self.entry(authors=names), version='v1')

    def test_one_bad_author_does_not_mask_entire_list(self):
        """A single malformed author must not wipe valid co-authors."""
        # 200 authors with distinct surnames: 199 good, 1 bad
        good_authors = [f'Firstname Surname{chr(65 + i % 26)}{chr(65 + (i // 26) % 26)}' for i in range(1, 200)]
        authors_with_bad = good_authors + ['UnknownSingleWordOrBadOrganization123']
        ref = self.reference(ref_authors=authors_with_bad)
        cleaned = clean_reference(ref)
        # Valid author keys must be preserved!
        self.assertGreater(len(cleaned['author_keys']), 100)
        self.assertFalse(cleaned['authors_missing'])
        self.assertTrue(cleaned['authors_incomplete'])
        self.assertEqual(len(cleaned['ref_authors']), 200)

    def test_candidate_2407_21783_with_van_der_linde(self):
        """Candidate 2407.21783 had 500 authors where J. van der Linde wiped all author keys."""
        authors = ['First Author', 'J. van der Linde', 'Third Author']
        ref = self.reference(ref_arxiv_id='2407.21783', ref_authors=authors)
        cleaned = clean_reference(ref)
        self.assertFalse(cleaned['authors_missing'])
        # J. van der Linde should be normalized to 'van der linde j'
        self.assertIn('van der linde j', cleaned['author_keys'])
        self.assertIn('author f', cleaned['author_keys'])

    def test_compound_surnames_and_particles(self):
        cases = {
            'J. van der Linde': 'van der linde j',
            'P. del Moral': 'del moral p',
            'John von Neumann': 'von neumann j',
            'Eduardo de Silva': 'de silva e',
            'Carlos da Silva': 'da silva c',
            'Marco di Bernardo': 'di bernardo m',
            'F. van den Berg': 'van den berg f',
            'van der Linde, J.': 'van der linde j',
            'del Moral, P.': 'del moral p',
            'von Neumann, John': 'von neumann j',
            'Winston T. Lin': 'lin wt',
            'H. T. Faal': 'faal ht',
            'J. F. T. Rabago': 'rabago jft',
            "G. 't Hooft": "'t hooft g",
            "'t Hooft G.": "'t hooft g",
            "’t Hooft, G.": "’t hooft g",
            'van der Linde J.': 'van der linde j',
            'UNICEF': 'unicef',
            'unicef': 'unicef',
            'Béla Bollobás.': 'bollobás b',
            'Lin Z.': 'lin z',
            'Xie H. S.': 'xie hs',
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                clean = clean_reference(self.reference(ref_authors=[raw]))
                self.assertEqual(clean['author_keys'], [expected])

    def test_vietnamese_and_unicode_hyphens(self):
        cases = {
            'Nguyễn Văn An': 'an nv',
            'Vũ Thị Bình': 'bình vt',
            'M. Maier\u2010Gerber': 'maier-gerber m',
            'Louis Poulain\u2013Auz\u00e9au': 'poulain-auzéau l',
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                clean = clean_reference(self.reference(ref_authors=[raw]))
                self.assertEqual(clean['author_keys'], [expected])

    def test_suffixes_and_name_order(self):
        cases = {
            'Ghassan J Alaka Jr': 'alaka gj',
            'Carl J. Schreck III': 'schreck cj',
            'Smith, Jr., John': 'smith j',
            'Alaka, Ghassan J., Jr.': 'alaka gj',
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                clean = clean_entry(self.entry(authors=[raw]))
                self.assertEqual(clean['author_keys'], [expected])

    def test_first_author_surname_isolation(self):
        """When first author is unparseable, first_author_surname must be None, NOT author 2."""
        # Bad author first, good author second
        authors = ['UnknownSingleWord123', 'Ashish Vaswani']
        surname = _first_author_surname(authors)
        self.assertIsNone(surname, 'Must NOT fall back to second author or alphabetized key')

        # Good author first
        self.assertEqual(_first_author_surname(['Ashish Vaswani', 'UnknownSingleWord123']), 'vaswani')

    def test_invalid_cited_arxiv_id_does_not_crash_entry(self):
        """Fake arXiv ID like 2501.XXXXX in journal/url must not crash entry cleaning."""
        row = self.entry(
            title='Real Title Here',
            authors=['Ashish Vaswani'],
            journal='arXiv preprint arXiv:2501.XXXXX',
            url='https://arxiv.org/abs/2501.XXXXX',
        )
        cleaned = clean_entry(row)
        self.assertEqual(cleaned['title_clean'], 'real title here')
        self.assertEqual(cleaned['author_keys'], ['vaswani a'])
        # cited_arxiv_ids should not contain the invalid string
        self.assertNotIn('2501.XXXXX', cleaned['cited_arxiv_ids'])

    def test_unbalanced_latex_title_does_not_crash_cleaner(self):
        """Unbalanced brace in title like 'bulk{boundary' must not crash cleaner."""
        row = self.reference(
            ref_title='Chiral symmetry and bulk{boundary correspondence in periodically driven one-dimensional systems',
            ref_authors=['J. Asbóth', 'B. Tarasinski', 'P. Delplace'],
        )
        cleaned = clean_reference(row)
        self.assertIn('bulk', cleaned['title_clean'])
        self.assertIn('boundary', cleaned['title_clean'])
        self.assertFalse(cleaned['title_missing'])


if __name__ == '__main__':
    unittest.main()
