import json
import tempfile
import unittest
from pathlib import Path

from src.m2.gather import _choose_root, _list_tex_files, flatten, TEX_SUFFIXES
from src.m2.bib import extract, select_entries, _find_entry_in_text, parse_bibitems, iter_bibitems
from src.m2.macros import expand_equation_macros
from src.m2.run_m2 import process_paper, PARSER_SCHEMA_VERSION, _compute_source_fingerprint


class TestR26801BibTeXCaseMatching(unittest.TestCase):
    """R268-01: Match citation keys according to actual backend semantics."""

    def test_exact_match_preferred(self):
        bib_text = (
            "@article{GQA, title={Exact Key}, author={Author, A}, year={2020}}\n"
            "@article{gqa, title={Lower Key}, author={Author, B}, year={2021}}\n"
        )
        # Exact GQA matches GQA, exact gqa matches gqa
        res_upper = select_entries(bib_text, {"GQA"})
        self.assertIn("Exact Key", res_upper)
        self.assertNotIn("Lower Key", res_upper)

        res_lower = select_entries(bib_text, {"gqa"})
        self.assertIn("Lower Key", res_lower)
        self.assertNotIn("Exact Key", res_lower)

    def test_unique_case_insensitive_bibtex_matching(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            bib_path = vdir / "refs.bib"
            bib_path.write_text(
                "@article{gqa, title={General Question Answering}, author={Hudson, D. and Manning, C.}, year={2019}}\n"
            )
            tex_content = (
                r"\documentclass{article}" "\n"
                r"\bibliographystyle{plain}" "\n"
                r"\begin{document}" "\n"
                r"We cite \cite{GQA}." "\n"
                r"\bibliography{refs}" "\n"
                r"\end{document}"
            )
            entries = extract(vdir, tex_content)
            self.assertEqual(len(entries), 1)
            # The entry citation_key must match the cited spelling
            self.assertEqual(entries[0].citation_key, "GQA")
            self.assertEqual(entries[0].title, "General Question Answering")

    def test_collision_in_bib_prevents_case_mapping(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            bib_path = vdir / "refs.bib"
            bib_path.write_text(
                "@article{gqa, title={Title 1}, author={A, B}, year={2019}}\n"
                "@article{Gqa, title={Title 2}, author={C, D}, year={2020}}\n"
            )
            tex_content = (
                r"\documentclass{article}" "\n"
                r"\bibliographystyle{plain}" "\n"
                r"\begin{document}" "\n"
                r"We cite \cite{GQA}." "\n"
                r"\bibliography{refs}" "\n"
                r"\end{document}"
            )
            # Collision: two candidates for GQA, cannot resolve unambiguously
            entries = extract(vdir, tex_content)
            # Should not map to either, because of collision
            matched_keys = {e.citation_key for e in entries}
            self.assertNotIn("GQA", matched_keys)

    def test_competing_citation_spellings_prevent_mapping(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            bib_path = vdir / "refs.bib"
            bib_path.write_text(
                "@article{gqa, title={Title 1}, author={A, B}, year={2019}}\n"
            )
            tex_content = (
                r"\documentclass{article}" "\n"
                r"\bibliographystyle{plain}" "\n"
                r"\begin{document}" "\n"
                r"We cite \cite{GQA} and \cite{Gqa}." "\n"
                r"\bibliography{refs}" "\n"
                r"\end{document}"
            )
            entries = extract(vdir, tex_content)
            matched_keys = {e.citation_key for e in entries}
            self.assertNotIn("GQA", matched_keys)
            self.assertNotIn("Gqa", matched_keys)

    def test_biber_backend_does_not_casefold(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            bib_path = vdir / "refs.bib"
            bib_path.write_text(
                "@article{lowerkey, title={Title}, author={Author, A}, year={2020}}\n"
            )
            # biblatex with backend=biber (or default biber) does NOT casefold
            tex_content = (
                r"\documentclass{article}" "\n"
                r"\usepackage[backend=biber]{biblatex}" "\n"
                r"\addbibresource{refs.bib}" "\n"
                r"\begin{document}" "\n"
                r"We cite \cite{LowerKey}." "\n"
                r"\printbibliography" "\n"
                r"\end{document}"
            )
            entries = extract(vdir, tex_content)
            self.assertEqual(len(entries), 0)

    def test_bibtex8_backend_case_matches(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            bib_path = vdir / "refs.bib"
            bib_path.write_text(
                "@article{lowerkey, title={Title}, author={Author, A}, year={2020}}\n"
            )
            tex_content = (
                r"\documentclass{article}" "\n"
                r"\usepackage[backend=bibtex8]{biblatex}" "\n"
                r"\bibliography{refs}" "\n"
                r"\begin{document}" "\n"
                r"We cite \cite{LowerKey}." "\n"
                r"\printbibliography" "\n"
                r"\end{document}"
            )
            entries = extract(vdir, tex_content)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].citation_key, "LowerKey")

    def test_nocite_all_with_case_mismatch(self):
        # Like 2606-17008: \nocite{*} with Howell_2000_Handbook cited and howell_2000_handbook in bib
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            bib_path = vdir / "refs.bib"
            bib_path.write_text(
                "@article{howell_2000_handbook, title={Handbook}, author={Howell, J.}, year={2000}}\n"
            )
            tex_content = (
                r"\documentclass{article}" "\n"
                r"\bibliographystyle{ComBAO}" "\n"
                r"\begin{document}" "\n"
                r"Text citing \cite{Howell_2000_Handbook}." "\n"
                r"\nocite{*}" "\n"
                r"\bibliography{refs}" "\n"
                r"\end{document}"
            )
            entries = extract(vdir, tex_content)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].citation_key, "Howell_2000_Handbook")


class TestR2680203BibliographyMacroExpansion(unittest.TestCase):
    """R268-02 & R268-03: Bibliography macro aliases and wrappers."""

    def test_macro_alias_and_mbibitem_expansion(self):
        source = (
            r"\newcommand{\nc}{\newcommand}" "\n"
            r"\nc{\mbibitem}[1]{\bibitem{#1}}" "\n"
            r"\begin{document}" "\n"
            r"Some body text." "\n"
            r"\begin{thebibliography}{99}" "\n"
            r"\mbibitem{BCD11} H. Bahouri et al., Fourier analysis, Springer, 2011." "\n"
            r"\mbibitem{BT82} R. Bott and L. W. Tu, Differential forms, Springer, 1982." "\n"
            r"\end{thebibliography}" "\n"
            r"\end{document}"
        )
        expanded, diags = expand_equation_macros(source)
        # Declaration must not produce \bibitem{#1}
        self.assertNotIn(r"\bibitem{#1}", expanded)
        # Calls must be expanded to \bibitem
        self.assertIn(r"\bibitem{BCD11}", expanded)
        self.assertIn(r"\bibitem{BT82}", expanded)

        # iter_bibitems must find exactly 2 items, and no #1
        items = iter_bibitems(expanded)
        keys = [k for k, l, b in items]
        self.assertEqual(keys, ["BCD11", "BT82"])
        self.assertNotIn("#1", keys)

    def test_bibitem_declaration_never_extracted_as_reference(self):
        source = (
            r"\documentclass{article}" "\n"
            r"\newcommand{\nc}{\newcommand}" "\n"
            r"\nc{\mbibitem}[1]{\bibitem{#1}}" "\n"
            r"\begin{document}" "\n"
            r"Article body here." "\n"
            r"\begin{thebibliography}{9}" "\n"
            r"\bibitem{RealKey} Real Author, Real Title, 2022." "\n"
            r"\end{thebibliography}" "\n"
            r"\end{document}"
        )
        entries = parse_bibitems(source)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].citation_key, "RealKey")
        self.assertNotIn("#1", [e.citation_key for e in entries])


class TestR26804RootAuxiliaryDistinction(unittest.TestCase):
    """R268-04: Distinguish manuscript from standalone figures, doc, and templates."""

    def test_standalone_figure_does_not_compete_with_main(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            (vdir / "figs").mkdir()
            fig = vdir / "figs/diagram.tex"
            fig.write_text(r"\documentclass[tikz,border=2pt]{standalone}\begin{document}\begin{tikzpicture}\draw(0,0)--(1,1);\end{tikzpicture}\end{document}")
            main = vdir / "main.tex"
            main.write_text(r"\documentclass{article}\begin{document}Main manuscript body text.\end{document}")

            texs = _list_tex_files(vdir)
            root, cands, diags = _choose_root(vdir, texs, {})
            self.assertEqual(root, main)
            self.assertFalse(any(d.startswith("multiple_root_candidates") for d in diags))

    def test_standalone_alone_is_not_dropped(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            fig = vdir / "diagram.tex"
            fig.write_text(r"\documentclass[tikz]{standalone}\begin{document}\begin{tikzpicture}\draw(0,0)--(1,1);\end{tikzpicture}\end{document}")

            texs = _list_tex_files(vdir)
            root, cands, diags = _choose_root(vdir, texs, {})
            self.assertEqual(root, fig)

    def test_documentation_file_does_not_compete(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            (vdir / "doc").mkdir()
            doc = vdir / "doc/elsdoc-cas.tex"
            doc.write_text(
                r"\documentclass{article}" "\n"
                r"\title{Documentation for Elsevier's CAS \LaTeX\ template}" "\n"
                r"\begin{document}Documentation text\end{document}"
            )
            main = vdir / "paper.tex"
            main.write_text(
                r"\documentclass{cas-dc}" "\n"
                r"\title{Actual Research Paper}" "\n"
                r"\begin{document}Scientific content.\end{document}"
            )
            texs = _list_tex_files(vdir)
            root, cands, diags = _choose_root(vdir, texs, {})
            self.assertEqual(root, main)
            self.assertFalse(any(d.startswith("multiple_root_candidates") for d in diags))

    def test_real_manuscript_named_paper_template_is_protected(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            tmpl = vdir / "paper_template.tex"
            tmpl.write_text(
                r"\documentclass[conference]{IEEEconf}" "\n"
                r"\title{A Fast and Robust Algorithm for Control Systems}" "\n"
                r"\begin{document}Main paper content.\end{document}"
            )
            texs = _list_tex_files(vdir)
            root, cands, diags = _choose_root(vdir, texs, {})
            self.assertEqual(root, tmpl)

    def test_two_different_manuscripts_remain_ambiguous(self):
        # Like 2606-16120: main.tex and link_floer_setting.tex
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            main = vdir / "main.tex"
            main.write_text(r"\documentclass{amsart}\begin{document}Main paper.\end{document}")
            other = vdir / "link_floer_setting.tex"
            other.write_text(r"\documentclass{amsart}\begin{document}Different setting paper.\end{document}")
            texs = _list_tex_files(vdir)
            root, cands, diags = _choose_root(vdir, texs, {})
            self.assertTrue(any(d.startswith("multiple_root_candidates") for d in diags))


class TestR26805IdenticalRoots(unittest.TestCase):
    """R268-05: Merge identical root candidates with identical expanded sha256 and bib scope."""

    def test_identical_root_candidates_merged_for_gate(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            (vdir / "subdir").mkdir()
            main1 = vdir / "main.tex"
            main1.write_text(r"\documentclass{article}\begin{document}Identical text across roots.\end{document}")
            main2 = vdir / "subdir/main.tex"
            main2.write_text(r"\documentclass{article}\begin{document}Identical text across roots.\end{document}")

            texs = _list_tex_files(vdir)
            root, cands, diags = _choose_root(vdir, texs, {})
            self.assertIsNotNone(root)
            self.assertEqual(root, main1)
            # Gate decision must not report multiple_root_candidates for identical compilation paths
            self.assertFalse(any(d.startswith("multiple_root_candidates") for d in diags))

    def test_different_roots_not_merged(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            main1 = vdir / "main.tex"
            main1.write_text(r"\documentclass{article}\begin{document}Text version A.\end{document}")
            main2 = vdir / "draft.tex"
            main2.write_text(r"\documentclass{article}\begin{document}Text version B.\end{document}")

            texs = _list_tex_files(vdir)
            root, cands, diags = _choose_root(vdir, texs, {})
            self.assertTrue(any(d.startswith("multiple_root_candidates") for d in diags))


class TestR26806MissingIncFile(unittest.TestCase):
    """R268-06: Log missing .inc files in missing_files."""

    def test_missing_inc_file_recorded_in_missing_files(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            vdir = Path(td)
            main = vdir / "main.tex"
            main.write_text(r"\documentclass{article}\input{body.inc}\begin{document}\end{document}")

            result = flatten(vdir)
            self.assertIn("body.inc", result.missing_files)
            self.assertTrue(any("missing_include: body.inc" in d for d in result.diagnostics))

    def test_cache_invalidation_when_file_changes(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            pdir = Path(td) / "paper"
            pdir.mkdir()
            v1 = pdir / "v1"
            v1.mkdir()
            (v1 / "main.tex").write_text(r"\documentclass{article}\begin{document}Hello\end{document}")
            specs = [{"version": 1, "source_status": "tex"}]

            fp1 = _compute_source_fingerprint(pdir, specs)
            # Add an extra file (e.g. .inc or other data file)
            (v1 / "extra.inc").write_text("some extra data")
            fp2 = _compute_source_fingerprint(pdir, specs)
            self.assertNotEqual(fp1, fp2)


class TestCacheMigrationSchema17ToCurrent(unittest.TestCase):
    """Verify that a Schema 17 cache is invalidated and rebuilt under Schema 18."""

    def test_schema17_cache_invalidated_to_schema18(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            td_path = Path(td)
            pdir = td_path / "paper_test"
            pdir.mkdir()
            (pdir / "metadata.json").write_text(json.dumps({
                "arxiv_id": "9999.99999",
                "specs": [{"version": 1, "source_status": "tex"}]
            }))
            v1 = pdir / "v1"
            v1.mkdir()
            (v1 / "main.tex").write_text(r"\documentclass{article}\begin{document}Hello world\end{document}")

            out_dir = td_path / "out"
            res1 = process_paper(str(pdir), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok")
            pub_dir = out_dir / "9999-99999"
            stats_path = pub_dir / "stats.json"
            stats = json.loads(stats_path.read_text())
            self.assertEqual(stats.get("parser_schema_version"), 18)

            # Downgrade stats to schema 17
            stats["parser_schema_version"] = 17
            stats_path.write_text(json.dumps(stats))

            # Running without force should detect schema mismatch and rebuild
            res2 = process_paper(str(pdir), str(out_dir), force=False)
            self.assertEqual(res2["status"], "ok")
            stats_after = json.loads(stats_path.read_text())
            self.assertEqual(stats_after.get("parser_schema_version"), 18)

            # Subsequent run without changes should skip
            res3 = process_paper(str(pdir), str(out_dir), force=False)
            self.assertEqual(res3["status"], "skipped")


class TestReviewFixesSchema18(unittest.TestCase):
    """Regression tests for S18-01 through S18-05 from independent review."""

    def test_s18_01_case_parent_crossref_inheritance(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            p = Path(td)
            (p / "refs.bib").write_text(
                "@article{Parent,title={Parent},journal={Inherited Journal},year={2020}}\n"
                "@inproceedings{child,title={Child},crossref={Parent}}"
            )
            s = r"\documentclass{article}\bibliographystyle{plain}\begin{document}\cite{PARENT,child}\bibliography{refs}\end{document}"
            entries = extract(p, s)
            by_k = {e.citation_key: e for e in entries}
            self.assertIn("PARENT", by_k)
            self.assertIn("child", by_k)
            self.assertEqual(by_k["PARENT"].journal, "Inherited Journal")
            self.assertEqual(by_k["child"].journal, "Inherited Journal")
            self.assertEqual(by_k["child"].year, 2020)

    def test_s18_02_crossfile_collision_prevents_aliasing(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            p = Path(td) / "paper"
            v = p / "sources/v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(json.dumps({"arxiv_id": "test.probe", "specs": [{"version": 1, "source_status": "ok"}]}))
            (v / "main.tex").write_text(r"\documentclass{article}\bibliographystyle{plain}\begin{document}\cite{GQA}.\bibliography{a,b}\end{document}")
            (v / "a.bib").write_text("@article{gqa,title={First Paper},author={Doe, A},year={2020}}")
            (v / "b.bib").write_text("@article{Gqa,title={Different Paper},author={Smith, B},year={2021}}")
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)
            self.assertFalse(res["export_ready"])
            self.assertEqual(res["unresolved_citation_keys"], 1)

    def test_s18_03_biber_requirepackage_backend_exact(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            p = Path(td) / "paper"
            v = p / "sources/v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(json.dumps({"arxiv_id": "test.biber", "specs": [{"version": 1, "source_status": "ok"}]}))
            (v / "main.tex").write_text(
                r"\documentclass{article}\RequirePackage[backend=biber]{biblatex}\newcommand{\unused}{\bibliographystyle{plain}}\addbibresource{refs.bib}\begin{document}\cite{LowerKey}.\printbibliography\end{document}"
            )
            (v / "refs.bib").write_text("@article{lowerkey,title={Actual Reference},author={Doe, J},year={2020}}")
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)
            self.assertFalse(res["export_ready"])
            self.assertEqual(res["unresolved_citation_keys"], 1)

    def test_s18_04_balanced_macro_masking_same_line_and_multiline(self):
        sA = r"\begin{thebibliography}{9}\newcommand{\noop}{}\bibitem{keep}Doe. Kept reference. 2020.\end{thebibliography}"
        keysA = [x[0] for x in iter_bibitems(sA)]
        self.assertEqual(keysA, ["keep"])

        sB = "\\begin{thebibliography}{9}\n\\newcommand{\\unused}{\n\\bibitem{fake}Fake reference. 2020.\n}\n\\bibitem{keep}Kept reference. 2021.\n\\end{thebibliography}"
        keysB = [x[0] for x in iter_bibitems(sB)]
        self.assertEqual(keysB, ["keep"])

    def test_s18_05_independent_paper_in_docs_not_dropped(self):
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            p = Path(td)
            (p / "docs").mkdir()
            (p / "main.tex").write_text(r"\documentclass{article}\title{Main Scientific Paper}\begin{document}Main article.\end{document}")
            (p / "docs/research.tex").write_text(r"\documentclass{article}\title{Independent Scientific Paper}\begin{document}Different complete research manuscript.\end{document}")
            g = flatten(p)
            self.assertIn("docs/research.tex", g.root_candidates)
            self.assertTrue(any("multiple_root_candidates:" in d for d in g.diagnostics))


if __name__ == "__main__":
    unittest.main()
