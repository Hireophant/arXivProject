"""Regression tests for M1 strict 10.48550/arXiv.<id> DOI fallback, cache invalidation, and offline rebuild."""
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from crawling.checkpoints import _artifact_audit
from crawling.dates import HYBRID_SOURCE, ReferenceDates, build_index, _digest, validate_evidence
from crawling.discover import OaiClient
from crawling.pipeline import load_manifest, run_pipeline
from crawling.references import (
    _API,
    _cached_result,
    collect_references,
    rebuild_references_from_saved,
)

POLICY = dict(
    timeout_seconds=10.0,
    max_attempts=1,
    arxiv_delay_seconds=3.1,
    s2_delay_seconds=3.1,
    backoff_cap_seconds=1.0,
    user_agent="M1DoiFallbackTests/1.0",
)
PAPER = "2606.15734"
REF_A = "1706.03762"
REF_B = "2505.21528"
LEGACY = "hep-th/9901001"
CREATED_A = "Mon, 12 Jun 2017 23:59:59 -0200"  # 2017-06-13 UTC
CREATED_B = "Tue, 27 May 2025 10:00:00 GMT"    # 2025-05-27 UTC
CREATED_LEGACY = "Fri, 01 Jan 1999 05:00:00 GMT"


def _raw_oai(identifier: str, versions: int = 1) -> bytes:
    history = "".join(
        f'<version version="v{v}"><date>Tue, {v:02d} Jul 2025 01:00:00 GMT</date></version>'
        for v in range(1, versions + 1)
    )
    return (
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
        f"<GetRecord><record><header><identifier>oai:arXiv.org:{identifier}</identifier></header>"
        '<metadata><arXivRaw xmlns="http://arxiv.org/OAI/arXivRaw/">'
        f"<id>{identifier}</id><title>Test paper</title><authors>Alice, Bob</authors>{history}"
        "</arXivRaw></metadata></record></GetRecord></OAI-PMH>"
    ).encode("utf-8")


class _Response:
    def __init__(self, body: bytes = b"", payload: dict | None = None):
        self.content = body
        self.payload = payload
        self.status_code = 200
        self.headers = {}
        self.raw = io.BytesIO(body)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class DoiFallbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.snapshot = self.root / "snapshot.jsonl"
        rows = [
            dict(id=REF_A, versions=[dict(version="v1", created=CREATED_A)]),
            dict(id=REF_B, versions=[dict(version="v1", created=CREATED_B)]),
            dict(id=LEGACY, versions=[dict(version="v1", created=CREATED_LEGACY)]),
        ]
        self.snapshot.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.index_path = self.root / "dates.sqlite"
        self.index_receipt = build_index(self.snapshot, self.index_path)

    def _resolver(self):
        oai = OaiClient(policy=POLICY, cache_dir=self.root / "metadata_cache", use_cache=True)
        resolver = ReferenceDates(
            oai,
            index=self.index_path,
            snapshot=self.index_receipt,
            cache_dir=self.root / "v1_cache",
        )
        self.addCleanup(resolver.close)
        return resolver

    @staticmethod
    def _cited(paper_id: str, title: str, *, authors=("Author A",), external_ids=None, pub_date=None):
        return {
            "citedPaper": {
                "paperId": paper_id,
                "title": title,
                "authors": [{"name": a} for a in authors],
                "externalIds": external_ids or {},
                "publicationDate": pub_date,
                "year": 2024,
                "venue": "arXiv",
            }
        }

    def test_valid_doi_fallback_and_non_arxiv_and_invalid_rejected(self):
        pages = [
            # Valid modern DOI without externalIds.ArXiv (version stripped, case-insensitive prefix)
            self._cited("s2-b", "Recovered B", external_ids={"DOI": f"10.48550/arxiv.{REF_B}v2"}),
            # Valid legacy archive DOI
            self._cited("s2-leg", "Recovered Legacy", external_ids={"DOI": f"10.48550/arXiv.{LEGACY}"}),
            # Normal publisher DOI -> ignored
            self._cited("s2-book", "Publisher Book", external_ids={"DOI": "10.1007/978-3-319-24043-5"}),
            # Zenodo 10.48550 DOI -> ignored
            self._cited("s2-zen", "Zenodo", external_ids={"DOI": "10.48550/zenodo.12345"}),
            # URL prefix or trailing junk -> must NOT match full DOI pattern
            self._cited("s2-url", "URL DOI", external_ids={"DOI": f"https://doi.org/10.48550/arXiv.{REF_A}"}),
            self._cited("s2-extra", "Extra DOI", external_ids={"DOI": f"10.48550/arXiv.{REF_A}; extra"}),
            # Invalid IDs (bad month, v0, truncated) -> rejected
            self._cited("s2-badmon", "Bad Month", external_ids={"DOI": "10.48550/arXiv.2413.12345"}),
            self._cited("s2-m00", "Month 00", external_ids={"DOI": "10.48550/arXiv.2400.12345"}),
            self._cited("s2-v0", "Version 0", external_ids={"DOI": f"10.48550/arXiv.{REF_A}v0"}),
            self._cited("s2-short", "Short ID", external_ids={"DOI": "10.48550/arXiv.2401.123"}),
        ]
        paper_dir = self.root / "paper"
        resolver = self._resolver()
        with (
            patch("crawling.references._request_s2", return_value=({"offset": 0, "data": pages}, 1)),
            patch("requests.get", side_effect=AssertionError("Kaggle index covers all valid IDs")),
            self.assertLogs("crawling.references", level="INFO") as logs,
        ):
            res = collect_references(PAPER, paper_dir, resolver, policy=POLICY)

        self.assertEqual(res["status"], "success")
        self.assertEqual(set(res["references"]), {REF_B.replace(".", "-"), LEGACY})
        self.assertEqual(res["references"][REF_B.replace(".", "-")]["submission_date"], "2025-05-27")
        self.assertEqual(res["references"][LEGACY]["submission_date"], "1999-01-01")
        self.assertEqual(res["id_sources"], {REF_B: "doi_fallback", LEGACY: "doi_fallback"})
        self.assertEqual(res["id_conflicts"], [])
        self.assertEqual(sum(r["arxiv_id"] is not None for r in res["all_references"]), 2)
        self.assertTrue(any("doi" in msg.lower() and REF_B in msg for msg in logs.output))
        receipt = json.loads((paper_dir / ".references_receipt.json").read_text(encoding="utf-8"))
        self.assertTrue(validate_evidence(receipt["date_evidence"][REF_B], REF_B, "2025-05-27"))

    def test_valid_arxiv_priority_records_conflict_and_invalid_arxiv_falls_back(self):
        pages = [
            # Both valid, pointing to different arXiv IDs -> ArXiv wins, conflict logged, still success
            self._cited(
                "s2-conflict",
                "Conflict Paper",
                external_ids={"ArXiv": REF_A, "DOI": f"10.48550/arXiv.{REF_B}"},
            ),
            # Invalid ArXiv field + valid DOI -> warning logged, falls back to valid DOI
            self._cited(
                "s2-bad-arx",
                "Bad ArXiv Field",
                external_ids={"ArXiv": "2413.99999", "DOI": f"10.48550/arXiv.{LEGACY}"},
            ),
        ]
        paper_dir = self.root / "conflict_paper"
        resolver = self._resolver()
        with (
            patch("crawling.references._request_s2", return_value=({"offset": 0, "data": pages}, 1)),
            self.assertLogs("crawling.references", level="WARNING") as logs,
        ):
            res = collect_references(PAPER, paper_dir, resolver, policy=POLICY)

        self.assertEqual(res["status"], "success")
        self.assertEqual(set(res["references"]), {REF_A.replace(".", "-"), LEGACY})
        self.assertNotIn(REF_B.replace(".", "-"), res["references"])
        self.assertEqual(res["id_sources"], {REF_A: "arxiv", LEGACY: "doi_fallback"})
        self.assertEqual(
            res["id_conflicts"],
            [
                {"arxiv_id": REF_A, "doi_arxiv_id": REF_B, "doi": f"10.48550/arXiv.{REF_B}"},
                {"raw_arxiv": "2413.99999", "doi_arxiv_id": LEGACY, "doi": f"10.48550/arXiv.{LEGACY}"},
            ],
        )
        self.assertTrue(any("keeping externalIds.ArXiv" in msg for msg in logs.output))

    def test_duplicate_edges_merge_cleanly_or_flag_metadata_conflict(self):
        # Compatible duplicate (one via ArXiv, one via DOI fallback with missing authors) -> merges cleanly
        compat_pages = [
            self._cited("s2-1", "Same Paper", authors=(), external_ids={"DOI": f"10.48550/arXiv.{REF_A}"}),
            self._cited("s2-1", "Same Paper", authors=("Alice",), external_ids={"ArXiv": REF_A}),
        ]
        paper_dir = self.root / "dedup_ok"
        resolver = self._resolver()
        with patch("crawling.references._request_s2", return_value=({"offset": 0, "data": compat_pages}, 1)):
            ok_res = collect_references(PAPER, paper_dir, resolver, policy=POLICY)

        self.assertEqual(ok_res["status"], "success")
        self.assertEqual(ok_res["kept_references"], 1)
        self.assertEqual(ok_res["references"][REF_A.replace(".", "-")]["authors"], ["Alice"])
        self.assertEqual(ok_res["id_sources"], {REF_A: "arxiv"})

        # Conflicting titles across two DOI-fallback rows with same ID -> partial
        bad_pages = [
            self._cited("s2-1", "Title One", external_ids={"DOI": f"10.48550/arXiv.{REF_A}"}),
            self._cited("s2-1", "Title Two", external_ids={"DOI": f"10.48550/arXiv.{REF_A}"}),
        ]
        bad_dir = self.root / "dedup_bad"
        with patch("crawling.references._request_s2", return_value=({"offset": 0, "data": bad_pages}, 1)):
            bad_res = collect_references(PAPER, bad_dir, resolver, policy=POLICY)

        self.assertEqual(bad_res["status"], "partial")
        self.assertIn("conflicting metadata", bad_res["error"])

    def test_missing_date_never_uses_publication_date_or_id_yymm_and_preserves_cache(self):
        resolver = self._resolver()
        # First save valid cache for the paper
        good_pages = [self._cited("s2-a", "Good A", external_ids={"DOI": f"10.48550/arXiv.{REF_A}"})]
        paper_dir = self.root / "missing_date_paper"
        with patch("crawling.references._request_s2", return_value=({"offset": 0, "data": good_pages}, 1)):
            good_res = collect_references(PAPER, paper_dir, resolver, policy=POLICY)
        self.assertEqual(good_res["status"], "success")
        good_bytes = (paper_dir / "references.json").read_bytes()

        # Second attempt has an ID missing from SQLite AND OAI fails, while publicationDate is set -> must stay missing
        missing_id = "2507.00001"
        pages = [
            self._cited("s2-miss", "Missing Date", external_ids={"DOI": f"10.48550/arXiv.{missing_id}"}, pub_date="2020-02-03"),
        ]
        empty_lookup = lambda ids: dict(
            dates={i: None for i in ids},
            errors={i: "not found" for i in ids},
            metadata_source=HYBRID_SOURCE,
            evidence={},
        )
        with patch("crawling.references._request_s2", return_value=({"offset": 0, "data": pages}, 1)):
            res = collect_references(PAPER, paper_dir, empty_lookup, policy=POLICY, use_cache=False)

        self.assertEqual(res["status"], "partial")
        self.assertEqual(res["missing_submission_dates"], 1)
        self.assertEqual(res["incomplete_references"], 1)
        self.assertIsNone(res["references"]["2507-00001"]["submission_date"])
        # Valid previous cache files preserved
        self.assertEqual((paper_dir / "references.json").read_bytes(), good_bytes)
        self.assertTrue((paper_dir / "references.partial.json").is_file())

    def test_stale_prefixed_completed_cache_is_refreshed_and_repeat_run_hits_cache(self):
        paper_dir = self.root / "stale_cache_paper"
        paper_dir.mkdir(parents=True)
        old_all = [
            {
                "title": "Recovered B",
                "authors": ["Author B"],
                "semantic_scholar_id": "s2-b",
                "publication_date": "2025-06-01",
                "arxiv_id": None,
                "submission_date": None,
                "year": 2025,
                "venue": "arXiv",
                "external_ids": {"DOI": f"10.48550/arXiv.{REF_B}"},
            }
        ]
        old_refs = {}
        retrieved_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        old_result = {
            "arxiv_id": PAPER,
            "metadata_source": HYBRID_SOURCE,
            "status": "success",
            "references": old_refs,
            "all_references": old_all,
            "total_references": 1,
            "kept_references": 0,
            "missing_submission_dates": 0,
            "incomplete_references": 0,
            "incomplete_non_arxiv_references": 0,
            "pagination_complete": True,
            "retrieved_at": retrieved_at,
            "elapsed_seconds": 0.1,
            "attempts": 1,
            "used_cache": False,
            "error": None,
        }
        ref_bytes = (json.dumps(old_refs, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        all_bytes = (json.dumps(old_all, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        (paper_dir / "references.json").write_bytes(ref_bytes)
        (paper_dir / "references_all.json").write_bytes(all_bytes)
        receipt = {
            "schema_version": "3.0",
            "metadata_source": HYBRID_SOURCE,
            "endpoint": _API,
            "metadata_prefix": None,
            "arxiv_id": PAPER,
            "result": old_result,
            "references_sha256": hashlib.sha256(ref_bytes).hexdigest(),
            "all_references_sha256": hashlib.sha256(all_bytes).hexdigest(),
            "date_evidence": {},
            "date_evidence_sha256": _digest({}),
        }
        (paper_dir / ".references_receipt.json").write_text(json.dumps(receipt), encoding="utf-8")

        # Offline audit with require_fresh=False still accepts the prior immutable snapshot...
        self.assertIsNotNone(_cached_result(PAPER, paper_dir, require_fresh=False))
        # ...while fresh runtime cache invalidates it because DOI fallback was unapplied.
        self.assertIsNone(_cached_result(PAPER, paper_dir, require_fresh=True))

        resolver = self._resolver()
        pages = [self._cited("s2-b", "Recovered B", authors=("Author B",), external_ids={"DOI": f"10.48550/arXiv.{REF_B}"})]
        with patch("crawling.references._request_s2", return_value=({"offset": 0, "data": pages}, 1)) as mock_s2:
            refreshed = collect_references(PAPER, paper_dir, resolver, policy=POLICY, use_cache=True)
        self.assertEqual(mock_s2.call_count, 1)
        self.assertFalse(refreshed["used_cache"])
        self.assertEqual(refreshed["kept_references"], 1)
        self.assertEqual(refreshed["id_sources"], {REF_B: "doi_fallback"})

        # Repeat run (chạy lặp) hits cache with zero S2 or OAI calls
        with (
            patch("crawling.references._request_s2", side_effect=AssertionError("Must reuse updated cache")),
            patch("requests.get", side_effect=AssertionError("Must reuse updated cache")),
        ):
            repeated = collect_references(PAPER, paper_dir, resolver, policy=POLICY, use_cache=True)
        self.assertTrue(repeated["used_cache"])
        self.assertEqual(repeated["attempts"], 0)
        self.assertEqual(repeated["references"], refreshed["references"])
        self.assertEqual(repeated["id_sources"], {REF_B: "doi_fallback"})

    def test_rebuild_from_saved_references_all_runs_without_s2_or_tex_and_is_idempotent(self):
        corpus = self.root / "corpus"
        scope = dict(mode="ids", ids=[PAPER], start_id=None, end_id=None)

        def network(url, **kw):
            if "oaipmh" in url:
                return _Response(_raw_oai(PAPER, versions=1))
            if "export.arxiv.org/src/" in url:
                return _Response(gzip.compress(b"\\documentclass{article}\n\\begin{document}x\\end{document}\n"))
            if "semanticscholar" in url:
                return _Response(
                    payload={
                        "offset": 0,
                        "data": [
                            self._cited("s2-b", "Recovered B", external_ids={"DOI": f"10.48550/arXiv.{REF_B}"}),
                        ],
                    }
                )
            raise AssertionError(url)

        with patch("requests.get", side_effect=network), patch("time.sleep"):
            run_pipeline(
                scope,
                corpus,
                policy=POLICY,
                resume=False,
                reference_dates_config=dict(
                    use_kaggle=True,
                    index_store=self.root / "store",
                    local_dir=self.root / "work",
                    snapshot=self.snapshot,
                    cache_dir=self.root / "shared_cache",
                ),
            )

        paper_dir = corpus / PAPER.replace(".", "-")
        # Simulate pre-fix saved references_all.json (without .references_receipt.json, like Drive backups)
        old_all = [
            {
                "title": "Recovered B",
                "authors": ["Author A"],
                "semantic_scholar_id": "s2-b",
                "publication_date": None,
                "arxiv_id": None,
                "submission_date": None,
                "year": 2024,
                "venue": "arXiv",
                "external_ids": {"DOI": f"10.48550/arXiv.{REF_B}"},
            }
        ]
        (paper_dir / ".references_receipt.json").unlink()
        (paper_dir / "references.json").write_text("{}\n", encoding="utf-8")
        (paper_dir / "references_all.json").write_text(json.dumps(old_all), encoding="utf-8")
        (paper_dir / "reference_result.json").write_text(
            json.dumps(
                {
                    "arxiv_id": PAPER,
                    "metadata_source": HYBRID_SOURCE,
                    "status": "success",
                    "references": {},
                    "all_references": old_all,
                    "total_references": 1,
                    "kept_references": 0,
                    "missing_submission_dates": 0,
                    "incomplete_references": 0,
                    "incomplete_non_arxiv_references": 0,
                    "pagination_complete": True,
                    "retrieved_at": "2026-10-19T14:31:30Z",
                    "elapsed_seconds": 1.0,
                    "attempts": 1,
                    "used_cache": False,
                    "error": None,
                }
            ),
            encoding="utf-8",
        )

        resolver = self._resolver()
        with (
            patch("crawling.references._request_s2", side_effect=AssertionError("No S2 HTTP during rebuild")),
            patch("requests.get", side_effect=AssertionError("No network TeX/OAI during rebuild")),
        ):
            rebuilt_1 = rebuild_references_from_saved(PAPER, paper_dir, resolver)
            rebuilt_2 = rebuild_references_from_saved(PAPER, paper_dir, resolver)

        self.assertEqual(rebuilt_1["status"], "success")
        self.assertEqual(rebuilt_1["kept_references"], 1)
        self.assertEqual(rebuilt_1["references"][REF_B.replace(".", "-")]["submission_date"], "2025-05-27")
        self.assertEqual(rebuilt_1["retrieved_at"], "2026-10-19T14:31:30Z")
        self.assertEqual(rebuilt_1["id_sources"], {REF_B: "doi_fallback"})
        self.assertEqual(rebuilt_1["references"], rebuilt_2["references"])
        self.assertEqual(rebuilt_1["all_references"], rebuilt_2["all_references"])

        manifest = load_manifest(corpus / "manifest.json")
        manifest["papers"][PAPER]["references"] = rebuilt_2
        self.assertTrue(all(r["valid"] for r in _artifact_audit(manifest, corpus, POLICY)))

        # When timestamp is fresh (<24h), pipeline resume must hit updated cache with zero S2/TeX network calls
        (paper_dir / ".references_receipt.json").unlink()
        fresh_ts = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        res_path = paper_dir / "reference_result.json"
        res_data = json.loads(res_path.read_text(encoding="utf-8"))
        res_data["retrieved_at"] = fresh_ts
        res_path.write_text(json.dumps(res_data), encoding="utf-8")
        rebuilt_fresh = rebuild_references_from_saved(PAPER, paper_dir, resolver)
        self.assertEqual(rebuilt_fresh["kept_references"], 1)
        with (
            patch("crawling.references._request_s2", side_effect=AssertionError("Resume must use rebuilt reference cache")),
            patch("requests.get", side_effect=AssertionError("Resume must use cached discovery/TeX/v1 dates")),
        ):
            resume_out = run_pipeline(
                scope,
                corpus,
                policy=POLICY,
                resume=True,
                reference_dates_config=dict(
                    use_kaggle=True,
                    index_store=self.root / "store",
                    local_dir=self.root / "work",
                    cache_dir=self.root / "shared_cache",
                ),
            )
        self.assertEqual(resume_out["status"], "success")
        resumed_manifest = load_manifest(corpus / "manifest.json")
        self.assertTrue(resumed_manifest["papers"][PAPER]["references"]["used_cache"])
        self.assertEqual(resumed_manifest["papers"][PAPER]["references"]["id_sources"], {REF_B: "doi_fallback"})


if __name__ == "__main__":
    unittest.main()
