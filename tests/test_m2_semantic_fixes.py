"""Regression tests for semantic fixes in M2 hierarchy and bibliography extraction.

Verifies:
1. \\endgroup, \\endinsert, \\endinput are not matched as bare \\end.
2. Termination tokens in declarations/verbatim do not cut document body.
3. Bare \\end and \\bye are handled correctly.
4. Literal dollar in verbatim, Highlighting, and Shaded does not swallow subsequent headings or body.
5. Inline math, \\partial, display math, and equation aliases remain correct.
6. Bibliography at end and in middle of document are excluded from hierarchy.
7. References followed by acknowledgements and appendix preserve posterior content.
8. CSLReferences and references environments do not leak into hierarchy.
9. \\bibitem inside code/verbatim is not treated as active bibliography.
"""

from __future__ import annotations

import unittest

from src.m2.bib import extract, iter_bibitems
from src.m2.hierarchy import _extract_document_body, build_tree
from src.m2.normalize import split_sentences


class TestPlainTexTermination(unittest.TestCase):
    def test_endgroup_endinsert_endinput_not_matched_as_bare_end(self) -> None:
        source = (
            r"\def\helperA{\endgroup}" "\n"
            r"\def\helperB{\endinsert}" "\n"
            r"\def\helperC{\endinput}" "\n"
            r"Body must survive." "\n"
            r"\bye" "\n"
            r"Outside document."
        )
        extracted = _extract_document_body(source)
        self.assertIn("Body must survive.", extracted)
        self.assertNotIn("Outside document.", extracted)
        self.assertTrue(extracted.endswith("Body must survive.\n"))

    def test_termination_token_inside_declaration_does_not_cut_body(self) -> None:
        # \end inside macro replacement text
        source_def = r"\def\helper{\end} Body must survive.\bye Outside."
        extracted_def = _extract_document_body(source_def)
        self.assertIn("Body must survive.", extracted_def)
        self.assertNotIn("Outside.", extracted_def)

        # \let\oldend=\end
        source_let = r"\let\oldend=\end Body must survive.\bye Outside."
        extracted_let = _extract_document_body(source_let)
        self.assertIn("Body must survive.", extracted_let)
        self.assertNotIn("Outside.", extracted_let)

        # \newcommand{\helper}{\end}
        source_new = r"\newcommand{\helper}{\end} Body must survive.\bye Outside."
        extracted_new = _extract_document_body(source_new)
        self.assertIn("Body must survive.", extracted_new)
        self.assertNotIn("Outside.", extracted_new)

    def test_bare_end_and_bye_handled_correctly(self) -> None:
        # Bare \bye
        source_bye = "Body text here.\n\\bye\nOutside text."
        self.assertEqual(_extract_document_body(source_bye).strip(), "Body text here.")

        # Bare \end in Plain TeX
        source_end = "Body text here.\n\\end\nOutside text."
        self.assertEqual(_extract_document_body(source_end).strip(), "Body text here.")

        # \end{env} is NOT bare \end
        source_env = (
            "\\begin{myenv}Enclosed.\\end{myenv} Body continues.\n"
            "\\bye\nOutside."
        )
        extracted_env = _extract_document_body(source_env)
        self.assertIn("Body continues.", extracted_env)
        self.assertNotIn("Outside.", extracted_env)

        # LaTeX documentclass without document body returns empty
        source_preamble = "\\documentclass{article}\n\\usepackage{amsmath}\n% no body"
        self.assertEqual(_extract_document_body(source_preamble), "")

        # LaTeX standard document
        source_latex = "\\documentclass{article}\n\\begin{document}\nReal LaTeX body.\n\\end{document}\nTrailing."
        self.assertEqual(_extract_document_body(source_latex).strip(), "Real LaTeX body.")

    def test_termination_in_verbatim_does_not_cut_body(self) -> None:
        source = (
            r"\begin{verbatim}" "\n"
            r"\bye" "\n"
            r"\end" "\n"
            r"\end{verbatim}" "\n"
            r"Body after verbatim." "\n"
            r"\bye" "\n"
            r"Outside."
        )
        extracted = _extract_document_body(source)
        self.assertIn("Body after verbatim.", extracted)
        self.assertNotIn("Outside.", extracted)


class TestCodeVerbatimProtection(unittest.TestCase):
    def test_verbatim_literal_dollar_does_not_swallow_heading_or_body(self) -> None:
        source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Body before code.\n"
            "\\begin{verbatim}\n"
            "$value\n"
            "\\end{verbatim}\n"
            "\\section*{References}\n"
            "\\begin{CSLReferences}{1}{1}\n"
            "\\bibitem{x} This is a reference.\n"
            "\\end{CSLReferences}\n"
            "\\end{document}\n"
        )
        tree = build_tree(source, split_sentences)
        nodes = list(tree.walk())
        contents = [n.content for n, _ in nodes]

        self.assertIn("Body before code.", contents)
        self.assertIn("$value", contents)
        self.assertFalse(any("bibitem" in c for c in contents))
        self.assertFalse(any("\\section" in c for c in contents))

    def test_highlighting_and_shaded_literal_dollar(self) -> None:
        source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\begin{Shaded}\n"
            "\\begin{Highlighting}[]\n"
            "df$M_star <- 10\n"
            "\\end{Highlighting}\n"
            "\\end{Shaded}\n"
            "\\section{Analysis}\n"
            "Analysis prose text.\n"
            "\\end{document}\n"
        )
        tree = build_tree(source, split_sentences)
        nodes = list(tree.walk())
        section_nodes = [n for n, _ in nodes if n.kind == "section"]
        sentence_nodes = [n for n, _ in nodes if n.kind == "sentence"]

        self.assertTrue(any(n.content == "Analysis" for n in section_nodes))
        self.assertTrue(any("Analysis prose text." in n.content for n in sentence_nodes))
        self.assertTrue(any("M_star" in n.content for n in sentence_nodes))

    def test_inline_verb_literal_dollar(self) -> None:
        source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Check \\verb|$param| in configuration.\n"
            "\\section{Next Steps}\n"
            "We proceed with the experiment.\n"
            "\\end{document}\n"
        )
        tree = build_tree(source, split_sentences)
        nodes = list(tree.walk())
        section_nodes = [n for n, _ in nodes if n.kind == "section"]

        self.assertTrue(any(n.content == "Next Steps" for n in section_nodes))

    def test_inline_math_partial_and_display_math_preserved(self) -> None:
        source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "The partial derivative $\\partial_H f$ is well-defined.\n"
            "$$\\int_0^1 f(x) dx = 1$$\n"
            "\\[g(x) = x^2\\]\n"
            "\\section{Conclusion}\n"
            "Final remarks.\n"
            "\\end{document}\n"
        )
        tree = build_tree(source, split_sentences)
        nodes = list(tree.walk())
        formulas = [n for n, _ in nodes if n.kind == "formula"]
        sections = [n for n, _ in nodes if n.kind == "section"]

        self.assertEqual(len(formulas), 2)
        self.assertTrue(any(n.content == "Conclusion" for n in sections))
        self.assertTrue(any("\\partial_H f" in n.content for n, _ in nodes if n.kind == "sentence"))


class TestBibliographyHandling(unittest.TestCase):
    def test_cslreferences_and_references_excluded_from_hierarchy(self) -> None:
        # CSLReferences
        csl_source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Text before references.\n"
            "\\begin{CSLReferences}{1}{1}\n"
            "\\bibitem[Mor]{mor2022} Mor, M. 2022. Title.\n"
            "\\end{CSLReferences}\n"
            "\\end{document}\n"
        )
        tree_csl = build_tree(csl_source, split_sentences)
        csl_contents = [n.content for n, _ in tree_csl.walk()]
        self.assertIn("Text before references.", csl_contents)
        self.assertFalse(any("bibitem" in c for c in csl_contents))

        # references environment
        ref_source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Text before references.\n"
            "\\begin{references}\n"
            "\\bibitem{Shen:2019} C. W. Shen et al.\n"
            "\\end{references}\n"
            "\\end{document}\n"
        )
        tree_ref = build_tree(ref_source, split_sentences)
        ref_contents = [n.content for n, _ in tree_ref.walk()]
        self.assertIn("Text before references.", ref_contents)
        self.assertFalse(any("bibitem" in c for c in ref_contents))

    def test_references_in_middle_and_end_of_document(self) -> None:
        # In middle
        middle_source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\section{Methods}\n"
            "Method description.\n"
            "\\begin{references}\n"
            "\\bibitem{r1} Ref 1.\n"
            "\\end{references}\n"
            "\\section{Discussion}\n"
            "Discussion follows references.\n"
            "\\end{document}\n"
        )
        tree_middle = build_tree(middle_source, split_sentences)
        sections = [n.content for n, _ in tree_middle.walk() if n.kind == "section"]
        sentences = [n.content for n, _ in tree_middle.walk() if n.kind == "sentence"]

        self.assertIn("Methods", sections)
        self.assertIn("Discussion", sections)
        self.assertIn("Method description.", sentences)
        self.assertIn("Discussion follows references.", sentences)
        self.assertFalse(any("bibitem" in s for s in sentences))

    def test_references_followed_by_acknowledgements_and_appendix(self) -> None:
        source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Main document body.\n"
            "\\section*{References}\n"
            "\\begin{CSLReferences}{1}{1}\n"
            "\\bibitem{x} Reference X.\n"
            "\\end{CSLReferences}\n"
            "\\section*{Acknowledgements}\n"
            "We thank the laboratory members.\n"
            "\\appendix\n"
            "\\section{Proof of Main Theorem}\n"
            "Detailed proof text.\n"
            "\\end{document}\n"
        )
        tree = build_tree(source, split_sentences)
        nodes = list(tree.walk())
        sections = [n.content for n, _ in nodes if n.kind == "section"]
        sentences = [n.content for n, _ in nodes if n.kind == "sentence"]

        self.assertIn("Acknowledgements", sections)
        self.assertIn("Proof of Main Theorem", sections)
        self.assertIn("We thank the laboratory members.", sentences)
        self.assertIn("Detailed proof text.", sentences)
        self.assertFalse(any("bibitem" in s for s in sentences))

    def test_bibitem_in_verbatim_not_extracted_as_active_bibliography(self) -> None:
        source = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "Here is how to format a citation:\n"
            "\\begin{verbatim}\n"
            "\\bibitem{code_example} Author. Title. 2024.\n"
            "\\end{verbatim}\n"
            "\\section*{References}\n"
            "\\begin{references}\n"
            "\\bibitem{actual_ref} Real Author. Real Work. 2025.\n"
            "\\end{references}\n"
            "\\end{document}\n"
        )
        # 1. Check tree: verbatim sentence kept, active bibitem excluded
        tree = build_tree(source, split_sentences)
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertTrue(any("code_example" in s for s in sentences))
        self.assertFalse(any("actual_ref" in s for s in sentences))

        # 2. Check bib extraction: code_example NOT extracted, actual_ref IS extracted
        bib_items = iter_bibitems(source)
        keys = [k for k, _, _ in bib_items]
        self.assertNotIn("code_example", keys)
        self.assertIn("actual_ref", keys)


class TestInlineCodeOptionsAndLists(unittest.TestCase):
    def test_probe_lstinline_with_options_preserves_enumerate(self) -> None:
        source = (
            r"\documentclass{article}\begin{document}" "\n"
            r"Intro \lstinline[language=c]!x!." "\n"
            r"\begin{enumerate}" "\n"
            r"\item One \lstinline[language=c]!y!." "\n"
            r"\item Two." "\n"
            r"\end{enumerate}" "\n"
            r"\end{document}"
        )
        tree = build_tree(source, split_sentences)
        # Verify structure: document -> sentence, list(enumerate) -> item -> sentence
        children = tree.children
        self.assertTrue(any(c.kind == "sentence" and r"\lstinline[language=c]!x!." in c.content for c in children))

        list_nodes = [c for c in children if c.kind == "list"]
        self.assertEqual(len(list_nodes), 1)
        enum_list = list_nodes[0]
        self.assertEqual(enum_list.content, "enumerate")

        # Two item nodes
        items = enum_list.children
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].kind, "item")
        self.assertEqual(items[1].kind, "item")

        # Item 1 contains sentence with y
        item1_sentences = [c.content for c in items[0].children if c.kind == "sentence"]
        self.assertTrue(any(r"\lstinline[language=c]!y!." in s for s in item1_sentences))

        # Item 2 contains sentence Two.
        item2_sentences = [c.content for c in items[1].children if c.kind == "sentence"]
        self.assertTrue(any("Two." in s for s in item2_sentences))

        # No raw \item sentences in document root
        for c in children:
            if c.kind == "sentence":
                self.assertFalse(c.content.startswith(r"\item"))

    def test_inline_code_delimiters_and_options(self) -> None:
        variants = [
            r"Intro \lstinline[language=c]!x!.\section{SecA} Body A.",
            r"Intro \lstinline[language=c]{x}.\section{SecB} Body B.",
            r"Intro \lstinline!x!.\section{SecC} Body C.",
            r"Intro \lstinline{x}.\section{SecD} Body D.",
            r"Intro \verb|x|.\section{SecE} Body E.",
            r"Intro \verb*|x|.\section{SecF} Body F.",
            r"Intro \verb[x[.\section{SecG} Body G.",
            r"Intro \verb6$x6.\section{SecH} Body H.",
        ]
        for v in variants:
            with self.subTest(variant=v):
                doc = f"\\documentclass{{article}}\\begin{{document}}\n{v}\n\\end{{document}}"
                tree = build_tree(doc, split_sentences)
                sections = [n.content for n, _ in tree.walk() if n.kind == "section"]
                self.assertEqual(len(sections), 1)
                self.assertTrue(sections[0].startswith("Sec"))

    def test_real_source_snippet_2606_16709(self) -> None:
        source = (
            r"\documentclass{article}\begin{document}" "\n"
            r"\begin{lstlisting}[language=c]" "\n"
            r"void some_c_function(struct fpX *a);" "\n"
            r"\end{lstlisting}" "\n"
            r"where \lstinline[language=c]!struct fpX {intX_t value;}!. Because the structure" "\n"
            r"contains only a single element, the following properties hold:" "\n"
            r"\begin{enumerate}" "\n"
            r"    \item The structure is not padded; i.e.," "\n"
            r"    \lstinline[language=c]!sizeof(intX_t)==sizeof(struct fpX)!." "\n"
            r"    \item A pointer to the structure is equivalent to a pointer to an integer" "\n"
            r"    of the same size." "\n"
            r"\end{enumerate}" "\n"
            r"\end{document}"
        )
        tree = build_tree(source, split_sentences)
        nodes = list(tree.walk())
        lists = [n for n, _ in nodes if n.kind == "list"]
        items = [n for n, _ in nodes if n.kind == "item"]
        sentences = [n for n, _ in nodes if n.kind == "sentence"]

        self.assertEqual(len(lists), 1)
        self.assertEqual(len(items), 2)
        # Ensure no raw \item sentence leaked
        raw_items = [s.content for s in sentences if s.content and s.content.strip().startswith(r"\item")]
        self.assertEqual(raw_items, [])


class TestResumeInvalidation(unittest.TestCase):
    def test_schema_6_baseline_output_invalidates_and_rebuilds_on_resume(self) -> None:
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from src.m2.run_m2 import PARSER_SCHEMA_VERSION, process_paper

        self.assertGreaterEqual(PARSER_SCHEMA_VERSION, 8)

        # Baseline directory for 2606-16683
        baseline_src = Path("/tmp/m2-audit/latest/run/full/2606-16683")
        prep_src = Path("/tmp/m2-audit/prep/2606-16683")
        if not baseline_src.is_dir() or not prep_src.is_dir():
            self.skipTest("Audit prep/baseline directories not available")

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            pub_dir = out_dir / "2606-16683"
            pub_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(baseline_src, pub_dir)

            # Confirm baseline has schema 6 and 20 bibitem sentences
            stats_before = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats_before.get("parser_schema_version"), 6)

            bib_before = 0
            with open(pub_dir / "elements.jsonl", encoding="utf-8") as f:
                for line in f:
                    if r"\bibitem" in json.loads(line).get("content", ""):
                        bib_before += 1
            self.assertEqual(bib_before, 20)

            # 1. Resume without force MUST rebuild because schema 6 != 8
            res1 = process_paper(str(prep_src), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok")

            # Verify rebuild cleared the 20 bibitem sentences and updated schema
            stats_after = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats_after.get("parser_schema_version"), PARSER_SCHEMA_VERSION)

            bib_after = 0
            with open(pub_dir / "elements.jsonl", encoding="utf-8") as f:
                for line in f:
                    if r"\bibitem" in json.loads(line).get("content", ""):
                        bib_after += 1
            self.assertEqual(bib_after, 0)

            # 2. Subsequent resume without force MUST be skipped
            res2 = process_paper(str(prep_src), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped")

            # 3. Resume with force=True MUST rebuild
            res3 = process_paper(str(prep_src), str(out_dir), force=True)
            self.assertEqual(res3["status"], "ok")

    def test_schema_7_baseline_output_invalidates_and_rebuilds_on_resume(self) -> None:
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from src.m2.run_m2 import PARSER_SCHEMA_VERSION, process_paper

        self.assertGreaterEqual(PARSER_SCHEMA_VERSION, 8)

        # Baseline directory for 2606-16433 (Schema 7)
        baseline_src = Path("/tmp/m2-audit/colab-20261112/run/full/2606-16433")
        if not baseline_src.is_dir():
            baseline_src = Path("/tmp/m2-audit/review-two-fixes-20261112/after-run/full/2606-16433")
        prep_src = Path("/tmp/m2-audit/prep/2606-16433")
        if not baseline_src.is_dir() or not prep_src.is_dir():
            self.skipTest("Audit prep/baseline directories not available")

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            pub_dir = out_dir / "2606-16433"
            pub_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(baseline_src, pub_dir)

            # Confirm baseline has schema 7 and broken formula missing closing brace
            stats_before = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats_before.get("parser_schema_version"), 7)

            broken_before = 0
            with open(pub_dir / "elements.jsonl", encoding="utf-8") as f:
                for line in f:
                    cnt = json.loads(line).get("content", "")
                    if r"\end{equation" in cnt and r"\end{equation}" not in cnt:
                        broken_before += 1
            self.assertEqual(broken_before, 1)

            # 1. Resume without force MUST rebuild because schema 7 != 8
            res1 = process_paper(str(prep_src), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok")

            # Verify rebuild fixed the broken formula and updated schema to 8
            stats_after = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats_after.get("parser_schema_version"), PARSER_SCHEMA_VERSION)

            broken_after = 0
            with open(pub_dir / "elements.jsonl", encoding="utf-8") as f:
                for line in f:
                    cnt = json.loads(line).get("content", "")
                    if r"\end{equation" in cnt and r"\end{equation}" not in cnt:
                        broken_after += 1
            self.assertEqual(broken_after, 0)

            # 2. Subsequent resume without force MUST be skipped
            res2 = process_paper(str(prep_src), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped")

            # 3. Resume with force=True MUST rebuild
            res3 = process_paper(str(prep_src), str(out_dir), force=True)
            self.assertEqual(res3["status"], "ok")


    def test_schema_10_baseline_output_invalidates_and_rebuilds_on_resume(self) -> None:
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from src.m2.run_m2 import PARSER_SCHEMA_VERSION, process_paper

        self.assertGreaterEqual(PARSER_SCHEMA_VERSION, 12)

        # Baseline directory for 2606-16113 (Schema 10)
        baseline_src = Path("/tmp/m2-audit/run-schema10-fresh/2606-16113")
        if not baseline_src.is_dir():
            baseline_src = Path("/tmp/m2-audit/baseline-schema10/2606-16113")
        prep_src = Path("/tmp/m2-audit/prep/2606-16113")
        if not baseline_src.is_dir() or not prep_src.is_dir():
            self.skipTest("Audit prep/schema10 baseline directory not available")

        with tempfile.TemporaryDirectory() as tmpdir:
            out_dir = Path(tmpdir) / "output"
            pub_dir = out_dir / "2606-16113"
            pub_dir.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(baseline_src, pub_dir)

            stats_before = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats_before.get("parser_schema_version"), 10)

            # 1. Resume without force MUST rebuild because schema 10 != 11
            res1 = process_paper(str(prep_src), str(out_dir), force=False)
            self.assertEqual(res1["status"], "ok")

            stats_after = json.loads((pub_dir / "stats.json").read_text(encoding="utf-8"))
            self.assertEqual(stats_after.get("parser_schema_version"), PARSER_SCHEMA_VERSION)

            # 2. Subsequent resume without force MUST be skipped
            res2 = process_paper(str(prep_src), str(out_dir), force=False)
            self.assertEqual(res2["status"], "skipped")


if __name__ == "__main__":
    unittest.main()
