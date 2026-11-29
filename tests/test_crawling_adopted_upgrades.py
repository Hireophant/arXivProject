"""Tests for M3 crawling upgrades adopted from the reference repository (M3-1..M3-7)."""
from __future__ import annotations

from copy import deepcopy
import gzip
import http.client
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import requests

from crawling import runtime_model
from crawling.checkpoints import BackgroundCheckpoints
from crawling.dates import HYBRID_SOURCE, ReferenceDates, build_index
from crawling.discover import OaiClient
from crawling.download import (
    HTTP_WAITS,
    MAX_ATTEMPTS,
    MIN_BUDGET,
    MIN_SPEED,
    RETRY_AFTER_MAX,
    UNKNOWN_SIZE_BUDGET,
    download_budget,
    download_version,
)
from crawling.failures import classify_failure, quarantined_ids
from crawling.metrics import JsonlLog
from crawling.pipeline import load_manifest, run_pipeline
from crawling.references import (
    BATCH_ROW_LIMIT,
    BATCH_SIZE,
    _request_s2,
    _request_s2_batch,
    collect_references,
)
from crawling.sessions import prepare_session
from test_reference_dates import CREATED, POLICY, Response, raw


def _tex_payload() -> bytes:
    return gzip.compress(b"\\documentclass{article}\n\\begin{document}hello\\end{document}\n")


class _TruncatedRaw:
    """Raw stream returning prefix bytes then raising IncompleteRead."""

    def __init__(self, chunk: bytes, exc: Exception | None = None) -> None:
        self._buf = io.BytesIO(chunk)
        self._exc = exc
        self._raised = False
        self.decode_content = True

    def read(self, size: int = -1) -> bytes:
        data = self._buf.read(size)
        if data:
            return data
        if self._exc is not None and not self._raised:
            self._raised = True
            raise self._exc
        return b""


class _NoDecodeRaw:
    def __init__(self, data: bytes) -> None:
        self._buf = io.BytesIO(data)

    def __setattr__(self, name: str, value) -> None:
        if name == "decode_content":
            raise AttributeError("read-only")
        super().__setattr__(name, value)

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)


class _IterContentResponse:
    def __init__(self, chunks: list[bytes], status_code: int = 200, headers: dict | None = None) -> None:
        self._chunks = chunks
        self.status_code = status_code
        self.headers = {} if headers is None else headers
        self.raw = None

    def iter_content(self, chunk_size: int = 65536):
        yield from self._chunks

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class M3DownloadUpgradesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = dict(POLICY, max_attempts=3, backoff_cap_seconds=300.0)

    def test_download_budget_constants_and_formula(self) -> None:
        self.assertEqual(MIN_SPEED, 10_000)
        self.assertEqual(MIN_BUDGET, 600.0)
        self.assertEqual(UNKNOWN_SIZE_BUDGET, 3600.0)
        self.assertEqual(MAX_ATTEMPTS, 60)
        self.assertEqual(download_budget(None), 3600.0)
        self.assertEqual(download_budget(1024), 600.0)
        self.assertEqual(download_budget(20_000_000), 2000.0)

    def test_range_resume_strong_etag_and_progress_resets_failures(self) -> None:
        full = _tex_payload()
        split1 = len(full) // 3
        split2 = (2 * len(full)) // 3
        seen_headers: list[dict[str, str]] = []
        events: list[dict] = []
        tele: list[dict] = []

        def fake_get(url, headers=None, **kwargs):
            seen_headers.append(dict(headers or {}))
            idx = len(seen_headers)
            if idx == 1:
                r = Response()
                r.status_code = 200
                r.headers = {
                    "Content-Length": str(len(full)),
                    "Accept-Ranges": "bytes",
                    "ETag": '"strong-123"',
                }
                r.raw = _TruncatedRaw(
                    full[:split1], http.client.IncompleteRead(full[:split1], len(full) - split1)
                )
                return r
            if idx == 2:
                self.assertEqual(headers.get("Range"), f"bytes={split1}-")
                self.assertEqual(headers.get("If-Range"), '"strong-123"')
                r = Response()
                r.status_code = 206
                r.headers = {
                    "Content-Range": f"bytes {split1}-{split2 - 1}/{len(full)}",
                    "Content-Length": str(split2 - split1),
                }
                r.raw = io.BytesIO(full[split1:split2])
                return r
            self.assertEqual(headers.get("Range"), f"bytes={split2}-")
            self.assertEqual(headers.get("If-Range"), '"strong-123"')
            r = Response()
            r.status_code = 206
            r.headers = {
                "Content-Range": f"bytes {split2}-{len(full) - 1}/{len(full)}",
                "Content-Length": str(len(full) - split2),
            }
            r.raw = io.BytesIO(full[split2:])
            return r

        strict_policy = dict(self.policy, max_attempts=1)
        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res = download_version(
                "2606.15734",
                1,
                self.root / "v1",
                policy=strict_policy,
                telemetry_cb=tele.append,
                event_cb=events.append,
            )

        self.assertEqual(res["status"], "success")
        self.assertEqual(res["attempts"], 3)
        self.assertEqual(res["archive_bytes"], len(full))
        self.assertTrue((self.root / "v1" / "main.tex").exists())
        event_names = [e["event"] for e in events]
        self.assertEqual(event_names, ["partial", "resume", "partial", "resume"])
        self.assertTrue(any(r.get("range") is True and r.get("status") == 206 for r in tele))

    def test_weak_etag_omits_if_range_and_206_mismatch_restarts(self) -> None:
        full = _tex_payload()
        mid = len(full) // 2
        seen_headers: list[dict[str, str]] = []
        events: list[dict] = []

        def fake_get(url, headers=None, **kwargs):
            seen_headers.append(dict(headers or {}))
            idx = len(seen_headers)
            if idx == 1:
                r = Response()
                r.status_code = 200
                r.headers = {
                    "Content-Length": str(len(full)),
                    "Accept-Ranges": "bytes",
                    "ETag": 'W/"weak-etag"',
                }
                r.raw = io.BytesIO(full[:mid])
                return r
            if idx == 2:
                self.assertEqual(headers.get("Range"), f"bytes={mid}-")
                self.assertNotIn("If-Range", headers)
                r = Response()
                r.status_code = 206
                r.headers = {
                    "Content-Range": f"bytes 0-{len(full) - 1}/{len(full) + 10}",
                }
                r.raw = io.BytesIO(full)
                return r
            self.assertNotIn("Range", headers)
            r = Response()
            r.status_code = 200
            r.headers = {"Content-Length": str(len(full))}
            r.raw = io.BytesIO(full)
            return r

        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res = download_version(
                "2606.15734", 1, self.root / "v1", policy=self.policy, event_cb=events.append
            )

        self.assertEqual(res["status"], "success")
        self.assertEqual(res["attempts"], 3)
        self.assertIn({"arxiv_id": "2606.15734", "version": 1, "event": "restart", "reason": "content_range_mismatch"}, events)

    def test_server_ignored_range_200_emits_restart_and_succeeds(self) -> None:
        full = _tex_payload()
        mid = len(full) // 2
        calls = 0
        events: list[dict] = []

        def fake_get(url, headers=None, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                r = Response()
                r.headers = {"Content-Length": str(len(full)), "Accept-Ranges": "bytes"}
                r.raw = io.BytesIO(full[:mid])
                return r
            r = Response()
            r.headers = {"Content-Length": str(len(full))}
            r.raw = io.BytesIO(full)
            return r

        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res = download_version(
                "2606.15734", 1, self.root / "v1", policy=self.policy, event_cb=events.append
            )
        self.assertEqual(res["status"], "success")
        self.assertTrue(any(e["event"] == "restart" and e["reason"] == "server_ignored_range" for e in events))

    def test_download_budget_exceeded_emits_gave_up(self) -> None:
        full = _tex_payload()
        events: list[dict] = []
        clock_ticks = iter([0.0, 0.1, 0.2, 4000.0, 4000.0])

        def fake_get(url, headers=None, **kwargs):
            r = Response()
            r.headers = {"Content-Length": str(len(full)), "Accept-Ranges": "bytes"}
            r.raw = io.BytesIO(full[:10])
            return r

        with patch("requests.get", side_effect=fake_get), patch("time.sleep"), patch(
            "crawling.download.time.monotonic", side_effect=lambda: next(clock_ticks, 4000.0)
        ):
            res = download_version(
                "2606.15734", 1, self.root / "v1", policy=self.policy, event_cb=events.append
            )
        self.assertEqual(res["status"], "failed")
        self.assertIn("budget", res["error"].lower())
        self.assertTrue(any(e["event"] == "gave_up" and e["reason"] == "time_budget" for e in events))

    def test_content_type_html_and_json_rejected_and_missing_headers_safe(self) -> None:
        for ct in ("text/html; charset=utf-8", "application/json"):
            with self.subTest(content_type=ct):
                def fake_get(url, **kwargs):
                    r = Response(b"<html>error</html>")
                    r.headers = {"Content-Type": ct}
                    return r

                with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
                    res = download_version("2606.15734", 1, self.root / "v_err", policy=self.policy)
                self.assertEqual(res["status"], "failed")
                self.assertEqual(res["error"], "Source endpoint returned an error document.")

        # Mock without headers attribute
        def fake_no_headers(url, **kwargs):
            r = Response(_tex_payload())
            del r.headers
            r.raw = _NoDecodeRaw(_tex_payload())
            return r

        with patch("requests.get", side_effect=fake_no_headers), patch("time.sleep"):
            res = download_version("2606.15734", 1, self.root / "v_ok1", policy=self.policy)
        self.assertEqual(res["status"], "success")

        # Mock with raw=None and iter_content
        def fake_iter(url, **kwargs):
            full = _tex_payload()
            return _IterContentResponse([full[:10], full[10:]])

        with patch("requests.get", side_effect=fake_iter), patch("time.sleep"):
            res = download_version("2606.15734", 1, self.root / "v_ok2", policy=self.policy)
        self.assertEqual(res["status"], "success")


class M3RetryAndJitterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = dict(POLICY, max_attempts=3, backoff_cap_seconds=300.0)

    def test_http_waits_jitter_across_download_discover_references(self) -> None:
        self.assertEqual(HTTP_WAITS, (15.0, 30.0, 60.0, 120.0, 240.0))
        self.assertEqual(RETRY_AFTER_MAX, 900.0)

        # 1) download_version 429 -> jittered HTTP_WAITS[0], HTTP_WAITS[1]
        sleeps: list[float] = []
        with patch("requests.get", side_effect=lambda *a, **kw: _status_resp(429)), patch(
            "time.sleep", side_effect=sleeps.append
        ), patch("crawling.download.random.uniform", return_value=0.9):
            res = download_version("2606.15734", 1, self.root / "v1", policy=self.policy)
        self.assertEqual(res["status"], "failed")
        self.assertIn(15.0 * 0.9, sleeps)
        self.assertIn(30.0 * 0.9, sleeps)

        # 2) OaiClient 503 -> jittered HTTP_WAITS
        sleeps.clear()
        client = OaiClient(policy=self.policy)
        with patch("requests.get", side_effect=lambda *a, **kw: _status_resp(503)), patch(
            "time.sleep", side_effect=sleeps.append
        ), patch("crawling.download.random.uniform", return_value=1.1):
            with self.assertRaises(RuntimeError):
                client._request("2606.15734")
        self.assertIn(15.0 * 1.1, sleeps)
        self.assertIn(30.0 * 1.1, sleeps)

        # 3) _request_s2 429 -> jittered HTTP_WAITS
        sleeps.clear()
        with patch("requests.get", side_effect=lambda *a, **kw: _s2_error_resp(429)), patch(
            "time.sleep", side_effect=sleeps.append
        ), patch("crawling.download.random.uniform", return_value=0.8):
            with self.assertRaises(requests.HTTPError):
                _request_s2("2606.15734", offset=0, policy=self.policy)
        self.assertIn(15.0 * 0.8, sleeps)
        self.assertIn(30.0 * 0.8, sleeps)

    def test_retry_after_max_900_fails_fast_and_preserves_transient_classification(self) -> None:
        sleeps: list[float] = []
        with patch("requests.get", side_effect=lambda *a, **kw: _status_resp(429, {"Retry-After": "901"})), patch(
            "time.sleep", side_effect=sleeps.append
        ):
            res = download_version("2606.15734", 1, self.root / "v1", policy=self.policy)
        self.assertEqual(res["attempts"], 1)
        self.assertEqual(len(sleeps), 1)  # Only initial pacing sleep, no retry sleep
        self.assertEqual(classify_failure("source", res["status"], res["error"])[0], "transient")

        sleeps.clear()
        client = OaiClient(policy=self.policy)
        with patch("requests.get", side_effect=lambda *a, **kw: _status_resp(503, {"Retry-After": "950"})), patch(
            "time.sleep", side_effect=sleeps.append
        ):
            with self.assertRaises(RuntimeError) as ctx:
                client._request("2606.15734")
        self.assertEqual(len(sleeps), 1)
        self.assertEqual(classify_failure("discovery", "failed", str(ctx.exception))[0], "transient")

        sleeps.clear()
        with patch("requests.get", side_effect=lambda *a, **kw: _s2_error_resp(429, {"Retry-After": "1200"})), patch(
            "time.sleep", side_effect=sleeps.append
        ):
            refs = collect_references(
                "2606.15734",
                self.root / "paper",
                lambda ids: {"dates": {}, "errors": {}, "metadata_source": "oai-pmh/arXivRaw"},
                policy=self.policy,
            )
        self.assertEqual(refs["status"], "failed")
        self.assertEqual(refs["attempts"], 1)
        self.assertEqual(len(sleeps), 1)
        self.assertEqual(classify_failure("references", refs["status"], refs["error"])[0], "transient")


def _status_resp(code: int, headers: dict | None = None) -> Response:
    r = Response()
    r.status_code = code
    r.headers = headers or {}
    return r


def _s2_error_resp(code: int, headers: dict | None = None) -> Response:
    r = Response(payload={})
    r.status_code = code
    r.headers = headers or {}

    def _raise():
        raise requests.HTTPError(f"HTTP {code}", response=r)

    r.raise_for_status = _raise
    return r


class M3BatchOverlapTelemetryGuardsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.policy = dict(POLICY, max_attempts=2, backoff_cap_seconds=1.0)

    def test_request_s2_batch_fields_none_and_normalization(self) -> None:
        self.assertEqual(BATCH_SIZE, 100)
        self.assertEqual(BATCH_ROW_LIMIT, 1000)
        captured: dict = {}

        def fake_post(url, params=None, json=None, headers=None, timeout=None):
            captured.update(url=url, params=params, json=json, headers=headers)
            return Response(
                payload=[
                    {
                        "references": [
                            {
                                "paperId": "s2-1",
                                "externalIds": {"ArXiv": "1706.03762"},
                                "title": "Attention",
                                "authors": [{"name": "Vaswani"}],
                                "publicationDate": "2017-06-12",
                                "year": 2017,
                                "venue": "NeurIPS",
                            }
                        ]
                    },
                    None,
                ]
            )

        with patch("requests.post", side_effect=fake_post), patch("time.sleep"):
            result, attempts = _request_s2_batch(["2606.15734", "2606.15735"], policy=self.policy)

        self.assertEqual(attempts, 1)
        self.assertTrue(captured["url"].endswith("/paper/batch"))
        for field in (
            "references.paperId",
            "references.externalIds",
            "references.title",
            "references.authors",
            "references.publicationDate",
            "references.year",
            "references.venue",
        ):
            self.assertIn(field, captured["params"]["fields"])
        self.assertEqual(captured["json"], {"ids": ["ARXIV:2606.15734", "ARXIV:2606.15735"]})
        self.assertIsNone(result["2606.15735"])
        self.assertEqual(result["2606.15734"][0]["citedPaper"]["year"], 2017)
        self.assertEqual(result["2606.15734"][0]["citedPaper"]["venue"], "NeurIPS")

    def test_pipeline_batch_overlap_thread_safety_receipt_and_telemetry(self) -> None:
        ids = ["2606.15734", "2606.15735", "2606.15736"]
        scope = dict(mode="ids", ids=ids, start_id=None, end_id=None)
        snap = self.root / "snap.jsonl"
        snap.write_text(
            json.dumps(
                {
                    "id": "1706.03762",
                    "versions": [{"version": "v1", "created": CREATED}],
                }
            )
            + "\n"
        )
        index_path = self.root / "index.sqlite"
        snap_receipt = build_index(snap, index_path)
        oai_client = OaiClient(policy=self.policy, cache_dir=self.root / "oai_cache")
        resolver = ReferenceDates(oai_client, index=index_path, snapshot=snap_receipt)
        self.addCleanup(resolver.close)

        main_thread = threading.main_thread()
        date_threads: list[threading.Thread] = []
        orig_call = ReferenceDates.__call__

        def checked_lookup(self_resolver, lookup_ids):
            date_threads.append(threading.current_thread())
            return orig_call(self_resolver, lookup_ids)

        post_calls: list[list[str]] = []
        get_urls: list[str] = []

        def fake_get(url, **kwargs):
            get_urls.append(url)
            if "oaipmh" in url:
                ident = kwargs["params"]["identifier"].split(":", 2)[-1]
                return Response(raw(ident, versions=1))
            if "export.arxiv.org/src/" in url:
                return Response(_tex_payload())
            if "semanticscholar" in url:
                # Paginated fallback for the >=1000 row paper (2606.15735)
                return Response(
                    payload={
                        "offset": 0,
                        "data": [
                            {
                                "citedPaper": {
                                    "paperId": "s2-ref",
                                    "title": "Reference",
                                    "authors": [{"name": "Author"}],
                                    "externalIds": {"ArXiv": "1706.03762"},
                                    "publicationDate": "2017-06-13",
                                    "year": 2017,
                                    "venue": "ICLR",
                                }
                            }
                        ],
                    }
                )
            raise AssertionError(url)

        def fake_post(url, **kwargs):
            req_ids = [i.split(":", 1)[1] for i in kwargs["json"]["ids"]]
            post_calls.append(req_ids)
            out = []
            for i in req_ids:
                if i == "2606.15734":
                    out.append(
                        {
                            "references": [
                                {
                                    "paperId": "s2-ref",
                                    "title": "Reference",
                                    "authors": [{"name": "Author"}],
                                    "externalIds": {"ArXiv": "1706.03762"},
                                    "publicationDate": "2017-06-13",
                                    "year": 2017,
                                    "venue": "ICLR",
                                }
                            ]
                        }
                    )
                elif i == "2606.15735":
                    # >= BATCH_ROW_LIMIT triggers paginated GET fallback
                    out.append({"references": [{"paperId": f"p{k}"} for k in range(BATCH_ROW_LIMIT)]})
                else:
                    # None maps to S2 404 not_found
                    out.append(None)
            return Response(payload=out)

        corpus = self.root / "corpus"
        with patch.dict(os.environ, {"S2_API_KEY": "secret-s2-token"}), patch(
            "requests.get", side_effect=fake_get
        ), patch("requests.post", side_effect=fake_post), patch("time.sleep"), patch(
            "crawling.pipeline.ReferenceDates", return_value=resolver
        ):
            # Also verify ReferenceDates SQLite directly on main thread via resolver
            with patch.object(ReferenceDates, "__call__", autospec=True, side_effect=checked_lookup):
                res = run_pipeline(
                    scope,
                    corpus,
                    policy=self.policy,
                    resume=False,
                    min_free_bytes=0,
                    reference_dates_config={"use_kaggle": False, "cache_dir": str(self.root / "v1_cache")},
                )

        self.assertEqual(len(post_calls), 1)
        self.assertEqual(set(post_calls[0]), set(ids))
        # Only 2606.15735 (>= 1000 rows) fell back to paginated GET
        s2_gets = [u for u in get_urls if "semanticscholar" in u]
        self.assertEqual(len(s2_gets), 1)
        self.assertIn("2606.15735", s2_gets[0])
        # DateLookup ran exclusively on main thread
        self.assertTrue(date_threads)
        self.assertTrue(all(t is main_thread for t in date_threads))

        manifest = load_manifest(corpus / "manifest.json")
        self.assertEqual(manifest["papers"]["2606.15734"]["references"]["status"], "success")
        self.assertEqual(manifest["papers"]["2606.15734"]["references"]["all_references"][0]["venue"], "ICLR")
        self.assertEqual(manifest["papers"]["2606.15735"]["references"]["status"], "success")
        self.assertEqual(manifest["papers"]["2606.15736"]["references"]["status"], "not_found")
        self.assertEqual(res["status"], "partial")
        self.assertEqual(quarantined_ids(manifest), {"2606.15736"})

        receipt = json.loads((corpus / "2606-15734" / ".references_receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["schema_version"], "3.0")

        # M3-5: Telemetry sanitization & runtime_model check
        req_text = (corpus / "manifests" / "requests.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("secret-s2-token", req_text)
        self.assertNotIn("https://", req_text)
        self.assertNotIn("2606.15734", req_text)
        req_rows = runtime_model.read_jsonl(corpus / "manifests" / "requests.jsonl")
        tim_rows = runtime_model.read_jsonl(corpus / "manifests" / "timings.jsonl")
        self.assertEqual(len(tim_rows), 3)
        checked = runtime_model.check_run(req_rows, tim_rows)
        self.assertIn(checked["verdict"], ("ĐẠT", "KHÔNG ĐẠT", "CHƯA ĐỦ SỐ LIỆU"))
        self.assertGreaterEqual(checked["arxiv"]["api_requests"], 3)
        self.assertIn("KẾT LUẬN:", runtime_model.describe(checked))
        self.assertEqual(len(runtime_model.load_sample_sizes()), 415)

    def test_batch_http_400_falls_back_to_get_while_429_does_not_fan_out(self) -> None:
        ids = ["2606.15734", "2606.15735"]
        scope = dict(mode="ids", ids=ids, start_id=None, end_id=None)

        # Case A: HTTP 400 batch error -> falls back to paginated GET per paper
        get_s2_urls: list[str] = []

        def fake_get_400(url, **kwargs):
            if "oaipmh" in url:
                return Response(raw(kwargs["params"]["identifier"].split(":", 2)[-1]))
            if "export.arxiv.org/src/" in url:
                return Response(_tex_payload())
            if "semanticscholar" in url:
                get_s2_urls.append(url)
                return Response(payload={"offset": 0, "data": []})
            raise AssertionError(url)

        def fake_post_400(url, **kwargs):
            return _s2_error_resp(400)

        with patch("requests.get", side_effect=fake_get_400), patch("requests.post", side_effect=fake_post_400), patch("time.sleep"):
            res = run_pipeline(scope, self.root / "c400", policy=self.policy, resume=False, min_free_bytes=0)
        self.assertEqual(res["status"], "success")
        self.assertEqual(len(get_s2_urls), 2)

        # Case B: HTTP 429 batch error -> NO 1-by-1 GET fan-out
        get_s2_urls.clear()

        def fake_post_429(url, **kwargs):
            return _s2_error_resp(429)

        with patch("requests.get", side_effect=fake_get_400), patch("requests.post", side_effect=fake_post_429), patch("time.sleep"):
            res = run_pipeline(
                scope,
                self.root / "c429",
                policy=dict(self.policy, max_attempts=1),
                resume=False,
                references_patience=120.0,
                min_free_bytes=0,
            )
        self.assertEqual(res["status"], "partial")
        self.assertEqual(get_s2_urls, [])

    def test_custom_reference_fn_runs_synchronously_and_requests_get_only_skips_post(self) -> None:
        ids = ["2606.15734", "2606.15735"]
        scope = dict(mode="ids", ids=ids, start_id=None, end_id=None)
        called: list[str] = []

        def custom_ref(arxiv_id, paper_dir, date_lookup, *, policy, use_cache=True):
            called.append(arxiv_id)
            return {
                "arxiv_id": arxiv_id,
                "metadata_source": "oai-pmh/arXivRaw",
                "status": "success",
                "references": {},
                "all_references": [],
                "total_references": 0,
                "kept_references": 0,
                "missing_submission_dates": 0,
                "incomplete_references": 0,
                "incomplete_non_arxiv_references": 0,
                "pagination_complete": True,
                "retrieved_at": "2026-11-28T00:00:00Z",
                "elapsed_seconds": 0.0,
                "attempts": 0,
                "used_cache": False,
                "error": None,
            }

        def fake_get(url, **kwargs):
            if "oaipmh" in url:
                return Response(raw(kwargs["params"]["identifier"].split(":", 2)[-1]))
            if "export.arxiv.org/src/" in url:
                return Response(_tex_payload())
            if "semanticscholar" in url:
                return Response(payload={"offset": 0, "data": []})
            raise AssertionError(url)

        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res = run_pipeline(scope, self.root / "custom", policy=self.policy, reference_fn=custom_ref, min_free_bytes=0)
        self.assertEqual(res["status"], "success")
        self.assertEqual(called, ids)

        # requests.get patched WITHOUT requests.post patched must never call live requests.post
        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res2 = run_pipeline(scope, self.root / "getonly", policy=self.policy, min_free_bytes=0)
        self.assertEqual(res2["status"], "success")

    def test_stop_range_and_disk_space_guards_and_jsonl_close(self) -> None:
        # JsonlLog.close() fences subsequent writes
        log_path = self.root / "test.jsonl"
        jlog = JsonlLog(log_path)
        jlog({"k": 1})
        jlog.close()
        jlog({"k": 2})
        self.assertEqual(len(runtime_model.read_jsonl(log_path)), 1)

        # STOP_RANGE after 1st paper
        ids = ["2606.15734", "2606.15735"]
        scope = dict(mode="ids", ids=ids, start_id=None, end_id=None)
        corpus = self.root / "stop_corpus"
        drive = self.root / "drive"
        plan = prepare_session(drive / "state.json", member="Danh", scope=deepcopy(scope))
        checkpoint = BackgroundCheckpoints(corpus, plan, self.policy, every=1)

        def fake_get_stop(url, **kwargs):
            if "oaipmh" in url:
                return Response(raw(kwargs["params"]["identifier"].split(":", 2)[-1]))
            if "export.arxiv.org/src/" in url:
                (corpus / "STOP_RANGE").write_text("stop", encoding="utf-8")
                return Response(_tex_payload())
            if "semanticscholar" in url:
                return Response(payload={"offset": 0, "data": []})
            raise AssertionError(url)

        with patch("requests.get", side_effect=fake_get_stop), patch("time.sleep"):
            res = run_pipeline(scope, corpus, policy=self.policy, checkpoint=checkpoint, min_free_bytes=0)

        self.assertTrue(res["stopped"])
        self.assertEqual(res["stop_reason"], "stop_range")
        self.assertEqual(res["status"], "partial")
        manifest = load_manifest(corpus / "manifest.json")
        self.assertEqual(set(manifest["papers"]), set(ids))
        self.assertIsNone(manifest["papers"]["2606.15735"]["downloads"]["1"])
        self.assertIsNone(manifest["papers"]["2606.15735"]["references"])
        self.assertEqual(res["summary"]["versions_pending"], 1)

        # min_free_bytes disk guard triggers immediately before paper 1 -> status='failed'
        class _LowDisk:
            total = 100
            used = 99
            free = 10

        with patch("requests.get", side_effect=fake_get_stop), patch("time.sleep"), patch(
            "crawling.pipeline.shutil.disk_usage", return_value=_LowDisk()
        ):
            res_disk = run_pipeline(
                scope, self.root / "disk_corpus", policy=self.policy, min_free_bytes=1024
            )
        self.assertTrue(res_disk["stopped"])
        self.assertEqual(res_disk["stop_reason"], "disk_space")
        self.assertEqual(res_disk["status"], "failed")

    def test_m3_7_default_404_quarantine_and_oai_contract_intact(self) -> None:
        scope = dict(mode="ids", ids=["2606.15734"], start_id=None, end_id=None)

        def fake_get_404(url, **kwargs):
            if "oaipmh" in url:
                return Response(raw("2606.15734", versions=1))
            if "export.arxiv.org/src/" in url:
                return _status_resp(404)
            if "semanticscholar" in url:
                return _s2_error_resp(404)
            raise AssertionError(url)

        with patch("requests.get", side_effect=fake_get_404), patch("time.sleep"):
            res = run_pipeline(scope, self.root / "q404", policy=self.policy, min_free_bytes=0)
        manifest = load_manifest(self.root / "q404" / "manifest.json")
        self.assertEqual(res["status"], "failed")
        self.assertEqual(manifest["metadata_source"], "oai-pmh/arXivRaw")
        self.assertEqual(quarantined_ids(manifest), {"2606.15734"})


if __name__ == "__main__":
    unittest.main()
