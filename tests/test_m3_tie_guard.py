"""Regression and edge-case tests for the opt-in M3 narrow ID tie guard."""
from __future__ import annotations

import unittest

from src.matching.cleaning import clean_entry, clean_reference
from src.matching.features import build_features
from src.matching.modeling import baseline_scores
from src.matching.tie_guard import (
    apply_guarded_blob_partial_tie,
    apply_narrow_id_tie_guard,
    extract_single_author_arxiv_id,
    has_evidence_conflict,
    repair_m2_leaked_fields,
)


def _rank_baseline(entries, refs):
    feats = build_features(entries, refs)
    scores = baseline_scores(feats)
    ordered = sorted(scores, key=lambda r: (-r["score"], r["ref_arxiv_id"]))
    return feats, [r["ref_arxiv_id"] for r in ordered[:5]]


class NarrowIdTieGuardTests(unittest.TestCase):
    def _pool(self, pid="2606.18172"):
        refs = [
            {
                "arxiv_id": pid,
                "ref_arxiv_id": "1405.3436",
                "ref_title": "Unrelated Graph Paper",
                "ref_authors": ["Alice Example"],
                "ref_submission_date": "2014-05-14",
                "ref_s2_id": "s2-1",
            },
            {
                "arxiv_id": pid,
                "ref_arxiv_id": "2512.12231",
                "ref_title": "Well-VE-Dominated Graphs",
                "ref_authors": ["Yasemin Büyükçolak"],
                "ref_submission_date": "2025-12-13",
                "ref_s2_id": "s2-2",
            },
        ]
        cleaned = [clean_reference(r, version="v2") for r in refs]
        return cleaned, {r["ref_arxiv_id"]: r for r in cleaned}

    def test_buyukcolaka_regression_promotes_id_on_tie_and_leaves_no_match_unchanged(self) -> None:
        refs, pool_by_id = self._pool()
        buyuk = clean_entry({
            "arxiv_id": "2606.18172",
            "citation_key": "Büyükçolaka",
            "entry_type": "misc",
            "title": None,
            "authors": ["Y. Büyükçolaka", "On Well-VE-Dominated Graphs. Preprint. Arxiv. 2512.12231"],
            "year": 2025,
            "doi": None,
            "journal": None,
            "url": None,
        }, version="v2")
        no_match = clean_entry({
            "arxiv_id": "2606.18172",
            "citation_key": "KS09cubic",
            "entry_type": "misc",
            "title": "465–504",
            "authors": ["A.V. Kostochka", "C. Stocker"],
            "year": 2009,
            "doi": None,
            "journal": None,
            "url": None,
        }, version="v2")

        feats_b, ranked_b = _rank_baseline([buyuk], refs)
        self.assertEqual(ranked_b[0], "1405.3436")
        guarded_b, promoted_b = apply_narrow_id_tie_guard(buyuk, feats_b, pool_by_id, ranked_b)
        self.assertEqual(promoted_b, "2512.12231")
        self.assertEqual(guarded_b[0], "2512.12231")

        feats_n, ranked_n = _rank_baseline([no_match], refs)
        guarded_n, promoted_n = apply_narrow_id_tie_guard(no_match, feats_n, pool_by_id, ranked_n)
        self.assertIsNone(promoted_n)
        self.assertEqual(guarded_n, ranked_n)

    def test_wang_2025vsx_conflict_in_pool_keeps_old_result(self) -> None:
        pid = "2602.03161"
        refs = [
            clean_reference({
                "arxiv_id": pid,
                "ref_arxiv_id": "2507.22494",
                "ref_title": "Geodesics and shadows in the Kerr-Bertotti-Robinson black hole spacetime",
                "ref_authors": ["Xinyu Wang", "Ye-Hui Hou", "Xi Wan", "Minyong Guo", "Bin Chen"],
                "ref_submission_date": "2025-07-30",
                "ref_s2_id": "s2-true",
            }, version="v2"),
            clean_reference({
                "arxiv_id": pid,
                "ref_arxiv_id": "2511.21538",
                "ref_title": "Hidden symmetries and separability structures of Ovcharenko-Podolsky spacetimes",
                "ref_authors": ["Finnian Gray", "David Kubiznak"],
                "ref_submission_date": "2025-11-26",
                "ref_s2_id": "s2-wrong",
            }, version="v2"),
        ]
        pool_by_id = {r["ref_arxiv_id"]: r for r in refs}
        entry = clean_entry({
            "arxiv_id": pid,
            "citation_key": "Wang:2025vsx",
            "entry_type": "misc",
            "title": "Geodesics and Shadows in the Kerr-Bertotti-Robinson Black Hole Spacetime",
            "authors": ["X. Wang", "Y. Hou", "X. Wan", "M. Y. Guo", "B. Chen"],
            "year": None,
            "doi": None,
            "journal": "[ https://arxiv.org/abs/",
            "url": "https://arxiv.org/abs/2511.21538",
        }, version="v2")
        # 1. Not tied in real features -> guard never runs.
        feats, ranked = _rank_baseline([entry], refs)
        guarded, promoted = apply_narrow_id_tie_guard(entry, feats, pool_by_id, ranked)
        self.assertIsNone(promoted)
        self.assertEqual(guarded, ranked)

        # 2. Even if forced into a tie with wrong ID in raw authors, conflict check blocks promotion.
        tied_entry = clean_entry({
            "arxiv_id": pid,
            "citation_key": "Wang:2025vsx",
            "entry_type": "misc",
            "title": "Geodesics and Shadows in the Kerr-Bertotti-Robinson Black Hole Spacetime",
            "authors": ["X. Wang", "Arxiv. 2511.21538"],
            "year": None,
            "doi": None,
            "journal": None,
            "url": None,
        }, version="v2")
        self.assertTrue(
            has_evidence_conflict(
                tied_entry,
                pool_by_id["2511.21538"],
                raw_author_element="Arxiv. 2511.21538",
                candidate_id="2511.21538",
            )
        )
        fake_tie_rows = [
            {**feats[0], "ref_arxiv_id": "2507.22494", "title_jaccard": 0.0, "author_jaccard": 0.0,
             "arxiv_id_signal": 0.0, "title_missing": 1, "authors_missing": 1, "title_char_3gram": 0.0, "author_coverage": 0.0},
            {**feats[0], "ref_arxiv_id": "2511.21538", "title_jaccard": 0.0, "author_jaccard": 0.0,
             "arxiv_id_signal": 0.0, "title_missing": 1, "authors_missing": 1, "title_char_3gram": 0.0, "author_coverage": 0.0},
        ]
        guarded_tied, promoted_tied = apply_narrow_id_tie_guard(
            tied_entry, fake_tie_rows, pool_by_id, ["2507.22494", "2511.21538"]
        )
        self.assertIsNone(promoted_tied)
        self.assertEqual(guarded_tied, ["2507.22494", "2511.21538"])

    def test_out_of_pool_multiple_ids_and_bare_id_keep_old_result(self) -> None:
        refs, pool_by_id = self._pool()
        cases = [
            ("out_of_pool", ["Y. Büyükçolaka", "On Well-VE-Dominated Graphs. Preprint. Arxiv. 2512.99999"]),
            ("two_ids_same_elem", ["Y. Büyükçolaka", "Arxiv. 2512.12231 and arXiv:1405.3436"]),
            ("two_ids_two_elems", ["Arxiv. 2512.12231", "arXiv:1405.3436"]),
            ("bare_id_no_prefix", ["Y. Büyükçolaka", "On Well-VE-Dominated Graphs. 2512.12231"]),
            ("author_prose_conflict", ["Jane Doe", "Completely Different Quantum Gravity Study. Arxiv. 2512.12231"]),
        ]
        for label, authors in cases:
            with self.subTest(label=label):
                entry = clean_entry({
                    "arxiv_id": "2606.18172",
                    "citation_key": label,
                    "entry_type": "misc",
                    "title": None,
                    "authors": authors,
                    "year": 2025,
                    "doi": None,
                    "journal": None,
                    "url": None,
                }, version="v2")
                feats, ranked = _rank_baseline([entry], refs)
                guarded, promoted = apply_narrow_id_tie_guard(entry, feats, pool_by_id, ranked)
                self.assertIsNone(promoted)
                self.assertEqual(guarded, ranked)

    def test_non_tie_never_triggers_guard(self) -> None:
        refs, pool_by_id = self._pool()
        entry = clean_entry({
            "arxiv_id": "2606.18172",
            "citation_key": "non_tie",
            "entry_type": "misc",
            "title": "Unrelated Graph Paper",
            "authors": ["Alice Example", "Arxiv. 2512.12231"],
            "year": 2014,
            "doi": None,
            "journal": None,
            "url": None,
        }, version="v2")
        feats, ranked = _rank_baseline([entry], refs)
        self.assertEqual(ranked[0], "1405.3436")
        guarded, promoted = apply_narrow_id_tie_guard(entry, feats, pool_by_id, ranked)
        self.assertIsNone(promoted)
        self.assertEqual(guarded, ranked)

    def test_extract_single_author_arxiv_id_normalizes_version_and_legacy(self) -> None:
        self.assertEqual(
            extract_single_author_arxiv_id(["A. Author", "Preprint arXiv:2512.12231v3"]),
            ("2512.12231", "Preprint arXiv:2512.12231v3"),
        )
        self.assertEqual(
            extract_single_author_arxiv_id(["A. Author", "arXiv:hep-th/9901001v2"]),
            ("hep-th/9901001", "arXiv:hep-th/9901001v2"),
        )

    def test_repair_m2_leaked_fields_and_guarded_blob_partial(self) -> None:
        raw = {
            "arxiv_id": "2606.18172",
            "citation_key": "Büyükçolaka",
            "entry_type": "misc",
            "title": None,
            "authors": ["Y. Büyükçolaka", "On Well-VE-Dominated Graphs. Preprint. Arxiv. 2512.12231"],
            "year": 2025,
            "doi": None,
            "journal": None,
            "url": None,
        }
        fixed = repair_m2_leaked_fields(raw)
        self.assertEqual(fixed["title"], "On Well-VE-Dominated Graphs")
        self.assertEqual(fixed["authors"], ["Y. Büyükçolaka"])
        self.assertEqual(fixed["journal"], "Preprint")
        self.assertEqual(fixed["url"], "https://arxiv.org/abs/2512.12231")

        refs, pool_by_id = self._pool()
        buyuk_clean = clean_entry(raw, version="v2")
        feats, ranked = _rank_baseline([buyuk_clean], refs)
        blob_ranked, changed = apply_guarded_blob_partial_tie(buyuk_clean, feats, pool_by_id, ranked)
        self.assertTrue(changed)
        self.assertEqual(blob_ranked[0], "2512.12231")


if __name__ == "__main__":
    unittest.main()
