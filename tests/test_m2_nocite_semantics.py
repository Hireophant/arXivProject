import json
import tempfile
import unittest
from pathlib import Path

from src.m2.normalize import clean
from src.m2.run_m2 import process_paper


class NociteSemanticsTests(unittest.TestCase):
    def test_missing_nocite_is_audited_without_becoming_a_sentence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paper = root / "raw" / "2603-00001"
            version = paper / "v1"
            version.mkdir(parents=True)
            (paper / "metadata.json").write_text(
                json.dumps({"arxiv_id": "2603-00001", "versions": [{"version": "v1", "source_status": "ok"}]}),
                encoding="utf-8",
            )
            (version / "main.tex").write_text(
                r"\documentclass{article}\begin{document}A sentence \cite{real}."
                r"\nocite{missing,hidden}\bibliography{refs}\end{document}",
                encoding="utf-8",
            )
            (version / "refs.bib").write_text(
                "@article{real, title={Real work}, author={A. Author}, year={2020}}\n"
                "@article{hidden, title={Hidden work}, author={B. Author}, year={2021}}\n",
                encoding="utf-8",
            )
            result = process_paper(str(paper), str(root / "out"))
            output = root / "out" / "2603-00001"
            stats = json.loads((output / "stats.json").read_text(encoding="utf-8"))
            elements = [
                json.loads(line)
                for line in (output / "elements.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            bibtex = [
                json.loads(line)
                for line in (output / "bibtex.jsonl").read_text(encoding="utf-8").splitlines()
            ]

        self.assertTrue(result["export_ready"])
        self.assertEqual(stats["unresolved_citation_keys"], {})
        self.assertEqual(stats["unresolved_nocite_keys"], {"v1": ["missing"]})
        self.assertFalse(any("\\nocite" in element["content"] for element in elements))
        self.assertEqual({entry["citation_key"] for entry in bibtex}, {"real", "hidden"})

    def test_cleanup_keeps_literal_nocite(self):
        literal = r"\begin{verbatim}\nocite{example}\end{verbatim}"
        self.assertEqual(clean(literal), literal)


if __name__ == "__main__":
    unittest.main()
