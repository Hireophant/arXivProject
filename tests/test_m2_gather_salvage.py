from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.m2.gather import flatten


def write(directory: Path, name: str, text: str) -> None:
    target = directory / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


class GatherSalvageTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_main_beats_standalone_supplement_without_ambiguity(self) -> None:
        write(self.dir, "main.tex", "\\documentclass{article}\\begin{document}Main.\\end{document}")
        write(self.dir, "SI.tex", "\\documentclass{article}\\begin{document}Supplement.\\end{document}")
        result = flatten(self.dir)
        self.assertEqual(result.root, "main.tex")
        self.assertNotIn("multiple_root_candidates", "\n".join(result.diagnostics))

    def test_two_non_secondary_manuscripts_remain_ambiguous(self) -> None:
        write(self.dir, "draft_a.tex", "\\documentclass{article}\\begin{document}A.\\end{document}")
        write(self.dir, "draft_b.tex", "\\documentclass{article}\\begin{document}B.\\end{document}")
        result = flatten(self.dir)
        self.assertIn("multiple_root_candidates", "\n".join(result.diagnostics))

    def test_formal_include_parameter_is_not_missing_file(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\newcommand{\\partfile}[1]{\\input{#1}}"
            "\\begin{document}Body.\\end{document}",
        )
        result = flatten(self.dir)
        self.assertEqual(result.missing_files, [])
        self.assertIn("\\input{#1}", result.text)

    def test_formal_include_in_uncalled_environment_is_not_missing_file(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\newenvironment{localsize}[1]"
            "{\\input{bk#1.clo}}{\\par}"
            "\\begin{document}Body.\\end{document}",
        )
        result = flatten(self.dir)
        self.assertEqual(result.missing_files, [])
        self.assertIn("\\input{bk#1.clo}", result.text)

    def test_called_environment_dynamic_include_is_not_silently_accepted(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\newenvironment{localsize}[1]"
            "{\\input{bk#1.clo}}{\\par}"
            "\\begin{document}\\begin{localsize}{12}Body\\end{localsize}\\end{document}",
        )
        result = flatten(self.dir)
        self.assertIn("bk#1.clo", result.missing_files)

    def test_called_dynamic_include_is_not_silently_accepted(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\newcommand{\\partfile}[1]{\\input{#1}}"
            "\\begin{document}\\partfile{missing.tex}\\end{document}",
        )
        result = flatten(self.dir)
        self.assertIn("#1", result.missing_files)

    def test_conditional_in_verbatim_is_left_literal(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\begin{document}"
            "\\begin{verbatim}\\IfFileExists{absent.tex}{TRUE}{FALSE}\\end{verbatim}"
            "\\end{document}",
        )
        result = flatten(self.dir)
        self.assertIn("\\IfFileExists{absent.tex}{TRUE}{FALSE}", result.text)

    def test_conditional_in_uncalled_macro_is_left_literal(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\newcommand{\\optional}{"
            "\\IfFileExists{absent.tex}{TRUE}{FALSE}}"
            "\\begin{document}Body.\\end{document}",
        )
        result = flatten(self.dir)
        self.assertIn("\\IfFileExists{absent.tex}{TRUE}{FALSE}", result.text)

    def test_selected_nested_conditional_is_resolved(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\begin{document}"
            "\\IfFileExists{outer.tex}{OUTER}{\\IfFileExists{inner.tex}{INNER}{FALLBACK}}"
            "\\end{document}",
        )
        result = flatten(self.dir)
        self.assertIn("FALLBACK", result.text)
        self.assertNotIn("IfFileExists", result.text)

    def test_active_dynamic_include_stays_missing(self) -> None:
        write(
            self.dir,
            "main.tex",
            "\\documentclass{article}\\begin{document}\\input{#1}\\end{document}",
        )
        result = flatten(self.dir)
        self.assertEqual(result.missing_files, ["#1"])


if __name__ == "__main__":
    unittest.main()
