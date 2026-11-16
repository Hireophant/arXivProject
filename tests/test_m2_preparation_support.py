"""Unit and integration tests for running M2 parser on prepared M1 corpus."""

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

from src.m2.run_m2 import (
    discover_papers,
    export_parquet_tables,
    inventory,
    load_version_specs,
    process_paper,
)


class PreparationSupportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.raw = self.root / "raw"
        self.raw.mkdir()
        self.out = self.root / "out"
        self.out.mkdir()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _create_prepared_paper(
        self,
        paper_name: str,
        arxiv_id: str,
        versions: list[int],
        tex_by_version: dict[int, str],
        bib_by_version: dict[int, str] | None = None,
    ) -> Path:
        pdir = self.raw / paper_name
        pdir.mkdir(parents=True, exist_ok=True)
        meta = {
            "arxiv_id": arxiv_id,
            "title": f"Paper {arxiv_id}",
            "authors": ["Author One", "Author Two"],
            "submission_date": "2026-06-01",
            "revised_dates": ["2026-06-15"],
            "venue": None,
        }
        (pdir / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
        sources_dir = pdir / "sources"
        sources_dir.mkdir(parents=True, exist_ok=True)

        for v in versions:
            vdir = sources_dir / f"v{v}"
            vdir.mkdir(parents=True, exist_ok=True)
            tex_content = tex_by_version.get(v, "")
            if tex_content:
                (vdir / "main.tex").write_text(tex_content, encoding="utf-8")
                (sources_dir / f".v{v}.receipt.json").write_text(
                    json.dumps({"status": "success"}), encoding="utf-8"
                )
            else:
                (sources_dir / f".v{v}.receipt.json").write_text(
                    json.dumps({"status": "empty_no_tex"}), encoding="utf-8"
                )
            if bib_by_version and v in bib_by_version:
                (vdir / "refs.bib").write_text(bib_by_version[v], encoding="utf-8")

        return pdir

    def test_discover_and_load_version_specs_sources_layout(self) -> None:
        self._create_prepared_paper(
            "2606-10001",
            "2606.10001",
            [1, 2],
            {
                1: r"\documentclass{article}\begin{document}\section{Intro}Hello.\end{document}",
                2: r"\documentclass{article}\begin{document}\section{Intro}Hello.\end{document}",
            },
        )
        papers = discover_papers(self.raw)
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0].name, "2606-10001")

        aid, specs = load_version_specs(papers[0])
        self.assertEqual(aid, "2606-10001")
        self.assertEqual(len(specs), 2)
        self.assertEqual(specs[0]["version"], 1)
        self.assertEqual(specs[0]["source_status"], "ok")
        self.assertEqual(specs[1]["version"], 2)

    def test_inventory_sources_layout(self) -> None:
        self._create_prepared_paper(
            "2606-10001",
            "2606.10001",
            [1, 2],
            {
                1: r"\documentclass{article}\begin{document}\section{Intro}Hello.\end{document}",
                2: r"\documentclass{article}\begin{document}\section{Intro}Hello.\end{document}",
            },
        )
        inv = inventory(self.raw)
        self.assertEqual(inv["papers"], 1)
        self.assertEqual(inv["versions"], 2)
        self.assertEqual(inv["tex_files"], 2)
        self.assertEqual(len(inv["missing_version_directories"]), 0)

    def test_process_paper_end_to_end_sources_layout(self) -> None:
        pdir = self._create_prepared_paper(
            "2606-10001",
            "2606.10001",
            [1, 2],
            {
                1: (
                    r"\documentclass{article}\begin{document}"
                    r"\section{Intro}Shared text. \cite{ref1}"
                    r"\begin{thebibliography}{1}\bibitem{ref1} Author, Title, 2020.\end{thebibliography}"
                    r"\end{document}"
                ),
                2: (
                    r"\documentclass{article}\begin{document}"
                    r"\section{Intro}Shared text. \cite{ref1}"
                    r"\begin{thebibliography}{1}\bibitem{ref1} Author, Title, 2020.\end{thebibliography}"
                    r"\end{document}"
                ),
            },
        )
        res = process_paper(str(pdir), str(self.out))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["versions_parsed"], 2)

        pub_out = self.out / "2606-10001"
        self.assertTrue((pub_out / "_SUCCESS").is_file())
        self.assertTrue((pub_out / "elements.jsonl").is_file())
        self.assertTrue((pub_out / "hierarchy.jsonl").is_file())
        self.assertTrue((pub_out / "bibtex.jsonl").is_file())

        # Verify bibtex row contains correct publication arxiv_id, not "sources"
        with (pub_out / "bibtex.jsonl").open(encoding="utf-8") as f:
            lines = [json.loads(line) for line in f if line.strip()]
        self.assertTrue(len(lines) > 0)
        self.assertEqual(lines[0]["arxiv_id"], "2606-10001")
        self.assertEqual(lines[0]["citation_key"], "ref1")

        # Test Parquet export
        if HAS_PYARROW:
            dest_parquet = export_parquet_tables(self.out)
            self.assertTrue((dest_parquet / "manifest.json").is_file())
            self.assertTrue((dest_parquet / "elements/part-00000.parquet").is_file())
            self.assertTrue((dest_parquet / "hierarchy/part-00000.parquet").is_file())
            self.assertTrue((dest_parquet / "bibtex/part-00000.parquet").is_file())

    def test_empty_version_recorded_correctly(self) -> None:
        pdir = self._create_prepared_paper(
            "2606-10002",
            "2606.10002",
            [1, 2],
            {
                1: r"\documentclass{article}\begin{document}\section{Intro}Hello.\end{document}",
                2: "",  # empty version without TeX
            },
        )
        res = process_paper(str(pdir), str(self.out))
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["versions_parsed"], 1)
        self.assertEqual(res["empty_versions"], 1)

        stats = json.loads((self.out / "2606-10002/stats.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["versions_seen"], 2)
        self.assertEqual(stats["versions_parsed"], 1)
        self.assertEqual(stats["empty_versions"], [2])


if __name__ == "__main__":
    unittest.main()
