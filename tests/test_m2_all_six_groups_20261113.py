"""Comprehensive regression test suite for all Milestone 2 groups up to Schema 12.

Covers:
- M2-01: Code literal preservation across the pipeline (percent, tilde, formatting,
  labels, declarations, inner math, cite renaming, digit delimiter inline verbs).
- M2-02: Bibliography inheritance (crossref, xdata, chained inheritance, cycle
  detection, journaltitle mapping, un-cited parent filtering, 2606.16653 verification).
- Schema 11 fixes: alias display labels, citation macros, lookahead scope protection,
  nested providecommand scoping.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.m2.bib import fast_bib_parse, parse_bib_text, resolve_bib_inheritance, select_entries, _bib_record_to_entry
from src.m2.hierarchy import build_tree, find_code_span_end, strip_comments
from src.m2.macros import expand_equation_macros
from src.m2.models import Node
from src.m2 import normalize
from src.m2.normalize import rename_cites, cite_keys
from src.m2.run_m2 import PARSER_SCHEMA_VERSION, _normalize_tree


class TestM201CodeLiterals(unittest.TestCase):
    """M2-01: Code literal preservation across pipeline stages."""

    def test_schema_version(self) -> None:
        self.assertGreaterEqual(PARSER_SCHEMA_VERSION, 12)

    def test_probe_matrix_all_seven_cases(self) -> None:
        probe_path = Path("data/m2_comparison_20261111/inventory_schema10/probe_matrix.json")
        if not probe_path.is_file():
            self.skipTest("probe_matrix.json not available")

        with probe_path.open() as f:
            matrix = json.load(f)

        for case in matrix["code_literals"]:
            with self.subTest(case=case["case"]):
                tree = build_tree(case["input"], normalize.split_sentences)
                rename_map = {"literal-key": "literal-key-v2"} if case["case"] == "citation_rename" else {}
                _normalize_tree(tree, normalize, rename_map)
                sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
                self.assertTrue(len(sentences) >= 2, f"Expected at least 2 sentences, got {sentences}")
                self.assertEqual(sentences[0], case["expected_literal"])
                self.assertEqual(sentences[1], "After.")

    def test_digit_delimiter_inline_verb(self) -> None:
        # \verb6$6 and \verb6\eq{x=y}6
        snippet = r"\newcommand{\eq}[1]{\begin{equation}#1\end{equation}}\begin{document}\verb6\eq{x=y}6\end{document}"
        verb_pos = snippet.find(r"\verb6")
        span_end = find_code_span_end(snippet, verb_pos)
        self.assertEqual(span_end, verb_pos + len(r"\verb6\eq{x=y}6"))

        # Macro expansion must NOT expand macros inside \verb6...6
        expanded, _ = expand_equation_macros(snippet)
        self.assertIn(r"\verb6\eq{x=y}6", expanded)
        self.assertNotIn(r"\begin{equation}", expanded)

    def test_inline_verb_dollar_sentence_boundary(self) -> None:
        # In 2606.16893: \verb6$6 was treated as math delimiter, breaking sentence boundary
        doc = (
            r"\documentclass{article}" "\n"
            r"\begin{document}" "\n"
            r"Thus, symbolic renderings are surrounded by \verb6$6 characters to distinguish them. Next sentence here." "\n"
            r"\end{document}"
        )
        tree = build_tree(doc, normalize.split_sentences)
        _normalize_tree(tree, normalize, {})
        sentences = [n.content for n, _ in tree.walk() if n.kind == "sentence"]
        self.assertEqual(len(sentences), 2)
        self.assertIn(r"\verb6$6", sentences[0])
        self.assertEqual(sentences[1], "Next sentence here.")

    def test_code_spans_in_strip_comments(self) -> None:
        # Comments outside code are stripped; percent inside code environments or inline verbs are preserved
        text = (
            "Prose before % comment 1\n"
            "\\begin{lstlisting}\n"
            "b, h1 = bh1 // H, bh1 % H\n"
            "\\end{lstlisting}\n"
            "Prose after % comment 2\n"
        )
        stripped = strip_comments(text)
        self.assertNotIn("comment 1", stripped)
        self.assertNotIn("comment 2", stripped)
        self.assertIn("bh1 % H", stripped)

    def test_clean_preserves_inline_code(self) -> None:
        raw = r"Text with \verb|arr[x % 16];| and regular~text with \textbf{bold}."
        cleaned = normalize.clean(raw)
        self.assertIn(r"\verb|arr[x % 16];|", cleaned)
        self.assertIn("regular text", cleaned)
        self.assertIn("with bold.", cleaned)

    def test_cite_keys_ignores_code_literals(self) -> None:
        raw = (
            r"\documentclass{article}" "\n"
            r"\begin{document}" "\n"
            r"\begin{verbatim}" "\n"
            r"\cite{literal-only}" "\n"
            r"\end{verbatim}" "\n"
            r"Real citation \cite{real-paper}." "\n"
            r"\end{document}"
        )
        keys = normalize.cite_keys(raw)
        self.assertEqual(keys, ["real-paper"])

    def test_literal_citation_in_verbatim_does_not_fail_gate(self) -> None:
        import tempfile
        from src.m2.run_m2 import process_paper
        s = r"\documentclass{article}\begin{document}Example:\begin{verbatim}\cite{literal-example}\end{verbatim}After.\end{document}"
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prep/test-code"
            v = p / "sources/v1"
            v.mkdir(parents=True)
            (v / "main.tex").write_text(s)
            (p / "metadata.json").write_text(json.dumps({"arxiv_id": "test-code", "versions": [{"version": 1, "source_status": "ok"}]}))
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)
            self.assertEqual(res["status"], "ok")
            self.assertTrue(res["export_ready"])
            self.assertEqual(res["unresolved_citation_keys"], 0)
            st = json.loads((out / "test-code/stats.json").read_text())
            self.assertEqual(st["unresolved_citation_keys"], {})

    def test_normalize_math_preserves_inline_and_figure_code(self) -> None:
        inline_doc = r"\documentclass{article}\begin{document}Example \verb|\[x=y\]|. After.\end{document}"
        tree_inline = build_tree(inline_doc, normalize.split_sentences)
        _normalize_tree(tree_inline, normalize, {})
        contents_inline = [n.content for n, _ in tree_inline.walk()]
        self.assertTrue(any(r"\verb|\[x=y\]|" in c for c in contents_inline))
        self.assertFalse(any(r"\begin{equation}" in c for c in contents_inline))

        fig_doc = r"\documentclass{article}\begin{document}\begin{figure}\begin{verbatim}\[x=y\]\end{verbatim}\end{figure}\end{document}"
        tree_fig = build_tree(fig_doc, normalize.split_sentences)
        _normalize_tree(tree_fig, normalize, {})
        contents_fig = [n.content for n, _ in tree_fig.walk()]
        self.assertTrue(any(r"\begin{verbatim}\[x=y\]\end{verbatim}" in c for c in contents_fig))
        self.assertFalse(any(r"\begin{equation}" in c for c in contents_fig))


class TestM202BibInheritance(unittest.TestCase):
    """M2-02: Bibliography crossref/xdata inheritance."""

    def test_single_xdata_inheritance(self) -> None:
        bib = (
            "@xdata{journal_data,\n"
            "  journaltitle = {Journal of Machine Learning Research},\n"
            "  publisher = {JMLR},\n"
            "}\n"
            "@article{art1,\n"
            "  author = {Smith, John},\n"
            "  title = {A Great Paper},\n"
            "  year = {2021},\n"
            "  xdata = {journal_data},\n"
            "}\n"
        )
        records = parse_bib_text(bib)
        by_id = {r["ID"]: r for r in records}
        self.assertIn("art1", by_id)
        entry = _bib_record_to_entry(by_id["art1"], "test-arxiv")
        self.assertEqual(entry.journal, "Journal of Machine Learning Research")

    def test_crossref_inheritance_and_child_precedence(self) -> None:
        bib = (
            "@proceedings{proc2020,\n"
            "  booktitle = {Proceedings of CoolConf},\n"
            "  year = {2020},\n"
            "  publisher = {ACM},\n"
            "}\n"
            "@inproceedings{paper1,\n"
            "  author = {Doe, Jane},\n"
            "  title = {Paper Title},\n"
            "  year = {2021},\n"  # child year takes precedence over parent year
            "  crossref = {proc2020},\n"
            "}\n"
        )
        records = parse_bib_text(bib)
        by_id = {r["ID"]: r for r in records}
        entry = _bib_record_to_entry(by_id["paper1"], "test-arxiv")
        self.assertEqual(entry.journal, "Proceedings of CoolConf")
        self.assertEqual(entry.year, 2021)  # child precedence

    def test_chained_inheritance(self) -> None:
        bib = (
            "@xdata{grandparent,\n"
            "  publisher = {Springer},\n"
            "}\n"
            "@xdata{parent,\n"
            "  journaltitle = {Nature Physics},\n"
            "  xdata = {grandparent},\n"
            "}\n"
            "@article{child,\n"
            "  author = {Scientist, A.},\n"
            "  title = {Discovery},\n"
            "  xdata = {parent},\n"
            "}\n"
        )
        records = parse_bib_text(bib)
        by_id = {r["ID"]: r for r in records}
        self.assertEqual(by_id["child"]["journaltitle"], "Nature Physics")
        self.assertEqual(by_id["child"]["publisher"], "Springer")

    def test_circular_inheritance_safety(self) -> None:
        # A crossrefs B, B crossrefs A - must not hang or crash
        bib = (
            "@article{nodeA,\n"
            "  title = {Node A},\n"
            "  crossref = {nodeB},\n"
            "}\n"
            "@article{nodeB,\n"
            "  title = {Node B},\n"
            "  crossref = {nodeA},\n"
            "}\n"
        )
        records = parse_bib_text(bib)
        self.assertEqual(len(records), 2)

    def test_select_entries_keeps_needed_parents_and_ignores_uncited(self) -> None:
        bib = (
            "@xdata{needed_parent,\n"
            "  journaltitle = {Target Journal},\n"
            "}\n"
            "@xdata{unused_parent,\n"
            "  journaltitle = {Other Journal},\n"
            "}\n"
            "@article{cited_child,\n"
            "  author = {Author, A.},\n"
            "  title = {Title},\n"
            "  crossref = {needed_parent},\n"
            "}\n"
            "@article{uncited_child,\n"
            "  author = {Other, B.},\n"
            "  title = {Other Title},\n"
            "}\n"
        )
        selected = select_entries(bib, {"cited_child"})
        self.assertIn("cited_child", selected)
        self.assertIn("needed_parent", selected)
        self.assertNotIn("unused_parent", selected)
        self.assertNotIn("uncited_child", selected)

    def test_real_paper_2606_16653_confirmed_keys(self) -> None:
        confirmed_path = Path("data/m2_comparison_20261111/inventory_schema10/confirmed_inheritance_loss.json")
        bib_path = Path("data/m2_stage_audit_20261108/restaged-raw/2606-16653/sources/v2/biblatex.bib")
        if not confirmed_path.is_file() or not bib_path.is_file():
            self.skipTest("2606-16653 confirmed loss or bib file not available")

        with confirmed_path.open() as f:
            loss_data = json.load(f)

        v2_cases = [x for x in loss_data if x["paper"] == "2606-16653" and x["version"] == "v2"]
        raw = bib_path.read_text(errors="ignore")

        target_keys = {c["key"] for c in v2_cases}
        selected = select_entries(raw, target_keys)
        parsed = parse_bib_text(selected)
        by_id = {r["ID"]: r for r in parsed}

        for case in v2_cases:
            key = case["key"]
            with self.subTest(key=key):
                self.assertIn(key, by_id)
                entry = _bib_record_to_entry(by_id[key], "2606-16653")
                self.assertEqual(entry.journal, case["expected_journal"])

    def test_cross_file_parent_inheritance(self) -> None:
        import tempfile
        from src.m2.run_m2 import process_paper
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "prep/test-cross"
            v = p / "sources/v1"
            v.mkdir(parents=True)
            (v / "main.tex").write_text(r"\documentclass{article}\begin{document}Citation \cite{child}.\bibliography{refs,parents}\end{document}")
            (v / "refs.bib").write_text("@article{child,title={A child},author={Doe, Jane},year={2020},crossref={p}}")
            (v / "parents.bib").write_text("@xdata{p,journaltitle={Parent Journal}}")
            (p / "metadata.json").write_text(json.dumps({"arxiv_id": "test-cross", "versions": [{"version": 1, "source_status": "ok"}]}))
            out = Path(td) / "out"
            res = process_paper(str(p), str(out), force=True)
            self.assertEqual(res["status"], "ok")
            self.assertTrue(res["export_ready"])
            rows = [json.loads(line) for line in (out / "test-cross/bibtex.jsonl").open(encoding="utf-8")]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["citation_key"], "child")
            self.assertEqual(rows[0]["journal"], "Parent Journal")

    def test_xdata_order_precedence_matches_biber(self) -> None:
        bib = (
            "@xdata{a,journaltitle={First}}\n"
            "@xdata{b,journaltitle={Second}}\n"
            "@article{c,title={Child},xdata={a,b}}\n"
        )
        parsed = parse_bib_text(bib)
        child = [r for r in parsed if r["ID"] == "c"][0]
        self.assertEqual(child.get("journaltitle"), "Second")


class TestSchema11Preservation(unittest.TestCase):
    """Ensure all previous Milestone 2 group fixes remain preserved."""

    def test_defcitealias_display_label_does_not_rename_real_key(self) -> None:
        text = r"\defcitealias{paperA}{paperB}\cite{paperB}"
        keys = normalize.cite_keys(text)
        self.assertEqual(keys, ["paperB"])

    def test_defcitealias_scope_restoration(self) -> None:
        text = (
            r"{\defcitealias{keyA}{aliasA}\citetalias{keyA}}" "\n"
            r"\citetalias{keyA}"
        )
        keys = normalize.cite_keys(text)
        self.assertEqual(keys, ["keyA", "keyA"])

    def test_defcitealias_collision_does_not_retarget_real_key(self) -> None:
        text = (
            r"\defcitealias{paperA}{paperB}" "\n"
            r"\defcitealias{paperB}{LabelB}" "\n"
            r"\citetalias{paperB}"
        )
        keys = normalize.cite_keys(text)
        self.assertEqual(keys, ["paperB"])

    def test_defcitealias_full_process_collision_ready(self) -> None:
        import tempfile
        from src.m2.run_m2 import process_paper
        for cmd in ("citetalias", "citepalias"):
            with self.subTest(cmd=cmd):
                with tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "prep/test-alias"
                    v = p / "sources/v1"
                    v.mkdir(parents=True)
                    source = (
                        r"\documentclass{article}\usepackage{natbib}" "\n"
                        r"\defcitealias{paperA}{paperB}\defcitealias{paperB}{LabelB}" "\n"
                        r"\begin{document}Text " + "\\" + cmd + r"{paperB}.\bibliography{refs}\end{document}"
                    )
                    (v / "main.tex").write_text(source)
                    (v / "refs.bib").write_text(
                        "@article{paperA,title={Alpha},author={Alpha, Alice},year={2020}}\n"
                        "@article{paperB,title={Beta},author={Beta, Bob},year={2021}}\n"
                    )
                    (p / "metadata.json").write_text(json.dumps({"arxiv_id": "test-alias", "versions": [{"version": 1, "source_status": "ok"}]}))
                    out = Path(td) / "out"
                    res = process_paper(str(p), str(out), force=True)
                    self.assertEqual(res["status"], "ok")
                    self.assertTrue(res["export_ready"])
                    self.assertEqual(res["unresolved_citation_keys"], 0)
                    rows = [json.loads(line) for line in (out / "test-alias/bibtex.jsonl").open(encoding="utf-8")]
                    self.assertEqual([r["citation_key"] for r in rows], ["paperB"])

    def test_nested_groups_with_providecommand(self) -> None:
        snippet = (
            r"\documentclass{article}" "\n"
            r"\newcommand{\eq}[1]{\begin{equation}#1\end{equation}}" "\n"
            r"\begin{document}" "\n"
            r"{\providecommand{\eq}[1]{#1}\eq{x=y}}" "\n"
            r"\end{document}"
        )
        expanded, diags = expand_equation_macros(snippet)
        self.assertEqual(diags, [])
        self.assertIn(r"\begin{equation}x=y\end{equation}", expanded)


class TestM204CitationSignatures(unittest.TestCase):
    """M2-04: Supported citation forms across extraction, renaming, and pipeline gates."""

    def test_all_fourteen_citation_commands(self) -> None:
        cmds = [
            "cite", "citep", "citet", "citealp", "nocite", "parencite", "textcite",
            "autocite", "footcite", "supercite", "citeauthor", "citeyear", "Citet", "Citep"
        ]
        for cmd in cmds:
            with self.subTest(cmd=cmd):
                tex = rf"Text \{cmd}{{key1, key2}}."
                keys = normalize.cite_keys(tex)
                self.assertEqual(keys, ["key1", "key2"])
                renamed = normalize.rename_cites(tex, {"key1": "new1"})
                self.assertIn(rf"\{cmd}{{new1,key2}}", renamed)

    def test_uppercase_full_process_exports_bibliography(self) -> None:
        import tempfile
        from src.m2.run_m2 import process_paper
        for cmd in ("Citep", "Citet"):
            with self.subTest(cmd=cmd):
                with tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "prep/test-upper"
                    v = p / "sources/v1"
                    v.mkdir(parents=True)
                    source = rf"\documentclass{{article}}\usepackage{{natbib}}\begin{{document}}Text \{cmd}{{alpha}}.\bibliography{{refs}}\end{{document}}"
                    (v / "main.tex").write_text(source)
                    (v / "refs.bib").write_text("@article{alpha,title={A study},author={Doe, Jane},year={2020}}")
                    (p / "metadata.json").write_text(json.dumps({"arxiv_id": "test-upper", "versions": [{"version": 1, "source_status": "ok"}]}))
                    out = Path(td) / "out"
                    res = process_paper(str(p), str(out), force=True)
                    self.assertEqual(res["status"], "ok")
                    self.assertTrue(res["export_ready"])
                    self.assertEqual(res["unresolved_citation_keys"], 0)
                    rows = [json.loads(line) for line in (out / "test-upper/bibtex.jsonl").open(encoding="utf-8")]
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(rows[0]["citation_key"], "alpha")


class TestM205SelectorLexicalState(unittest.TestCase):
    """M2-05: Lexical state scanner handling quotes, comments, parentheses, and braces."""

    def test_quoted_parenthesis_in_title(self) -> None:
        raw = '@article(keep, title = "A ) inside title", year={2024})\n@article(drop,title={D})'
        selected = select_entries(raw, {"keep"})
        parsed = parse_bib_text(selected)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "A ) inside title")

    def test_comment_with_closing_brace(self) -> None:
        raw = '@article{keep,\n% example } is a comment\ntitle={A title},year={2024}}\n@article{drop,title={D}}'
        selected = select_entries(raw, {"keep"})
        parsed = parse_bib_text(selected)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "A title")

    def test_bib_selector_percent_in_braced_field(self) -> None:
        raw = "@article{drop,title={95% accuracy},year={2020}}\n@article{keep,title={A kept paper},year={2021}}"
        selected = select_entries(raw, {"keep"})
        parsed = parse_bib_text(selected)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "A kept paper")

    def test_bib_selector_open_brace_in_comment(self) -> None:
        raw = "@article{drop,\n% example { is a comment\ntitle={Dropped},year={2020}}\n@article{keep,title={Kept},year={2021}}"
        selected = select_entries(raw, {"keep"})
        parsed = parse_bib_text(selected)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "Kept")

    def test_bib_selector_multiline_quote(self) -> None:
        raw = '@article{drop,title="A title\non a second line",year={2020}}\n@article{keep,title={Kept},year={2021}}'
        selected = select_entries(raw, {"keep"})
        parsed = parse_bib_text(selected)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "Kept")

    def test_real_papers_bibliography_recovery_four_papers(self) -> None:
        trace_path = Path("data/m2_comparison_20261111/review_schema13_20261113/bibliography_regression_trace.json")
        if not trace_path.exists():
            self.skipTest("Trace data not available")
        with trace_path.open() as f:
            traces = json.load(f)
        for item in traces:
            paper = item["paper"]
            ver = item["version"]
            fname = item["file"]
            lost_keys = item.get("lost_valid_source_keys", [])
            bib_path = Path(f"data/m2_stage_audit_20261108/restaged-raw/{paper}/sources/{ver}/{fname}")
            if not bib_path.exists():
                continue
            raw = bib_path.read_text(errors="ignore")
            sel = select_entries(raw, set(lost_keys))
            parsed = parse_bib_text(sel)
            found_keys = {e["ID"] for e in parsed}
            self.assertEqual(set(lost_keys) - found_keys, set(), f"Missing lost keys in {paper} {ver}")


class TestCitationCanonicalizationDedup(unittest.TestCase):
    """Citation canonicalization and deduplication invariants."""

    def test_rename_cites_canonicalizes_spacing_on_empty_map(self) -> None:
        t1 = r"\citep{bevilacqua2021recent,nanjundan2023analysis}"
        t2 = r"\citep{bevilacqua2021recent, nanjundan2023analysis}"
        self.assertEqual(rename_cites(t1, {}), t1)
        self.assertEqual(rename_cites(t2, {}), t1)

    def test_rename_cites_identity_and_unrelated_map(self) -> None:
        t = r"\citep{keyA, keyB}"
        expected = r"\citep{keyA,keyB}"
        self.assertEqual(rename_cites(t, {}), expected)
        self.assertEqual(rename_cites(t, {"keyA": "keyA"}), expected)
        self.assertEqual(rename_cites(t, {"unrelated": "other"}), expected)
        self.assertEqual(rename_cites(t, {"keyA": "keyNew"}), r"\citep{keyNew,keyB}")

    def test_rename_cites_protects_literal_code(self) -> None:
        code_text = r"Example: \verb|\citep{a, b}| and prose \citep{a, b}."
        expected = r"Example: \verb|\citep{a, b}| and prose \citep{a,b}."
        self.assertEqual(rename_cites(code_text, {}), expected)

    def test_real_papers_dedup_sentence_counts(self) -> None:
        # Check against prep papers
        prep_cases = [
            ("2606-16560", 679),
            ("2606-17010", 1513),
            ("2606-16462", 380),
        ]
        import tempfile
        from src.m2.run_m2 import process_paper
        for pid, exp_elements in prep_cases:
            p_dir = Path(f"/tmp/m2-audit/prep/{pid}")
            if not p_dir.exists():
                continue
            with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
                out = Path(td) / "out"
                process_paper(str(p_dir), str(out))
                with open(out / pid / "elements.jsonl") as f:
                    cnt = sum(1 for _ in f)
                self.assertEqual(cnt, exp_elements, f"Element count mismatch for {pid}")


class TestParenthesisCommentHangRegression(unittest.TestCase):
    """Regression tests for parenthesized comments and entries infinite loop."""

    def test_comment_parenthesis_nested_hang_repro(self) -> None:
        import subprocess
        import sys
        fixture = (
            "@comment(This is a comment (nested text) here)\n"
            "@article{keep,author={Doe, Jane},title={Kept},year={2021}}\n"
        )
        code = (
            "from src.m2.bib import select_entries, parse_bib_text\n"
            f"sel = select_entries({fixture!r}, {{'keep'}})\n"
            "parsed = parse_bib_text(sel)\n"
            "assert len(parsed) == 1\n"
            "assert parsed[0]['ID'] == 'keep'\n"
            "assert parsed[0]['title'] == 'Kept'\n"
            "assert parsed[0]['author'] == 'Doe, Jane'\n"
            "print('OK')\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=5.0,
            env={"PYTHONPATH": "."}
        )
        self.assertEqual(proc.returncode, 0, f"Subprocess failed or timed out: {proc.stderr}")
        self.assertIn("OK", proc.stdout)

    def test_comment_parenthesis_multi_level_nested(self) -> None:
        text = (
            "@comment(Level 1 (Level 2 (Level 3) Level 2 again) Level 1 end)\n"
            "@article{keep,author={Doe, Jane},title={Kept},year={2021}}\n"
        )
        sel = select_entries(text, {"keep"})
        parsed = parse_bib_text(sel)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "Kept")

    def test_comment_parenthesis_with_fake_article(self) -> None:
        text = (
            "@comment(A comment with @article{fake, title={Fake}} inside)\n"
            "@article{keep,author={Doe, Jane},title={Kept},year={2021}}\n"
        )
        sel = select_entries(text, {"keep", "fake"})
        parsed = parse_bib_text(sel)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "Kept")

    def test_parenthesized_article_with_closing_paren_in_fields(self) -> None:
        text = (
            '@article(keep, title = "A ) in quote", author = {A ) in brace}, year = 2021)\n'
            '@article(drop, title = {Drop})\n'
        )
        sel = select_entries(text, {"keep"})
        parsed = parse_bib_text(sel)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["ID"], "keep")
        self.assertEqual(parsed[0]["title"], "A ) in quote")
        self.assertEqual(parsed[0]["author"], "A ) in brace")

    def test_malformed_unclosed_paren_does_not_hang(self) -> None:
        import subprocess
        import sys
        code = (
            "from src.m2.bib import select_entries\n"
            "sel = select_entries('@comment(Unclosed without closing paren', {'keep'})\n"
            "print('DONE')\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=3.0,
            env={"PYTHONPATH": "."}
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("DONE", proc.stdout)


class TestBibtexCommentSemanticsRegression(unittest.TestCase):
    """Verify BibTeX @comment semantics: nested parens/braces, quotes, fake entries, parent lookup."""

    def test_case_a_nested_parenthesis_with_fake_article_in_comment(self) -> None:
        import subprocess, sys
        code = (
            "from src.m2.bib import select_entries, parse_bib_text\n"
            "text = ('@comment(A(nested text) @article{fake,title={Fake}} end)\\n'\n"
            "        '@article{keep,title={Kept},year={2021}}\\n')\n"
            "sel = select_entries(text, {'keep', 'fake'})\n"
            "rec_sel = parse_bib_text(sel)\n"
            "rec_all = parse_bib_text(text)\n"
            "assert [r['ID'] for r in rec_sel] == ['keep'], f'rec_sel failed: {rec_sel}'\n"
            "assert [r['ID'] for r in rec_all] == ['keep'], f'rec_all failed: {rec_all}'\n"
            "assert rec_sel[0]['title'] == 'Kept'\n"
            "assert rec_sel[0]['year'] == '2021'\n"
            "print('PASS_CASE_A')\n"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=5.0, env={"PYTHONPATH": "."})
        self.assertEqual(proc.returncode, 0, f"Case A failed: {proc.stderr}")
        self.assertIn("PASS_CASE_A", proc.stdout)

    def test_case_b_single_unmatched_quote_in_comment_does_not_swallow_file(self) -> None:
        import subprocess, sys
        code = (
            "from src.m2.bib import select_entries, parse_bib_text\n"
            "text = ('@comment(A comment with \" one quote)\\n'\n"
            "        '@article{keep,title={Kept},year={2021}}\\n')\n"
            "sel = select_entries(text, {'keep'})\n"
            "rec_sel = parse_bib_text(sel)\n"
            "rec_all = parse_bib_text(text)\n"
            "assert [r['ID'] for r in rec_sel] == ['keep'], f'rec_sel failed: {rec_sel}'\n"
            "assert [r['ID'] for r in rec_all] == ['keep'], f'rec_all failed: {rec_all}'\n"
            "assert rec_sel[0]['title'] == 'Kept'\n"
            "assert rec_sel[0]['year'] == '2021'\n"
            "print('PASS_CASE_B')\n"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=5.0, env={"PYTHONPATH": "."})
        self.assertEqual(proc.returncode, 0, f"Case B failed: {proc.stderr}")
        self.assertIn("PASS_CASE_B", proc.stdout)

    def test_comment_brace_variant_with_nested_and_quotes(self) -> None:
        text = (
            "@comment{A comment with {nested} braces and \" quote and @article{fake,title={F}}}\n"
            "@article{keep,title={Kept},year={2021}}\n"
        )
        sel = select_entries(text, {"keep", "fake"})
        rec_sel = parse_bib_text(sel)
        self.assertEqual([r["ID"] for r in rec_sel], ["keep"])
        self.assertEqual(rec_sel[0]["title"], "Kept")

    def test_comment_whitespace_variants(self) -> None:
        text = (
            "@comment   { A comment with space before delim }\n"
            "@article{k1,title={K1},year={2021}}\n"
            "@comment   ( A comment with paren space )\n"
            "@article{k2,title={K2},year={2022}}\n"
            "@comment{  nested space  }\n"
            "@article{k3,title={K3},year={2023}}\n"
            "@comment(  nested paren space  )\n"
            "@article{k4,title={K4},year={2024}}\n"
        )
        sel = select_entries(text, {"k1", "k2", "k3", "k4"})
        rec_sel = parse_bib_text(sel)
        self.assertEqual([r["ID"] for r in rec_sel], ["k1", "k2", "k3", "k4"])

    def test_comment_multiline_and_consecutive(self) -> None:
        text = (
            "@comment(\n"
            "  Multi-line comment line 1\n"
            "  Line 2 with \"quotes\" and (nested) parens\n"
            "  Line 3 end\n"
            ")\n"
            "@comment{Second consecutive comment}\n"
            "@article{keep,title={Kept},year={2021}}\n"
        )
        sel = select_entries(text, {"keep"})
        rec = parse_bib_text(sel)
        self.assertEqual([r["ID"] for r in rec], ["keep"])
        self.assertEqual(rec[0]["title"], "Kept")

    def test_comment_special_characters_and_percent(self) -> None:
        text = (
            "@comment(Comment with % percent line comment\n)\n"
            "@comment(Comment with special chars: $, &, ~, #, _, ^, \\, \")\n"
            "@article{keep,title={Kept},year={2021}}\n"
        )
        sel = select_entries(text, {"keep"})
        rec = parse_bib_text(sel)
        self.assertEqual([r["ID"] for r in rec], ["keep"])

    def test_comment_fake_strings_and_xdata_ignored(self) -> None:
        text = (
            '@comment( @string{fake_macro = "fake"} @xdata{fake_x, title={Fake}} )\n'
            '@article{keep,title={Kept},year={2021}}\n'
        )
        sel = select_entries(text, {"keep", "fake_x"})
        rec = parse_bib_text(sel)
        self.assertEqual([r["ID"] for r in rec], ["keep"])

    def test_comment_same_key_for_fake_and_real_article(self) -> None:
        text = (
            "@comment(@article{same_key, title={Fake Title}})\n"
            "@article{same_key, title={Real Title}, year={2023}}\n"
        )
        sel = select_entries(text, {"same_key"})
        rec = parse_bib_text(sel)
        self.assertEqual(len(rec), 1)
        self.assertEqual(rec[0]["ID"], "same_key")
        self.assertEqual(rec[0]["title"], "Real Title")
        self.assertEqual(rec[0]["year"], "2023")

    def test_comment_parent_lookup_ignores_fake_parent(self) -> None:
        text = (
            "@comment(\n"
            "  @article{fake_parent, title={Fake Parent}}\n"
            ")\n"
            "@article{child, crossref={fake_parent}, title={Child}}\n"
        )
        from src.m2.bib import _find_entry_in_text
        self.assertIsNone(_find_entry_in_text(text, "fake_parent"))
        sel = select_entries(text, {"child"})
        rec = parse_bib_text(sel)
        self.assertEqual(len(rec), 1)
        self.assertEqual(rec[0]["ID"], "child")
        self.assertNotIn("year", rec[0])

    def test_comment_parent_lookup_finds_real_parent_outside_comment(self) -> None:
        text = (
            "@comment(\n"
            "  @article{parent_key, title={Fake Parent}}\n"
            ")\n"
            "@article{parent_key, title={Real Parent}, year={2021}}\n"
            "@article{child, crossref={parent_key}, title={Child}}\n"
        )
        from src.m2.bib import _find_entry_in_text
        ptext = _find_entry_in_text(text, "parent_key")
        self.assertIsNotNone(ptext)
        self.assertIn("Real Parent", ptext)
        sel = select_entries(text, {"child"})
        rec = parse_bib_text(sel)
        by_id = {r["ID"]: r for r in rec}
        self.assertIn("child", by_id)
        self.assertIn("parent_key", by_id)
        self.assertEqual(by_id["child"]["year"], "2021")
        self.assertEqual(by_id["parent_key"]["title"], "Real Parent")

    def test_comment_article_before_and_after(self) -> None:
        text = (
            "@article{k1, title={First}, year={2020}}\n"
            "@comment(Middle comment with \" quote and (nested) parens)\n"
            "@article{k2, title={Second}, year={2021}}\n"
        )
        sel = select_entries(text, {"k1", "k2"})
        rec = parse_bib_text(sel)
        self.assertEqual([r["ID"] for r in rec], ["k1", "k2"])

    def test_comment_keys_none_and_keys_empty(self) -> None:
        text = (
            "@comment(@article{fake, title={Fake}})\n"
            "@article{keep, title={Kept}, year={2021}}\n"
        )
        # keys=None keeps whole file but parses only real entries
        sel_none = select_entries(text, None)
        rec_none = parse_bib_text(sel_none)
        self.assertEqual([r["ID"] for r in rec_none], ["keep"])

        # keys=empty keeps nothing
        sel_empty = select_entries(text, set())
        rec_empty = parse_bib_text(sel_empty)
        self.assertEqual(rec_empty, [])

    def test_malformed_unclosed_comment_does_not_hang(self) -> None:
        import subprocess, sys
        code = (
            "from src.m2.bib import select_entries, parse_bib_text\n"
            "text1 = '@comment(Unclosed paren comment without closer'\n"
            "text2 = '@comment{Unclosed brace comment without closer'\n"
            "sel1 = select_entries(text1, {'k'})\n"
            "sel2 = select_entries(text2, {'k'})\n"
            "rec1 = parse_bib_text(text1)\n"
            "rec2 = parse_bib_text(text2)\n"
            "print('DONE_MALFORMED')\n"
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=3.0, env={"PYTHONPATH": "."})
        self.assertEqual(proc.returncode, 0)
        self.assertIn("DONE_MALFORMED", proc.stdout)


class TestCacheMigrationSchema15ToCurrent(unittest.TestCase):
    """Cache invalidation and migration from real Schema 15 to the current parser."""

    def test_real_schema_15_output_rebuilds_then_skips_then_rebuilds_on_corruption(self) -> None:
        import tempfile, shutil
        from src.m2.run_m2 import process_paper, PARSER_SCHEMA_VERSION

        real_schema15_src = Path("/tmp/m2-audit/run-schema15-fresh/2606-15991")
        real_prep = Path("data/m2_stage_audit_20261108/restaged-raw/2606-15991")
        if not real_schema15_src.exists() or not real_prep.exists():
            self.skipTest("Real schema 15 baseline or prep not found")

        with tempfile.TemporaryDirectory(dir="/private/tmp") as td:
            out = Path(td) / "out"
            pub = out / "2606-15991"
            pub.mkdir(parents=True)
            for f in real_schema15_src.iterdir():
                shutil.copy2(f, pub / f.name)

            st_orig = json.loads((pub / "stats.json").read_text())
            self.assertEqual(st_orig.get("parser_schema_version"), 15)

            # A valid Schema 15 cache must be rebuilt by the current parser.
            res1 = process_paper(str(real_prep), str(out), force=False)
            self.assertEqual(res1["status"], "ok")
            st1 = json.loads((pub / "stats.json").read_text())
            self.assertEqual(st1.get("parser_schema_version"), PARSER_SCHEMA_VERSION)
            self.assertGreaterEqual(PARSER_SCHEMA_VERSION, 17)

            # 2. Subsequent resume must skip
            res2 = process_paper(str(real_prep), str(out), force=False)
            self.assertEqual(res2["status"], "skipped")

            # 3. Artifact corruption triggers rebuild
            (pub / "elements.jsonl").write_text("corrupted content")
            res3 = process_paper(str(real_prep), str(out), force=False)
            self.assertEqual(res3["status"], "ok")


if __name__ == "__main__":
    unittest.main()
