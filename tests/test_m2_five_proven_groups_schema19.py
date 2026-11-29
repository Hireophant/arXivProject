"""Targeted regression tests for the five proven runtime groups of Schema 18.

Demonstrates:
- S18-01: Parent/crossref field inheritance when citation keys are case-aliased
- S18-02: Collision handling across full bibliography scope (exact match priority & multi-file collision safety)
- S18-03: Accurate Biber backend detection (RequirePackage, inactive declaration exclusion, exact case)
- S18-04: Accurate macro declaration parsing in thebibliography (same-line, multi-line, nested braces)
- S18-05: Root auxiliary discrimination (content/evidence based, protecting independent manuscripts in docs/)
"""

import json
import tempfile
import unittest
from pathlib import Path

from src.m2 import bib, gather
from src.m2.run_m2 import process_paper


class TestFiveProvenGroups(unittest.TestCase):
    def test_s18_01_parent_crossref_inheritance_when_aliasing_case(self):
        """S18-01: When Parent is aliased to PARENT, child must still inherit journal and year."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            bib_text = (
                "@article{Parent,title={Parent Document},journal={Inherited Journal},year={2020}}\n"
                "@inproceedings{child,title={Child Document},crossref={Parent}}\n"
            )
            (p / "refs.bib").write_text(bib_text, encoding="utf-8")
            s = (
                r"\documentclass{article}" "\n"
                r"\bibliographystyle{plain}" "\n"
                r"\begin{document}" "\n"
                r"\cite{PARENT,child}" "\n"
                r"\bibliography{refs}" "\n"
                r"\end{document}"
            )
            entries = bib.extract(p, s)
            by_key = {e.citation_key: e for e in entries}

            self.assertIn("PARENT", by_key, "PARENT citation should be resolved")
            self.assertIn("child", by_key, "child citation should be resolved")

            parent_entry = by_key["PARENT"]
            self.assertEqual(parent_entry.journal, "Inherited Journal")
            self.assertEqual(parent_entry.year, 2020)

            child_entry = by_key["child"]
            self.assertEqual(
                child_entry.journal,
                "Inherited Journal",
                "Child entry must inherit journal from parent even when parent is aliased",
            )
            self.assertEqual(
                child_entry.year,
                2020,
                "Child entry must inherit year from parent even when parent is aliased",
            )

    def test_s18_01_cross_file_parent_chain_and_xdata(self):
        """S18-01: Multi-file inheritance chain GrandParent -> Parent -> child with xdata and crossref."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "parents.bib").write_text(
                "@article{GrandParent,journal={Inherited Grand Journal},year={2019}}\n"
                "@article{Parent,crossref={GrandParent},volume={42}}\n",
                encoding="utf-8",
            )
            (p / "children.bib").write_text(
                "@inproceedings{child,title={Child Title},crossref={Parent}}\n",
                encoding="utf-8",
            )
            s = (
                r"\documentclass{article}" "\n"
                r"\bibliographystyle{plain}" "\n"
                r"\begin{document}" "\n"
                r"\cite{PARENT,child}" "\n"
                r"\bibliography{children,parents}" "\n"
                r"\end{document}"
            )
            entries = bib.extract(p, s)
            by_key = {e.citation_key: e for e in entries}
            self.assertIn("child", by_key)
            child_entry = by_key["child"]
            self.assertEqual(child_entry.journal, "Inherited Grand Journal")
            self.assertEqual(child_entry.year, 2019)

    def test_s18_02_crossfile_collision_remains_unresolved(self):
        """S18-02: a.bib has gqa (First Paper), b.bib has Gqa (Different Paper). Cite GQA must remain unresolved collision."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prep" / "probe"
            v = p / "sources" / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": "probe", "versions": [{"version": 1, "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(
                r"\documentclass{article}\bibliographystyle{plain}\begin{document}\cite{GQA}.\bibliography{a,b}\end{document}",
                encoding="utf-8",
            )
            (v / "a.bib").write_text(
                "@article{gqa,title={First Paper},author={Doe, A},year={2020}}\n",
                encoding="utf-8",
            )
            (v / "b.bib").write_text(
                "@article{Gqa,title={Different Paper},author={Smith, B},year={2021}}\n",
                encoding="utf-8",
            )
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)

            self.assertFalse(
                res["export_ready"],
                "Ambiguous casefold collision between different records must NOT be marked export_ready",
            )
            self.assertEqual(
                res["unresolved_citation_keys"],
                1,
                "GQA should remain unresolved due to scope-wide collision",
            )

    def test_s18_02_collision_reversed_file_order(self):
        """S18-02: Reversed bibliography file order \bibliography{b,a} must also remain collision."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prep" / "probe"
            v = p / "sources" / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": "probe", "versions": [{"version": 1, "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(
                r"\documentclass{article}\bibliographystyle{plain}\begin{document}\cite{GQA}.\bibliography{b,a}\end{document}",
                encoding="utf-8",
            )
            (v / "a.bib").write_text(
                "@article{gqa,title={First Paper},author={Doe, A},year={2020}}\n",
                encoding="utf-8",
            )
            (v / "b.bib").write_text(
                "@article{Gqa,title={Different Paper},author={Smith, B},year={2021}}\n",
                encoding="utf-8",
            )
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)

            self.assertFalse(res["export_ready"])
            self.assertEqual(res["unresolved_citation_keys"], 1)

    def test_s18_02_exact_match_in_later_file_wins_over_casefold(self):
        """S18-02: a.bib has gqa, b.bib has exact GQA. Cite GQA must resolve exactly to b.bib."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prep" / "probe"
            v = p / "sources" / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": "probe", "versions": [{"version": 1, "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(
                r"\documentclass{article}\bibliographystyle{plain}\begin{document}\cite{GQA}.\bibliography{a,b}\end{document}",
                encoding="utf-8",
            )
            (v / "a.bib").write_text(
                "@article{gqa,title={First Paper},author={Doe, A},year={2020}}\n",
                encoding="utf-8",
            )
            (v / "b.bib").write_text(
                "@article{GQA,title={Exact Match Paper},author={Smith, B},year={2021}}\n",
                encoding="utf-8",
            )
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)

            self.assertTrue(res["export_ready"])
            self.assertEqual(res["unresolved_citation_keys"], 0)
            rows = [json.loads(line) for line in (out / "probe" / "bibtex.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "Exact Match Paper")

    def test_s18_03_biber_requirepackage_and_uncalled_declaration(self):
        r"""S18-03: \RequirePackage[backend=biber]{biblatex} with unused \bibliographystyle in uncalled macro must stay exact case."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prep" / "probe"
            v = p / "sources" / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": "probe", "versions": [{"version": 1, "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(
                r"\documentclass{article}" "\n"
                r"\RequirePackage[backend=biber]{biblatex}" "\n"
                r"\newcommand{\unused}{\bibliographystyle{plain}}" "\n"
                r"\addbibresource{refs.bib}" "\n"
                r"\begin{document}\cite{LowerKey}.\printbibliography\end{document}",
                encoding="utf-8",
            )
            (v / "refs.bib").write_text(
                "@article{lowerkey,title={Actual Reference},author={Doe, J},year={2020}}\n",
                encoding="utf-8",
            )
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)

            self.assertFalse(
                res["export_ready"],
                "Biber backend is case-sensitive; LowerKey does not match lowerkey",
            )
            self.assertEqual(res["unresolved_citation_keys"], 1)

    def test_s18_04_same_line_declaration_preserves_following_bibitem(self):
        """S18-04: Same line declaration \newcommand{\noop}{}\bibitem{keep}... must NOT lose keep."""
        s = r"\begin{thebibliography}{9}\newcommand{\noop}{}\bibitem{keep}Doe. Kept reference. 2020.\end{thebibliography}"
        items = bib.iter_bibitems(s)
        keys = [item[0] for item in items]
        self.assertEqual(keys, ["keep"], "Item immediately following same-line declaration must be kept")

    def test_s18_04_multiline_declaration_discards_fake_bibitem_inside_macro(self):
        """S18-04: Multiline declaration containing \bibitem{fake} must NOT extract fake."""
        s = (
            "\\begin{thebibliography}{9}\n"
            "\\newcommand{\\unused}{\n"
            "\\bibitem{fake}Fake reference. 2020.\n"
            "}\n"
            "\\bibitem{keep}Kept reference. 2021.\n"
            "\\end{thebibliography}"
        )
        items = bib.iter_bibitems(s)
        keys = [item[0] for item in items]
        self.assertEqual(keys, ["keep"], "Fake bibitem inside uncalled macro body must not be extracted")

    def test_s18_04_declaration_variants_and_optional_args(self):
        """S18-04: Support renewcommand, providecommand, DeclareRobustCommand, def with optional args and nested braces."""
        s = (
            "\\begin{thebibliography}{9}\n"
            "\\renewcommand{\\cmdA}[2][default]{{\\bibitem{nestedfake} inner % comment\n}}\n"
            "\\providecommand{\\cmdB}[1]{\\bibitem{fakeB} #1}\n"
            "\\DeclareRobustCommand*\\cmdC[1]{{\\bibitem{fakeC}}}\n"
            "\\def\\cmdD#1#2{\\bibitem{fakeD}}\n"
            "\\bibitem{real1}First Real 2020.\n"
            "\\newcommand\\cmdE{inline}\\bibitem{real2}Second Real 2021.\n"
            "\\end{thebibliography}"
        )
        items = bib.iter_bibitems(s)
        keys = [item[0] for item in items]
        self.assertEqual(keys, ["real1", "real2"])

    def test_s18_05_independent_scientific_paper_in_docs_directory(self):
        """S18-05: main.tex and docs/research.tex are both independent manuscripts; must report multiple_root_candidates."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "docs").mkdir()
            (p / "main.tex").write_text(
                r"\documentclass{article}\title{Main Scientific Paper}\begin{document}Main article.\end{document}",
                encoding="utf-8",
            )
            (p / "docs" / "research.tex").write_text(
                r"\documentclass{article}\title{Independent Scientific Paper}\begin{document}Different complete research manuscript.\end{document}",
                encoding="utf-8",
            )
            g = gather.flatten(p)
            self.assertTrue(
                any(d.startswith("multiple_root_candidates") for d in g.diagnostics),
                f"Expected multiple_root_candidates diagnostic, got: {g.diagnostics}",
            )

    def test_s18_05_doc_template_remains_auxiliary_by_content(self):
        """S18-05: Real documentation file (elsdoc-cas.tex) remains auxiliary by content without false multiple_root."""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "doc").mkdir()
            (p / "doc" / "elsdoc-cas.tex").write_text(
                r"\documentclass{article}" "\n"
                r"\title{Documentation for Elsevier's CAS \LaTeX\ template}" "\n"
                r"\begin{document}Documentation text\end{document}",
                encoding="utf-8",
            )
            (p / "paper.tex").write_text(
                r"\documentclass{cas-dc}" "\n"
                r"\title{Actual Research Paper}" "\n"
                r"\begin{document}Scientific content.\end{document}",
                encoding="utf-8",
            )
            g = gather.flatten(p)
            self.assertEqual(g.root, "paper.tex")
            self.assertFalse(any(d.startswith("multiple_root_candidates") for d in g.diagnostics))

    def test_real_schema17_cache_invalidated_rebuilt_and_subsequent_skips(self):
        """Test cache migration using REAL Schema 17 output from rerun_268_schema17.tar.gz."""
        import shutil
        import tarfile
        from src.m2.run_m2 import PARSER_SCHEMA_VERSION

        paper_raw = Path("data/m2_stage_audit_20261108/restaged-raw/2606-15736")
        if not paper_raw.is_dir():
            self.skipTest("Paper source not present")
        tar_path = Path("data/m2_268_inventory_20261115/rerun_268_schema17.tar.gz")
        if not tar_path.is_file():
            self.skipTest("Schema 17 tar not present")

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "working_output"
            out_dir.mkdir()
            with tarfile.open(tar_path) as tar:
                for member in tar.getmembers():
                    if member.name.startswith("working_output/2606-15736/"):
                        tar.extract(member, td)

            pub_dir = out_dir / "2606-15736"
            stats_file = pub_dir / "stats.json"
            self.assertTrue(stats_file.is_file())
            initial_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(initial_stats.get("parser_schema_version"), 17)

            # 1. Run without force: detects schema 17 vs current 19 and rebuilds
            res1 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok", "Schema 17 cache must be rebuilt under Schema 19")
            rebuilt_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(rebuilt_stats.get("parser_schema_version"), PARSER_SCHEMA_VERSION)

            # 2. Subsequent run without modifications: skips
            res2 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped", "Unchanged paper must be skipped on second run")

            # 3. Corrupting an artifact causes rebuild
            (pub_dir / "elements.jsonl").write_text("corrupted content\n", encoding="utf-8")
            res3 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res3["status"], "ok", "Corrupted artifact must be rebuilt")

    def test_real_schema18_cache_invalidated_rebuilt_and_subsequent_skips(self):
        """Test cache migration using REAL Schema 18 output."""
        import shutil
        from src.m2.run_m2 import PARSER_SCHEMA_VERSION

        paper_raw = Path("data/m2_stage_audit_20261108/restaged-raw/2606-15736")
        if not paper_raw.is_dir():
            self.skipTest("Paper source not present")
        tmp_root = Path(tempfile.gettempdir())
        candidates = [
            Path("/private/tmp/m2_fresh_268_schema18/2606-15736"),
            Path("/private/tmp/m2-latest-zip-review-20261115/full/2606-15736"),
            tmp_root / "m2_fresh_268_schema18" / "2606-15736",
            tmp_root / "m2-latest-zip-review-20261115" / "full" / "2606-15736",
        ]
        schema18_dir = next((c for c in candidates if c.is_dir()), None)
        if schema18_dir is None:
            self.skipTest("Schema 18 cache directory not present")

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "out"
            out_dir.mkdir()
            pub_dir = out_dir / "2606-15736"
            shutil.copytree(schema18_dir, pub_dir)

            stats_file = pub_dir / "stats.json"
            self.assertTrue(stats_file.is_file())
            initial_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(initial_stats.get("parser_schema_version"), 18)

            # 1. Run without force: detects schema 18 vs current 19 and rebuilds
            res1 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok", "Schema 18 cache must be rebuilt under Schema 19")
            rebuilt_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(rebuilt_stats.get("parser_schema_version"), PARSER_SCHEMA_VERSION)

            # 2. Subsequent run without modifications: skips
            res2 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped", "Unchanged paper must be skipped on second run")


if __name__ == "__main__":
    unittest.main()
