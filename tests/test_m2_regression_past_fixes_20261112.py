"""Mandatory regression test suite for past fixes (Part B of specification).

Verifies the following papers from real preparation fixtures:
- 2606.16433 / 2606.17179: escaped braces and formula closing delimiters.
- 2606.16251 / 2606.16462: drop empty formulas, keep non-empty formulas.
- 2606.15814 / 2606.15827 / 2606.16315 / 2606.17149: equation aliases still expand.
- 2606.16149 / 2606.16428 / 2606.16852: bibliography entries with @ in field values not truncated.
- 2606.15794: Harvmac formula/section/25 bibliography, no \\lref or library in body.
- 2606.17275 / 2606.17014: multi-file DAG does not lose body or re-select preamble.
- 2606.16732: uppercase .TEX accepted.
- 2606.16619: \\partial not confused with \\part.
- 2606.16709: keeps 6 lists / 20 items.
- 2606.16683 / 2606.17009 / 2606.17273: References do not leak into sentences, bibliography kept.
- 2606.15815: keeps 54 cited bibliography entries from anthology.bib.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.m2.run_m2 import process_paper

PREP_BASE = Path("/tmp/m2-audit/prep")


class TestPastFixesRegressions(unittest.TestCase):
    """Verify past fixes remain functional on real paper sources."""

    def test_2606_16433_and_17179_escaped_braces_and_formula_closing(self) -> None:
        for pid in ("2606-16433", "2606-17179"):
            pdir = PREP_BASE / pid
            if not pdir.is_dir():
                self.skipTest(f"{pid} fixture not available")
            with tempfile.TemporaryDirectory() as tmpdir:
                res = process_paper(str(pdir), tmpdir, force=True)
                self.assertIn(res["status"], ("ok", "partial"))
                elem_file = Path(tmpdir) / pid / "elements.jsonl"
                formulas = []
                with open(elem_file, encoding="utf-8") as f:
                    for line in f:
                        elem = json.loads(line)
                        if elem.get("kind") == "formula":
                            formulas.append(elem.get("content", "").strip())
                self.assertGreater(len(formulas), 0, f"{pid} must have formulas")
                for cnt in formulas:
                    self.assertFalse(
                        r"\end{equation" in cnt and r"\end{equation}" not in cnt,
                        f"{pid} has broken \\end{{equation",
                    )
                    self.assertFalse(
                        cnt.endswith(r"\end{equation") or cnt.endswith(r"\end{align") or cnt.endswith(r"\end{align*"),
                        f"{pid} formula truncated without closing brace: {cnt[-40:]}",
                    )

    def test_2606_16251_and_16462_empty_formulas_dropped(self) -> None:
        for pid in ("2606-16251", "2606-16462"):
            pdir = PREP_BASE / pid
            if not pdir.is_dir():
                self.skipTest(f"{pid} fixture not available")
            with tempfile.TemporaryDirectory() as tmpdir:
                res = process_paper(str(pdir), tmpdir, force=True)
                self.assertIn(res["status"], ("ok", "partial"))
                elem_file = Path(tmpdir) / pid / "elements.jsonl"
                formulas = []
                with open(elem_file, encoding="utf-8") as f:
                    for line in f:
                        elem = json.loads(line)
                        if elem.get("kind") == "formula":
                            formulas.append(elem.get("content", ""))
                self.assertGreater(len(formulas), 0, f"{pid} should have formulas")
                for f in formulas:
                    inner = f.strip()
                    # Must not be an empty environment or empty $$
                    self.assertNotIn(inner, ("$$$$", "$$", "\\begin{equation}\\end{equation}"))

    def test_equation_aliases_2606_15814_15827_16315_17149(self) -> None:
        for pid in ("2606-15814", "2606-15827", "2606-16315", "2606-17149"):
            pdir = PREP_BASE / pid
            if not pdir.is_dir():
                self.skipTest(f"{pid} fixture not available")
            with tempfile.TemporaryDirectory() as tmpdir:
                res = process_paper(str(pdir), tmpdir, force=True)
                self.assertIn(res["status"], ("ok", "partial"))
                elem_file = Path(tmpdir) / pid / "elements.jsonl"
                formulas = []
                with open(elem_file, encoding="utf-8") as f:
                    for line in f:
                        elem = json.loads(line)
                        if elem.get("kind") == "formula":
                            formulas.append(elem.get("content", ""))
                self.assertGreater(len(formulas), 0, f"{pid} should have formulas expanded from aliases")

    def test_bib_at_in_fields_2606_16149_16428_16852(self) -> None:
        for pid in ("2606-16149", "2606-16428", "2606-16852"):
            pdir = PREP_BASE / pid
            if not pdir.is_dir():
                self.skipTest(f"{pid} fixture not available")
            with tempfile.TemporaryDirectory() as tmpdir:
                res = process_paper(str(pdir), tmpdir, force=True)
                self.assertIn(res["status"], ("ok", "partial"))
                bib_file = Path(tmpdir) / pid / "bibtex.jsonl"
                self.assertTrue(bib_file.is_file(), f"{pid} must have bibtex.jsonl")
                count = 0
                with open(bib_file, encoding="utf-8") as f:
                    for line in f:
                        count += 1
                self.assertGreater(count, 0, f"{pid} must have parsed bibtex entries")

    def test_harvmac_2606_15794(self) -> None:
        pid = "2606-15794"
        pdir = PREP_BASE / pid
        if not pdir.is_dir():
            self.skipTest(f"{pid} fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(pdir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            out_dir = Path(tmpdir) / pid
            # Check 25 bibtex entries
            bib_count = 0
            with open(out_dir / "bibtex.jsonl", encoding="utf-8") as f:
                for line in f:
                    bib_count += 1
            self.assertEqual(bib_count, 25)

            # Check 0 \lref sentences in elements.jsonl
            lref_sentences = []
            sections = []
            formulas = []
            with open(out_dir / "elements.jsonl", encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    k = elem.get("kind")
                    cnt = elem.get("content", "")
                    if k == "sentence" and r"\lref" in cnt:
                        lref_sentences.append(cnt)
                    elif k == "section":
                        sections.append(cnt)
                    elif k == "formula":
                        formulas.append(cnt)
            self.assertEqual(len(lref_sentences), 0)
            self.assertGreaterEqual(len(sections), 5)
            self.assertGreaterEqual(len(formulas), 80)

    def test_entry_point_dag_2606_17275_and_17014(self) -> None:
        for pid in ("2606-17275", "2606-17014"):
            pdir = PREP_BASE / pid
            if not pdir.is_dir():
                self.skipTest(f"{pid} fixture not available")
            with tempfile.TemporaryDirectory() as tmpdir:
                res = process_paper(str(pdir), tmpdir, force=True)
                self.assertIn(res["status"], ("ok", "partial"))
                elem_file = Path(tmpdir) / pid / "elements.jsonl"
                sentences = []
                with open(elem_file, encoding="utf-8") as f:
                    for line in f:
                        elem = json.loads(line)
                        if elem.get("kind") == "sentence":
                            sentences.append(elem.get("content", ""))
                # Body must not be empty or lost
                self.assertGreater(len(sentences), 50, f"{pid} body must not be lost")

    def test_uppercase_tex_extension_2606_16732(self) -> None:
        pid = "2606-16732"
        pdir = PREP_BASE / pid
        if not pdir.is_dir():
            self.skipTest(f"{pid} fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(pdir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            elem_file = Path(tmpdir) / pid / "elements.jsonl"
            elem_count = 0
            with open(elem_file, encoding="utf-8") as f:
                for line in f:
                    elem_count += 1
            self.assertGreater(elem_count, 10, f"{pid} must have elements from .TEX source")

    def test_partial_not_part_2606_16619(self) -> None:
        pid = "2606-16619"
        pdir = PREP_BASE / pid
        if not pdir.is_dir():
            self.skipTest(f"{pid} fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(pdir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            elem_file = Path(tmpdir) / pid / "elements.jsonl"
            parts = []
            sentences = []
            with open(elem_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    if elem.get("kind") == "part":
                        parts.append(elem.get("content", ""))
                    elif elem.get("kind") == "sentence":
                        sentences.append(elem.get("content", ""))
            # Must not convert \partial into part headings
            self.assertEqual(len(parts), 0, f"{pid} should have 0 part headings")
            self.assertTrue(any(r"\partial" in s for s in sentences))

    def test_list_and_items_2606_16709(self) -> None:
        pid = "2606-16709"
        pdir = PREP_BASE / pid
        if not pdir.is_dir():
            self.skipTest(f"{pid} fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(pdir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            elem_file = Path(tmpdir) / pid / "elements.jsonl"
            lists = []
            items = []
            with open(elem_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    if elem.get("kind") == "list":
                        lists.append(elem)
                    elif elem.get("kind") == "item":
                        items.append(elem)
            self.assertEqual(len(lists), 6, f"{pid} should have 6 lists")
            self.assertEqual(len(items), 20, f"{pid} should have 20 items")

    def test_references_not_in_sentences_2606_16683_17009_17273(self) -> None:
        for pid in ("2606-16683", "2606-17009", "2606-17273"):
            pdir = PREP_BASE / pid
            if not pdir.is_dir():
                self.skipTest(f"{pid} fixture not available")
            with tempfile.TemporaryDirectory() as tmpdir:
                res = process_paper(str(pdir), tmpdir, force=True)
                self.assertIn(res["status"], ("ok", "partial"))
                elem_file = Path(tmpdir) / pid / "elements.jsonl"
                bib_sentences = []
                with open(elem_file, encoding="utf-8") as f:
                    for line in f:
                        elem = json.loads(line)
                        if elem.get("kind") == "sentence" and r"\bibitem" in elem.get("content", ""):
                            bib_sentences.append(elem.get("content", ""))
                self.assertEqual(len(bib_sentences), 0, f"{pid} has \\bibitem leaked into sentences")
                # And bibtex.jsonl must have entries
                bib_file = Path(tmpdir) / pid / "bibtex.jsonl"
                self.assertTrue(bib_file.is_file())
                count = sum(1 for _ in open(bib_file, encoding="utf-8"))
                self.assertGreater(count, 0)

    def test_anthology_bib_selector_2606_15815(self) -> None:
        pid = "2606-15815"
        pdir = PREP_BASE / pid
        if not pdir.is_dir():
            self.skipTest(f"{pid} fixture not available")
        with tempfile.TemporaryDirectory() as tmpdir:
            res = process_paper(str(pdir), tmpdir, force=True)
            self.assertIn(res["status"], ("ok", "partial"))
            bib_file = Path(tmpdir) / pid / "bibtex.jsonl"
            self.assertTrue(bib_file.is_file())
            bib_keys = set()
            with open(bib_file, encoding="utf-8") as f:
                for line in f:
                    elem = json.loads(line)
                    bib_keys.add(elem.get("citation_key"))
            self.assertEqual(len(bib_keys), 54, f"{pid} should retain exactly 54 cited bibliography entries")


if __name__ == "__main__":
    unittest.main()
