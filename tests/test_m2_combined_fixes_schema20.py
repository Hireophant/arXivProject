import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.m2 import bib, gather
from src.m2.run_m2 import PARSER_SCHEMA_VERSION, process_paper

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = REPO_ROOT / "data" / "m2_stage_audit_20261108" / "restaged-raw"


class TestB1BiberCrossrefCaseSensitivity(unittest.TestCase):
    """B1 / S19-01: Biber must not inherit metadata from wrong-case crossref."""

    def test_biber_wrong_case_crossref_not_inherited(self) -> None:
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            p = Path(td)
            bib_content = (
                "@article{Parent,title={Parent},journal={Parent Journal},year={2020}}\n"
                "@inproceedings{child,title={Child},crossref={parent}}\n"
            )
            (p / "refs.bib").write_text(bib_content)
            tex_content = (
                r"\documentclass{article}"
                r"\usepackage[backend=biber]{biblatex}"
                r"\addbibresource{refs.bib}"
                r"\begin{document}\cite{child}.\printbibliography\end{document}"
            )
            entries = bib.extract(p, tex_content)
            child_entry = next((e for e in entries if e.citation_key == "child"), None)
            self.assertIsNotNone(child_entry)
            # Under Biber, 'parent' does not match 'Parent' -> child must not inherit journal or year
            self.assertIsNone(
                child_entry.journal,
                f"Biber should not inherit journal from wrong-case parent, got {child_entry.journal}",
            )
            self.assertIsNone(
                child_entry.year,
                f"Biber should not inherit year from wrong-case parent, got {child_entry.year}",
            )

    def test_biber_exact_case_crossref_inherited(self) -> None:
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            p = Path(td)
            bib_content = (
                "@article{Parent,title={Parent},journal={Parent Journal},year={2020}}\n"
                "@inproceedings{child,title={Child},crossref={Parent}}\n"
            )
            (p / "refs.bib").write_text(bib_content)
            tex_content = (
                r"\documentclass{article}"
                r"\usepackage[backend=biber]{biblatex}"
                r"\addbibresource{refs.bib}"
                r"\begin{document}\cite{child}.\printbibliography\end{document}"
            )
            entries = bib.extract(p, tex_content)
            child_entry = next((e for e in entries if e.citation_key == "child"), None)
            self.assertIsNotNone(child_entry)
            self.assertEqual(child_entry.journal, "Parent Journal")
            self.assertEqual(child_entry.year, 2020)

    def test_bibtex_case_alias_crossref_preserved(self) -> None:
        # S18-01 protection: in BibTeX mode with case aliasing, child still inherits
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            p = Path(td)
            bib_content = (
                "@article{Parent,title={Parent Title},journal={Inherited Journal},year={2020}}\n"
                "@inproceedings{child,title={Child Title},crossref={Parent}}\n"
            )
            (p / "refs.bib").write_text(bib_content)
            tex_content = (
                r"\documentclass{article}"
                r"\bibliographystyle{plain}"
                r"\begin{document}\cite{PARENT,child}\bibliography{refs}\end{document}"
            )
            entries = bib.extract(p, tex_content)
            child_entry = next((e for e in entries if e.citation_key == "child"), None)
            self.assertIsNotNone(child_entry)
            self.assertEqual(child_entry.journal, "Inherited Journal")
            self.assertEqual(child_entry.year, 2020)


class TestB2DeclarationInsideLiteral(unittest.TestCase):
    """B2 / S19-02: Macro declarations inside literal blocks must not swallow bibitems."""

    def test_verbatim_with_unclosed_declaration_preserves_keep(self) -> None:
        s = (
            "\\begin{thebibliography}{9}\n"
            "\\bibitem{first}First real. 2020.\n"
            "\\begin{verbatim}\n"
            "\\newcommand{\\unfinished}{\n"
            "\\end{verbatim}\n"
            "\\bibitem{keep}Second real. 2021.\n"
            "\\end{thebibliography}\n"
        )
        items = bib.iter_bibitems(s)
        keys = [item[0] for item in items]
        self.assertIn("first", keys)
        self.assertIn("keep", keys, "keep must not be swallowed by verbatim literal")
        self.assertEqual(len(keys), 2)

    def test_process_paper_with_verbatim_literal_is_export_ready(self) -> None:
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            root = Path(td)
            prep_dir = root / "prep" / "lit-probe"
            vdir = prep_dir / "sources" / "v1"
            vdir.mkdir(parents=True)
            (prep_dir / "metadata.json").write_text(
                json.dumps({"arxiv_id": "lit-probe", "versions": [{"version": 1, "source_status": "ok"}]})
            )
            tex = (
                "\\documentclass{article}\n"
                "\\begin{document}\n"
                "Citation \\cite{first,keep}.\n"
                "\\begin{thebibliography}{9}\n"
                "\\bibitem{first}First real. 2020.\n"
                "\\begin{verbatim}\n"
                "\\newcommand{\\unfinished}{\n"
                "\\end{verbatim}\n"
                "\\bibitem{keep}Second real. 2021.\n"
                "\\end{thebibliography}\n"
                "\\end{document}\n"
            )
            (vdir / "main.tex").write_text(tex)
            out_dir = root / "out"
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            self.assertTrue(res["export_ready"], "Paper with literal in bibliography should be export_ready")
            st = json.loads((out_dir / "lit-probe" / "stats.json").read_text())
            self.assertEqual(st["unresolved_citation_keys"], {})


class TestB4ConditionalInclude(unittest.TestCase):
    """B4 / 2606-16662: IfFileExists should evaluate fallback branch when file is absent."""

    def test_neutral_oracle_if_file_exists_absent(self) -> None:
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            root = Path(td)
            prep_dir = root / "prep" / "cond-probe"
            vdir = prep_dir / "sources" / "v1"
            vdir.mkdir(parents=True)
            (prep_dir / "metadata.json").write_text(
                json.dumps({"arxiv_id": "cond-probe", "versions": [{"version": 1, "source_status": "ok"}]})
            )
            tex = (
                "\\documentclass{article}\n"
                "\\IfFileExists{proven_absent_fixture.tex}{\\input{proven_absent_fixture}}{\\typeout{FALLBACK}}\n"
                "\\begin{document}Main text.\\end{document}\n"
            )
            (vdir / "main.tex").write_text(tex)
            out_dir = root / "out"
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            st = json.loads((out_dir / "cond-probe" / "stats.json").read_text())
            gather_info = st["gather"]["v1"]
            self.assertEqual(
                gather_info["missing_files"],
                [],
                "Absent file in \\IfFileExists must not trigger missing_files",
            )
            self.assertEqual(st["version_status"]["1"], "parsed")

    def test_real_paper_2606_16662_is_parsed_and_ready(self) -> None:
        pdir = RAW_DIR / "2606-16662"
        if not pdir.is_dir():
            self.skipTest("2606-16662 not available in restaged-raw")
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            res = process_paper(str(pdir), td, force=True)
            self.assertTrue(res["export_ready"], "2606-16662 should be export_ready")
            st = json.loads((Path(td) / "2606-16662" / "stats.json").read_text())
            self.assertEqual(st["version_status"]["1"], "parsed")
            self.assertEqual(st["version_status"]["2"], "parsed")
            self.assertEqual(st["unresolved_citation_keys"], {})

    def test_unconditional_missing_include_still_fails(self) -> None:
        # Negative test: real missing file outside conditional still marks missing_files
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            root = Path(td)
            prep_dir = root / "prep" / "uncond-probe"
            vdir = prep_dir / "sources" / "v1"
            vdir.mkdir(parents=True)
            (prep_dir / "metadata.json").write_text(
                json.dumps({"arxiv_id": "uncond-probe", "versions": [{"version": 1, "source_status": "ok"}]})
            )
            tex = (
                "\\documentclass{article}\n"
                "\\input{genuinely_missing_chapter}\n"
                "\\begin{document}Main text.\\end{document}\n"
            )
            (vdir / "main.tex").write_text(tex)
            out_dir = root / "out"
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            st = json.loads((out_dir / "uncond-probe" / "stats.json").read_text())
            self.assertIn("genuinely_missing_chapter", st["gather"]["v1"]["missing_files"])
            self.assertEqual(st["version_status"]["1"], "partial")


class TestB3SelectorPerformanceAndCorrectness(unittest.TestCase):
    """B3: Large anthology selector retains exact 54 keys and executes efficiently."""

    def test_anthology_bib_selector_2606_15815_keys_and_output(self) -> None:
        pdir = RAW_DIR / "2606-15815"
        if not pdir.is_dir():
            self.skipTest("2606-15815 not available in restaged-raw")
        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            res = process_paper(str(pdir), td, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            bib_file = Path(td) / "2606-15815" / "bibtex.jsonl"
            self.assertTrue(bib_file.is_file())
            bib_keys = set()
            with open(bib_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    bib_keys.add(elem.get("citation_key"))
            self.assertEqual(len(bib_keys), 54, "2606-15815 must retain exactly 54 bibliography entries")


class TestCacheMigrationSchemas171819To20(unittest.TestCase):
    """Verify that real Schema 17, 18, and 19 caches are correctly invalidated, rebuilt under Schema 20, and skipped on rerun."""

    def test_real_schema17_cache_migration(self) -> None:
        paper_raw = RAW_DIR / "2606-15736"
        if not paper_raw.is_dir():
            self.skipTest("Paper source not present")
        schema17_dir = Path("/private/tmp/true_bench_base_1/2606-15736")
        if not schema17_dir.is_dir():
            self.skipTest("Schema 17 cache directory not present")

        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            out_dir = Path(td) / "out"
            out_dir.mkdir()
            pub_dir = out_dir / "2606-15736"
            shutil.copytree(schema17_dir, pub_dir)

            stats_file = pub_dir / "stats.json"
            self.assertTrue(stats_file.is_file())
            initial_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(initial_stats.get("parser_schema_version"), 17)

            # 1. Run without force: detects schema 17 vs current 20 and rebuilds
            res1 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok", "Schema 17 cache must be rebuilt under Schema 20")
            rebuilt_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(rebuilt_stats.get("parser_schema_version"), PARSER_SCHEMA_VERSION)
            self.assertEqual(PARSER_SCHEMA_VERSION, 20)

            # Check artifacts present
            for art in ["elements.jsonl", "hierarchy.jsonl", "bibtex.jsonl"]:
                art_file = pub_dir / art
                self.assertTrue(art_file.is_file())
            self.assertGreater((pub_dir / "elements.jsonl").stat().st_size, 0)
            self.assertGreater((pub_dir / "hierarchy.jsonl").stat().st_size, 0)

            # 2. Subsequent run without modifications: skips
            res2 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped", "Unchanged paper must be skipped on second run")

    def test_real_schema18_cache_migration(self) -> None:
        paper_raw = RAW_DIR / "2606-15736"
        if not paper_raw.is_dir():
            self.skipTest("Paper source not present")
        schema18_dir = Path("/private/tmp/m2_fresh_268_schema18/2606-15736")
        if not schema18_dir.is_dir():
            self.skipTest("Schema 18 cache directory not present")

        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            out_dir = Path(td) / "out"
            out_dir.mkdir()
            pub_dir = out_dir / "2606-15736"
            shutil.copytree(schema18_dir, pub_dir)

            stats_file = pub_dir / "stats.json"
            self.assertTrue(stats_file.is_file())
            initial_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(initial_stats.get("parser_schema_version"), 18)

            # 1. Run without force: detects schema 18 vs current 20 and rebuilds
            res1 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok", "Schema 18 cache must be rebuilt under Schema 20")
            rebuilt_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(rebuilt_stats.get("parser_schema_version"), PARSER_SCHEMA_VERSION)
            self.assertEqual(PARSER_SCHEMA_VERSION, 20)

            # 2. Subsequent run without modifications: skips
            res2 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped", "Unchanged paper must be skipped on second run")

            # 3. Corrupt artifact: rebuilds even without force
            (pub_dir / "elements.jsonl").unlink()
            res3 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res3["status"], "ok", "Missing artifact must trigger rebuild")
            self.assertTrue((pub_dir / "elements.jsonl").is_file())

    def test_real_schema19_cache_migration(self) -> None:
        paper_raw = RAW_DIR / "2606-15736"
        if not paper_raw.is_dir():
            self.skipTest("Paper source not present")
        schema19_dir = Path("/private/tmp/m2_full_corpus_schema19/2606-15736")
        if not schema19_dir.is_dir():
            self.skipTest("Schema 19 cache directory not present")

        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            out_dir = Path(td) / "out"
            out_dir.mkdir()
            pub_dir = out_dir / "2606-15736"
            shutil.copytree(schema19_dir, pub_dir)

            stats_file = pub_dir / "stats.json"
            self.assertTrue(stats_file.is_file())
            initial_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(initial_stats.get("parser_schema_version"), 19)

            # 1. Run without force: detects schema 19 vs current 20 and rebuilds
            res1 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok", "Schema 19 cache must be rebuilt under Schema 20")
            rebuilt_stats = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertEqual(rebuilt_stats.get("parser_schema_version"), PARSER_SCHEMA_VERSION)
            self.assertEqual(PARSER_SCHEMA_VERSION, 20)

            # 2. Subsequent run without modifications: skips
            res2 = process_paper(str(paper_raw), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped", "Unchanged paper must be skipped on second run")


if __name__ == "__main__":
    unittest.main()
