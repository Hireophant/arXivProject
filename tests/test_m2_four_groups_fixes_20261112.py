"""Regression and verification tests for the 4 M2 bug groups:
1. defcitealias display label overrides real citation key.
2. Key-list macro expansion inconsistent across cite command variants.
3. BibTeX selector cuts entry inside field.
4. Lookahead math closer handles providecommand incorrectly.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from src.m2.bib import fast_bib_parse, select_entries
from src.m2.hierarchy import build_tree
from src.m2.macros import expand_equation_macros, has_macro_candidate
from src.m2.normalize import cite_keys, rename_cites, split_sentences
from src.m2.run_m2 import process_paper


class TestGroup1DefcitealiasDisplayLabel(unittest.TestCase):
    """Group 1: defcitealias display label must not override real citation key."""

    def test_alias_display_label_does_not_override_normal_cite(self) -> None:
        # User defined \defcitealias{paperA}{paperB}, then cites \cite{paperB}
        tex = r"\defcitealias{paperA}{paperB} \cite{paperB}"
        keys = cite_keys(tex)
        self.assertEqual(keys, ["paperB"], "cite{paperB} must cite paperB, not paperA")

    def test_citetalias_and_citepalias_use_correct_reference_key(self) -> None:
        # Standard natbib: \citetalias{key} takes the citation key
        tex = (
            r"\defcitealias{paperA}{DisplayLabelA}"
            r"\citetalias{paperA} and \citepalias{paperA} and \cite{paperB}"
        )
        keys = cite_keys(tex)
        self.assertEqual(keys, ["paperA", "paperA", "paperB"])

    def test_defcitealias_declaration_is_not_a_citation(self) -> None:
        tex = r"\defcitealias{paperA}{paperB}"
        keys = cite_keys(tex)
        self.assertEqual(keys, [], "defcitealias declaration must not be counted as citation usage")

    def test_rename_cites_does_not_rename_display_label(self) -> None:
        tex = r"\defcitealias{paperA}{paperB} \cite{paperB}"
        rename_map = {"paperA": "renamedA", "paperB": "renamedB"}
        renamed = rename_cites(tex, rename_map)
        self.assertIn(r"\defcitealias{paperA}{paperB}", renamed, "Display label paperB must not be rewritten")
        self.assertIn(r"\cite{renamedB}", renamed, "Normal cite of paperB must be renamed to renamedB")

    def test_scoped_alias_redefinition(self) -> None:
        # Redefinition within scope
        tex = (
            r"\defcitealias{paperA}{LabelX}"
            r"{\defcitealias{paperC}{LabelX}\citetalias{paperC}}"
            r"\citetalias{paperA}"
        )
        keys = cite_keys(tex)
        self.assertEqual(keys, ["paperC", "paperA"])

    def test_full_process_alias_collision_ab(self) -> None:
        # Full process paper test with refs.bib containing paperA and paperB
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            prep_dir = tmp / "prep" / "test-alias"
            v1_dir = prep_dir / "sources" / "v1"
            v1_dir.mkdir(parents=True)

            meta = {
                "arxiv_id": "test-alias",
                "versions": [{"version": 1, "source_status": "ok"}],
            }
            (prep_dir / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")

            bib_content = (
                "@article{paperA, title={Paper A Title}, author={Author A}, year={2020}}\n"
                "@article{paperB, title={Paper B Title}, author={Author B}, year={2021}}\n"
            )
            (v1_dir / "refs.bib").write_text(bib_content, encoding="utf-8")

            # Document defines alias paperA -> paperB, but cites paperB!
            tex_content = (
                r"\documentclass{article}" "\n"
                r"\defcitealias{paperA}{paperB}" "\n"
                r"\begin{document}" "\n"
                r"We cite \cite{paperB}." "\n"
                r"\bibliography{refs}" "\n"
                r"\end{document}" "\n"
            )
            (v1_dir / "main.tex").write_text(tex_content, encoding="utf-8")

            out_dir = tmp / "out"
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            self.assertEqual(res["status"], "ok")

            stats_file = out_dir / "test-alias" / "stats.json"
            self.assertTrue(stats_file.is_file())
            stats = json.loads(stats_file.read_text(encoding="utf-8"))

            unresolved = stats.get("unresolved_citation_keys", {}).get("v1", [])
            self.assertNotIn("paperB", unresolved, "paperB must be resolved from refs.bib")
            self.assertEqual(len(unresolved), 0)

            # Check bibtex.jsonl has paperB, not paperA
            bib_file = out_dir / "test-alias" / "bibtex.jsonl"
            lines = [json.loads(line) for line in bib_file.read_text(encoding="utf-8").splitlines() if line]
            keys_in_bib = {e["citation_key"] for e in lines}
            self.assertIn("paperB", keys_in_bib)
            self.assertNotIn("paperA", keys_in_bib)
            self.assertTrue(stats.get("export_ready", False))


class TestGroup2KeyListMacroExpansion(unittest.TestCase):
    """Group 2: Key-list macro expansion across all 14 cite commands."""

    ALL_14_COMMANDS = [
        "cite",
        "citep",
        "citet",
        "citealp",
        "nocite",
        "parencite",
        "textcite",
        "autocite",
        "footcite",
        "supercite",
        "citeauthor",
        "citeyear",
        "Citet",
        "Citep",
    ]

    def test_all_14_commands_expand_key_list_macro(self) -> None:
        for cmd in self.ALL_14_COMMANDS:
            tex = (
                r"\newcommand{\Refs}{alpha,beta}" "\n"
                rf"\begin{{document}}Prior work \{cmd}{{\Refs}}.\end{{document}}"
            )
            expanded, diags = expand_equation_macros(tex)
            self.assertIn(
                f"\\{cmd}{{alpha,beta}}",
                expanded,
                f"Command \\{cmd} must expand \\Refs to alpha,beta; got:\n{expanded}",
            )
            self.assertEqual(diags, [])

    def test_star_and_optional_arguments(self) -> None:
        tex = (
            r"\newcommand{\Refs}{alpha,beta}" "\n"
            r"\begin{document}See \Citep*[see][p. 10]{\Refs}.\end{document}"
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn(r"\Citep*[see][p. 10]{alpha,beta}", expanded)
        self.assertEqual(diags, [])

    def test_mixed_literal_keys_and_macro(self) -> None:
        tex = (
            r"\newcommand{\Refs}{beta,gamma}" "\n"
            r"\begin{document}See \autocite{alpha,\Refs,delta}.\end{document}"
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn(r"\autocite{alpha,beta,gamma,delta}", expanded)

    def test_unresolved_citation_macro_diagnostic(self) -> None:
        tex = r"\begin{document}\cite{\UnknownMacro}\end{document}"
        expanded, diags = expand_equation_macros(tex)
        self.assertTrue(any("unsupported_citation_macro" in d for d in diags))
        self.assertIn(r"\cite{\UnknownMacro}", expanded, "Must not guess keys for unresolved macro")


class TestGroup3BibtexSelector(unittest.TestCase):
    """Group 3: BibTeX selector cuts entry inside field."""

    def test_fixture_entry_with_at_inside_title_field(self) -> None:
        fixture = (
            "@article{keep,\n"
            " title = {A demonstration:\n"
            "@article{fake, title={not a separate entry}}\n"
            "end of title},\n"
            " year = {2024}\n"
            "}\n"
            "@article{drop, title={D}, year={2025}}\n"
        )
        selected = select_entries(fixture, {"keep"})
        self.assertIn("keep", selected)
        self.assertIn("end of title", selected)
        self.assertNotIn("@article{drop", selected)

        # Must parse cleanly with fast_bib_parse
        entries = fast_bib_parse(selected)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["ID"], "keep")
        self.assertIn("end of title", entries[0]["title"])
        self.assertEqual(entries[0]["year"], "2024")

    def test_at_in_quoted_field_and_multiple_entries_same_line(self) -> None:
        fixture = (
            '@article{e1, title = "Email: user@example.com", year = 2021} '
            '@article{e2, title = "Second entry", year = 2022}'
        )
        selected = select_entries(fixture, {"e2"})
        self.assertIn("e2", selected)
        self.assertNotIn("e1", selected)
        entries = fast_bib_parse(selected)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["ID"], "e2")

    def test_at_in_comment_and_string_preamble(self) -> None:
        fixture = (
            "% @article{commented, title={Ignored}}\n"
            "@string{my_journal = {Journal of Testing}}\n"
            "@article{c1, journal = my_journal, title = {Title}, year = 2023}\n"
        )
        selected = select_entries(fixture, {"c1"})
        self.assertIn("my_journal", selected)
        self.assertIn("c1", selected)
        self.assertNotIn("commented", selected)
        entries = fast_bib_parse(selected)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["journal"], "Journal of Testing")


class TestGroup4LookaheadMathCloserProvidecommand(unittest.TestCase):
    """Group 4: Lookahead math closer handles providecommand correctly."""

    def test_lookahead_closer_with_existing_ee_and_providecommand(self) -> None:
        tex = (
            r"\documentclass{article}" "\n"
            r"\newcommand{\be}{\begin{equation}}" "\n"
            r"\newcommand{\ee}{\end{equation}}" "\n"
            r"\begin{document}" "\n"
            r"\be x=y \providecommand{\ee}{IGNORED}\ee" "\n"
            r"\end{document}"
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertEqual(diags, [], f"Expected 0 diagnostics, got: {diags}")
        self.assertIn(r"\begin{equation}", expanded)
        self.assertIn(r"\end{equation}", expanded)

        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        self.assertEqual(len(formulas), 1, "Must extract exactly 1 formula")
        self.assertIn("x=y", formulas[0].content)

    def test_full_process_lookahead_closer_providecommand(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            prep_dir = tmp / "prep" / "test-lookahead"
            v1_dir = prep_dir / "sources" / "v1"
            v1_dir.mkdir(parents=True)

            meta = {
                "arxiv_id": "test-lookahead",
                "versions": [{"version": 1, "source_status": "ok"}],
            }
            (prep_dir / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")

            tex_content = (
                r"\documentclass{article}" "\n"
                r"\newcommand{\be}{\begin{equation}}" "\n"
                r"\newcommand{\ee}{\end{equation}}" "\n"
                r"\begin{document}" "\n"
                r"\be a+b=c \providecommand{\ee}{IGNORED}\ee" "\n"
                r"\end{document}" "\n"
            )
            (v1_dir / "main.tex").write_text(tex_content, encoding="utf-8")

            out_dir = tmp / "out"
            res = process_paper(str(prep_dir), str(out_dir), force=True)
            self.assertEqual(res["status"], "ok")

            elements_file = out_dir / "test-lookahead" / "elements.jsonl"
            self.assertTrue(elements_file.is_file())
            elements = [json.loads(l) for l in elements_file.read_text(encoding="utf-8").splitlines() if l]
            formulas = [e for e in elements if e.get("kind") == "formula"]
            self.assertEqual(len(formulas), 1)
            self.assertIn("a+b=c", formulas[0]["content"])

    def test_lookahead_closer_providecommand_when_not_previously_defined(self) -> None:
        # providecommand acts like newcommand when not defined
        tex = (
            r"\documentclass{article}" "\n"
            r"\newcommand{\be}{\begin{equation}}" "\n"
            r"\begin{document}" "\n"
            r"\be x=y \providecommand{\ee}{\end{equation}}\ee" "\n"
            r"\end{document}"
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertEqual(diags, [])
        self.assertIn(r"\begin{equation}", expanded)
        self.assertIn(r"\end{equation}", expanded)

    def test_lookahead_closer_renewcommand_validly_changes_definition(self) -> None:
        # renewcommand does change the definition
        tex = (
            r"\documentclass{article}" "\n"
            r"\newcommand{\be}{\begin{equation}}" "\n"
            r"\newcommand{\ee}{\end{equation}}" "\n"
            r"\begin{document}" "\n"
            r"\be x=y \renewcommand{\ee}{NOT_CLOSER}\ee" "\n"
            r"\end{document}"
        )
        expanded, diags = expand_equation_macros(tex)
        # Here \ee was validly changed by renewcommand, so it should be unmatched
        self.assertTrue(any("unmatched_math_opener" in d for d in diags))


if __name__ == "__main__":
    unittest.main()
