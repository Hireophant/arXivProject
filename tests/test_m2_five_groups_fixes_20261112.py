"""Comprehensive regression and verification test suite for the 5 verified M2 bug groups.

Groups tested:
1. Math wrappers taking arguments not extracted as formula nodes
   (2606.15900, 2606.16125, 2606.16675, 2606.16873, 2606.16906).
2. Configuration commands misclassified as citations (bstctlcite, setcitestyle)
   (2606.15764, 2606.16170, 2606.16330, 2606.16835, 2606.17004, 2606.16156).
3. defcitealias display labels misclassified as citation keys
   (2606.15974, 2606.16182, 2606.16450).
4. Parameterized citation wrappers and declaration leakage
   (2606.16113).
5. Macro citation key-list expansion
   (2606.17323).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.m2.hierarchy import _strip_macro_declarations, build_tree
from src.m2.macros import (
    _DECL_RE,
    _parse_env_pair,
    _resolve_key_macro,
    discover_equation_aliases,
    expand_equation_macros,
    has_macro_candidate,
)
from src.m2.normalize import clean, cite_keys, rename_cites, split_sentences
from src.m2.run_m2 import process_paper

PREP_BASE = Path("/tmp/m2-audit/prep")


class TestGroup1MathWrappersWithArguments(unittest.TestCase):
    """Group 1: Math wrappers with 1 or 2 arguments."""

    def test_single_arg_align_wrapper(self) -> None:
        tex = (
            "\\newcommand{\\eq}[1]{\\begin{align}#1\\end{align}}\n"
            "Sentence before.\n"
            "\\eq{x &= y + 1}\n"
            "Sentence after."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\begin{align}", expanded)
        self.assertIn("x &= y + 1", expanded)
        self.assertIn("\\end{align}", expanded)

        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertEqual(len(formulas), 1)
        self.assertIn("x &= y + 1", formulas[0].content)
        self.assertTrue(any("Sentence before." in s for s in sentences))
        self.assertTrue(any("Sentence after." in s for s in sentences))
        self.assertFalse(any("\\eq" in s for s in sentences))

    def test_two_arg_gather_wrapper_with_label(self) -> None:
        tex = (
            "\\newcommand{\\ga}[2]{\\begin{gather}\\label{#1}#2\\end{gather}}\n"
            "Prose one. \\ga{eq:mygather}{a + b = c} Prose two."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\begin{gather}\\label{eq:mygather}a + b = c\\end{gather}", expanded)

        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertEqual(len(formulas), 1)
        self.assertIn("\\label{eq:mygather}", formulas[0].content)
        self.assertIn("a + b = c", formulas[0].content)
        self.assertTrue(any("Prose one." in s for s in sentences))
        self.assertTrue(any("Prose two." in s for s in sentences))

    def test_two_arg_beq_wrapper_with_label(self) -> None:
        tex = (
            "\\newcommand{\\beq}[2]{\\begin{equation}\\label{#1}#2\\end{equation}}\n"
            "Intro text. \\beq{eq:test}{\\int_0^1 f(x) dx = 0} Outro text."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\begin{equation}\\label{eq:test}\\int_0^1 f(x) dx = 0\\end{equation}", expanded)

        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        self.assertEqual(len(formulas), 1)
        self.assertIn("\\label{eq:test}", formulas[0].content)
        self.assertIn("\\int_0^1 f(x) dx = 0", formulas[0].content)

    def test_boxedeq_wrapper(self) -> None:
        tex = (
            "\\newcommand{\\boxedeq}[1]{\\begin{equation}\\fbox{\\ensuremath{#1}}\\end{equation}}\n"
            "Text before. \\boxedeq{\\mathcal{P}_\\mathcal{R} = 1} Text after."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\begin{equation}", expanded)
        self.assertIn("\\mathcal{P}_\\mathcal{R} = 1", expanded)

        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        self.assertEqual(len(formulas), 1)
        self.assertIn("\\mathcal{P}_\\mathcal{R} = 1", formulas[0].content)

    def test_escaped_braces_in_math_wrapper(self) -> None:
        tex = (
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "Before. \\eq{S = \\{x \\mid x > 0\\}} After."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\{x \\mid x > 0\\}", expanded)
        tree = build_tree(expanded, split_sentences)
        formulas = [n for n, _ in tree.walk() if n.kind == "formula"]
        self.assertEqual(len(formulas), 1)
        self.assertIn("\\{x \\mid x > 0\\}", formulas[0].content)

    def test_verbatim_protects_wrapper_call(self) -> None:
        tex = (
            "\\newcommand{\\eq}[1]{\\begin{equation}#1\\end{equation}}\n"
            "Here is verbatim: \\verb|\\eq{not_math}| and code:\n"
            "\\begin{verbatim}\n\\eq{still_not_math}\n\\end{verbatim}\n"
            "And real math: \\eq{y = 2}."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\verb|\\eq{not_math}|", expanded)
        self.assertIn("\\begin{verbatim}\n\\eq{still_not_math}\n\\end{verbatim}", expanded)
        self.assertIn("\\begin{equation}y = 2\\end{equation}", expanded)

    def test_redefinition_and_scope_semantics(self) -> None:
        tex = (
            "\\newcommand{\\mymath}[1]{\\begin{equation}#1\\end{equation}}\n"
            "First \\mymath{1+1=2}.\n"
            "\\renewcommand{\\mymath}[1]{\\begin{align}#1\\end{align}}\n"
            "Second \\mymath{2+2=4}."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\begin{equation}1+1=2\\end{equation}", expanded)
        self.assertIn("\\begin{align}2+2=4\\end{align}", expanded)

    def test_real_paper_2606_15900_beq_extracted_as_formula(self) -> None:
        paper_dir = PREP_BASE / "2606-15900"
        if not paper_dir.is_dir():
            self.skipTest("2606-15900 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            out_file = Path(tmpdir) / "2606-15900" / "elements.jsonl"
            formulas = []
            sentences_with_beq = []
            with open(out_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    if elem.get("kind") == "formula":
                        formulas.append(elem.get("content", ""))
                    elif elem.get("kind") == "sentence":
                        cnt = elem.get("content", "")
                        if r"\beq{" in cnt:
                            sentences_with_beq.append(cnt)
            self.assertGreater(len(formulas), 0)
            self.assertEqual(len(sentences_with_beq), 0)

    def test_real_paper_2606_16125_eq_extracted_as_formula(self) -> None:
        paper_dir = PREP_BASE / "2606-16125"
        if not paper_dir.is_dir():
            self.skipTest("2606-16125 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            out_file = Path(tmpdir) / "2606-16125" / "elements.jsonl"
            formulas = []
            with open(out_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    if elem.get("kind") == "formula":
                        formulas.append(elem.get("content", ""))
            self.assertGreater(len(formulas), 20)

    def test_real_paper_2606_16873_ga_extracted_as_formula(self) -> None:
        paper_dir = PREP_BASE / "2606-16873"
        if not paper_dir.is_dir():
            self.skipTest("2606-16873 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            out_file = Path(tmpdir) / "2606-16873" / "elements.jsonl"
            formulas = []
            sentences_with_ga = []
            with open(out_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    if elem.get("kind") == "formula":
                        formulas.append(elem.get("content", ""))
                    elif elem.get("kind") == "sentence":
                        cnt = elem.get("content", "")
                        if r"\ga{" in cnt:
                            sentences_with_ga.append(cnt)
            self.assertGreater(len(formulas), 0)
            self.assertEqual(len(sentences_with_ga), 0)

    def test_real_paper_2606_16906_boxedeq_extracted_as_formula(self) -> None:
        paper_dir = PREP_BASE / "2606-16906"
        if not paper_dir.is_dir():
            self.skipTest("2606-16906 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            out_file = Path(tmpdir) / "2606-16906" / "elements.jsonl"
            formulas = []
            with open(out_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    if elem.get("kind") == "formula":
                        formulas.append(elem.get("content", ""))
            self.assertTrue(any(r"\mathcal{P}_\mathcal{R}=\Delta_\mathcal{R}^2" in f for f in formulas))


class TestGroup2ConfigurationCommandsNotCites(unittest.TestCase):
    """Group 2: bstctlcite and setcitestyle must not be treated as citations."""

    def test_bstctlcite_excluded_from_cite_keys_and_cleaned(self) -> None:
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\bstctlcite{IEEEexample:BSTcontrol}\n"
            "This is a real sentence citing \\cite{author2024}.\n"
            "\\end{document}\n"
        )
        keys = cite_keys(tex)
        self.assertEqual(keys, ["author2024"])
        self.assertNotIn("IEEEexample:BSTcontrol", keys)

        tree = build_tree(tex, split_sentences)
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertFalse(any("bstctlcite" in s for s in sentences))
        self.assertFalse(any("IEEEexample:BSTcontrol" in s for s in sentences))
        self.assertTrue(any("This is a real sentence" in s for s in sentences))

    def test_setcitestyle_excluded_from_cite_keys_and_cleaned(self) -> None:
        tex = (
            "\\documentclass{article}\n"
            "\\setcitestyle{super}\n"
            "\\begin{document}\n"
            "\\setcitestyle{authoryear}\n"
            "Scientific statement \\cite{goodman2020}.\n"
            "\\end{document}\n"
        )
        keys = cite_keys(tex)
        self.assertEqual(keys, ["goodman2020"])
        self.assertNotIn("super", keys)
        self.assertNotIn("authoryear", keys)

        tree = build_tree(tex, split_sentences)
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertFalse(any("setcitestyle" in s for s in sentences))
        self.assertFalse(any("super" in s for s in sentences))

    def test_real_paper_bstctlcite_zero_unresolved(self) -> None:
        for pid in ("2606-15764", "2606-16170", "2606-16330", "2606-16835", "2606-17004"):
            paper_dir = PREP_BASE / pid
            if not paper_dir.is_dir():
                continue
            with tempfile.TemporaryDirectory() as tmpdir:
                res = process_paper(str(paper_dir), tmpdir, force=True)
                self.assertIn(res["status"], ("ok", "partial"))
                stats_file = Path(tmpdir) / pid / "stats.json"
                stats = json.loads(stats_file.read_text(encoding="utf-8"))
                unresolved = []
                for v_keys in stats.get("unresolved_citation_keys", {}).values():
                    unresolved.extend(v_keys)
                self.assertNotIn("IEEEexample:BSTcontrol", unresolved, f"{pid} has IEEEexample:BSTcontrol unresolved")

    def test_real_paper_setcitestyle_zero_unresolved(self) -> None:
        paper_dir = PREP_BASE / "2606-16156"
        if not paper_dir.is_dir():
            self.skipTest("2606-16156 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            stats_file = Path(tmpdir) / "2606-16156" / "stats.json"
            stats = json.loads(stats_file.read_text(encoding="utf-8"))
            unresolved = []
            for v_keys in stats.get("unresolved_citation_keys", {}).values():
                unresolved.extend(v_keys)
            self.assertNotIn("super", unresolved)


class TestGroup3DefcitealiasDisplayLabels(unittest.TestCase):
    """Group 3: defcitealias second argument is display label, not citation key."""

    def test_defcitealias_second_arg_not_key(self) -> None:
        tex = (
            "\\defcitealias{gao-wan-2022-dialsummeval}{DialSummEval}\n"
            "We evaluate on \\citetalias{gao-wan-2022-dialsummeval} and \\cite{vaswani2017}."
        )
        keys = cite_keys(tex)
        self.assertNotIn("DialSummEval", keys)
        self.assertIn("gao-wan-2022-dialsummeval", keys)
        self.assertIn("vaswani2017", keys)

    def test_defcitealias_clean_and_tree(self) -> None:
        tex = (
            "\\documentclass{article}\n"
            "\\begin{document}\n"
            "\\defcitealias{key1}{Label1}\n"
            "Sentence referencing \\citetalias{key1}.\n"
            "\\end{document}\n"
        )
        tree = build_tree(tex, split_sentences)
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertFalse(any("defcitealias" in s for s in sentences))
        self.assertTrue(any("Sentence referencing" in s for s in sentences))

    def test_multicite_not_triggered_by_s_suffix(self) -> None:
        # Commands ending in "s" that are NOT multicite
        tex = "\\defcitealias{key1}{Label1} \\myalias{key2}{Label2}"
        # Only commands ending in 'cites' should be treated as multicite
        keys = cite_keys(tex)
        self.assertNotIn("Label1", keys)

    def test_rename_cites_preserves_defcitealias_display_label(self) -> None:
        tex = "\\defcitealias{old-key}{MyDisplayLabel} \\cite{old-key}"
        mapping = {"old-key": "new-key", "MyDisplayLabel": "WRONG_LABEL"}
        renamed = rename_cites(tex, mapping)
        # defcitealias is not a citation usage so it is untouched; display label is preserved
        self.assertIn("{MyDisplayLabel}", renamed)
        self.assertNotIn("WRONG_LABEL", renamed)
        self.assertIn("\\cite{new-key}", renamed)

    def test_real_paper_2606_15974_no_alias_labels_in_unresolved(self) -> None:
        paper_dir = PREP_BASE / "2606-15974"
        if not paper_dir.is_dir():
            self.skipTest("2606-15974 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            stats_file = Path(tmpdir) / "2606-15974" / "stats.json"
            stats = json.loads(stats_file.read_text(encoding="utf-8"))
            unresolved = []
            for v_keys in stats.get("unresolved_citation_keys", {}).values():
                unresolved.extend(v_keys)
            self.assertNotIn("DialSummEval", unresolved)
            self.assertNotIn("DiaSumFact", unresolved)

    def test_real_paper_2606_16182_no_paper_labels_in_unresolved(self) -> None:
        paper_dir = PREP_BASE / "2606-16182"
        if not paper_dir.is_dir():
            self.skipTest("2606-16182 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            stats_file = Path(tmpdir) / "2606-16182" / "stats.json"
            stats = json.loads(stats_file.read_text(encoding="utf-8"))
            unresolved = []
            for v_keys in stats.get("unresolved_citation_keys", {}).values():
                unresolved.extend(v_keys)
            for i in ("I", "II", "III", "IV", "V", "VI", "VII"):
                self.assertNotIn(f"Paper {i}", unresolved)

    def test_real_paper_2606_16450_no_jb_labels_in_unresolved(self) -> None:
        paper_dir = PREP_BASE / "2606-16450"
        if not paper_dir.is_dir():
            self.skipTest("2606-16450 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            stats_file = Path(tmpdir) / "2606-16450" / "stats.json"
            stats = json.loads(stats_file.read_text(encoding="utf-8"))
            unresolved = []
            for v_keys in stats.get("unresolved_citation_keys", {}).values():
                unresolved.extend(v_keys)
            for jb in ("JB23", "JB24", "JB25a", "JB25b"):
                self.assertNotIn(jb, unresolved)


class TestGroup4ParameterizedCitationWrapper(unittest.TestCase):
    """Group 4: Parameterized citation wrapper (algcite) & declaration stripping."""

    def test_decl_re_identifies_cite_wrapper(self) -> None:
        macro_text = r"\newcommand{\algcite}[2]{#1 \citep{#2}}"
        m = _DECL_RE.search(macro_text)
        self.assertIsNotNone(m)
        self.assertEqual(m.group("cname"), "algcite")
        # Verify expand_equation_macros recognizes and expands it
        exp, diags = expand_equation_macros(macro_text + r" \algcite{MyAlg}{refKey}")
        self.assertIn(r"MyAlg \citep{refKey}", exp)

    def test_expand_cite_wrapper_and_strip_declaration(self) -> None:
        tex = (
            "\\newcommand{\\algcite}[2]{#1 \\citep{#2}}\n"
            "We compare against \\algcite{Feature Tweak}{tolomei2017interpretable} in experiments."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("Feature Tweak \\citep{tolomei2017interpretable}", expanded)

        # cite_keys on expanded text extracts the real key
        keys = cite_keys(expanded)
        self.assertIn("tolomei2017interpretable", keys)
        self.assertNotIn("#2", keys)
        self.assertNotIn("Feature Tweak", keys)

        # _strip_macro_declarations strips the declaration
        stripped = _strip_macro_declarations(expanded)
        self.assertNotIn("\\newcommand{\\algcite}", stripped)
        self.assertIn("We compare against Feature Tweak", stripped)

    def test_typeset_code_with_macro_decl_protected(self) -> None:
        tex = (
            "Here is an example: \\texttt{\\newcommand{\\foo}{bar}}\n"
            "And verbatim:\n"
            "\\begin{verbatim}\n\\newcommand{\\bar}{baz}\n\\end{verbatim}\n"
            "Normal text here."
        )
        stripped = _strip_macro_declarations(tex)
        self.assertIn("\\texttt{\\newcommand{\\foo}{bar}}", stripped)
        self.assertIn("\\begin{verbatim}\n\\newcommand{\\bar}{baz}\n\\end{verbatim}", stripped)
        self.assertIn("Normal text here.", stripped)

    def test_real_paper_2606_16113_no_hash2_or_feature_tweak(self) -> None:
        paper_dir = PREP_BASE / "2606-16113"
        if not paper_dir.is_dir():
            self.skipTest("2606-16113 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            stats_file = Path(tmpdir) / "2606-16113" / "stats.json"
            stats = json.loads(stats_file.read_text(encoding="utf-8"))
            unresolved = []
            for v_keys in stats.get("unresolved_citation_keys", {}).values():
                unresolved.extend(v_keys)
            self.assertNotIn("#2", unresolved)
            self.assertNotIn("Feature Tweak", unresolved)

            # Check bibtex.jsonl contains tolomei2017interpretable
            bib_file = Path(tmpdir) / "2606-16113" / "bibtex.jsonl"
            bib_keys = set()
            with open(bib_file, encoding="utf-8") as f:
                for line in f:
                    entry = json.loads(line)
                    bib_keys.add(entry.get("citation_key"))
            self.assertIn("tolomei2017interpretable", bib_keys)

            # Verify no \newcommand sentence in elements.jsonl
            elem_file = Path(tmpdir) / "2606-16113" / "elements.jsonl"
            newcommand_sentences = []
            with open(elem_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    if elem.get("kind") == "sentence" and "\\newcommand{\\algcite" in elem.get("content", ""):
                        newcommand_sentences.append(elem.get("content", ""))
            self.assertEqual(len(newcommand_sentences), 0)


class TestGroup5KeyListMacroExpansion(unittest.TestCase):
    """Group 5: Key-list macro expansion in \\cite{\\macro}."""

    def test_resolve_key_macro_basic(self) -> None:
        macros = {"SMref": ("key_list", "key1, key2, key3")}
        resolved, diags = _resolve_key_macro([macros], r"\SMref")
        self.assertEqual(resolved, "key1, key2, key3")
        self.assertEqual(len(diags), 0)

    def test_resolve_key_macro_cycle_detection(self) -> None:
        macros = {
            "loopA": ("key_list", r"\loopB"),
            "loopB": ("key_list", r"\loopA"),
        }
        resolved, diags = _resolve_key_macro([macros], r"\loopA")
        self.assertIn("cyclic", " ".join(diags).lower())

    def test_resolve_key_macro_depth_limit(self) -> None:
        macros = {f"d{i}": ("key_list", f"\\d{i+1}") for i in range(10)}
        macros["d10"] = ("key_list", "finalKey")
        resolved, diags = _resolve_key_macro([macros], r"\d0", depth=6)
        self.assertIn("deep", " ".join(diags).lower())

    def test_expand_key_list_in_cite(self) -> None:
        tex = (
            "\\def\\SMref{alpha2020, beta2021, gamma2022}\n"
            "Prior studies \\cite{\\SMref} demonstrate the effect."
        )
        expanded, diags = expand_equation_macros(tex)
        self.assertIn("\\cite{alpha2020, beta2021, gamma2022}", expanded)

        keys = cite_keys(expanded)
        self.assertIn("alpha2020", keys)
        self.assertIn("beta2021", keys)
        self.assertIn("gamma2022", keys)
        self.assertNotIn("\\SMref", keys)

    def test_real_paper_2606_17323_all_60_keys_resolved(self) -> None:
        paper_dir = PREP_BASE / "2606-17323"
        if not paper_dir.is_dir():
            self.skipTest("2606-17323 fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(paper_dir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            stats_file = Path(tmpdir) / "2606-17323" / "stats.json"
            stats = json.loads(stats_file.read_text(encoding="utf-8"))
            unresolved = []
            for v_keys in stats.get("unresolved_citation_keys", {}).values():
                unresolved.extend(v_keys)
            self.assertNotIn("\\SMref", unresolved)
            self.assertNotIn("SMref", unresolved)

            # Check bibtex entries count
            bib_file = Path(tmpdir) / "2606-17323" / "bibtex.jsonl"
            bib_keys = set()
            with open(bib_file, encoding="utf-8") as f:
                for line in f:
                    entry = json.loads(line)
                    bib_keys.add(entry.get("citation_key"))
            self.assertGreaterEqual(len(bib_keys), 60)
            self.assertIn("Aoyama:2012wk", bib_keys)


if __name__ == "__main__":
    unittest.main()
