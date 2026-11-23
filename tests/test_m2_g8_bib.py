from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from src.m2.bib import (
    Entry,
    dedup,
    extract,
    latex_to_text,
    normalize_arxiv,
    normalize_doi,
    parse_bib_text,
    parse_bibitems,
    parse_bibtex_authors,
    select_entries,
)


def item(text: str) -> Entry:
    entries = parse_bibitems(text)
    assert len(entries) == 1, entries
    return entries[0]


class FieldTests(unittest.TestCase):
    def test_latex_to_text(self) -> None:
        self.assertEqual(latex_to_text("J{\\'e}r{\\^o}me M\\\"uller \\& {GAN}s --- x"), "Jérôme Müller & GANs — x")

    def test_bibtex_authors(self) -> None:
        self.assertEqual(
            parse_bibtex_authors("Vaswani, Ashish and Noam Shazeer and {Google Brain} and others"),
            ["Ashish Vaswani", "Noam Shazeer", "Google Brain"],
        )

    def test_identifiers(self) -> None:
        self.assertEqual(normalize_doi("https://doi.org/10.1103/PhysRevA.1.2."), "10.1103/physreva.1.2")
        self.assertEqual(normalize_doi("(doi:10.1000/example)."), "10.1000/example")
        self.assertEqual(
            normalize_doi("doi:10.1002/(SICI)1099-0844(199912)17:4"),
            "10.1002/(sici)1099-0844(199912)17:4",
        )
        self.assertEqual(normalize_arxiv("arXiv preprint arXiv:1706.03762v5"), "1706.03762")
        self.assertEqual(normalize_arxiv("hep-th/9901001"), "hep-th/9901001")


class FastBibParserTests(unittest.TestCase):
    def test_strings_concatenation_quotes_and_parentheses(self) -> None:
        text = (
            '@string{jmlr = "Journal of {ML} Research"}\n'
            "@comment{ignored @article{fake, title={No}} }\n"
            '@article{a, title = "A {"}quoted{"} title", journal = jmlr # " (JMLR)",\n'
            "  author={Doe, Jane and Roe, R.}, year = 2020, month = jan, note={mail me@x.org},}\n"
            "@inproceedings(b, title={Nested {Braces} here}, booktitle={Proc})\n"
        )
        entries = parse_bib_text(text)
        self.assertEqual([entry["ID"] for entry in entries], ["a", "b"])
        a, b = entries
        self.assertEqual(a["title"], 'A {"}quoted{"} title')
        self.assertEqual(a["journal"], "Journal of {ML} Research (JMLR)")
        self.assertEqual((a["year"], a["month"], a["note"]), ("2020", "January", "mail me@x.org"))
        self.assertEqual((b["ENTRYTYPE"], b["title"]), ("inproceedings", "Nested {Braces} here"))

    def test_select_entries_keeps_strings_and_cited(self) -> None:
        text = "@string{x = {X}}\n@article{keep, title={K}}\n@article{drop, title={D}}\n"
        self.assertEqual([entry["ID"] for entry in parse_bib_text(select_entries(text, {"keep"}))], ["keep"])

    def test_malformed_file_falls_back_without_crashing(self) -> None:
        entries = parse_bib_text("@article{ok, title={Fine}}\n@article{broken, title={Unclosed\n")
        self.assertIsInstance(entries, list)


class BibitemTests(unittest.TestCase):
    def test_ieee_quoted_title(self) -> None:
        entry = item(
            "\\bibitem{GRW} G. C. Ghirardi, A. Rimini, and T. Weber, ``Unified dynamics,'' "
            "Phys. Rev. D \\textbf{34}, 470 (1986)."
        )
        self.assertEqual(entry.citation_key, "GRW")
        self.assertEqual(entry.title, "Unified dynamics")
        self.assertEqual(entry.authors, ["G. C. Ghirardi", "A. Rimini", "T. Weber"])
        self.assertEqual((entry.year, entry.journal, entry.entry_type), (1986, "Phys. Rev. D", "article"))

    def test_natbib_newblock(self) -> None:
        entry = item(
            "\\bibitem[Aziz and Monnot(2020)]{Aziz2020} Haris Aziz and J{\\'e}r{\\^o}me Monnot. "
            "\\newblock Computing pareto optimal committees. \\newblock \\emph{Autonomous Agents}, 2020. "
            "\\newblock \\doi{10.1007/s10458-020-09445-y}."
        )
        self.assertEqual(entry.authors, ["Haris Aziz", "Jérôme Monnot"])
        self.assertEqual(entry.title, "Computing pareto optimal committees")
        self.assertEqual(entry.journal, "Autonomous Agents")
        self.assertEqual(entry.doi, "10.1007/s10458-020-09445-y")

    def test_apa_author_year(self) -> None:
        entry = item(
            "\\bibitem{av} Avellaneda, M. and Stoikov, S. (2008). High-frequency trading in a limit "
            "order book. \\emph{Quantitative Finance}, 8(3), 217--224."
        )
        self.assertEqual(entry.authors, ["M. Avellaneda", "S. Stoikov"])
        self.assertEqual(entry.title, "High-frequency trading in a limit order book")
        self.assertEqual((entry.year, entry.journal), (2008, "Quantitative Finance"))

    def test_acs_semicolon_authors(self) -> None:
        entry = item(
            "\\bibitem{rong} Rong,~Z.; Malik,~R.; Ceder,~G. Materials design rules. "
            "\\emph{Chemistry of Materials} \\textbf{2015}, \\emph{27}, 6016--6021\\relax"
        )
        self.assertEqual(entry.authors, ["Z. Rong", "R. Malik", "G. Ceder"])
        self.assertEqual(entry.title, "Materials design rules")
        self.assertEqual((entry.year, entry.journal), (2015, "Chemistry of Materials"))

    def test_math_style_italic_title(self) -> None:
        entry = item(
            "\\bibitem{Ar} D.~Arapura, {\\em Geometry of cohomology support loci}, "
            "J. Algebraic Geom. \\textbf{6} (1997), no.~3, 563--597."
        )
        self.assertEqual(entry.authors, ["D. Arapura"])
        self.assertEqual(entry.title, "Geometry of cohomology support loci")
        self.assertEqual(entry.year, 1997)

    def test_initials_first_with_year_after_authors(self) -> None:
        # Regression: 2603-05580 leaked the last author into the title.
        entry = item(
            "\\bibitem{AAV} Y. Aharonov, D.Z. Albert, L. Vaidmann, 1988, How the result of a measurement "
            "can turn out to be 100, \\textit{Phys. Rev. Lett.} \\textbf{60} (1988), 1351-1354."
        )
        self.assertEqual(entry.authors, ["Y. Aharonov", "D.Z. Albert", "L. Vaidmann"])
        self.assertEqual(entry.title, "How the result of a measurement can turn out to be 100")
        self.assertEqual((entry.journal, entry.year), ("Phys. Rev. Lett", 1988))
        entry = item(
            "\\bibitem{c} Y. Aharonov, I. Sabadini, D. C. Struppa, and J. Tollaksen, 2017,\n"
            "The Mathematics of Superoscillations,\n\\textit{Memoirs of the AMS}, Vol. 247."
        )
        self.assertEqual(entry.authors, ["Y. Aharonov", "I. Sabadini", "D. C. Struppa", "J. Tollaksen"])
        self.assertEqual(entry.title, "The Mathematics of Superoscillations")

    def test_initials_first_without_commas_or_italic_venue(self) -> None:
        lee = item(
            "\\bibitem{Lee} D. G. Lee and P. J. S. G. Ferreira 2014 Direct construction of superoscillations, "
            "IEEE \\textit{ Trans. Signal Process.} 62, 3125-34."
        )
        self.assertEqual(lee.authors, ["D. G. Lee", "P. J. S. G. Ferreira"])
        self.assertEqual((lee.title, lee.journal), ("Direct construction of superoscillations", "IEEE Trans. Signal Process"))
        weier = item(
            "\\bibitem{w} K.Weierstrass, \\\"Uber continuirliche Functionen eines reellen Arguments, "
            "[On continuous functions], in: K\\\"oniglich Preu\\ss ische Akademie der Wissenschaften, "
            "Mathematische Werke (Berlin: Mayer \\& Mueller, 1895), vol. 2, pages 71--74."
        )
        self.assertEqual(weier.authors, ["K. Weierstrass"])
        self.assertEqual(weier.title, "Über continuirliche Functionen eines reellen Arguments")
        self.assertEqual(weier.journal, "Königlich Preußische Akademie der Wissenschaften")

    def test_physics_style_without_title(self) -> None:
        entry = item("\\bibitem{EM} M. R. Evans and S. N. Majumdar, Phys. Rev. Lett. \\textbf{106}, 160601 (2011).")
        self.assertEqual(entry.authors, ["M. R. Evans", "S. N. Majumdar"])
        self.assertIsNone(entry.title)
        self.assertEqual((entry.year, entry.journal), (2011, "Phys. Rev. Lett"))

    def test_revtex_bibinfo(self) -> None:
        entry = item(
            "\\bibitem[{Ab(2020)}]{rx}\\BibitemOpen \\bibfield {author} {\\bibinfo {author} {\\bibfnamefont {A.}~"
            "\\bibnamefont {Abc}}}\\bibfield {title} {\\bibinfo {title} {Quantum things},\\ }"
            "\\href {https://doi.org/10.1103/PhysRevA.1.2} {\\bibfield {journal} {\\bibinfo {journal} {Phys. Rev. A}\\ }"
            "(\\bibinfo {year} {2020})}\\BibitemShut {NoStop}"
        )
        self.assertEqual((entry.title, entry.authors, entry.year), ("Quantum things", ["A. Abc"], 2020))
        self.assertEqual((entry.journal, entry.doi), ("Phys. Rev. A", "10.1103/physreva.1.2"))

    def test_arxiv_preprint_and_access_date(self) -> None:
        entry = item(
            "\\bibitem{d} G.~Dhama. \\newblock On limits. \\newblock \\emph{arXiv preprint arXiv:2605.27557}, 2026."
        )
        self.assertEqual((entry.eprint, entry.entry_type, entry.year), ("2605.27557", "misc", 2026))
        web = item(
            "\\bibitem{w} OpenAI, ``ChatGPT,'' \\emph{OpenAI Blog}, 2022. [Online]. "
            "Available: \\url{https://openai.com/blog}. [Accessed: Oct. 2, 2025]."
        )
        self.assertEqual((web.year, web.url), (2022, "https://openai.com/blog"))

    def test_acronym_heavy_item_does_not_backtrack(self) -> None:
        # Regression: 2606-00335 hung the corpus run on such an item.
        started = time.perf_counter()
        entry = item("\\bibitem{x} A. Author, " + "ABCDEFGHIJKLMNOPQRSTUVWXYZ" * 3 + " groups")
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertEqual(entry.citation_key, "x")

    def test_end_of_bibliography_is_not_part_of_last_item(self) -> None:
        entries = parse_bibitems("\\bibitem{a} A. B, ``T1,'' 2001.\n\\bibitem{b} C. D, ``T2,'' 2002.\n\\end{thebibliography}\nAfter")
        self.assertEqual([entry.citation_key for entry in entries], ["a", "b"])
        self.assertEqual(entries[1].title, "T2")


class ExtractTests(unittest.TestCase):
    def test_only_cited_bib_entries_and_bibitems(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            version_dir = Path(tmp) / "2605.00001" / "v1"
            version_dir.mkdir(parents=True)
            (version_dir / "refs.bib").write_text(
                "@article{used, title={Used Paper}, author={Doe, Jane}, year={2020}, journal={J}}\n"
                "@article{unused, title={Unused}, year={2019}}\n"
                "@misc{arx, title={Preprint}, eprint={1706.03762}, archivePrefix={arXiv}}\n",
                encoding="utf-8",
            )
            text = "\\cite{used} \\citep{arx}\\bibliography{refs}"
            entries = extract(version_dir, text)
        self.assertEqual([entry.citation_key for entry in entries], ["used", "arx"])
        self.assertEqual(entries[0].authors, ["Jane Doe"])
        self.assertEqual(entries[0].arxiv_id, "2605-00001")
        self.assertEqual(entries[1].eprint, "1706.03762")

    def test_missing_named_bib_falls_back_to_present_bib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            version_dir = Path(tmp) / "2605-00002" / "v1"
            version_dir.mkdir(parents=True)
            (version_dir / "other.bib").write_text("@book{k, title={Book}, year=1999}", encoding="utf-8")
            entries = extract(version_dir, "\\cite{k}\\bibliography{references}")
        self.assertEqual([entry.citation_key for entry in entries], ["k"])


class DedupTests(unittest.TestCase):
    def test_statement_example(self) -> None:
        v1 = Entry("vaswani2017", "article", "Attention Is All You Need", ["Ashish Vaswani"], 2017)
        v2 = Entry("vit_transformer", "article", "Attention is all you need", ["Ashish Vaswani"], 2017,
                   doi="10.5555/3295222")
        v3 = Entry("vit_transformer", "article", "Attention is all you need", ["Ashish Vaswani"], None)
        rows, maps = dedup({1: [v1], 2: [v2], 3: [v3]})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["citation_key"], "vit_transformer")
        self.assertEqual((rows[0]["year"], rows[0]["doi"]), (2017, "10.5555/3295222"))
        self.assertEqual(rows[0]["authors"], ["Ashish Vaswani"])
        self.assertEqual(maps, {1: {"vaswani2017": "vit_transformer"}, 2: {}, 3: {}})

    def test_duplicates_inside_one_version_merge_by_doi(self) -> None:
        a = Entry("a", "article", "Some title here", doi="10.1/x", year=2020)
        b = Entry("b", "article", None, ["X Y"], doi="10.1/x", journal="J")
        rows, maps = dedup({1: [a, b]})
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["title"], rows[0]["journal"], rows[0]["authors"]), ("Some title here", "J", ["X Y"]))
        self.assertEqual(len(maps[1]), 1)

    def test_same_title_different_works_not_merged(self) -> None:
        a = Entry("lecun", "article", "Deep learning", ["Yann LeCun"], 2015)
        b = Entry("goodfellow", "book", "Deep learning", ["Ian Goodfellow"], 2016)
        rows, _ = dedup({1: [a, b]})
        self.assertEqual(len(rows), 2)

    def test_reused_key_for_different_work_gets_unique_key(self) -> None:
        old = Entry("smith2020", "article", "Old paper on graphs", doi="10.1/old")
        new = Entry("smith2020", "article", "New paper on proteins", doi="10.1/new")
        rows, maps = dedup({1: [old], 2: [new]})
        self.assertEqual(sorted(row["citation_key"] for row in rows), ["smith2020", "smith2020_2"])
        self.assertEqual(maps, {1: {"smith2020": "smith2020_2"}, 2: {}})

    def test_arxiv_url_fallback(self) -> None:
        rows, _ = dedup({1: [Entry("k", "misc", "T", eprint="1706.03762")]})
        self.assertEqual(rows[0]["url"], "https://arxiv.org/abs/1706.03762")
        self.assertEqual(
            sorted(rows[0]), sorted(["arxiv_id", "citation_key", "entry_type", "title", "authors", "year", "doi", "journal", "url"])
        )

    def test_bibitem_trailing_year_and_multiauthor_parsing(self) -> None:
        # Case 1: Trailing year with title (AAP04 / ref-24 style) must not trigger fake APA
        text1 = r"\bibitem{AAP04} A. Author, B. Author, Analysis of Astronomical Phenomena, Astron. Astrophys. 415, 123 (2004)."
        e1 = item(text1)
        self.assertEqual(e1.citation_key, "AAP04")
        self.assertEqual(e1.authors, ["A. Author", "B. Author"])
        self.assertEqual(e1.title, "Analysis of Astronomical Phenomena")
        self.assertEqual(e1.year, 2004)

        # Case 2: Multi-author preprint (ref-24 style)
        text2 = r"\bibitem{ref-24} X. Li, Y. Hu, A. Beirami, and Z. Smith, Optimal regret bounds for bandit learning, arXiv preprint arXiv:2401.12345 (2024)."
        e2 = item(text2)
        self.assertEqual(e2.citation_key, "ref-24")
        self.assertEqual(e2.authors, ["X. Li", "Y. Hu", "A. Beirami", "Z. Smith"])
        self.assertEqual(e2.year, 2024)
        self.assertIn("Optimal regret bounds", e2.title or "")

        # Case 3: Titleless physics paper with DOI (GomezLeon style)
        text3 = r"\bibitem{GomezLeon2024anomalousfloquet} A. Gomez-Leon, Phys. Rev. Lett. 132, 123456 (2024), doi:10.1103/PhysRevLett.132.123456."
        e3 = item(text3)
        self.assertEqual(e3.citation_key, "GomezLeon2024anomalousfloquet")
        self.assertEqual(e3.authors, ["A. Gomez-Leon"])
        self.assertIsNone(e3.title)
        self.assertEqual(e3.doi, "10.1103/physrevlett.132.123456")
        self.assertEqual(e3.year, 2024)

    def test_bibitem_parenthesized_year_positions_do_not_swallow_title(self) -> None:
        cases = [
            (r'\bibitem{apa} Smith, J. (2020). A clear paper title. Journal of Testing 4, 12.',
             ['J. Smith'], 'A clear paper title', 2020),
            (r'\bibitem{middle} J. Smith and A. Doe, A clear paper title (2020), J. Test 4, 12. doi:10.1234/foo',
             ['J. Smith', 'A. Doe'], 'A clear paper title', 2020),
            (r'\bibitem{doi_only} J. Smith and A. Doe, A clear paper title (2020), doi:10.1234/foo',
             ['J. Smith', 'A. Doe'], 'A clear paper title', 2020),
            (r'\bibitem{many} Smith, J. (2020). The 2019 review of 2018 results. J. Test 4 (2021).',
             ['J. Smith'], 'The 2019 review of 2018 results', 2020),
            (r'\bibitem{titleyear} Smith, J. (2020). The (2019) review of results. J. Test 4.',
             ['J. Smith'], 'The (2019) review of results', 2020),
            (r'\bibitem{titleyear2} J. Smith and A. Doe, The (2019) review of results, J. Test 4 (2020).',
             ['J. Smith', 'A. Doe'], 'The (2019) review of results', 2020),
        ]
        for raw, authors, title, year in cases:
            with self.subTest(raw=raw):
                entry = item(raw)
                self.assertEqual(entry.authors, authors)
                self.assertEqual(entry.title, title)
                self.assertEqual(entry.year, year)


    def test_real_corpus_recovered_keys(self) -> None:
        # 1. 2606.16216/AAP04: Colon delimiter after surname-first authors
        raw_aap04 = r"\bibitem{AAP04} Al-Qassem, H., Al-Salman, A., Pan, Y.: Singular integrals associated to homogeneous mappings with rough kernels. Hokkaido Math. J. \textbf{33}, 551--569 (2004)"
        e_aap04 = item(raw_aap04)
        self.assertEqual(e_aap04.citation_key, "AAP04")
        self.assertEqual(e_aap04.authors, ["H. Al-Qassem", "A. Al-Salman", "Y. Pan"])
        self.assertEqual(e_aap04.title, "Singular integrals associated to homogeneous mappings with rough kernels")
        self.assertEqual(e_aap04.year, 2004)
        self.assertEqual(e_aap04.journal, "Hokkaido Math. J")

        # 2. 2606.16304/ref-24: Vancouver style unpunctuated initials and title with colon
        raw_ref24 = r"\bibitem{ref-24} Li T, Hu S, Beirami A, Smith V. Ditto: Fair and robust federated learning through personalization. In: Proceedings of the 38th International Conference on Machine Learning (ICML); 2021 Jul 18-24; Virtual. p. 6357-6368."
        e_ref24 = item(raw_ref24)
        self.assertEqual(e_ref24.citation_key, "ref-24")
        self.assertEqual(e_ref24.authors, ["Li T", "Hu S", "Beirami A", "Smith V"])
        self.assertEqual(e_ref24.title, "Ditto: Fair and robust federated learning through personalization")
        self.assertEqual(e_ref24.year, 2021)
        self.assertEqual(e_ref24.entry_type, "inproceedings")

        # 3. 2606.16942/GomezLeon2024anomalousfloquet: RevTeX deep bibinfo nesting, title=None
        raw_gomez = (
            r"\bibitem [{\citenamefont {G{\'{o}}mez-Le{\'{o}}n}(2024)}]{GomezLeon2024anomalousfloquet}%\n"
            r"  \BibitemOpen\n"
            r"  \bibfield  {author} {\bibinfo {author} {\bibfnamefont {{\'{A}}.}~\bibnamefont {G{\'{o}}mez-Le{\'{o}}n}},\ }\href {https://doi.org/10.22331/q-2024-11-13-1522} {\bibfield  {journal} {\bibinfo  {journal} {{Quantum}}\ }\textbf {\bibinfo {volume} {8}},\ \bibinfo {pages} {1522} (\bibinfo {year} {2024})}\BibitemShut {NoStop}%"
        )
        e_gomez = item(raw_gomez)
        self.assertEqual(e_gomez.citation_key, "GomezLeon2024anomalousfloquet")
        self.assertEqual(e_gomez.authors, ["Á. Gómez-León"])
        self.assertIsNone(e_gomez.title)
        self.assertEqual(e_gomez.doi, "10.22331/q-2024-11-13-1522")
        self.assertEqual(e_gomez.year, 2024)
        self.assertEqual(e_gomez.journal, "Quantum")

    def test_colon_in_title_does_not_swallow_into_authors(self) -> None:
        raw = r"\bibitem{k} A. Smith and B. Jones, Quantum topology: New results. Phys. Rev. D 12 (2020)."
        e = item(raw)
        self.assertEqual(e.authors, ["A. Smith", "B. Jones"])
        self.assertEqual(e.title, "Quantum topology: New results")
        self.assertEqual(e.journal, "Phys. Rev. D")
        self.assertEqual(e.year, 2020)

    def test_real_corpus_source_archive_hash_and_extraction(self) -> None:
        import hashlib
        import zipfile
        archive_path = Path("data/Danh-transport.zip")
        if not archive_path.is_file():
            self.skipTest(f"M1 transport archive missing: {archive_path}")
        expected_sha256 = "b92d8af326760e6575d942fff829e60a6001f9ed1515630979e08b80a84d2b96"
        actual_sha256 = hashlib.sha256(archive_path.read_bytes()).hexdigest()
        self.assertEqual(actual_sha256, expected_sha256)

        with zipfile.ZipFile(archive_path) as z:
            # 1. AAP04 from CJWW_Block_vs_Orlicz_Spaces.tex
            content_aap = z.read("2606-16216/sources/v1/CJWW_Block_vs_Orlicz_Spaces.tex").decode("utf-8")
            entries_aap = parse_bibitems(content_aap)
            e_aap = next(e for e in entries_aap if e.citation_key == "AAP04")
            self.assertEqual(e_aap.authors, ["H. Al-Qassem", "A. Al-Salman", "Y. Pan"])
            self.assertEqual(e_aap.title, "Singular integrals associated to homogeneous mappings with rough kernels")
            self.assertEqual(e_aap.journal, "Hokkaido Math. J")
            self.assertEqual(e_aap.year, 2004)

            # 2. ref-24 from TSP_template.tex
            content_ref = z.read("2606-16304/sources/v1/TSP_template.tex").decode("utf-8")
            entries_ref = parse_bibitems(content_ref)
            e_ref = next(e for e in entries_ref if e.citation_key == "ref-24")
            self.assertEqual(e_ref.authors, ["Li T", "Hu S", "Beirami A", "Smith V"])
            self.assertEqual(e_ref.title, "Ditto: Fair and robust federated learning through personalization")
            self.assertEqual(e_ref.entry_type, "inproceedings")
            self.assertEqual(e_ref.year, 2021)

            # 3. GomezLeon from manuscript-arxiv.tex
            content_gomez = z.read("2606-16942/sources/v1/manuscript-arxiv.tex").decode("utf-8")
            entries_gomez = parse_bibitems(content_gomez)
            e_gomez = next(e for e in entries_gomez if e.citation_key == "GomezLeon2024anomalousfloquet")
            self.assertEqual(e_gomez.authors, ["Á. Gómez-León"])
            self.assertIsNone(e_gomez.title)
            self.assertEqual(e_gomez.doi, "10.22331/q-2024-11-13-1522")
            self.assertEqual(e_gomez.journal, "Quantum")
            self.assertEqual(e_gomez.year, 2024)


class SelectiveReprocessingTests(unittest.TestCase):
    def test_source_fingerprint_uses_portable_case_sensitive_order(self) -> None:
        from src.m2.run_m2 import _compute_source_fingerprint

        with tempfile.TemporaryDirectory() as tmp:
            paper = Path(tmp) / "2606-00001"
            source = paper / "sources" / "v1"
            source.mkdir(parents=True)
            (source / "A").mkdir()
            (source / "A" / "file.tex").write_bytes(b"F")
            (source / "A.txt").write_bytes(b"A")
            (source / "B.tex").write_bytes(b"B")
            (source / "a.tex").write_bytes(b"a")
            specs = [{"version": "v1", "source_status": "ok"}]

            # Linux Path order compares path components case-sensitively.
            self.assertEqual(
                _compute_source_fingerprint(paper, specs),
                "9b286658f1847c21c9de2fc3",
            )

    def test_selective_reprocessing_skips_unaffected_and_reparses_targeted(self) -> None:
        """Prove that selective reprocessing skips papers outside the list and reparses affected papers."""
        import argparse
        import hashlib
        import json
        from unittest.mock import patch
        from src.m2 import run_m2
        from src.m2.run_m2 import process_paper

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            raw_corpus = tmp_path / "raw"
            out_corpus = tmp_path / "out"
            raw_corpus.mkdir(parents=True)
            out_corpus.mkdir(parents=True)

            # Paper 1: 2606.16216 (colon in title, AAP04)
            p1_dir = raw_corpus / "2606-16216"
            v1_dir = p1_dir / "sources" / "v1"
            v1_dir.mkdir(parents=True)
            (p1_dir / "metadata.json").write_text(
                json.dumps({"arxiv_id": "2606.16216", "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            tex_content_1 = (
                r"\documentclass{article}" "\n"
                r"\begin{document}" "\n"
                r"Test paper 1 citing \cite{AAP04}." "\n"
                r"\begin{thebibliography}{1}" "\n"
                r"\bibitem{AAP04} Al-Qassem, H., Al-Salman, A., Pan, Y.: Singular integrals associated to homogeneous mappings with rough kernels. Hokkaido Math. J. \textbf{33}, 551--569 (2004)" "\n"
                r"\end{thebibliography}" "\n"
                r"\end{document}"
            )
            (v1_dir / "main.tex").write_text(tex_content_1, encoding="utf-8")

            # Paper 2: 2606.99999 (unaffected paper)
            p2_dir = raw_corpus / "2606-99999"
            v2_dir = p2_dir / "sources" / "v1"
            v2_dir.mkdir(parents=True)
            (p2_dir / "metadata.json").write_text(
                json.dumps({"arxiv_id": "2606.99999", "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            tex_content_2 = (
                r"\documentclass{article}" "\n"
                r"\begin{document}" "\n"
                r"Test paper 2 citing \cite{standard}." "\n"
                r"\begin{thebibliography}{1}" "\n"
                r"\bibitem{standard} J. Doe, A Standard Title, Journal of Tests 1 (2020)." "\n"
                r"\end{thebibliography}" "\n"
                r"\end{document}"
            )
            (v2_dir / "main.tex").write_text(tex_content_2, encoding="utf-8")

            # 1. Initial baseline run for both papers
            res1 = process_paper(str(p1_dir), str(out_corpus), force=True)
            res2 = process_paper(str(p2_dir), str(out_corpus), force=True)
            self.assertEqual(res1["status"], "ok")
            self.assertEqual(res2["status"], "ok")

            out_p1_dir = out_corpus / "2606-16216"
            out_p2_dir = out_corpus / "2606-99999"
            self.assertTrue((out_p1_dir / "_SUCCESS").is_file())
            self.assertTrue((out_p2_dir / "_SUCCESS").is_file())

            p1_bibtex_hash_before = hashlib.sha256((out_p1_dir / "bibtex.jsonl").read_bytes()).hexdigest()
            p2_bibtex_hash_before = hashlib.sha256((out_p2_dir / "bibtex.jsonl").read_bytes()).hexdigest()
            raw_p1_hash_before = hashlib.sha256((v1_dir / "main.tex").read_bytes()).hexdigest()
            raw_p2_hash_before = hashlib.sha256((v2_dir / "main.tex").read_bytes()).hexdigest()

            # 2. Run selective reprocessing for only 2606.16216
            args = argparse.Namespace(
                input=str(raw_corpus),
                output=str(out_corpus),
                workers=1,
                limit=None,
                force=False,
                reprocess_papers=["2606.16216"],
                parquet=False,
                recovery=None,
                export_mode="handoff",
                archive=None,
                inventory=False,
            )
            results = {}
            original_process = run_m2.process_paper

            def record_process(*call_args, **call_kwargs):
                result = original_process(*call_args, **call_kwargs)
                results[result["arxiv_id"]] = result["status"]
                return result

            with patch.object(run_m2, "process_paper", side_effect=record_process):
                exit_code = run_m2.run(args)
            self.assertEqual(exit_code, 0)
            self.assertEqual(results, {"2606-16216": "ok", "2606-99999": "skipped"})

            # 3. Verify Paper 2 was SKIPPED and completely untouched
            p2_bibtex_hash_after = hashlib.sha256((out_p2_dir / "bibtex.jsonl").read_bytes()).hexdigest()
            self.assertEqual(p2_bibtex_hash_before, p2_bibtex_hash_after)

            # 4. Verify Paper 1 was REPROCESSED with patched bib.py
            p1_bibtex_hash_after = hashlib.sha256((out_p1_dir / "bibtex.jsonl").read_bytes()).hexdigest()
            self.assertEqual(p1_bibtex_hash_before, p1_bibtex_hash_after)

            reparsed_p1_rows = [json.loads(line) for line in (out_p1_dir / "bibtex.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(len(reparsed_p1_rows), 1)
            self.assertEqual(reparsed_p1_rows[0]["title"], "Singular integrals associated to homogeneous mappings with rough kernels")
            self.assertEqual(reparsed_p1_rows[0]["authors"], ["H. Al-Qassem", "A. Al-Salman", "Y. Pan"])

            # 5. Verify raw input corpus is completely unchanged (read-only snapshot)
            self.assertEqual(hashlib.sha256((v1_dir / "main.tex").read_bytes()).hexdigest(), raw_p1_hash_before)
            self.assertEqual(hashlib.sha256((v2_dir / "main.tex").read_bytes()).hexdigest(), raw_p2_hash_before)

            args.reprocess_papers = ["2606.00000"]
            with self.assertRaisesRegex(ValueError, "reprocess.*not found"):
                run_m2.run(args)
            args.reprocess_papers = ["2606.99999"]
            args.limit = 1
            with self.assertRaisesRegex(ValueError, "reprocess.*excluded"):
                run_m2.run(args)
            args.limit = None
            bad_json = tmp_path / "bad.json"
            bad_json.write_text("{broken", encoding="utf-8")
            args.reprocess_papers = str(bad_json)
            with self.assertRaises(ValueError):
                run_m2.run(args)


if __name__ == "__main__":
    unittest.main()
