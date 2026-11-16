from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.m2.bib import Entry, dedup, extract


class BibliographySalvageTests(unittest.TestCase):
    def test_exact_publication_key_can_select_sibling_bibliography_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            version_dir = Path(tmp) / "2602-00001" / "sources" / "v2"
            version_dir.mkdir(parents=True)
            (version_dir / "refs.bib").write_text(
                "@article{sibling, title={Shared reference}, author={Doe, Jane}, year={2026}}",
                encoding="utf-8",
            )
            entries = extract(
                version_dir,
                "\\bibliography{refs}",
                extra_citation_keys={"sibling"},
            )

        self.assertEqual([entry.citation_key for entry in entries], ["sibling"])

    def test_conflicting_same_version_key_preserves_both_references(self) -> None:
        first = Entry("same", "article", "First distinct work", ["Alice One"], 2020, doi="10.1000/first")
        second = Entry("same", "article", "Second distinct work", ["Bob Two"], 2021, doi="10.1000/second")

        rows, maps, conflicts = dedup({1: [first, second]}, return_conflicts=True)

        self.assertEqual(len(rows), 2)
        self.assertEqual({row["doi"] for row in rows}, {"10.1000/first", "10.1000/second"})
        self.assertEqual(maps, {1: {}})
        self.assertEqual(
            conflicts,
            [{"version": 1, "citation_key": "same", "reason": "same_version_key_conflict"}],
        )

    def test_classic_bibliography_without_style_uses_unique_case_alias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            version_dir = Path(tmp) / "2602-00001" / "sources" / "v1"
            version_dir.mkdir(parents=True)
            (version_dir / "refs.bib").write_text(
                "@article{Williams1984, title={A study}, author={Williams, A}, year={1984}}",
                encoding="utf-8",
            )
            entries = extract(
                version_dir,
                "\\documentclass{biophys-new}\\begin{document}"
                "\\cite{williams1984}\\bibliography{refs}\\end{document}",
            )
        self.assertEqual([entry.citation_key for entry in entries], ["williams1984"])

    def test_biblatex_biber_remains_exact_case(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            version_dir = Path(tmp) / "2602-00001" / "sources" / "v1"
            version_dir.mkdir(parents=True)
            (version_dir / "refs.bib").write_text(
                "@article{Williams1984, title={A study}, author={Williams, A}, year={1984}}",
                encoding="utf-8",
            )
            entries = extract(
                version_dir,
                "\\usepackage{biblatex}\\addbibresource{refs.bib}"
                "\\begin{document}\\cite{williams1984}\\end{document}",
            )
        self.assertEqual(entries, [])

    def test_uncited_conflicting_bibtex_key_does_not_block_export_ready(self) -> None:
        import json
        from src.m2.run_m2 import process_paper

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paper = root / "raw" / "2602-02078"
            version = paper / "v1"
            version.mkdir(parents=True)
            (paper / "metadata.json").write_text(
                json.dumps({"arxiv_id": "2602-02078", "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            # The text cites 'real', but the bibliography contains two conflicting entries for 'Bouchaud2011Tribute'
            (version / "main.tex").write_text(
                "\\documentclass{article}\\begin{document}\n"
                "A paper with citations \\cite{real}.\n"
                "\\begin{thebibliography}{9}\n"
                "\\bibitem{real} Real Author, Real Title, 2020.\n"
                "\\bibitem{Bouchaud2011Tribute} J.-P. Bouchaud (2000). Wealth condensation in a simple model.\n"
                "\\bibitem{Bouchaud2011Tribute} J.-P. Bouchaud (2011). Benoit Mandelbrot, a personal tribute.\n"
                "\\end{thebibliography}\n"
                "\\end{document}",
                encoding="utf-8",
            )
            result = process_paper(str(paper), str(root / "out"))
            output = root / "out" / "2602-02078"
            stats = json.loads((output / "stats.json").read_text(encoding="utf-8"))

        self.assertTrue(result["export_ready"])
        self.assertEqual(len(stats["bibtex_conflicts"]), 1)
        self.assertEqual(stats["bibtex_conflicts"][0]["citation_key"], "Bouchaud2011Tribute")

    def test_cited_conflicting_bibtex_key_blocks_export_ready(self) -> None:
        import json
        from src.m2.run_m2 import process_paper

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paper = root / "raw" / "2602-02077"
            version = paper / "v1"
            version.mkdir(parents=True)
            (paper / "metadata.json").write_text(
                json.dumps({"arxiv_id": "2602-02077", "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            # The text explicitly cites 'Sato', which is conflicting
            (version / "main.tex").write_text(
                "\\documentclass{article}\\begin{document}\n"
                "Citing ambiguous \\cite{Sato}.\n"
                "\\begin{thebibliography}{9}\n"
                "\\bibitem{Sato} Author One (2010). Book One.\n"
                "\\bibitem{Sato} Author Two (2020). Book Two.\n"
                "\\end{thebibliography}\n"
                "\\end{document}",
                encoding="utf-8",
            )
            result = process_paper(str(paper), str(root / "out"))
            output = root / "out" / "2602-02077"
            stats = json.loads((output / "stats.json").read_text(encoding="utf-8"))

        self.assertFalse(result["export_ready"])
        self.assertEqual(stats["version_status"]["1"], "partial")
        self.assertEqual(len(stats["bibtex_conflicts"]), 1)
        self.assertEqual(stats["bibtex_conflicts"][0]["citation_key"], "Sato")


if __name__ == "__main__":
    unittest.main()
