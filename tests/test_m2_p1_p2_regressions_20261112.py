"""Regression tests for P1 (providecommand in subscope) and P2 (code protection across pipeline).

Verifies:
1. P1: providecommand in subscope does not throw KeyError, respects LaTeX scoping,
   does not shadow outer definitions, handles wrapper/cite_wrapper/non-math,
   restores outer definition on scope exit, preserves prose/formulas,
   and works end-to-end through process_paper.
2. P2: code protection across pipeline (minted, verbatim, lstlisting, Verbatim,
   highlighting, shaded, code, alltt, inline verb/lstinline with options/delimiters),
   commands inside code preserved verbatim, commands outside code processed properly,
   macro declarations inside code do not leak or alter active definitions,
   literal braces/dollar/%/backslash inside code do not corrupt subsequent parsing,
   empty/adjacent code blocks, code in list/section, and end-to-end JSONL verification.
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from src.m2.hierarchy import Node, build_tree, find_code_span_end
from src.m2.macros import expand_equation_macros
from src.m2.normalize import clean, cite_keys, split_sentences
from src.m2.run_m2 import _normalize_tree, process_paper
import src.m2.normalize as norm


class TestP1ProvidecommandInGroup(unittest.TestCase):
    """P1: providecommand in subscopes must not crash and must respect LaTeX semantics."""

    def test_reproduced_input_no_keyerror(self) -> None:
        """Original reproduced probe: providecommand inside group when outer definition exists."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "{\\providecommand{\\eq}[1]{#1}\\eq{x=y}}\n"
            "\\end{document}\n"
        )
        # In broken code: threw KeyError: 'eq'
        expanded, diags = expand_equation_macros(tex)
        self.assertNotIn("unmatched", str(diags))
        self.assertIn(r"\begin{equation}x=y\end{equation}", expanded)

        root = build_tree(expanded, split_sentences)
        _normalize_tree(root, norm, {})
        kinds = [n.kind for n, _ in root.walk()]
        self.assertIn("formula", kinds)
        formulas = [n.content for n, _ in root.walk() if n.kind == "formula"]
        self.assertTrue(any("x=y" in f for f in formulas))

    def test_provide_when_no_prior_definition(self) -> None:
        """providecommand when macro is not defined in any outer scope."""
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "{\\providecommand{\\myformula}[1]{\\begin{equation}#1\\end{equation}}\\myformula{a+b=c}}\n"
            "Outside \\myformula{d+e=f}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        self.assertIn(r"\begin{equation}a+b=c\end{equation}", expanded)
        # Outside the group, \\myformula is no longer defined, so it remains literal
        self.assertIn(r"Outside \myformula{d+e=f}", expanded)

    def test_nested_groups_provide_no_shadowing(self) -> None:
        """Deeply nested groups with providecommand must not shadow outer definition."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "{\n"
            "  \\providecommand{\\eq}[1]{\\begin{align}#1\\end{align}}\n"
            "  {\n"
            "    \\providecommand{\\eq}[1]{\\begin{gather}#1\\end{gather}}\n"
            "    \\eq{k=1}\n"
            "  }\n"
            "  \\eq{k=2}\n"
            "}\n"
            "\\eq{k=3}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        # Outer definition (equation) must be used everywhere because providecommand never shadows
        self.assertEqual(expanded.count(r"\begin{equation}k=1\end{equation}"), 1)
        self.assertEqual(expanded.count(r"\begin{equation}k=2\end{equation}"), 1)
        self.assertEqual(expanded.count(r"\begin{equation}k=3\end{equation}"), 1)
        self.assertNotIn(r"\begin{align}", expanded)
        self.assertNotIn(r"\begin{gather}", expanded)

    def test_provide_cite_wrapper_and_non_math(self) -> None:
        """providecommand with cite wrappers and non-math definitions."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\mycite}[1]{\\cite{#1}}\n"
            "\\begin{document}\n"
            "{\\providecommand{\\mycite}[1]{\\textbf{#1}}\\mycite{einstein1905}}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        # Since \\mycite was already defined as cite wrapper, providecommand does not shadow
        self.assertIn(r"\cite{einstein1905}", expanded)

    def test_exit_group_restores_outer_definition(self) -> None:
        """Shadowing via renewcommand inside group is restored upon group exit."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "Before \\eq{1=1}\n"
            "{\\renewcommand{\\eq}[1]{\\textbf{#1}}\\eq{2=2}}\n"
            "After \\eq{3=3}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        self.assertIn(r"\begin{equation}1=1\end{equation}", expanded)
        # Inside group: renewcommand shadowed it with non-math
        self.assertIn(r"\eq{2=2}", expanded)
        # Outside group: restored to equation wrapper
        self.assertIn(r"\begin{equation}3=3\end{equation}", expanded)

    def test_prose_before_and_after_macro_preserved(self) -> None:
        """Sentence content immediately before and after wrapper call is preserved."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "Prefix sentence.\n"
            "{\\providecommand{\\eq}[1]{#1}\\eq{E=mc^2}}\n"
            "Suffix sentence.\n"
            "\\end{document}\n"
        )
        root = build_tree(expand_equation_macros(tex)[0], split_sentences)
        _normalize_tree(root, norm, {})
        sentences = [n.content for n, _ in root.walk() if n.kind == "sentence"]
        self.assertTrue(any("Prefix sentence." in s for s in sentences))
        self.assertTrue(any("Suffix sentence." in s for s in sentences))

    def test_process_paper_integration_p1(self) -> None:
        """Full process_paper execution with providecommand probe."""
        tex_content = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "\\section{Introduction}\n"
            "We introduce the main model.\n"
            "{\\providecommand{\\eq}[1]{#1}\\eq{L_\\mu = 0}}\n"
            "Conclusion of the paragraph.\n"
            "\\end{document}\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            prep_dir = Path(tmpdir) / "prep" / "test-p1"
            v1_dir = prep_dir / "sources" / "v1"
            v1_dir.mkdir(parents=True, exist_ok=True)
            out_dir = Path(tmpdir) / "out"
            (v1_dir / "main.tex").write_text(tex_content, encoding="utf-8")
            (prep_dir / "metadata.json").write_text(
                json.dumps({"arxiv_id": "test-p1", "versions": [{"version": 1, "source_status": "ok"}]}),
                encoding="utf-8",
            )
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            self.assertEqual(res["status"], "ok")

            elements_file = out_dir / "test-p1" / "elements.jsonl"
            self.assertTrue(elements_file.is_file())
            elements = [json.loads(line) for line in elements_file.read_text(encoding="utf-8").splitlines() if line]
            kinds = {el["kind"] for el in elements}
            self.assertIn("formula", kinds)
            formulas = [el["content"] for el in elements if el["kind"] == "formula"]
            self.assertTrue(any(r"L_\mu = 0" in f for f in formulas))


class TestP2CodeProtectionAcrossPipeline(unittest.TestCase):
    """P2: Code environments and inline code must be protected across the entire pipeline."""

    def test_reproduced_minted_not_expanded(self) -> None:
        """Case 2A: Macro wrapper inside minted environment must NOT be expanded."""
        tex = (
            "\\documentclass{article}\n"
            "\\usepackage{minted}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "\\begin{minted}{tex}\n"
            "\\eq{x=y}\n"
            "\\end{minted}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        # Inside minted, \\eq{x=y} must remain literal
        self.assertIn(r"\eq{x=y}", expanded)
        self.assertNotIn(r"\begin{equation}x=y\end{equation}", expanded)

        root = build_tree(expanded, split_sentences)
        _normalize_tree(root, norm, {})
        formulas = [n.content for n, _ in root.walk() if n.kind == "formula"]
        self.assertEqual(len(formulas), 0)
        sentences = [n.content for n, _ in root.walk() if n.kind == "sentence"]
        self.assertTrue(any(r"\eq{x=y}" in s for s in sentences))

    def test_reproduced_verbatim_bstctlcite_not_deleted(self) -> None:
        """Case 2B: bstctlcite inside verbatim must NOT be deleted."""
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Before.\n"
            "\\begin{verbatim}\n"
            "\\bstctlcite{IEEEexample:BSTcontrol}\n"
            "\\end{verbatim}\n"
            "After.\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        root = build_tree(expanded, split_sentences)
        _normalize_tree(root, norm, {})
        sentences = [n.content for n, _ in root.walk() if n.kind == "sentence"]
        self.assertTrue(any("Before." in s for s in sentences))
        self.assertTrue(any(r"\bstctlcite{IEEEexample:BSTcontrol}" in s for s in sentences))
        self.assertTrue(any("After." in s for s in sentences))

    def test_same_macro_inside_and_outside_code(self) -> None:
        """Same macro appearing both inside and outside code: outside expanded, inside literal."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "Real formula: \\eq{A=B}\n"
            "\\begin{minted}{tex}\n"
            "Code example: \\eq{C=D}\n"
            "\\end{minted}\n"
            "Another real formula: \\eq{E=F}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        self.assertIn(r"\begin{equation}A=B\end{equation}", expanded)
        self.assertIn(r"\eq{C=D}", expanded)
        self.assertIn(r"\begin{equation}E=F\end{equation}", expanded)

    def test_declaration_inside_code_does_not_affect_outside(self) -> None:
        """Macro declaration inside code block must not alter active definitions outside."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "\\begin{verbatim}\n"
            "\\renewcommand{\\eq}[1]{OVERWRITTEN}\n"
            "\\end{verbatim}\n"
            "Formula after code: \\eq{x_1=y_1}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        # Outside formula must expand with original equation wrapper
        self.assertIn(r"\begin{equation}x_1=y_1\end{equation}", expanded)
        # Verbatim block must be preserved verbatim
        self.assertIn(r"\renewcommand{\eq}[1]{OVERWRITTEN}", expanded)
        # But the formula after code was NOT overwritten
        self.assertNotIn(r"Formula after code: OVERWRITTEN", expanded)

    def test_special_characters_inside_code(self) -> None:
        """Braces, dollar, %, backslash inside code must not corrupt subsequent parsing."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "\\begin{verbatim}\n"
            "{ unclosed brace\n"
            "$math mode$\n"
            "% not a comment line\n"
            "\\undefined\\command\n"
            "\\end{verbatim}\n"
            "Follow-up sentence.\n"
            "\\eq{z=10}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        self.assertIn(r"\begin{equation}z=10\end{equation}", expanded)
        root = build_tree(expanded, split_sentences)
        _normalize_tree(root, norm, {})
        sentences = [n.content for n, _ in root.walk() if n.kind == "sentence"]
        self.assertTrue(any("Follow-up sentence." in s for s in sentences))
        formulas = [n.content for n, _ in root.walk() if n.kind == "formula"]
        self.assertTrue(any("z=10" in f for f in formulas))

    def test_empty_and_adjacent_code_blocks(self) -> None:
        """Empty code blocks and adjacent code blocks."""
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\begin{verbatim}\n"
            "\\end{verbatim}\n"
            "\\begin{lstlisting}\n"
            "Block 1\n"
            "\\end{lstlisting}\n"
            "\\begin{lstlisting}\n"
            "Block 2\n"
            "\\end{lstlisting}\n"
            "End.\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        root = build_tree(expanded, split_sentences)
        _normalize_tree(root, norm, {})
        sentences = [n.content for n, _ in root.walk() if n.kind == "sentence"]
        self.assertTrue(any("Block 1" in s for s in sentences))
        self.assertTrue(any("Block 2" in s for s in sentences))
        self.assertTrue(any("End." in s for s in sentences))

    def test_code_in_list_and_section(self) -> None:
        """Code block nested in enumerate list and section."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "\\section{Code Section}\n"
            "\\begin{enumerate}\n"
            "\\item Here is code:\n"
            "\\begin{verbatim}\n"
            "\\eq{inside_list}\n"
            "\\end{verbatim}\n"
            "\\item And here is math: \\eq{outside_list}\n"
            "\\end{enumerate}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        self.assertIn(r"\eq{inside_list}", expanded)
        self.assertIn(r"\begin{equation}outside_list\end{equation}", expanded)

    def test_inline_code_variations(self) -> None:
        """Inline code: verb, verb*, lstinline with options and various delimiters."""
        tex = (
            "\\documentclass{article}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "Test 1: \\verb|\\eq{v1}|\n"
            "Test 2: \\verb*+\\eq{v2}+\n"
            "Test 3: \\lstinline[language=Python]|\\eq{v3}|\n"
            "Test 4: \\lstinline{\\eq{v4}}\n"
            "Real formula: \\eq{real=1}\n"
            "\\end{document}\n"
        )
        expanded, _ = expand_equation_macros(tex)
        self.assertIn(r"\verb|\eq{v1}|", expanded)
        self.assertIn(r"\verb*+\eq{v2}+", expanded)
        self.assertIn(r"\lstinline[language=Python]|\eq{v3}|", expanded)
        self.assertIn(r"\lstinline{\eq{v4}}", expanded)
        self.assertIn(r"\begin{equation}real=1\end{equation}", expanded)

    def test_supported_environments_covered(self) -> None:
        """Check all required code environments are recognized by find_code_span_end."""
        envs = [
            "verbatim", "verbatim*", "Verbatim", "lstlisting", "lstlisting*",
            "minted", "minted*", "highlighting", "shaded", "code", "alltt"
        ]
        for env in envs:
            sample = f"\\begin{{{env}}}\ncode content\n\\end{{{env}}}"
            span = find_code_span_end(sample, 0)
            self.assertEqual(span, len(sample), f"Failed to match environment: {env}")

    def test_process_paper_integration_p2(self) -> None:
        """Full process_paper execution with minted and verbatim code examples."""
        tex_content = (
            "\\documentclass{article}\n"
            "\\usepackage{minted}\n"
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "\\begin{document}\n"
            "\\section{Code Demo}\n"
            "Here is the minted snippet:\n"
            "\\begin{minted}{tex}\n"
            "\\eq{literal_minted}\n"
            "\\end{minted}\n"
            "Here is the verbatim snippet:\n"
            "\\begin{verbatim}\n"
            "\\bstctlcite{IEEEexample:BSTcontrol}\n"
            "\\end{verbatim}\n"
            "And real equation: \\eq{real_eq=1}\n"
            "\\end{document}\n"
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            prep_dir = Path(tmpdir) / "prep" / "test-p2"
            v1_dir = prep_dir / "sources" / "v1"
            v1_dir.mkdir(parents=True, exist_ok=True)
            out_dir = Path(tmpdir) / "out"
            (v1_dir / "main.tex").write_text(tex_content, encoding="utf-8")
            (prep_dir / "metadata.json").write_text(
                json.dumps({"arxiv_id": "test-p2", "versions": [{"version": 1, "source_status": "ok"}]}),
                encoding="utf-8",
            )
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            self.assertEqual(res["status"], "ok")

            elements_file = out_dir / "test-p2" / "elements.jsonl"
            self.assertTrue(elements_file.is_file())
            elements = [json.loads(line) for line in elements_file.read_text(encoding="utf-8").splitlines() if line]
            formulas = [el["content"] for el in elements if el["kind"] == "formula"]
            # Exactly 1 real formula must be extracted (NOT the one in minted)
            self.assertEqual(len(formulas), 1)
            self.assertIn("real_eq=1", formulas[0])
            self.assertNotIn("literal_minted", formulas[0])

            sentences = [el["content"] for el in elements if el["kind"] == "sentence"]
            # Both code snippets must be preserved in sentences
            self.assertTrue(any(r"\eq{literal_minted}" in s for s in sentences))
            self.assertTrue(any(r"\bstctlcite{IEEEexample:BSTcontrol}" in s for s in sentences))


if __name__ == "__main__":
    unittest.main()
