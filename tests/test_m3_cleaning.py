"""Synthetic behavior cases plus read-only smoke checks of Khánh's fixed packs."""
from copy import deepcopy
from pathlib import Path
import unittest

from src.matching.cleaning import _cited_ids, ascii_fold, clean_entry, clean_reference, compact_title
from src.matching.contracts import normalize_arxiv_id, validate_records
from src.matching.inputs import read_pack_table


PACK = Path(__file__).resolve().parents[1] / 'data-M3/khanh/F0_raw'


class CleaningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = read_pack_table(PACK, 'bibtex')
        cls.references = read_pack_table(PACK, 'references')

    def entry(self, **updates):
        return {**deepcopy(self.entries[0]), **updates}

    def test_nested_wrappers_keep_subtitle_parts_and_math(self):
        row = self.entry(title=r'  \textbf{Alpha \emph{Beta}}: Part II $x^2 + \alpha \leq 3$ \& More  ')
        clean = clean_entry(row)
        self.assertEqual(clean['title_clean'], 'alpha beta: part ii x^2 + α ≤ 3 & more')
        self.assertNotEqual(clean['title_clean'], clean_entry({**row, 'title': row['title'].replace('II', 'I')})['title_clean'])

    def test_grouping_accents_escaped_symbols_and_unknown_macros(self):
        cases = [
            (r'{BERT}: Caf\'e and G\"{o}del', 'bert: café and gödel'),
            (r'Price \$5: \{x\} at 50\% and a\_b', 'price $5: {x} at 50% and a_b'),
            (r'$\frac{a}{b}$ and \unknown{XY}', r'\frac{a}{b} and \unknown{xy}'),
            ('  A\t B\nC  ', 'a b c'),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(clean_entry(self.entry(title=raw))['title_clean'], expected)

    def test_malformed_latex_reports_record_key(self):
        with self.assertRaisesRegex(ValueError, 'shared.*unbalanced'):
            clean_entry(self.entry(title=r'\textbf{unfinished'), version='v1')
        self.assertEqual(clean_entry(self.entry(title=r'\textbf{unfinished'))['title_clean'], 'unfinished')

    def test_authors_sort_deduplicate_initials_and_keep_raw_order(self):
        authors = ['Ashish Vaswani', 'A. Vaswani', 'García, José', 'Chin-Yew Lin', 'M.-W. Chang', 'et al.']
        row = self.entry(authors=authors)
        clean = clean_entry(row)
        self.assertEqual(clean['author_keys'], ['chang mw', 'garcía j', 'lin cy', 'vaswani a'])
        self.assertTrue(clean['authors_incomplete'])
        self.assertEqual(clean['authors'], authors)

    def test_unicode_composed_and_decomposed_names_agree(self):
        self.assertEqual(clean_entry(self.entry(authors=['José García']))['author_keys'],
                         clean_entry(self.entry(authors=['Jose\u0301 Garci\u0301a']))['author_keys'])

    def test_missing_and_incomplete_are_separate(self):
        for authors, incomplete in [(None, False), ([], False), (['others'], True), (['et al.'], True)]:
            with self.subTest(authors=authors):
                row = clean_entry(self.entry(title=None, authors=authors, year=None, doi=None))
                self.assertEqual((row['title_clean'], row['author_keys']), ('', []))
                self.assertTrue(row['title_missing'])
                self.assertTrue(row['authors_missing'])
                self.assertEqual(row['authors_incomplete'], incomplete)
                self.assertIsNone(row['year'])
                self.assertIsNone(row['doi'])
        self.assertTrue(clean_entry(self.entry(title=r'\emph{}'))['title_missing'])
        self.assertEqual(clean_entry(self.entry(year=2049))['year'], 2049)

    def test_name_policies_not_yet_confirmed_raise_instead_of_guessing(self):
        # v1 behavior preserved via version='v1'
        for author in ['UnknownOrganization', 'Jane Van Dijk', 'Smith, Jr., John', 'Smith, John Jr.', 'Victor R\ufffdhle']:
            with self.subTest(author=author, version='v1'), self.assertRaisesRegex(ValueError, 'shared.*author needs'):
                clean_entry(self.entry(authors=[author]), version='v1')
        # v2 behavior: confirmed compound surnames & suffixes, unconfirmed/corrupted isolated gracefully
        self.assertEqual(clean_entry(self.entry(authors=['Jane Van Dijk']))['author_keys'], ['van dijk j'])
        self.assertEqual(clean_entry(self.entry(authors=['Smith, Jr., John']))['author_keys'], ['smith j'])
        self.assertEqual(clean_entry(self.entry(authors=['Smith, John Jr.']))['author_keys'], ['smith j'])
        for author in ['UnknownOrganization', 'Victor R\ufffdhle']:
            with self.subTest(author=author, version='v2'):
                clean = clean_entry(self.entry(authors=[author]))
                self.assertEqual(clean['author_keys'], [])
                self.assertTrue(clean['authors_missing'])
                self.assertTrue(clean['authors_incomplete'])

    def test_confirmed_organizations_compound_surnames_and_le_yu(self):
        cases = {
            'OpenAI': 'openai', 'Anthropic': 'anthropic',
            'Cynthia Van Hee': 'van hee c', 'C. Van Hee': 'van hee c',
            'Van Hee, Cynthia': 'van hee c', 'Lalindra De Silva': 'de silva l',
            "Artur d'Avila Garcez": "d'avila garcez a",
            "A. S. d'Avila Garcez": "d'avila garcez as", 'Le Yu': 'yu l',
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(clean_entry(self.entry(authors=[raw]))['author_keys'], [expected])

    def test_ai_at_meta_keeps_distinct_organization_and_valid_coauthor(self):
        # 2602.00056 / llama3modelcard has AI@Meta in M2, per the M3 handoff.
        row = self.entry(arxiv_id='2602.00056', citation_key='llama3modelcard',
                         authors=['AI@Meta', 'Alice Smith'])
        clean = clean_entry(row)
        self.assertEqual(clean['author_keys'], ['ai@meta', 'smith a'])
        self.assertNotEqual(clean_entry(self.entry(authors=['Meta']))['author_keys'], ['ai@meta'])

    def test_real_train_cleans_all_records_and_preserves_input(self):
        for table, cleaner, output_table in [('bibtex', clean_entry, 'clean_entries'),
                                              ('references', clean_reference, 'clean_references')]:
            rows = read_pack_table(PACK.parent / 'real_train', table)
            before = deepcopy(rows)
            cleaned = [cleaner(row) for row in rows]
            validate_records(output_table, cleaned)
            self.assertEqual(rows, before)
            self.assertEqual(len(cleaned), 33 if table == 'bibtex' else 15)

    def test_does_not_split_an_author_list_again_on_and(self):
        with self.assertRaisesRegex(ValueError, 'unsupported encoding/list'):
            clean_entry(self.entry(authors=['Alice Smith and Bob Jones']), version='v1')
        clean = clean_entry(self.entry(authors=['Alice Smith and Bob Jones']))
        self.assertTrue(clean['authors_incomplete'])

    def test_extract_ids_from_urls_journal_doi_and_preserve_conflicts(self):
        row = self.entry(url='https://arxiv.org/pdf/hep-th/9901001v2.pdf?download=1',
                         journal='arXiv:2101-00027v3; arXiv:2201.00001.',
                         doi='https://doi.org/10.48550/arXiv.2101.00027')
        self.assertEqual(clean_entry(row)['cited_arxiv_ids'], ['2101.00027', '2201.00001', 'hep-th/9901001'])
        self.assertEqual(clean_entry(self.entry(doi='10.1000/not-arxiv', url='https://example.org/2101.00027'))['cited_arxiv_ids'], [])

    def test_bad_explicit_cited_id_reports_location(self):
        for field, value in [('journal', 'arXiv:banana'), ('url', 'https://arxiv.org/abs/2101.00027oops')]:
            with self.subTest(field=field, version='v1'), self.assertRaisesRegex(ValueError, f'shared.*{field}.*invalid cited'):
                clean_entry(self.entry(**{field: value}), version='v1')
            with self.subTest(field=field, version='v2'):
                clean = clean_entry(self.entry(**{field: value}))
                self.assertEqual(clean['cited_arxiv_ids'], [])

    def test_key_ids_normalized_citation_key_unchanged(self):
        row = clean_entry(self.entry(arxiv_id='arXiv:2606-10001v2', citation_key='CaseSensitive'))
        self.assertEqual((row['arxiv_id'], row['citation_key']), ('2606.10001', 'CaseSensitive'))
        ref = clean_reference({**self.references[0], 'ref_arxiv_id': 'https://arxiv.org/pdf/hep-th/9901001v2.pdf'})
        self.assertEqual(ref['ref_arxiv_id'], 'hep-th/9901001')
        with self.assertRaisesRegex(ValueError, 'bibtex.*Invalid arxiv_id'):
            clean_entry(self.entry(arxiv_id='bad'))

    def test_records_and_nested_lists_are_not_mutated_or_aliased(self):
        for cleaner, raw, field in [(clean_entry, self.entries[0], 'authors'),
                                    (clean_reference, self.references[0], 'ref_authors')]:
            before = deepcopy(raw)
            clean = cleaner(raw)
            clean[field].append('Another Person')
            self.assertEqual(raw, before)

    def test_reference_does_not_invent_doi_or_year(self):
        ref = clean_reference(self.references[2])
        self.assertTrue(ref['title_missing'])
        self.assertTrue(ref['authors_missing'])
        self.assertNotIn('year', ref)
        self.assertNotIn('doi', ref)

    def test_all_f0_records_satisfy_contract_without_mutating_pack(self):
        before = deepcopy((self.entries, self.references))
        validate_records('clean_entries', [clean_entry(row) for row in self.entries])
        validate_records('clean_references', [clean_reference(row) for row in self.references])
        self.assertEqual((self.entries, self.references), before)

    def test_wrong_columns_and_types_fail_with_key(self):
        for updates in [dict(authors='A. Nguyen'), dict(year='2020'), dict(unknown=1)]:
            with self.subTest(updates=updates), self.assertRaisesRegex(ValueError, 'bibtex.*shared'):
                clean_entry(self.entry(**updates))
        with self.assertRaisesRegex(ValueError, 'bibtex.*expected a record dict'):
            clean_entry(None)

    def test_f2_nfkd_folding_compact_title_years_and_fallback_authors(self):
        self.assertEqual(ascii_fold('Søren Łukasiewicz Straße Æther Œuvre Đặng'),
                         'soren lukasiewicz strasse aether oeuvre dang')
        self.assertEqual(compact_title('Topological insulator Bi_2Te_3 and WTe_2'),
                         'topological insulator bi2te3 and wte2')
        row = self.entry(
            title='Hexagonal warping in Bi_2Te_3 by Søren',
            authors=['T. A. Brun', 'Alice Smith and Bob Jones', 'Victor R\ufffdhle', 'et al.'],
            year=2025,
        )
        clean = clean_entry(row)
        self.assertEqual(clean['title_folded'], 'hexagonal warping in bi_2te_3 by soren')
        self.assertEqual(clean['year_int'], 2025)
        self.assertIn('brun', clean['author_fallback_tokens'])
        self.assertIn('smith', clean['author_fallback_tokens'])
        self.assertIn('jones', clean['author_fallback_tokens'])
        self.assertFalse(any('\ufffd' in tok or 'et' == tok for tok in clean['author_fallback_tokens']))

        ref = clean_reference({**self.references[0], 'ref_submission_date': '2024-03-15'})
        self.assertEqual(ref['ref_year_int'], 2024)
        self.assertNotIn('year', ref)
        self.assertNotIn('doi', ref)

    def test_f2_extended_arxiv_id_extraction_and_rejections(self):
        self.assertEqual(normalize_arxiv_id('https://arxiv.org/html/2401.12345v2'), '2401.12345')
        self.assertEqual(normalize_arxiv_id('https://arxiv.org/html/2401.12345v2.html'), '2401.12345')
        self.assertEqual(normalize_arxiv_id('https://doi.org/10.48550/arXiv.2101.00027'), '2101.00027')
        self.assertEqual(normalize_arxiv_id('https://dx.doi.org/10.48550/arxiv.hep-th/9901001v2'), 'hep-th/9901001')
        for bad in ('10.1000/not-arxiv', 'https://example.org/2101.00027', 'unknown', 'bad'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                normalize_arxiv_id(bad)

        # 2606.18172 / Büyükçolaka pattern: ID inside authors preprint note + title/eprint extraction
        buyuk = clean_entry(self.entry(
            title=None,
            authors=['Y. Büyükçolaka', 'On Well-VE-Dominated Graphs. Preprint. Arxiv. 2512.12231'],
            url=None, journal=None, doi=None,
        ))
        self.assertEqual(buyuk['cited_arxiv_ids'], ['2512.12231'])
        self.assertIn('buyukcolaka', buyuk['author_fallback_tokens'])

        html_title = clean_entry(self.entry(
            title='Results from arXiv:2301.01234v1',
            url='https://arxiv.org/html/2401.12345v1',
            doi='https://doi.org/10.48550/arXiv.2202.02222',
            journal=None,
        ))
        self.assertEqual(html_title['cited_arxiv_ids'], ['2202.02222', '2301.01234', '2401.12345'])

        self.assertEqual(
            _cited_ids({'arxiv_id': '2606.10001', 'citation_key': 'ep', 'url': None, 'journal': None,
                        'doi': None, 'title': None, 'authors': None,
                        'eprint': '2405.01234', 'archiveprefix': 'arXiv'}),
            ['2405.01234'],
        )

        # Non-arXiv URL/DOI and placeholder XXXXX stay empty
        self.assertEqual(clean_entry(self.entry(doi='10.1000/not-arxiv', url='https://example.org/2101.00027'))['cited_arxiv_ids'], [])
        self.assertEqual(clean_entry(self.entry(journal='arXiv:2501.XXXXX', url=None, doi=None))['cited_arxiv_ids'], [])


if __name__ == '__main__':
    unittest.main()
