from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from src.m2 import normalize, run_m2
from src.m2.models import Node
from src.m2.run_m2 import PARSER_SCHEMA_VERSION, _normalize_tree, archive_output, _write_paper_stats_jsonl, process_paper


class RunnerIntegrationTests(unittest.TestCase):
    def test_benchmark_samples_ram_during_parquet_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            version = root / "raw" / "2603.00001" / "v1"
            version.mkdir(parents=True)
            (version.parent / "metadata.json").write_text(
                json.dumps({"arxiv_id": "2603.00001", "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (version / "main.tex").write_text(
                r"\documentclass{article}\begin{document}A sentence.\end{document}",
                encoding="utf-8",
            )
            output = root / "processed"
            args = run_m2.build_argument_parser().parse_args([
                "--input", str(root / "raw"), "--output", str(output),
                "--workers", "1", "--parquet",
            ])
            exporting, export_sampled = Event(), Event()

            def sample_ram(_sampler):
                if exporting.is_set():
                    export_sampled.set()
                    return 256.0
                return 64.0

            def export_tables(*_args, **_kwargs):
                exporting.set()
                try:
                    self.assertTrue(export_sampled.wait(timeout=2))
                finally:
                    exporting.clear()
                return output / "tables"

            with patch.object(run_m2.MemorySampler, "_sample_once", sample_ram), patch.object(
                run_m2, "export_parquet_tables", side_effect=export_tables
            ):
                self.assertEqual(run_m2.run(args), 0)

            benchmark = output / "benchmark"
            receipt = json.loads((benchmark / "benchmark_receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["boundaries"]["parse_phase"]["peak_ram_mb"], 64.0)
            self.assertEqual(receipt["boundaries"]["ram_sampling_scope"], "parse_and_export")
            self.assertEqual(receipt["metrics"]["peak_ram_mb"], 256.0)
            self.assertIn(",256.000", (benchmark / "resource_samples.csv").read_text(encoding="utf-8"))

    def test_end_to_end_paper_outputs_and_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paper = root / "raw" / "2603.00001"
            version = paper / "v1"
            version.mkdir(parents=True)
            (paper / "metadata.json").write_text(
                json.dumps(
                    {
                        "arxiv_id": "2603.00001",
                        "versions": [
                            {"version": "v1", "source_status": "ok"},
                            {"version": "v2", "source_status": "pdf_only"},
                            {"version": "v3", "source_status": "blocked_input"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (version / "main.tex").write_text(
                r"""\documentclass{article}
\begin{document}
\title{Must not leak}
\author{Hidden Author}
\begin{abstract}Abstract sentence.\end{abstract}
\section{Intro}
A cited sentence \cite{paper2020}.
\begin{align}x &= y \\ z &= q\end{align}
\begin{deluxetable*}{lc}A & B \\\end{deluxetable*}
\bibliography{refs}
\end{document}
""",
                encoding="utf-8",
            )
            (version / "refs.bib").write_text(
                "@article{paper2020, title={A Paper}, author={Doe, Jane}, "
                "year={2020}, journal={Journal}}\n",
                encoding="utf-8",
            )

            result = process_paper(str(paper), str(root / "processed"))
            resumed = process_paper(str(paper), str(root / "processed"))
            publication = root / "processed" / "2603-00001"
            stale_stats = json.loads((publication / "stats.json").read_text(encoding="utf-8"))
            stale_stats["parser_schema_version"] = PARSER_SCHEMA_VERSION - 1
            (publication / "stats.json").write_text(json.dumps(stale_stats), encoding="utf-8")
            rebuilt = process_paper(str(paper), str(root / "processed"))
            stats = json.loads((publication / "stats.json").read_text(encoding="utf-8"))
            elements = [
                json.loads(line)
                for line in (publication / "elements.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            aggregate_count = _write_paper_stats_jsonl(root / "processed", ["2603-00001"])
            aggregate = [
                json.loads(line)
                for line in (root / "processed" / "paper_stats.jsonl").read_text(encoding="utf-8").splitlines()
            ]

        self.assertEqual(result["status"], "ok")
        self.assertEqual(resumed["status"], "skipped")
        self.assertEqual(rebuilt["status"], "ok")
        self.assertEqual(resumed["versions_parsed"], 1)
        self.assertEqual(resumed["elements_after_dedup"], result["elements_after_dedup"])
        self.assertEqual((result["versions_parsed"], result["empty_versions"]), (1, 2))
        self.assertEqual(stats["version_status"], {"1": "parsed", "2": "empty_no_tex", "3": "blocked_input"})
        self.assertEqual(result["version_status_counts"], resumed["version_status_counts"])
        self.assertEqual(stats["gather"]["v1"]["root"], "main.tex")
        self.assertEqual(stats["bibtex_source_counts_before_dedup"], {"bib": 1})
        self.assertEqual(stats["unresolved_citation_keys"], {})
        self.assertEqual(stats["parser_schema_version"], PARSER_SCHEMA_VERSION)
        self.assertEqual((aggregate_count, len(aggregate)), (1, 1))
        self.assertEqual(aggregate[0]["arxiv_id"], "2603-00001")
        self.assertTrue(any(row["kind"] == "abstract" for row in elements))
        self.assertFalse(any("Must not leak" in row["content"] or "Hidden Author" in row["content"] for row in elements))
        self.assertTrue(any(row["kind"] == "formula" and "\\begin{aligned}" in row["content"] for row in elements))
        self.assertTrue(any(row["kind"] == "figure" and "deluxetable" in row["content"] for row in elements))


    def test_sentences_empty_after_cleanup_are_dropped(self) -> None:
        root = Node("document", "Document")
        section = root.add(Node("section", "Intro"))
        section.add(Node("sentence", r"\label{sec:intro}"))
        section.add(Node("sentence", "Kept sentence."))
        section.add(Node("sentence", r"\vspace{2mm} "))
        _normalize_tree(root, normalize, {})
        self.assertEqual([child.content for child in section.children], ["Kept sentence."])

    def test_archive_output_keeps_folder(self) -> None:
        import tarfile

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "m2_out"
            (output / "2603-00001").mkdir(parents=True)
            (output / "2603-00001" / "bibtex.jsonl").write_text("{}\n", encoding="utf-8")
            (output / "m2_stats.json").write_text("{}", encoding="utf-8")

            archive = archive_output(output)

            self.assertEqual(archive, Path(tmp).resolve() / "m2_out.tar.gz")
            self.assertTrue((output / "2603-00001" / "bibtex.jsonl").is_file())
            self.assertFalse(archive.with_name("m2_out.tar.gz.part").exists())
            with tarfile.open(archive) as tar:
                names = set(tar.getnames())
            self.assertIn("m2_out/2603-00001/bibtex.jsonl", names)
            self.assertIn("m2_out/m2_stats.json", names)
            with self.assertRaises(ValueError):
                archive_output(output, output / "inside.tar.gz")


if __name__ == "__main__":
    unittest.main()
