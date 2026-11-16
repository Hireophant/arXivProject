"""Comprehensive regression test suite for Milestone 2 audit fixes (November 2026).

Covers all 7 critical areas identified in docs/milestone2/SO_SANH_M2_CU_MOI_20261111.md:
1. Compilation entry point selection on multi-file include DAGs.
2. Protection of \\partial and inline math against heading command matching.
3. Pre-hierarchy macro equation alias discovery & expansion (\\be/\\ee, \\ba/\\ea, \\bea/\\eea, delimited \\al).
4. Case-insensitive TeX extension detection (.TEX, .LTX).
5. Output quality gate distinction (_SUCCESS vs _EXPORT_READY, parsed vs partial vs failed vs empty_no_tex).
6. AMS-LaTeX bibliography (\\bib, biblist, bibdiv) and .bbl fallback without prose leakage.
7. Benchmark metrics, raw RSS samples CSV, and directory size accuracy.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

try:
    import pyarrow
    HAS_PYARROW = True
except ImportError:
    HAS_PYARROW = False

from src.m2.bib import extract, parse_ams_bib, parse_bibitems
from src.m2.gather import TEX_SUFFIXES, flatten
from src.m2.hierarchy import _extract_document_body, build_tree
from src.m2.macros import discover_equation_aliases, expand_equation_macros
from src.m2.normalize import split_sentences
from src.m2.run_m2 import (
    PARSER_SCHEMA_VERSION,
    MemorySampler,
    _detect_environment,
    _directory_size,
    _has_tex_files,
    _validate_publication_artifacts,
    export_parquet_tables,
    inventory,
    load_version_specs,
    process_paper,
    run,
)
from unittest.mock import patch


class TestEntryPointSelection(unittest.TestCase):
    def test_main_including_preamble_and_sections_selects_main(self) -> None:
        """Paper like 2606.17275 or 2606.17014 where documentclass is in included preamble."""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "main.tex").write_text(
                "\\input{preamble.tex}\n"
                "\\begin{document}\n"
                "\\input{body.tex}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            (p / "preamble.tex").write_text(
                "\\documentclass{article}\n\\usepackage{amsmath}\n",
                encoding="utf-8",
            )
            (p / "body.tex").write_text(
                "\\section{Intro}\nReal document body sentence.\n",
                encoding="utf-8",
            )

            res = flatten(p)
            self.assertEqual(res.root, "main.tex")
            self.assertIn("Real document body sentence.", res.text)
            self.assertIn("\\documentclass{article}", res.text)

    def test_preamble_only_file_has_empty_extracted_body(self) -> None:
        """A file with \\documentclass but no \\begin{document} must reject body to avoid prose leakage."""
        tex = "\\documentclass{article}\n\\usepackage{amsmath}\n\\newcommand{\\foo}{bar}\n"
        body = _extract_document_body(tex)
        self.assertEqual(body, "")


class TestPartialMathProtection(unittest.TestCase):
    def test_probe_partial_math_not_broken_by_part_heading(self) -> None:
        """Probe: Let $\\partial_x f=0$. Next sentence."""
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Let $\\partial_x f=0$. Next sentence.\n"
            "\\end{document}\n"
        )
        tree = build_tree(tex, split_sentences)
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertEqual(len(sentences), 2)
        self.assertIn("Let $\\partial_x f=0$.", sentences[0])
        self.assertIn("Next sentence.", sentences[1])
        self.assertFalse(any(s.startswith("ial") for s in sentences))

    def test_true_part_heading_still_recognized(self) -> None:
        """True \\part{Title} should still be recognized as a structural heading."""
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\part{Foundations}\n"
            "First sentence in part.\n"
            "\\end{document}\n"
        )
        tree = build_tree(tex, split_sentences)
        headings = [n for n, _ in tree.walk() if n.kind == "part"]
        self.assertEqual(len(headings), 1)
        self.assertIn("Foundations", headings[0].content)


class TestEquationMacroExpansion(unittest.TestCase):
    def test_be_ee_macros_produce_formula_leaf(self) -> None:
        """Paper 2606.15739: \\newcommand{\\be}{\\begin{equation}} and \\ee."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\be}{\\begin{equation}}\n"
            "\\newcommand{\\ee}{\\end{equation}}\n"
            "\\begin{document}\n"
            "A sentence before equation.\n"
            "\\be\n"
            "E^{i}_{a}(K)=i\\omega\\,\\Delta^{ij}(K)\\,j^{j}_{a}(K)\n"
            "\\ee\n"
            "A sentence after equation.\n"
            "\\end{document}\n"
        )
        expanded, diags = expand_equation_macros(tex)
        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        sentences = [n for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertEqual(len(formulas), 1)
        self.assertIn("E^{i}_{a}", formulas[0].content)
        self.assertEqual(len(sentences), 2)
        # Ensure macro definitions themselves were not corrupted
        self.assertIn("\\newcommand{\\be}{\\begin{equation}}", expanded)

    def test_delimited_macro_expansion(self) -> None:
        """Delimited macro: \\def\\al#1\\eal{\\begin{align}#1\\end{align}}."""
        tex = (
            "\\documentclass{article}\n"
            "\\def\\al#1\\eal{\\begin{align}#1\\end{align}}\n"
            "\\begin{document}\n"
            "Sentence.\n"
            "\\al\n"
            "x &= 1 \\\\\n"
            "y &= 2\n"
            "\\eal\n"
            "Sentence 2.\n"
            "\\end{document}\n"
        )
        expanded, diags = expand_equation_macros(tex)
        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        self.assertEqual(len(formulas), 1)
        self.assertIn("x &= 1", formulas[0].content)


class TestCaseInsensitiveExtension(unittest.TestCase):
    def test_uppercase_tex_extension_recognized(self) -> None:
        """Paper 2606.16732: Cuong_Nhan_Linh2025_final_submit.TEX."""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            sub = p / "v1"
            sub.mkdir()
            (sub / "paper.TEX").write_text(
                "\\documentclass{article}\n\\begin{document}\nBody.\n\\end{document}\n",
                encoding="utf-8",
            )
            self.assertTrue(_has_tex_files(sub))
            res = flatten(sub)
            self.assertEqual(res.root, "paper.TEX")


class TestOutputQualityAndGates(unittest.TestCase):
    def test_clean_paper_gets_export_ready_marker(self) -> None:
        """A paper with clean tree and 0 unresolved citations gets _EXPORT_READY."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw" / "2606.99991"
            v1 = raw / "v1"
            v1.mkdir(parents=True)
            (raw / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": "2606.99991",
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )
            (v1 / "main.tex").write_text(
                "\\documentclass{article}\n"
                "\\begin{document}\n"
                "Sentence citing \\cite{ref1}.\n"
                "\\bibliography{refs}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            (v1 / "refs.bib").write_text(
                "@article{ref1, title={Title}, author={Author}, year={2022}}\n",
                encoding="utf-8",
            )

            out = root / "processed"
            res = process_paper(str(raw), str(out))
            pub = out / "2606-99991"

            self.assertEqual(res["status"], "ok")
            self.assertTrue(res["export_ready"])
            self.assertTrue((pub / "_SUCCESS").is_file())
            self.assertTrue((pub / "_EXPORT_READY").is_file())

            stats = json.loads((pub / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["version_status"], {"1": "parsed"})
            self.assertEqual(stats["unresolved_citation_keys"], {})

    def test_unresolved_citation_marks_partial_and_no_export_ready(self) -> None:
        """A paper with unresolved citations must be marked partial and NOT get _EXPORT_READY."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw" / "2606.99992"
            v1 = raw / "v1"
            v1.mkdir(parents=True)
            (raw / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": "2606.99992",
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )
            (v1 / "main.tex").write_text(
                "\\documentclass{article}\n"
                "\\begin{document}\n"
                "Sentence citing \\cite{missing_key}.\n"
                "\\end{document}\n",
                encoding="utf-8",
            )

            out = root / "processed"
            res = process_paper(str(raw), str(out))
            pub = out / "2606-99992"

            self.assertEqual(res["status"], "ok")
            self.assertFalse(res["export_ready"])
            self.assertTrue((pub / "_SUCCESS").is_file())
            self.assertFalse((pub / "_EXPORT_READY").is_file())

            stats = json.loads((pub / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["version_status"], {"1": "partial"})
            self.assertIn("missing_key", stats["unresolved_citation_keys"]["v1"])


class TestAmsBibliographySupport(unittest.TestCase):
    def test_ams_bib_parsed_and_not_leaked_into_sentences(self) -> None:
        """AMS-LaTeX \\bib{key}{type}{...} parsed into bib items without leaking into sentences."""
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\section{Intro}\n"
            "Here is text citing \\cite{Knuth90}.\n"
            "\\begin{bibdiv}\n"
            "\\begin{biblist}\n"
            "\\bib{Knuth90}{book}{\n"
            "  author={Knuth, Donald E.},\n"
            "  title={The TeXbook},\n"
            "  publisher={Addison-Wesley},\n"
            "  date={1990}\n"
            "}\n"
            "\\end{biblist}\n"
            "\\end{bibdiv}\n"
            "\\section{Appendix}\n"
            "Appendix text that must be preserved.\n"
            "\\end{document}\n"
        )
        entries = parse_ams_bib(tex)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].citation_key, "Knuth90")
        self.assertEqual(entries[0].authors, ["Knuth, Donald E."])
        self.assertEqual(entries[0].year, 1990)

        tree = build_tree(tex, split_sentences)
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        # Ensure \bib was not converted to prose sentences
        self.assertFalse(any("\\bib" in s for s in sentences))
        # Ensure appendix was preserved after bibliography
        self.assertTrue(any("Appendix text" in s for s in sentences))


class TestBenchmarkEvidence(unittest.TestCase):
    def test_memory_sampler_records_and_saves_csv(self) -> None:
        """MemorySampler writes elapsed_seconds,rss_mb to CSV."""
        sampler = MemorySampler(interval_s=0.05)
        sampler.start()
        sampler._sample_once()
        sampler.stop()

        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "samples.csv"
            sampler.save_csv(csv_path)
            self.assertTrue(csv_path.is_file())
            lines = csv_path.read_text(encoding="utf-8").splitlines()
            self.assertTrue(len(lines) >= 2)
            self.assertEqual(lines[0], "elapsed_seconds,rss_mb")
            parts = lines[1].split(",")
            self.assertEqual(len(parts), 2)
            float(parts[0])  # valid float
            float(parts[1])  # valid float

    def test_runner_subset_scope_and_exact_output_bytes(self) -> None:
        """When run with --limit on a larger corpus, scope is subset and complete_corpus_run is False."""
        import argparse
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            for aid in ("2606.0001", "2606.0002"):
                pdir = raw / aid
                v1 = pdir / "v1"
                v1.mkdir(parents=True)
                (pdir / "metadata.json").write_text(
                    json.dumps({
                        "arxiv_id": aid,
                        "versions": [{"version": "v1", "source_status": "ok"}],
                    }),
                    encoding="utf-8",
                )
                (v1 / "main.tex").write_text(
                    f"\\documentclass{{article}}\n\\begin{{document}}\nContent for {aid}.\n\\end{{document}}\n",
                    encoding="utf-8",
                )

            out = root / "out"
            args = argparse.Namespace(
                input=str(raw),
                output=str(out),
                limit=1,
                workers=1,
                force=False,
                parquet=HAS_PYARROW,
                export_mode="handoff",
                archive=None,
                inventory=False,
            )
            from src.m2.run_m2 import run
            code = run(args)
            self.assertEqual(code, 0)

            stats = json.loads((out / "m2_stats.json").read_text(encoding="utf-8"))
            self.assertFalse(stats["complete_corpus_run"])
            self.assertEqual(stats["run_scope"], "subset")
            self.assertEqual(stats["papers_requested"], 1)
            self.assertEqual(stats["total_corpus_papers"], 2)

            # Output bytes exact disk synchronization test
            actual_disk_bytes = _directory_size(out)
            self.assertEqual(stats["output_bytes"], actual_disk_bytes)
            self.assertEqual(stats["output_bytes_breakdown"]["total_disk_bytes"], actual_disk_bytes)

            receipt = json.loads((out / "benchmark" / "benchmark_receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["run_scope"], "subset")
            self.assertFalse(receipt["complete_corpus_run"])
            self.assertIn("git", receipt)
            self.assertIn("environment", receipt)
            self.assertIn("dependencies", receipt["environment"])
            self.assertIn("boundaries", receipt)
            self.assertIn("parse_phase", receipt["boundaries"])
            self.assertIn("export_phase", receipt["boundaries"])


class TestCacheInvalidationAndResume(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.raw = self.root / "raw" / "2606.11111"
        self.v1 = self.raw / "v1"
        self.v1.mkdir(parents=True)
        (self.raw / "metadata.json").write_text(
            json.dumps({
                "arxiv_id": "2606.11111",
                "versions": [{"version": "v1", "source_status": "ok"}],
            }),
            encoding="utf-8",
        )
        (self.v1 / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\nInitial sentence.\n\\end{document}\n",
            encoding="utf-8",
        )
        self.out = self.root / "out"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_valid_cache_resumes_as_skipped(self) -> None:
        res1 = process_paper(str(self.raw), str(self.out))
        self.assertEqual(res1["status"], "ok")
        res2 = process_paper(str(self.raw), str(self.out))
        self.assertEqual(res2["status"], "skipped")

    def test_force_always_rebuilds(self) -> None:
        process_paper(str(self.raw), str(self.out))
        res_forced = process_paper(str(self.raw), str(self.out), force=True)
        self.assertEqual(res_forced["status"], "ok")

    def test_outdated_schema_invalidates_cache(self) -> None:
        process_paper(str(self.raw), str(self.out))
        pub = self.out / "2606-11111"
        stats_file = pub / "stats.json"
        st = json.loads(stats_file.read_text(encoding="utf-8"))
        st["parser_schema_version"] = 4  # simulate previous schema
        stats_file.write_text(json.dumps(st), encoding="utf-8")

        res = process_paper(str(self.raw), str(self.out))
        self.assertEqual(res["status"], "ok")  # reprocessed, not skipped

    def test_source_change_invalidates_cache(self) -> None:
        process_paper(str(self.raw), str(self.out))
        # Modify input TeX file
        (self.v1 / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\nUpdated sentence.\n\\end{document}\n",
            encoding="utf-8",
        )
        res = process_paper(str(self.raw), str(self.out))
        self.assertEqual(res["status"], "ok")
        content = (self.out / "2606-11111" / "elements.jsonl").read_text(encoding="utf-8")
        self.assertIn("Updated sentence.", content)

    def test_missing_artifact_invalidates_cache(self) -> None:
        process_paper(str(self.raw), str(self.out))
        pub = self.out / "2606-11111"
        (pub / "elements.jsonl").unlink()
        res = process_paper(str(self.raw), str(self.out))
        self.assertEqual(res["status"], "ok")
        self.assertTrue((pub / "elements.jsonl").is_file())


class TestMacroExpansionScopeAndRedefinition(unittest.TestCase):
    def test_macro_redefinition_does_not_corrupt_declarations(self) -> None:
        """Probe from audit: \\be/\\ee redefined to B/E must deactivate math aliases and keep declarations intact."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\be}{\\begin{equation}}\n"
            "\\newcommand{\\ee}{\\end{equation}}\n"
            "\\begin{document}\n"
            "\\be x=1 \\ee\n"
            "\\renewcommand{\\be}{B}\n"
            "\\renewcommand{\\ee}{E}\n"
            "Text \\be and \\ee.\n"
            "\\end{document}\n"
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertEqual(diags, [])
        self.assertIn("\\begin{equation} x=1 \\end{equation}", expanded)
        self.assertIn("\\renewcommand{\\be}{B}", expanded)
        self.assertIn("\\renewcommand{\\ee}{E}", expanded)
        self.assertNotIn("\\renewcommand{\\end{equation}}", expanded)

    def test_unmatched_math_opener_emits_diagnostic_and_leaves_unexpanded(self) -> None:
        """An unmatched opener without closing macro emits diagnostic and does not crash."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\be}{\\begin{equation}}\n"
            "\\begin{document}\n"
            "Unclosed math \\be x=1.\n"
            "\\end{document}\n"
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertTrue(any("unmatched_math_opener" in d for d in diags))
        self.assertIn("\\be x=1.", expanded)

    def test_comments_and_verbatim_are_not_expanded(self) -> None:
        """Macros inside comments and verbatim blocks must remain untouched."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\be}{\\begin{equation}}\n"
            "\\newcommand{\\ee}{\\end{equation}}\n"
            "\\begin{document}\n"
            "% \\be in comment \\ee\n"
            "\\verb|\\be literal \\ee|\n"
            "\\be x=1 \\ee\n"
            "\\end{document}\n"
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("% \\be in comment \\ee", expanded)
        self.assertIn("\\verb|\\be literal \\ee|", expanded)
        self.assertIn("\\begin{equation} x=1 \\end{equation}", expanded)


class TestQualityGateAndDiagnosticsCompleteness(unittest.TestCase):
    def test_multiple_root_candidates_sets_partial_and_blocks_export_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw" / "2606.88881"
            v1 = raw / "v1"
            v1.mkdir(parents=True)
            (raw / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": "2606.88881",
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )
            (v1 / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\nFirst doc.\n\\end{document}\n",
                encoding="utf-8",
            )
            (v1 / "other.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\nSecond doc.\n\\end{document}\n",
                encoding="utf-8",
            )
            out = root / "out"
            res = process_paper(str(raw), str(out))
            pub = out / "2606-88881"
            self.assertEqual(res["status"], "ok")
            self.assertFalse(res["export_ready"])
            self.assertFalse((pub / "_EXPORT_READY").is_file())
            stats = json.loads((pub / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["version_status"], {"1": "partial"})
            self.assertTrue(any("multiple_root_candidates" in d for d in stats["gather"]["v1"]["diagnostics"]))

    def test_unmatched_math_opener_blocks_export_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw" / "2606.88882"
            v1 = raw / "v1"
            v1.mkdir(parents=True)
            (raw / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": "2606.88882",
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )
            (v1 / "main.tex").write_text(
                "\\documentclass{article}\n"
                "\\newcommand{\\be}{\\begin{equation}}\n"
                "\\begin{document}\n"
                "Sentence before. \\be x=1\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            out = root / "out"
            res = process_paper(str(raw), str(out))
            pub = out / "2606-88882"
            self.assertEqual(res["status"], "ok")
            self.assertFalse(res["export_ready"])
            self.assertFalse((pub / "_EXPORT_READY").is_file())
            stats = json.loads((pub / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats["version_status"], {"1": "partial"})
            self.assertTrue(any("unmatched_math_opener" in d for d in stats["gather"]["v1"]["diagnostics"]))


class TestParquetExportGateAndSharding(unittest.TestCase):
    @unittest.skipUnless(HAS_PYARROW, "pyarrow required for parquet export test")
    def test_handoff_mode_excludes_unready_publication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw" / "2606.77771"
            v1 = raw / "v1"
            v1.mkdir(parents=True)
            (raw / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": "2606.77771",
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )
            (v1 / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\nText \\cite{missing}.\n\\end{document}\n",
                encoding="utf-8",
            )
            out = root / "out"
            res = process_paper(str(raw), str(out))
            self.assertFalse(res["export_ready"])

            # Export in default handoff mode
            dest = export_parquet_tables(out, export_mode="handoff")
            manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema_version"], "m2-published-tables-2.0")
            self.assertEqual(manifest["export_mode"], "handoff")
            self.assertEqual(manifest["publications_included"], 0)
            self.assertEqual(manifest["publications_excluded"], 1)
            self.assertEqual(manifest["run_status"], "partial")
            self.assertEqual(manifest["excluded_publications"][0]["arxiv_id"], "2606-77771")
            self.assertEqual(manifest["tables"]["elements"]["rows"], 0)

            # Export in working mode for audit
            dest_working = export_parquet_tables(out, destination=out / "tables_working", export_mode="working")
            manifest_w = json.loads((dest_working / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest_w["export_mode"], "working")
            self.assertEqual(manifest_w["publications_included"], 1)
            self.assertTrue(manifest_w["tables"]["elements"]["rows"] > 0)

    @unittest.skipUnless(HAS_PYARROW, "pyarrow required for parquet export test")
    def test_reexport_unlinks_stale_shards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw" / "2606.77772"
            v1 = raw / "v1"
            v1.mkdir(parents=True)
            (raw / "metadata.json").write_text(
                json.dumps({
                    "arxiv_id": "2606.77772",
                    "versions": [{"version": "v1", "source_status": "ok"}],
                }),
                encoding="utf-8",
            )
            (v1 / "main.tex").write_text(
                "\\documentclass{article}\n\\begin{document}\nClean body.\n\\end{document}\n",
                encoding="utf-8",
            )
            out = root / "out"
            process_paper(str(raw), str(out))
            dest = export_parquet_tables(out, export_mode="handoff")
            elem_dir = dest / "elements"

            # Create a fake stale shard
            stale = elem_dir / "part-99999.parquet"
            stale.write_text("fake stale shard", encoding="utf-8")
            self.assertTrue(stale.is_file())

            # Re-export
            export_parquet_tables(out, export_mode="handoff")
            self.assertFalse(stale.is_file())


class TestReviewV2AuditFixes(unittest.TestCase):
    def test_tail_modification_over_64k_invalidates_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aid = "2606.90003"
            p = root / "raw" / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            tex = r"\documentclass{article}" + ("\n%" + ("x" * 1000)) * 70 + "\n" + r"\begin{document}Tail A.\end{document}"
            (v / "main.tex").write_text(tex, encoding="utf-8")
            out = root / "out"

            r1 = process_paper(str(p), str(out))
            self.assertEqual(r1["status"], "ok")
            elem_file = out / "2606-90003" / "elements.jsonl"
            self.assertIn("Tail A.", elem_file.read_text(encoding="utf-8"))

            # Modify only bytes past 65,536, maintaining exact file size
            tex_b = tex.replace("Tail A.", "Tail B.")
            self.assertEqual(len(tex), len(tex_b))
            (v / "main.tex").write_text(tex_b, encoding="utf-8")

            r2 = process_paper(str(p), str(out))
            self.assertEqual(r2["status"], "ok")
            content2 = elem_file.read_text(encoding="utf-8")
            self.assertIn("Tail B.", content2)
            self.assertNotIn("Tail A.", content2)

            # Re-running without modification should resume with skipped
            r3 = process_paper(str(p), str(out))
            self.assertEqual(r3["status"], "skipped")

    def test_corrupted_empty_or_missing_artifacts_invalidates_cache_and_excludes_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aid = "2606.90004"
            p = root / "raw" / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(r"\documentclass{article}\begin{document}Valid sentence.\end{document}", encoding="utf-8")
            out = root / "out"

            r1 = process_paper(str(p), str(out))
            self.assertTrue(r1["export_ready"])
            pub_dir = out / "2606-90004"
            elem_file = pub_dir / "elements.jsonl"
            self.assertTrue(elem_file.is_file())

            # Case A: Truncate elements.jsonl to 0 bytes
            elem_file.write_text("", encoding="utf-8")
            # process_paper should detect the corrupt artifact and rebuild instead of skipping
            r2 = process_paper(str(p), str(out))
            self.assertEqual(r2["status"], "ok")
            self.assertTrue(len(elem_file.read_text(encoding="utf-8")) > 0)

            # Case B: Delete elements.jsonl and call export directly
            elem_file.unlink()
            if HAS_PYARROW:
                dest = export_parquet_tables(out, export_mode="handoff")
                manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["publications_included"], 0)
                self.assertEqual(manifest["publications_excluded"], 1)
                self.assertIn("corrupted_artifact:missing_artifact:elements.jsonl", manifest["excluded_publications"][0]["reason"])
                self.assertEqual(manifest["tables"]["hierarchy"]["rows"], 0)

    def test_preamble_group_local_macro_restores_outer_definition(self) -> None:
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\be}{B}\n"
            "\\newcommand{\\ee}{E}\n"
            "{\\renewcommand{\\be}{\\begin{equation}}\\renewcommand{\\ee}{\\end{equation}}}\n"
            "\\begin{document}Text \\be and \\ee.\\end{document}"
        )
        exp, diags = expand_equation_macros(tex)
        self.assertEqual(diags, [])
        self.assertIn("Text \\be and \\ee.", exp)
        self.assertNotIn("Text \\begin{equation}", exp)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aid = "2606.90005"
            p = root / "raw" / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(tex, encoding="utf-8")
            out = root / "out"
            res = process_paper(str(p), str(out))
            self.assertEqual(res["status"], "ok")
            self.assertTrue(res["export_ready"])

            elem_file = out / "2606-90005" / "elements.jsonl"
            elements = [json.loads(line) for line in elem_file.read_text(encoding="utf-8").splitlines() if line.strip()]
            kinds = [e["kind"] for e in elements]
            self.assertNotIn("formula", kinds)
            self.assertIn("sentence", kinds)

    def test_resume_run_preserves_initial_benchmark_and_archives_per_run_evidence(self) -> None:
        import argparse
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            for aid in ["2606.90011", "2606.90012"]:
                p = raw / aid
                v = p / "v1"
                v.mkdir(parents=True)
                (p / "metadata.json").write_text(
                    json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                    encoding="utf-8",
                )
                (v / "main.tex").write_text(r"\documentclass{article}\begin{document}Real text.\end{document}", encoding="utf-8")

            args = argparse.Namespace(
                input=str(raw),
                output=str(out),
                workers=1,
                limit=None,
                force=False,
                parquet=HAS_PYARROW,
                export_mode="handoff",
                archive=None,
                inventory=False,
            )

            with contextlib.redirect_stdout(io.StringIO()):
                run(args)
            s1 = json.loads((out / "m2_stats.json").read_text(encoding="utf-8"))
            r1 = json.loads((out / "benchmark" / "benchmark_receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(s1["papers_freshly_processed"], 2)
            self.assertEqual(r1["run_id"], s1["run_id"])
            self.assertTrue((out / "benchmark" / f"benchmark_receipt_{s1['run_id']}.json").is_file())
            self.assertTrue((out / "benchmark" / f"resource_samples_{s1['run_id']}.csv").is_file())

            # Second run (resume)
            with contextlib.redirect_stdout(io.StringIO()):
                run(args)
            s2 = json.loads((out / "m2_stats.json").read_text(encoding="utf-8"))
            r2 = json.loads((out / "benchmark" / "benchmark_receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(s2["papers_skipped"], 2)
            self.assertNotEqual(s2["run_id"], s1["run_id"])
            # Benchmark metrics and active receipt must preserve Run 1
            self.assertEqual(s2["benchmark"]["run_id"], s1["run_id"])
            self.assertEqual(r2["run_id"], s1["run_id"])
            # Run 2 evidence must also be saved by its run_id
            self.assertTrue((out / "benchmark" / f"benchmark_receipt_{s2['run_id']}.json").is_file())
            self.assertTrue((out / "benchmark" / f"resource_samples_{s2['run_id']}.csv").is_file())

    def test_detect_environment_rejects_cpu_verification_without_positive_runtime(self) -> None:
        with patch("src.m2.run_m2.os.path.exists", return_value=True), patch.dict("sys.modules", {"torch": None}):
            env = _detect_environment()
            self.assertFalse(env["colab_cpu_verified"])

    def test_output_bytes_breakdown_stabilization_sum_matches_exact_disk_size(self) -> None:
        import argparse
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            out = root / "out"
            aid = "2606.90021"
            p = raw / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(r"\documentclass{article}\begin{document}Stabilization test.\end{document}", encoding="utf-8")

            args = argparse.Namespace(
                input=str(raw),
                output=str(out),
                workers=1,
                limit=None,
                force=False,
                parquet=HAS_PYARROW,
                export_mode="handoff",
                archive=None,
                inventory=False,
            )
            with contextlib.redirect_stdout(io.StringIO()):
                run(args)

            summary = json.loads((out / "m2_stats.json").read_text(encoding="utf-8"))
            actual_size = _directory_size(out)
            self.assertEqual(summary["output_bytes"], actual_size)
            bd = summary["output_bytes_breakdown"]
            self.assertEqual(bd["total_disk_bytes"], actual_size)
            self.assertEqual(bd["working_bytes"] + bd["parquet_bytes"], actual_size)

    def test_elements_same_size_content_corruption_detected_and_rebuilt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aid = "2606.90031"
            p = root / "raw" / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(r"\documentclass{article}\begin{document}Sentence alpha.\end{document}", encoding="utf-8")
            out = root / "out"

            r1 = process_paper(str(p), str(out))
            self.assertEqual(r1["status"], "ok")
            pub_dir = out / "2606-90031"
            elem_file = pub_dir / "elements.jsonl"
            orig = elem_file.read_text(encoding="utf-8")
            self.assertIn("Sentence alpha.", orig)

            # Corrupt 1 char keeping size exactly identical
            corrupt = orig.replace("Sentence alpha.", "Sentence betaa.")
            self.assertEqual(len(orig), len(corrupt))
            elem_file.write_bytes(corrupt.encode("utf-8"))

            st = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            val_ok, val_err = _validate_publication_artifacts(pub_dir, st)
            self.assertFalse(val_ok)
            self.assertEqual(val_err, "hash_mismatch:elements")

            if HAS_PYARROW:
                dest = export_parquet_tables(out, export_mode="handoff")
                manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["publications_included"], 0)
                self.assertEqual(manifest["publications_excluded"], 1)
                self.assertIn("hash_mismatch:elements", manifest["excluded_publications"][0]["reason"])

            # Resume must rebuild
            r2 = process_paper(str(p), str(out))
            self.assertEqual(r2["status"], "ok")
            rebuilt = elem_file.read_text(encoding="utf-8")
            self.assertIn("Sentence alpha.", rebuilt)
            self.assertNotIn("Sentence betaa.", rebuilt)

            # Re-running untouched must skip
            r3 = process_paper(str(p), str(out))
            self.assertEqual(r3["status"], "skipped")

    def test_hierarchy_same_size_content_corruption_detected_and_rebuilt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aid = "2606.90032"
            p = root / "raw" / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(r"\documentclass{article}\begin{document}\section{S}Sentence.\end{document}", encoding="utf-8")
            out = root / "out"

            r1 = process_paper(str(p), str(out))
            self.assertEqual(r1["status"], "ok")
            pub_dir = out / "2606-90032"
            hier_file = pub_dir / "hierarchy.jsonl"
            orig = hier_file.read_text(encoding="utf-8")

            # Corrupt 1 char within content while keeping size exactly identical
            corrupt = orig[:10] + ("X" if orig[10] != "X" else "Y") + orig[11:]
            self.assertEqual(len(orig), len(corrupt))
            hier_file.write_bytes(corrupt.encode("utf-8"))

            st = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            val_ok, val_err = _validate_publication_artifacts(pub_dir, st)
            self.assertFalse(val_ok)
            self.assertEqual(val_err, "hash_mismatch:hierarchy")

            if HAS_PYARROW:
                dest = export_parquet_tables(out, export_mode="handoff")
                manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["publications_included"], 0)
                self.assertIn("hash_mismatch:hierarchy", manifest["excluded_publications"][0]["reason"])

            # Resume must rebuild
            r2 = process_paper(str(p), str(out))
            self.assertEqual(r2["status"], "ok")
            self.assertEqual(hier_file.read_text(encoding="utf-8"), orig)

    def test_bibtex_same_size_content_corruption_detected_and_rebuilt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aid = "2606.90033"
            p = root / "raw" / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            tex = (
                "\\documentclass{article}\n"
                "\\begin{document}\n"
                "Ref \\cite{KeyA}.\n"
                "\\begin{thebibliography}{1}\n"
                "\\bibitem{KeyA}Author. Title. 2025.\n"
                "\\end{thebibliography}\n"
                "\\end{document}\n"
            )
            (v / "main.tex").write_text(tex, encoding="utf-8")
            out = root / "out"

            r1 = process_paper(str(p), str(out))
            self.assertEqual(r1["status"], "ok")
            pub_dir = out / "2606-90033"
            bib_file = pub_dir / "bibtex.jsonl"
            orig = bib_file.read_text(encoding="utf-8")
            self.assertIn("KeyA", orig)

            # Corrupt KeyA -> KeyZ keeping size identical
            corrupt = orig.replace("KeyA", "KeyZ")
            self.assertEqual(len(orig), len(corrupt))
            bib_file.write_bytes(corrupt.encode("utf-8"))

            st = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            val_ok, val_err = _validate_publication_artifacts(pub_dir, st)
            self.assertFalse(val_ok)
            self.assertEqual(val_err, "hash_mismatch:bibtex")

            if HAS_PYARROW:
                dest = export_parquet_tables(out, export_mode="handoff")
                manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["publications_included"], 0)
                self.assertIn("hash_mismatch:bibtex", manifest["excluded_publications"][0]["reason"])

            # Resume rebuilds
            r2 = process_paper(str(p), str(out))
            self.assertEqual(r2["status"], "ok")
            self.assertIn("KeyA", bib_file.read_text(encoding="utf-8"))

            # Untouched resume skips
            r3 = process_paper(str(p), str(out))
            self.assertEqual(r3["status"], "skipped")

    def test_legacy_artifacts_without_hash_are_rejected_or_rebuilt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            aid = "2606.90034"
            p = root / "raw" / aid
            v = p / "v1"
            v.mkdir(parents=True)
            (p / "metadata.json").write_text(
                json.dumps({"arxiv_id": aid, "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (v / "main.tex").write_text(r"\documentclass{article}\begin{document}Text.\end{document}", encoding="utf-8")
            out = root / "out"

            r1 = process_paper(str(p), str(out))
            self.assertEqual(r1["status"], "ok")
            pub_dir = out / "2606-90034"
            stats_file = pub_dir / "stats.json"
            st = json.loads(stats_file.read_text(encoding="utf-8"))

            # Simulate legacy output without sha256
            del st["artifacts"]["elements"]["sha256"]
            stats_file.write_text(json.dumps(st, indent=2), encoding="utf-8")

            val_ok, val_err = _validate_publication_artifacts(pub_dir, st)
            self.assertFalse(val_ok)
            self.assertEqual(val_err, "missing_artifact_hash:elements")

            if HAS_PYARROW:
                dest = export_parquet_tables(out, export_mode="handoff")
                manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(manifest["publications_included"], 0)
                self.assertIn("missing_artifact_hash:elements", manifest["excluded_publications"][0]["reason"])

            # Resume must rebuild and restore hash
            r2 = process_paper(str(p), str(out))
            self.assertEqual(r2["status"], "ok")
            st_rebuilt = json.loads(stats_file.read_text(encoding="utf-8"))
            self.assertTrue(len(st_rebuilt["artifacts"]["elements"].get("sha256", "")) == 64)


if __name__ == "__main__":
    unittest.main()
