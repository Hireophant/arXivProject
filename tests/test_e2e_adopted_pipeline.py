"""Requirement-driven 4-tier opaque-box E2E test suite (108 cases).

Covers all 9 SCOPE.md feature areas (F-E2E-1..F-E2E-9) across:
- Tier 1: Feature Coverage (45 cases, T1-01..T1-45)
- Tier 2: Boundary & Corner Cases (45 cases, T2-01..T2-45)
- Tier 3: Cross-Feature Pairwise Combinations (12 cases, T3-01..T3-12)
- Tier 4: Real-World Application Scenarios (6 cases, T4-01..T4-06)

100% offline, deterministic, and Windows MAX_PATH safe via tmp_path.
"""
from __future__ import annotations

from copy import deepcopy
import csv
import gzip
import hashlib
import importlib
import io
import json
import logging
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tarfile
from unittest.mock import patch
import zipfile

import pyarrow.parquet as pq
import pytest
import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src import source_paths
from src.crawling import ReferenceReceipt
from src.crawling.backup import backup_run
from src.crawling.checkpoints import BackgroundCheckpoints
from src.crawling.dates import HYBRID_SOURCE, ReferenceDates, build_index
from src.crawling.discover import OaiClient
from src.crawling.download import download_version, prepare_source
from src.crawling.failures import quarantined_ids
from src.crawling.metrics import export_report_data
from src.crawling.pipeline import (
    initialize_manifest,
    load_manifest,
    paper_directory,
    run_pipeline,
    save_manifest,
)
from src.crawling.references import collect_references
from src.crawling.sessions import finish_session, plan_session, prepare_session, seed_pending
from src.m2 import bib as m2_bib
from src.m2 import export_log as m2_export_log
from src.m2 import gather as m2_gather
from src.m2 import harvmac as m2_harvmac
from src.m2 import hierarchy as m2_hierarchy
from src.m2 import normalize as m2_normalize
from src.m2 import run_m2
from src.m2 import salvage_missing_sources as m2_salvage
from src.m2.store import PublicationStore
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import (
    FEATURE_COLUMNS_V2,
    MatcherConfig,
    ModelConfig,
    RunConfig,
    normalize_arxiv_id,
    validate_records,
)
from src.matching.export import stage_submission_dataset
from src.matching.features import build_features
from src.matching.inputs import stage_m1_m2_snapshot, write_exchange_pack
from src.matching.labelling import suggest_label
from src.matching.pipeline import run_matching
from src.matching.samples import make_development_cases
from src.matching.splitting import save_selection
from src.preparation.milestone2 import inspect_backups, prepare_corpus
from src.preparation.validation import validate_prepared_corpus
from scripts.run_m3_pilot import run_pilot
from scripts.stage_m3_submission import stage_release, verify_prediction_handoff


POLICY = dict(
    timeout_seconds=10.0,
    max_attempts=1,
    arxiv_delay_seconds=3.1,
    s2_delay_seconds=3.1,
    backoff_cap_seconds=1.0,
    user_agent="E2ETests/1.0",
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _make_oai_raw(
    identifier: str,
    versions: int = 1,
    title: str = "Test Quantum Paper",
    authors: str = "Ada Lovelace, Grace Hopper",
) -> bytes:
    history = "".join(
        f'<version version="v{v}"><date>Tue, {v:02d} Jul 2025 01:00:00 GMT</date></version>'
        for v in range(1, versions + 1)
    )
    return (
        '<OAI-PMH xmlns="http://www.openarchives.org/OAI/2.0/">'
        f"<GetRecord><record><header><identifier>oai:arXiv.org:{identifier}</identifier></header>"
        '<metadata><arXivRaw xmlns="http://arxiv.org/OAI/arXivRaw/">'
        f"<id>{identifier}</id><title>{title}</title><authors>{authors}</authors>{history}"
        "</arXivRaw></metadata></record></GetRecord></OAI-PMH>"
    ).encode("utf-8")


def _make_tar_gz(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class FakeResponse:
    """Offline mock matching requests.Response (raw + iter_content + json)."""

    def __init__(
        self,
        body: bytes = b"",
        payload: dict | None = None,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        url: str = "https://mock.local/",
        stream_error: Exception | None = None,
    ) -> None:
        self.content = body
        self.payload = payload
        self.status_code = status_code
        self.headers = dict(headers or {})
        self.url = url
        self._stream_error = stream_error
        self.raw = _FailingBytesIO(body, stream_error) if stream_error else io.BytesIO(body)

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args) -> None:
        return None

    def iter_content(self, chunk_size: int = 8192):
        if self.content:
            yield self.content
        if self._stream_error is not None:
            raise self._stream_error

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self) -> dict:
        if self.payload is None:
            return json.loads(self.content.decode("utf-8"))
        return self.payload


class _FailingBytesIO:
    def __init__(self, prefix: bytes, exc: Exception) -> None:
        self._buf = io.BytesIO(prefix)
        self._exc = exc
        self.decode_content = False

    def read(self, size: int = -1) -> bytes:
        chunk = self._buf.read(size)
        if chunk:
            return chunk
        raise self._exc


class FakeUrlOpenResp:
    """Offline urllib.request.urlopen mock response."""

    def __init__(self, data: bytes, headers: dict[str, str] | None = None) -> None:
        self._buf = io.BytesIO(data)
        self.headers = dict(headers or {})

    def __enter__(self) -> FakeUrlOpenResp:
        return self

    def __exit__(self, *args) -> None:
        return None

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)


def _make_m1_backup(
    root: Path,
    name: str,
    papers_spec: dict[str, dict],
    *,
    run_id: str = "run-1",
    wrap_zip: Path | None = None,
    extra_entries: dict[str, bytes] | None = None,
) -> Path:
    """Create a verified M1 backup folder (corpus.zip, report.zip, backup_receipt.json)."""
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    corpus_files: dict[str, bytes] = {}
    manifest_papers: dict[str, dict] = {}
    discovery_papers: list[dict] = []

    for aid, spec in papers_spec.items():
        key = aid.replace(".", "-").replace("/", "-")
        versions = spec.get("versions", [1])
        sources = spec.get("sources", {1: {"main.tex": b"\\documentclass{article}\\begin{document}Hi.\\end{document}"}})
        downloads: dict[str, dict] = {}
        for v in versions:
            files_map = sources.get(v)
            if files_map == "failed":
                res = dict(
                    arxiv_id=aid, version=v, status="failed", source_bytes_before=0,
                    source_bytes_after=0, archive_bytes=0, file_count=0,
                    elapsed_seconds=0.1, attempts=1, used_cache=False, error="HTTP 503",
                )
                downloads[str(v)] = res
                continue
            is_no_tex = files_map is None
            status = "no_tex" if is_no_tex else "success"
            hashes: dict[str, str] = {}
            src_paths: dict[str, str] | None = None
            prefix = f"{key}/sources/v{v}"
            corpus_files[prefix + "/"] = b""
            total_bytes = 0
            if files_map:
                logical_names = list(files_map.keys())
                planned = source_paths.plan_paths(logical_names)
                rev = {logical: phys for phys, logical in planned.items()} if planned else {}
                for logical, content in files_map.items():
                    phys = rev.get(logical, logical)
                    corpus_files[f"{prefix}/{phys}"] = content
                    hashes[phys] = _sha256(content)
                    total_bytes += len(content)
                if planned:
                    src_paths = planned
            res = dict(
                arxiv_id=aid, version=v, status=status,
                source_bytes_before=total_bytes, source_bytes_after=total_bytes,
                archive_bytes=max(total_bytes, 64), file_count=len(hashes),
                elapsed_seconds=0.2, attempts=1, used_cache=False,
                error="Verified pdf source without TeX." if is_no_tex else None,
            )
            if src_paths is not None:
                res["source_paths"] = src_paths
            downloads[str(v)] = res
            receipt = dict(
                schema_version="3.0", arxiv_id=aid, version=v,
                source_url=f"https://export.arxiv.org/src/{aid}v{v}",
                source_kind="pdf" if is_no_tex else "tex",
                result=res, files_sha256=hashes,
            )
            corpus_files[f"{key}/sources/.v{v}.receipt.json"] = json.dumps(receipt).encode("utf-8")

        metadata = dict(
            arxiv_id=aid,
            title=spec.get("title", f"Paper {aid}"),
            authors=spec.get("authors", ["Ada Lovelace"]),
            submission_date=spec.get("submission_date", "2025-07-01"),
            revised_dates=["2025-08-01"] * (len(versions) - 1),
            venue=None,
        )
        record = dict(arxiv_id=aid, versions=list(versions), metadata=metadata)
        discovery_papers.append(record)
        refs_dict = spec.get("references", {})
        all_refs = spec.get("all_references", [])
        refs_obj = dict(
            arxiv_id=aid,
            metadata_source="oai-pmh/arXivRaw",
            status="success",
            references=refs_dict,
            all_references=all_refs,
            total_references=len(all_refs),
            kept_references=len(refs_dict),
            missing_submission_dates=0,
            incomplete_references=0,
            incomplete_non_arxiv_references=0,
            pagination_complete=True,
            retrieved_at="2026-01-01T00:00:00Z",
            elapsed_seconds=0.1,
            attempts=1,
            used_cache=False,
            error=None,
        )
        manifest_papers[aid] = dict(
            record=record, metadata_path=f"{key}/metadata.json",
            downloads=downloads, references=refs_obj, elapsed_seconds=0.5,
        )
        corpus_files[f"{key}/metadata.json"] = json.dumps(metadata).encode("utf-8")
        corpus_files[f"{key}/references.json"] = json.dumps(refs_dict).encode("utf-8")
        corpus_files[f"{key}/references_all.json"] = json.dumps(all_refs).encode("utf-8")

    if extra_entries:
        corpus_files.update(extra_entries)

    manifest = dict(
        schema_version="3.0",
        run_id=run_id,
        updated_at="2026-01-01T00:00:00+00:00",
        metadata_source="oai-pmh/arXivRaw",
        papers=manifest_papers,
        scope=dict(mode="ids", ids=list(papers_spec.keys()), start_id=None, end_id=None),
        discovery=dict(
            status="success",
            scope=dict(mode="ids", ids=list(papers_spec.keys()), start_id=None, end_id=None),
            requested_count=len(papers_spec),
            scope_complete=True,
            papers=discovery_papers,
            issues=[],
            elapsed_seconds=0.1,
            metadata_source="oai-pmh/arXivRaw",
        ),
    )
    corpus_files["manifest.json"] = json.dumps(manifest).encode("utf-8")
    for arch_name, entries in [("corpus", corpus_files), ("report", {"manifest.json": corpus_files["manifest.json"]})]:
        zpath = folder / f"{arch_name}.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as zf:
            for p_name, data in entries.items():
                if p_name.endswith("/"):
                    zf.writestr(p_name, b"")
                else:
                    zf.writestr(p_name, data)
    receipt = dict(
        schema_version="1.0",
        run_id=run_id,
        created_at_utc="2026-01-01T00:00:00+00:00",
        archives={
            k: dict(
                filename=f"{k}.zip",
                bytes=(folder / f"{k}.zip").stat().st_size,
                sha256=_sha256((folder / f"{k}.zip").read_bytes()),
            )
            for k in ("corpus", "report")
        },
    )
    (folder / "backup_receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
    if wrap_zip is not None:
        with zipfile.ZipFile(wrap_zip, "w", zipfile.ZIP_DEFLATED) as ozf:
            for f in sorted(folder.iterdir()):
                ozf.write(f, arcname=f"{name}/{f.name}")
        return wrap_zip
    return folder


def _make_m2_paper(
    raw_root: Path,
    arxiv_id: str,
    versions: dict[int, dict[str, str]],
    *,
    title: str = "Synthetic Paper",
    authors: list[str] | None = None,
    empty_versions: tuple[int, ...] = (),
) -> Path:
    """Create a flat M2 raw paper directory with metadata.json and vN files."""
    pdir = raw_root / arxiv_id
    pdir.mkdir(parents=True, exist_ok=True)
    meta_versions = []
    for v, files in sorted(versions.items()):
        vdir = pdir / f"v{v}"
        vdir.mkdir(parents=True, exist_ok=True)
        for rel, text in files.items():
            target = vdir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        meta_versions.append({"version": f"v{v}", "source_status": "ok"})
    for v in empty_versions:
        (pdir / f"v{v}").mkdir(parents=True, exist_ok=True)
        meta_versions.append({"version": f"v{v}", "source_status": "pdf_only"})
    (pdir / "metadata.json").write_text(
        json.dumps(
            {
                "arxiv_id": arxiv_id,
                "title": title,
                "authors": authors or ["Ada Lovelace"],
                "submission_date": "2025-07-01",
                "versions": meta_versions,
            }
        ),
        encoding="utf-8",
    )
    return pdir


def _build_m3_fixtures(root: Path) -> tuple[Path, Path, Path, dict]:
    """Build deterministic M3 exchange pack + selection + v3 labels."""
    cases = make_development_cases()
    readiness = {
        "2606.10001": "READY",
        "2606.10002": "READY_EMPTY",
        "2606.10004": "READY",
        "2606.10005": "READY",
    }
    tables = {
        tname: [r for r in rows if r["arxiv_id"] in readiness]
        for tname, rows in cases["tables"].items()
        if tname in ("bibtex", "references")
    }
    tables["papers"] = [
        {
            "arxiv_id": aid,
            "title": f"Synthetic Paper {aid}",
            "authors": ["Ada Lovelace"],
            "submission_date": "2026-06-01",
            "revised_dates": [],
            "venue": None,
        }
        for aid in sorted(readiness)
    ]
    tables["elements"] = []
    tables["hierarchy"] = []
    for idx, aid in enumerate(sorted(readiness), 1):
        root_id = f"{aid}#root-v1"
        sent_id = f"{aid}#sentence-{idx:020d}"
        tables["elements"].append({"element_id": root_id, "arxiv_id": aid, "kind": "document", "content": "Version 1 root"})
        tables["elements"].append({"element_id": sent_id, "arxiv_id": aid, "kind": "sentence", "content": f"Sentence for {aid}."})
        tables["hierarchy"].append({"arxiv_id": aid, "version": 1, "element_id": sent_id, "parent_id": root_id})
    pack_dir = write_exchange_pack(
        root / "pk",
        tables,
        readiness=readiness,
        synthetic=True,
        provenance={"kind": "e2e-test"},
    )
    tables["labels"] = [r for r in cases["tables"]["labels"] if r["arxiv_id"] in readiness]
    pubs = [
        {"arxiv_id": "2606.10001", "pool": "manual", "partition": "train", "annotator": "Danh", "reviewer": "Khanh", "status": "locked"},
        {"arxiv_id": "2606.10002", "pool": "automatic", "partition": "test", "annotator": "matcher", "reviewer": None, "status": "locked"},
        {"arxiv_id": "2606.10004", "pool": "manual", "partition": "valid", "annotator": "Danh", "reviewer": "Khanh", "status": "locked"},
        {"arxiv_id": "2606.10005", "pool": "automatic", "partition": "test", "annotator": "matcher", "reviewer": None, "status": "locked"},
    ]
    snap_id = json.loads((pack_dir / "manifest.json").read_text("utf-8"))["snapshot_id"]
    sel_dir = save_selection(root / "sl", pubs, metadata={"snapshot_id": snap_id})
    labels_path = root / "lb.jsonl"
    labels = []
    for row in tables["labels"]:
        item = dict(row)
        if item["arxiv_id"] in ("2606.10002", "2606.10005"):
            item["label_source"] = "automatic"
            item["rule_version"] = "khanh-cascade-m3-v3"
            item["annotator"] = "khanh-cascade-m3-v3"
            item["reviewer"] = None
        labels.append(item)
    labels_path.write_text("".join(json.dumps(r) + "\n" for r in labels), encoding="utf-8")
    return pack_dir, sel_dir, labels_path, tables


def _make_m1_stub_for_m2(m1_root: Path, paper_refs: dict[str, dict]) -> None:
    """Create minimal M1 per-paper metadata.json + reference_result.json for stage_m1_m2_snapshot."""
    for aid, refs in paper_refs.items():
        key = aid.replace(".", "-").replace("/", "-")
        pdir = m1_root / key
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "metadata.json").write_text(
            json.dumps(
                {
                    "arxiv_id": aid,
                    "title": f"Title {aid}",
                    "authors": ["Ada Lovelace"],
                    "submission_date": "2025-07-01",
                    "revised_dates": [],
                    "venue": None,
                }
            ),
            encoding="utf-8",
        )
        (pdir / "reference_result.json").write_text(
            json.dumps(
                {
                    "arxiv_id": aid,
                    "status": "success",
                    "references": refs,
                    "all_references": list(refs.values()),
                    "pagination_complete": True,
                }
            ),
            encoding="utf-8",
        )


def _mock_m1_network(
    *,
    s2_refs_by_id: dict[str, list[dict]] | None = None,
    source_bytes_by_id: dict[str, bytes] | None = None,
    s2_status: int = 200,
    src_status: int = 200,
    versions_by_id: dict[str, int] | None = None,
    calls: list[tuple[str, dict | None]] | None = None,
):
    default_tex = gzip.compress(b"\\documentclass{article}\n\\begin{document}Hello.\\end{document}\n")

    def _get(url, **kwargs):
        if calls is not None:
            calls.append((url, kwargs.get("params")))
        if "oaipmh" in url:
            ident = kwargs["params"]["identifier"].split(":", 2)[-1]
            vers = (versions_by_id or {}).get(ident, 1)
            return FakeResponse(body=_make_oai_raw(ident, versions=vers), url=url)
        if "export.arxiv.org/src/" in url:
            if src_status != 200:
                return FakeResponse(body=b"", status_code=src_status, url=url)
            tail = url.rsplit("/", 1)[-1]
            aid = tail.rsplit("v", 1)[0]
            body = (source_bytes_by_id or {}).get(aid, default_tex)
            return FakeResponse(body=body, status_code=200, url=url)
        if "semanticscholar" in url:
            aid = url.split("ARXIV:", 1)[1].split("/", 1)[0]
            rows = (s2_refs_by_id or {}).get(aid, [])
            return FakeResponse(
                payload={"offset": 0, "data": [{"citedPaper": r} for r in rows]},
                status_code=s2_status,
                url=url,
            )
        raise AssertionError(f"Unexpected GET {url}")

    return _get


# ===========================================================================
# TIER 1: FEATURE COVERAGE (45 CASES, T1-01..T1-45)
# ===========================================================================


class TestTier1Features:
    """Tier 1: >= 5 tests per feature area F-E2E-1..F-E2E-9."""

    # --- F-E2E-1: M1 Crawling Core & Contracts ---

    def test_t1_m1_cold_run_id_scope(self, tmp_path: Path) -> None:
        """[T1-01][STABLE] Cold ID-scope crawl produces schema 3.0 manifest, receipts & summary."""
        ids = ["2603.00001", "2603.00002"]
        s2_map = {
            "2603.00001": [
                {
                    "paperId": "s2-1",
                    "title": "Ref One",
                    "authors": [{"name": "Alice Smith"}],
                    "externalIds": {"ArXiv": "2501.00001"},
                    "publicationDate": "2025-01-02",
                }
            ],
            "2603.00002": [],
        }
        calls: list[tuple[str, dict | None]] = []
        net = _mock_m1_network(s2_refs_by_id=s2_map, calls=calls)
        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=net), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=ids, start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=False,
            )
        assert res["status"] == "success"
        assert res["summary"]["versions_success"] == 2
        manifest = load_manifest(corpus / "manifest.json")
        assert manifest["schema_version"] == "3.0"
        assert manifest["metadata_source"] == "oai-pmh/arXivRaw"
        assert set(manifest["papers"]) == set(ids)
        assert (corpus / "metrics" / "run_summary.json").is_file()
        rec = json.loads((corpus / "2603-00001" / ".references_receipt.json").read_text("utf-8"))
        assert rec["schema_version"] == "3.0"

    def test_t1_m1_range_scope_and_resume(self, tmp_path: Path) -> None:
        """[T1-02][STABLE] Range scope crawl followed by resume=True reuses verified cache."""
        calls: list[tuple[str, dict | None]] = []
        net = _mock_m1_network(calls=calls)
        scope = dict(mode="range", ids=[], start_id="2603.00001", end_id="2603.00002")
        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=net), patch("time.sleep"):
            first = run_pipeline(scope, corpus, policy=POLICY, resume=False)
            calls.clear()
            second = run_pipeline(scope, corpus, policy=POLICY, resume=True)
        assert first["status"] == "success"
        assert second["status"] == "success"
        assert second["benchmark"]["cache_mode"] == "resume"
        assert sum(1 for u, _ in calls if "/src/" in u) == 0

    def test_t1_m1_ref_dates_resolution(self, tmp_path: Path) -> None:
        """[T1-03][STABLE] ReferenceDates Kaggle snapshot + OAI fallback writes date_evidence."""
        snap = tmp_path / "snap.jsonl"
        snap.write_text(
            json.dumps(
                {
                    "id": "1706.03762",
                    "versions": [{"version": "v1", "created": "Mon, 12 Jun 2017 23:59:59 -0200"}],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        s2_map = {
            "2606.15734": [
                {
                    "paperId": "s2-attn",
                    "title": "Attention Is All You Need",
                    "authors": [{"name": "A. Vaswani"}],
                    "externalIds": {"ArXiv": "1706.03762"},
                    "publicationDate": "2017-06-12",
                }
            ]
        }
        net = _mock_m1_network(s2_refs_by_id=s2_map)
        corpus = tmp_path / "c"
        date_cfg = dict(
            use_kaggle=True,
            index_store=tmp_path / "ix",
            local_dir=tmp_path / "wk",
            snapshot=snap,
            cache_dir=tmp_path / "dc",
        )
        with patch("requests.get", side_effect=net), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=["2606.15734"], start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=False,
                reference_dates_config=date_cfg,
            )
        assert res["status"] == "success"
        stats = json.loads((corpus / "metrics" / "reference_date_stats.json").read_text("utf-8"))
        assert stats["lookups"]["kaggle_hits"] >= 1
        rec = json.loads((corpus / "2606-15734" / ".references_receipt.json").read_text("utf-8"))
        assert rec["metadata_source"] == HYBRID_SOURCE
        assert rec["date_evidence"]["1706.03762"]["submission_date"] == "2017-06-13"

    def test_t1_m1_quarantine_404_default(self, tmp_path: Path) -> None:
        """[T1-04][STABLE] Default policy quarantines S2 404 as permanent failure."""
        net = _mock_m1_network(s2_status=404)
        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=net), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=["2606.15734"], start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=False,
            )
        assert res["status"] != "success"
        manifest = load_manifest(corpus / "manifest.json")
        assert quarantined_ids(manifest) == {"2606.15734"}
        with patch("requests.get", side_effect=net), patch("time.sleep"):
            res2 = run_pipeline(
                dict(mode="ids", ids=["2606.15734"], start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=True,
            )
        assert res2["status"] != "success"
        perm = json.loads((corpus / "permanent_tasks.json").read_text("utf-8"))
        assert "2606.15734" in perm

    def test_t1_m1_no_tex_pdf_only(self, tmp_path: Path) -> None:
        """[T1-05][STABLE] PDF-only /src/ payload records verified no_tex and file_count=0."""
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\nstartxref\n0\n%%EOF\n"
        net = _mock_m1_network(source_bytes_by_id={"2606.15734": pdf_bytes})
        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=net), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=["2606.15734"], start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=False,
            )
        assert res["status"] == "success"
        assert res["summary"]["versions_no_tex"] == 1
        rec = json.loads((corpus / "2606-15734" / "sources" / ".v1.receipt.json").read_text("utf-8"))
        assert rec["source_kind"] == "pdf"
        assert rec["result"]["status"] == "no_tex"
        assert rec["result"]["file_count"] == 0

    # --- F-E2E-2: M1 Resilience, Batch, Telemetry & Guards ---

    def test_t1_m3_http_range_resume_206(self, tmp_path: Path) -> None:
        """[T1-06][ADOPTED-M3] download_version resumes truncated stream with Range + If-Range."""
        full_tar = _make_tar_gz({"main.tex": b"\\documentclass{article}\\begin{document}Resumed!\\end{document}"})
        split = len(full_tar) // 2
        seen_headers: list[dict[str, str]] = []

        def fake_get(url, **kwargs):
            hdrs = dict(kwargs.get("headers") or {})
            seen_headers.append(hdrs)
            if len(seen_headers) == 1:
                return FakeResponse(
                    body=full_tar[:split],
                    status_code=200,
                    headers={
                        "Content-Length": str(len(full_tar)),
                        "ETag": '"etag-strong-1"',
                        "Accept-Ranges": "bytes",
                    },
                    url=url,
                )
            assert hdrs.get("Range") == f"bytes={split}-"
            assert hdrs.get("If-Range") == '"etag-strong-1"'
            return FakeResponse(
                body=full_tar[split:],
                status_code=206,
                headers={
                    "Content-Length": str(len(full_tar) - split),
                    "Content-Range": f"bytes {split}-{len(full_tar) - 1}/{len(full_tar)}",
                },
                url=url,
            )

        vdir = tmp_path / "2603-00001" / "sources" / "v1"
        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res = download_version("2603.00001", 1, vdir, policy=dict(POLICY, max_attempts=3))
        assert res["status"] == "success"
        assert len(seen_headers) == 2
        assert (vdir / "main.tex").read_text("utf-8").endswith("\\end{document}")

    def test_t1_m3_429_jitter_retry_after(self, tmp_path: Path) -> None:
        """[T1-07][ADOPTED-M3] Retry-After > 900s fails fast; <= 900s retries with jitter."""
        sleeps: list[float] = []
        vdir1 = tmp_path / "p1" / "v1"
        with (
            patch("requests.get", return_value=FakeResponse(status_code=429, headers={"Retry-After": "1200"})),
            patch("time.sleep", side_effect=sleeps.append),
        ):
            failed = download_version("2603.00001", 1, vdir1, policy=dict(POLICY, max_attempts=3))
        assert failed["status"] == "failed"
        assert all(s < 900.0 for s in sleeps)

        sleeps.clear()
        good_gz = gzip.compress(b"\\documentclass{article}\\begin{document}Ok\\end{document}")
        seq = [
            FakeResponse(status_code=429, headers={"Retry-After": "5"}),
            FakeResponse(body=good_gz, status_code=200, headers={"Content-Length": str(len(good_gz))}),
        ]
        vdir2 = tmp_path / "p2" / "v1"
        with patch("requests.get", side_effect=seq), patch("time.sleep", side_effect=sleeps.append):
            ok = download_version("2603.00002", 1, vdir2, policy=dict(POLICY, max_attempts=3))
        assert ok["status"] == "success"
        assert ok["attempts"] == 2
        assert any(s >= 4.0 for s in sleeps)

        # No Retry-After header -> jittered backoff in [0.8 * cap, 1.2 * cap]
        jitter_waits: list[float] = []
        jitter_policy = dict(POLICY, max_attempts=3, backoff_cap_seconds=10.0)
        for idx, seed in enumerate((11, 29), start=3):
            sleeps.clear()
            no_hdr_seq = [
                FakeResponse(status_code=429, headers={}),
                FakeResponse(body=good_gz, status_code=200, headers={"Content-Length": str(len(good_gz))}),
            ]
            random.seed(seed)
            with patch("requests.get", side_effect=no_hdr_seq), patch("time.sleep", side_effect=sleeps.append):
                res_j = download_version(f"2603.0000{idx}", 1, tmp_path / f"p{idx}" / "v1", policy=jitter_policy)
            assert res_j["status"] == "success"
            assert len(sleeps) == 3  # floor, jittered backoff, floor
            backoff_wait = sleeps[1]
            assert 8.0 <= backoff_wait <= 12.0
            assert backoff_wait not in (3.0, 3.1)
            jitter_waits.append(backoff_wait)
        assert jitter_waits[0] != jitter_waits[1]

    def test_t1_m3_content_type_guard(self, tmp_path: Path) -> None:
        """[T1-08][ADOPTED-M3] Rejects text/html and application/json on /src/ HTTP 200."""
        for ctype, payload in [("text/html; charset=utf-8", b"<html>busy</html>"), ("application/json", b'{"err":1}')]:
            vdir = tmp_path / ctype.split("/")[1].split(";")[0] / "v1"
            resp = FakeResponse(body=payload, status_code=200, headers={"Content-Type": ctype})
            with patch("requests.get", return_value=resp), patch("time.sleep"):
                res = download_version("2603.00003", 1, vdir, policy=POLICY)
            assert res["status"] == "failed"
            assert not (vdir / "main.tex").exists()

    def test_t1_m3_s2_batch_post_overlap(self, tmp_path: Path) -> None:
        """[T1-09][ADOPTED-M3] S2 POST /paper/batch populates references_all.json & receipt 3.0."""
        ids = ["2603.00001", "2603.00002"]
        post_calls: list[str] = []

        def fake_post(url, **kwargs):
            post_calls.append(url)
            batch_rows = [
                {
                    "paperId": "s2-main-1",
                    "externalIds": {"ArXiv": "2603.00001"},
                    "references": [
                        {
                            "paperId": "s2-ref-1",
                            "title": "Batch Ref One",
                            "authors": [{"name": "A. Author"}],
                            "externalIds": {"ArXiv": "2501.00001"},
                            "publicationDate": "2025-01-01",
                        }
                    ],
                },
                {"paperId": "s2-main-2", "externalIds": {"ArXiv": "2603.00002"}, "references": []},
            ]
            return FakeResponse(payload=batch_rows, status_code=200, url=url)

        net_get = _mock_m1_network()
        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=net_get), patch("requests.post", side_effect=fake_post), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=ids, start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=False,
            )
        assert res["status"] == "success"
        assert len(post_calls) >= 1
        all_refs = json.loads((corpus / "2603-00001" / "references_all.json").read_text("utf-8"))
        assert len(all_refs) == 1
        rec = json.loads((corpus / "2603-00001" / ".references_receipt.json").read_text("utf-8"))
        assert rec["schema_version"] == "3.0"

    def test_t1_m3_telemetry_and_stop_range(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """[T1-10][ADOPTED-M3] Telemetry JSONLs omit secrets; STOP_RANGE stops cleanly; runtime_model validates."""
        runtime_model = importlib.import_module("src.crawling.runtime_model")
        monkeypatch.setenv("S2_API_KEY", "SECRET_KEY_MUST_NOT_LEAK")
        corpus = tmp_path / "c"
        net = _mock_m1_network()
        src_429_done = False

        def stop_after_first(url, **kwargs):
            nonlocal src_429_done
            if "2603.00001" in url and "/src/" in url and not src_429_done:
                src_429_done = True
                return FakeResponse(status_code=429, headers={"Retry-After": "1"}, url=url)
            resp = net(url, **kwargs)
            if "2603.00001" in url and "/src/" in url:
                (corpus / "STOP_RANGE").write_text("stop\n", encoding="utf-8")
            return resp

        with patch("requests.get", side_effect=stop_after_first), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=["2603.00001", "2603.00002"], start_id=None, end_id=None),
                corpus,
                policy=dict(POLICY, max_attempts=3),
                resume=False,
            )
        assert res["status"] != "success" or not (corpus / "2603-00002" / "sources" / "v1").exists()
        telemetry_files = list(corpus.rglob("requests.jsonl")) + list(corpus.rglob("http-events.jsonl")) + list(corpus.rglob("timings.jsonl"))
        assert len(telemetry_files) >= 3
        for tf in telemetry_files:
            txt = tf.read_text("utf-8")
            assert "SECRET_KEY_MUST_NOT_LEAK" not in txt
        reqs = runtime_model.read_jsonl(corpus / "manifests" / "requests.jsonl")
        timings = runtime_model.read_jsonl(corpus / "manifests" / "timings.jsonl")
        report = runtime_model.check_run(reqs, timings)
        assert isinstance(report, dict)
        assert report["publications_visited"] >= 1
        assert report["arxiv"]["requests"] >= 1

    # --- F-E2E-3: M1->M2 Preparation & Path Safety ---

    def test_t1_prep_dir(self, tmp_path: Path) -> None:
        """[T1-11][STABLE] prepare_corpus restores verified M1 backup folder into m2-input-1.0."""
        broot = tmp_path / "b"
        _make_m1_backup(
            broot,
            "run1",
            {"2606.20274": {"versions": [1], "sources": {1: {"main.tex": b"\\documentclass{article}\\begin{document}Ok.\\end{document}"}}}},
        )
        out = tmp_path / "p"
        summary = prepare_corpus(broot, out)
        assert summary["status"] == "ready"
        assert summary["schema_version"] == "m2-input-1.0"
        assert summary["input_valid"] is True
        assert summary["versions_ready_tex"] == 1
        assert (out / "preparation.json").is_file()
        assert (out / "manifest.json").is_file()
        assert (out / "2606-20274" / "sources" / "v1" / "main.tex").is_file()

    def test_t1_prep_zip(self, tmp_path: Path) -> None:
        """[T1-12][STABLE] prepare_corpus extracts outer Drive ZIP with ready_tex & empty_no_tex."""
        zpath = tmp_path / "drive.zip"
        _make_m1_backup(
            tmp_path / "b",
            "run1",
            {
                "2606.20274": {
                    "versions": [1, 2],
                    "sources": {
                        1: {"main.tex": b"\\documentclass{article}\\begin{document}V1\\end{document}"},
                        2: None,
                    },
                }
            },
            wrap_zip=zpath,
        )
        out = tmp_path / "p"
        summary = prepare_corpus(zpath, out)
        assert summary["status"] == "ready"
        assert summary["versions_ready_tex"] == 1
        assert summary["versions_empty_no_tex"] == 1
        val = validate_prepared_corpus(out)
        assert val["valid"] is True and val["complete"] is True

    def test_t1_p_win(self, tmp_path: Path) -> None:
        """[T1-13][STABLE] source_paths encodes Windows reserved & case-colliding names cleanly."""
        broot = tmp_path / "b"
        _make_m1_backup(
            broot,
            "run1",
            {
                "2606.20275": {
                    "versions": [1],
                    "sources": {
                        1: {
                            "aux.tex": b"\\def\\x{1}",
                            "Main.tex": b"\\documentclass{article}\\begin{document}Cap\\end{document}",
                            "main.tex": b"\\documentclass{article}\\begin{document}Low\\end{document}",
                        }
                    },
                }
            },
        )
        out = tmp_path / "p"
        summary = prepare_corpus(broot, out)
        assert summary["status"] == "ready"
        vdir = out / "2606-20275" / "sources" / "v1"
        inv = source_paths.source_inventory(vdir)
        assert set(inv.keys()) == {"aux.tex", "Main.tex", "main.tex"}
        assert all(p.startswith("_m1src/") for p in inv.values())
        assert source_paths.source_path(vdir, "Main.tex", inv).read_text("utf-8").endswith("Cap\\end{document}")
        assert source_paths.source_path(vdir, "main.tex", inv).read_text("utf-8").endswith("Low\\end{document}")

    def test_t1_p_batch(self, tmp_path: Path) -> None:
        """[T1-14][STABLE] max_papers=2 prepares in bounded batches and resumes to full completion."""
        broot = tmp_path / "b"
        _make_m1_backup(
            broot,
            "run1",
            {
                "2606.10001": {"versions": [1]},
                "2606.10002": {"versions": [1]},
                "2606.10003": {"versions": [1]},
            },
        )
        out = tmp_path / "p"
        s1 = prepare_corpus(broot, out, max_papers=2)
        assert len(s1["batch"]["selected_ids"]) == 2
        assert s1["batch"]["papers_pending"] == 1
        s2 = prepare_corpus(broot, out, max_papers=2)
        assert s2["status"] == "ready"
        assert s2["batch"]["papers_pending"] == 0
        assert s2["versions_ready_tex"] == 3

    def test_t1_prep_inspect_backups_ro(self, tmp_path: Path) -> None:
        """[T1-15][STABLE] inspect_backups reads inventory without mutating disk."""
        broot = tmp_path / "b"
        folder = _make_m1_backup(broot, "run1", {"2606.10001": {"versions": [1]}})
        qdir = broot / "retry-state"
        qdir.mkdir(parents=True)
        (qdir / "member-1.json").write_text(
            json.dumps({"member": "Danh", "assignment_ids": ["2606.10001"], "pending_ids": []}),
            encoding="utf-8",
        )
        before_bytes = (folder / "backup_receipt.json").read_bytes()
        info = inspect_backups(broot)
        assert info["backup_count"] == 1
        assert info["verified"] is False
        assert len(info["queues"]) == 1
        assert (folder / "backup_receipt.json").read_bytes() == before_bytes

    # --- F-E2E-4: M2 TeX Gathering, Conditionals & Root Resolution ---

    def test_t1_gather_bare_dist_warning(self, tmp_path: Path) -> None:
        """[T1-16][ADOPTED-M2] Bare distribution \\input{physics}/\\input{epsf} is non-blocking."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00016",
            {
                1: {
                    "main.tex": (
                        "\\documentclass{article}\n"
                        "\\input{physics}\n\\input{epsf}\n"
                        "\\begin{document}\n\\section{Intro}Body sentence.\\end{document}\n"
                    )
                }
            },
        )
        res = m2_gather.flatten(pdir / "v1")
        assert res.missing_files == []
        assert any("physics" in d or "epsf" in d for d in res.diagnostics)
        proc = run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        assert proc["export_ready"] is True

    def test_t1_gather_iftrue_ifnum_branches(self, tmp_path: Path) -> None:
        """[T1-17][ADOPTED-M2] Evaluates \\iftrue and \\ifnum conditionals cleanly."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n"
            "\\iftrue KeptAlpha \\else DroppedAlpha \\fi\n"
            "\\ifnum 1<2 KeptBeta \\else DroppedBeta \\fi\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        res = m2_gather.flatten(vdir)
        assert "KeptAlpha" in res.text and "DroppedAlpha" not in res.text
        assert "KeptBeta" in res.text and "DroppedBeta" not in res.text
        assert "\\iftrue" not in res.text and "\\ifnum" not in res.text

    def test_t1_gather_verbatim_lstinline(self, tmp_path: Path) -> None:
        """[T1-18][ADOPTED-M2] Protects % and \\iffalse inside verbatim and \\lstinline."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "main.tex").write_text(
            "\\documentclass{article}\n\\begin{document}\n"
            "\\begin{verbatim}\n% keep percent\n\\iffalse keep\n\\end{verbatim}\n"
            "Inline \\lstinline|%keep_inline| text.\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        res = m2_gather.flatten(vdir)
        assert "% keep percent" in res.text
        assert "\\iffalse keep" in res.text
        assert "\\lstinline|%keep_inline|" in res.text

    def test_t1_gather_title_hint_multi_root(self, tmp_path: Path) -> None:
        """[T1-19][ADOPTED-M2] title_hint disambiguates multiple \\documentclass roots."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00019",
            {
                1: {
                    "alpha.tex": "\\documentclass{article}\\title{Unrelated Draft}\\begin{document}Wrong.\\end{document}",
                    "paper.tex": "\\documentclass{article}\\title{Target Quantum Paper}\\begin{document}Right.\\end{document}",
                }
            },
            title="Target Quantum Paper",
        )
        res = m2_gather.flatten(pdir / "v1", title_hint="Target Quantum Paper")
        assert res.root == "paper.tex"
        proc = run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        assert proc["export_ready"] is True

    def test_t1_gather_rel_include_unused(self, tmp_path: Path) -> None:
        """[T1-20][STABLE] Inlines sec/intro.tex and reports unused.tex in unused_files."""
        vdir = tmp_path / "v1"
        (vdir / "sec").mkdir(parents=True)
        (vdir / "main.tex").write_text(
            "\\documentclass{article}\\begin{document}\\input{sec/intro}\\end{document}",
            encoding="utf-8",
        )
        (vdir / "sec" / "intro.tex").write_text("Intro prose.", encoding="utf-8")
        (vdir / "unused.tex").write_text("Orphan.", encoding="utf-8")
        res = m2_gather.flatten(vdir)
        assert res.root == "main.tex"
        assert "Intro prose." in res.text
        assert "sec/intro.tex" in res.used_files
        assert "unused.tex" in res.unused_files

    # --- F-E2E-5: M2 Math/Text Normalization & Structure ---

    def test_t1_norm_alignat_columns(self) -> None:
        """[T1-21][ADOPTED-M2] alignat{3} preserves {3} inside alignedat{3}."""
        src = r"\begin{alignat}{3} a &= b & c &= d & e &= f \end{alignat}"
        out = m2_normalize.normalize_math(src)
        assert r"\begin{equation}\begin{alignedat}{3}" in out
        assert r"\end{alignedat}\end{equation}" in out

    def test_t1_norm_control_word_spacing(self) -> None:
        """[T1-22][ADOPTED-M2] Prevents \\alpha\\hspace{1em}x -> \\alphax merging."""
        cleaned = m2_normalize.clean(r"\alpha\hspace{1em}x and \beta\vspace{2mm}y")
        assert r"\alphax" not in cleaned
        assert r"\betay" not in cleaned
        assert r"\alpha x" in cleaned and r"\beta y" in cleaned

    def test_t1_norm_empty_math_handling(self, tmp_path: Path) -> None:
        """[T1-23][ADOPTED-M2] Empty \\begin{math}\\end{math} does not emit $$ and empty formula dropped."""
        norm = m2_normalize.normalize_math(r"Text \begin{math} \end{math} end.")
        assert "$$" not in norm
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00023",
            {1: {"main.tex": "\\documentclass{article}\\begin{document}Hello.\\begin{equation}\\end{equation}\\end{document}"}},
        )
        run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        elems = [json.loads(l) for l in (tmp_path / "o" / "2603-00023" / "elements.jsonl").read_text("utf-8").splitlines()]
        assert not any(e["kind"] == "formula" and not e["content"].strip() for e in elems)

    def test_t1_struct_hierarchy_store_dedup(self, tmp_path: Path) -> None:
        """[T1-24][STABLE] Shared sentence across v1/v2 reuses 20-hex element_id; roots stay distinct."""
        t1 = m2_hierarchy.build_tree(
            "\\begin{document}\\section{Intro}Shared sentence. Old tail.\\end{document}",
            m2_normalize.split_sentences,
        )
        t2 = m2_hierarchy.build_tree(
            "\\begin{document}\\section{Intro}Shared sentence. New tail.\\end{document}",
            m2_normalize.split_sentences,
        )
        store = PublicationStore("2603.00024")
        store.add_version(1, t1)
        store.add_version(2, t2)
        assert "2603-00024#root-v1" in store.elements
        assert "2603-00024#root-v2" in store.elements
        shared = [e for e in store.elements.values() if e.content == "Shared sentence."]
        assert len(shared) == 1
        assert len(shared[0].element_id.split("-")[-1]) == 20

    def test_t1_struct_abbrevs_and_harvmac(self) -> None:
        """[T1-25][STABLE] Abbreviations do not split sentences; Harvmac \\newsec adapts to \\section."""
        sents = m2_normalize.split_sentences("See Fig. 1 and Smith et al. (e.g. case A). Next sentence.")
        assert len(sents) == 2
        adapted = m2_harvmac.adapt_harvmac_text("\\input harvmac\n\\newsec{Introduction}\nBody \\RefA.\n\\lref\\RefA{A. Author, 2020.}\n\\bye")
        assert "\\section{Introduction}" in adapted
        assert "\\cite{RefA}" in adapted

    # --- F-E2E-6: M2 Bibliography Extraction & Dedup ---

    def test_t1_bib_href_keeps_title(self, tmp_path: Path) -> None:
        """[T1-26][ADOPTED-M2] \\href{url}{title} preserves link text as title & cleans $."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "refs.bib").write_text(
            "@article{k1, title={\\href{https://example.org/p}{Linked Title} for \\$5 and $x^2$}, author={Doe, Jane}, year={2024}}\n",
            encoding="utf-8",
        )
        tex = "\\documentclass{article}\\begin{document}\\cite{k1}\\bibliography{refs}\\end{document}"
        entries = m2_bib.extract(vdir, tex)
        assert len(entries) == 1
        assert entries[0].title == "Linked Title for $5 and $x^2$"

    def test_t1_bib_biblatex_bbl_entry(self, tmp_path: Path) -> None:
        """[T1-27][ADOPTED-M2] Parses BibLaTeX/Biber \\entry{key}{type}...\\endentry from .bbl."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "main.bbl").write_text(
            "\\refsection{0}\n"
            "  \\entry{k1}{article}{}\n"
            "    \\name{author}{1}{}{{family={Lovelace},given={Ada}}}{}\n"
            "    \\field{title}{Biber Engine Title}\n"
            "    \\field{year}{2023}\n"
            "    \\verb{doi}\n"
            "    \\verb 10.1000/biber\n"
            "    \\endverb\n"
            "  \\endentry\n",
            encoding="utf-8",
        )
        tex = "\\documentclass{article}\\begin{document}\\cite{k1}\\end{document}"
        entries = m2_bib.extract(vdir, tex)
        assert len(entries) == 1
        assert entries[0].citation_key == "k1"
        assert entries[0].title == "Biber Engine Title"
        assert entries[0].year == 2023
        assert entries[0].doi == "10.1000/biber"

    def test_t1_bib_crossref_isolation(self, tmp_path: Path) -> None:
        """[T1-28][ADOPTED-M2] crossref inherits venue/year only, not parent title/author/doi/url."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "refs.bib").write_text(
            "@proceedings{conf, title={Proceedings of X}, editor={Ed, Chief}, doi={10.1/proc}, url={https://proc.org}, booktitle={Proc. X}, year={2023}}\n"
            "@inproceedings{c1, author={Alice Smith}, crossref={conf}}\n",
            encoding="utf-8",
        )
        tex = "\\documentclass{article}\\begin{document}\\cite{c1}\\bibliography{refs}\\end{document}"
        entries = m2_bib.extract(vdir, tex)
        child = next(e for e in entries if e.citation_key == "c1")
        assert child.year == 2023
        assert child.journal and "Proc. X" in child.journal
        assert child.title is None
        assert child.doi is None
        assert child.url is None

    def test_t1_bib_leading_newblock_two_blk(self) -> None:
        """[T1-29][ADOPTED-M2] Leading \\newblock with 2 blocks keeps title distinct from venue."""
        tex = (
            "\\begin{thebibliography}{1}\n"
            "\\bibitem{k} \\newblock A. Smith. Real Paper Title. \\newblock \\textit{J. Phys.} 2024.\n"
            "\\end{thebibliography}"
        )
        entries = m2_bib.parse_bibitems(tex, "2603-00029")
        assert len(entries) == 1
        assert entries[0].title and "Real Paper Title" in entries[0].title
        assert "J. Phys" not in entries[0].title

    def test_t1_bib_dedup_rename_dup_field(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        """[T1-30][STABLE+ADOPTED-M2] Cross-version cite rename unifies keys & logs duplicate_field_conflict."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00030",
            {
                1: {
                    "main.tex": "\\documentclass{article}\\begin{document}See \\cite{old_k}.\\bibliography{r}\\end{document}",
                    "r.bib": "@article{old_k, title={Unified Quantum Paper}, title={Unified Quantum Paper Revised}, author={Smith, A.}, doi={10.1000/u}, year={2022}}\n",
                },
                2: {
                    "main.tex": "\\documentclass{article}\\begin{document}See \\cite{new_k}.\\bibliography{r}\\end{document}",
                    "r.bib": "@article{new_k, title={Unified Quantum Paper}, author={Smith, A.}, doi={10.1000/u}, year={2022}}\n",
                },
            },
        )
        with caplog.at_level(logging.WARNING):
            proc = run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        assert proc["export_ready"] is True
        out = tmp_path / "o" / "2603-00030"
        bibs = [json.loads(l) for l in (out / "bibtex.jsonl").read_text("utf-8").splitlines()]
        assert len(bibs) == 1
        assert bibs[0]["citation_key"] == "new_k"
        assert bibs[0]["doi"] == "10.1000/u"
        stats = json.loads((out / "stats.json").read_text("utf-8"))
        gather_diags = [d for v in (stats.get("gather") or {}).values() for d in v.get("diagnostics", [])]
        assert (
            "duplicate_field_conflict" in caplog.text
            or bool(stats.get("bibtex_conflicts"))
            or any("duplicate_field_conflict" in str(d) for d in gather_diags)
        )

    # --- F-E2E-7: M2 Runner, Parquet Export, Log & Salvage ---

    def test_t1_run_m2_parquet_and_rev(self, tmp_path: Path) -> None:
        """[T1-31][STABLE+ADOPTED-M2] run_m2 --parquet writes 5 tables and code_revision != 'unknown'."""
        raw = tmp_path / "raw"
        _make_m2_paper(
            raw,
            "2603-00031",
            {
                1: {
                    "main.tex": "\\documentclass{article}\\begin{document}\\section{S}Text \\cite{k1}.\\bibliography{r}\\end{document}",
                    "r.bib": "@article{k1, title={Paper K1}, author={Doe, J.}, year={2024}}\n",
                }
            },
        )
        out = tmp_path / "o"
        args = run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--parquet"])
        rc = run_m2.run(args)
        assert rc == 0
        manifest = json.loads((out / "tables" / "manifest.json").read_text("utf-8"))
        assert manifest["kind"] == "m2-handoff-tables-1.0"
        assert set(manifest["rows"]) == {"papers", "references", "elements", "hierarchy", "bibtex"}
        assert manifest["code_revision"] != "unknown"
        for tbl in manifest["rows"]:
            pq.read_table(out / "tables" / tbl / "part-00000.parquet")

    def test_t1_run_m2_benchmark_and_archive(self, tmp_path: Path) -> None:
        """[T1-32][STABLE] run_m2 --parquet --archive produces benchmark receipt, CSV, and tar.gz."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00032", {1: {"main.tex": "\\documentclass{article}\\begin{document}Hello.\\end{document}"}})
        out = tmp_path / "o"
        arch = tmp_path / "out.tar.gz"
        args = run_m2.build_argument_parser().parse_args(
            ["--input", str(raw), "--output", str(out), "--workers", "1", "--parquet", "--archive", str(arch)]
        )
        assert run_m2.run(args) == 0
        receipt = json.loads((out / "benchmark" / "benchmark_receipt.json").read_text("utf-8"))
        assert receipt["boundaries"]["ram_sampling_scope"] == "parse_and_export"
        assert (out / "benchmark" / "resource_samples.csv").is_file()
        assert arch.is_file()
        with tarfile.open(arch, "r:gz") as tf:
            assert any(m.name.endswith("m2_stats.json") for m in tf.getmembers())

    def test_t1_run_m2_store_invariants(self, tmp_path: Path) -> None:
        """[T1-33][ADOPTED-M2] Store validation passes clean paper and rejects tampered hierarchy on resume."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00033",
            {
                1: {
                    "main.tex": (
                        "\\documentclass{article}\\begin{document}"
                        "\\section{Methods}First sentence."
                        "\\section{References}Should be stripped."
                        "\\end{document}"
                    )
                }
            },
        )
        out = tmp_path / "o"
        r1 = run_m2.process_paper(str(pdir), str(out))
        assert r1["export_ready"] is True
        pub = out / "2603-00033"
        stats = json.loads((pub / "stats.json").read_text("utf-8"))
        assert stats["validation_errors"] == []
        elems = [json.loads(l) for l in (pub / "elements.jsonl").read_text("utf-8").splitlines()]
        assert not any(e["kind"] == "section" and "References" in e["content"] for e in elems)
        # Tamper hierarchy.jsonl with a dangling/cycle edge; resume must detect and rebuild
        (pub / "hierarchy.jsonl").write_text(
            json.dumps({"arxiv_id": "2603-00033", "version": 1, "element_id": "bad#id", "parent_id": "bad#id"}) + "\n",
            encoding="utf-8",
        )
        r2 = run_m2.process_paper(str(pdir), str(out))
        assert r2["status"] == "ok"

    def test_t1_export_log_full_report(self, tmp_path: Path) -> None:
        """[T1-34][STABLE] generate_txt_report renders all 5 banners and Parquet metrics."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00034", {1: {"main.tex": "\\documentclass{article}\\begin{document}\\section{S}Line.\\end{document}"}})
        out = tmp_path / "o"
        args = run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--parquet"])
        assert run_m2.run(args) == 0
        txt = m2_export_log.generate_txt_report(out, dataset_name="E2EDS")
        for header in (
            "1. CORPUS-LEVEL BENCHMARK",
            "2. EXPORTED PARQUET TABLES",
            "3. AST ELEMENT KIND DISTRIBUTION",
            "4. BIBTEX SOURCES BREAKDOWN",
            "5. PER-PAPER AUDIT LOG",
            "END OF MILESTONE 2 AUDIT REPORT",
        ):
            assert header in txt
        assert "2603-00034" in txt

    def test_t1_salvage(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """[T1-35][STABLE+ADOPTED-M2] run_salvage uses CONTACT_EMAIL UA, verifies receipt, resolves cite."""
        monkeypatch.setenv("CONTACT_EMAIL", "qa@example.org")
        tex_bytes = b"\\documentclass{article}\\begin{document}See \\cite{Sal24}.\\end{document}\n"
        bbl_bytes = (
            b"\\begin{thebibliography}{1}\n"
            b"\\bibitem{Sal24} J. Salvage, Recovered Title, J. Test 2024.\n"
            b"\\end{thebibliography}\n"
        )
        _make_m1_backup(
            tmp_path / "b",
            "r1",
            {"2603.00035": {"versions": [1], "sources": {1: {"main.tex": tex_bytes}}}},
        )
        raw = tmp_path / "p"
        prepare_corpus(tmp_path / "b", raw)
        pdir = raw / "2603-00035"
        vdir = pdir / "sources" / "v1"
        tar_bytes = _make_tar_gz({"main.tex": tex_bytes, "main.bbl": bbl_bytes})
        seen_ua: list[str] = []

        def fake_urlopen(req, timeout=45):
            seen_ua.append(req.get_header("User-agent") or "")
            return FakeUrlOpenResp(tar_bytes, headers={"Content-Length": str(len(tar_bytes))})

        out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1"])) == 0
        bundle = tmp_path / "r"
        with patch("urllib.request.urlopen", side_effect=fake_urlopen), patch("time.sleep"):
            summary = m2_salvage.run_salvage(raw, bundle, cache_dir=tmp_path / "sc", stats_jsonl=out / "paper_stats.jsonl")
        assert summary["versions_verified"] == 1
        assert any("qa@example.org" in ua for ua in seen_ua)
        assert not (vdir / "main.bbl").exists()
        rebuilt = run_m2.process_paper(str(pdir), str(out), force=True, recovery_manifest=str(bundle / "manifest.json"))
        assert rebuilt["export_ready"] is True

    # --- F-E2E-8: M3 Matching v2/v3 & Submission Staging ---

    def test_t1_matching_stage_snapshot(self, tmp_path: Path) -> None:
        """[T1-36][STABLE] stage_m1_m2_snapshot produces m3-contract-1.0 pack with READY/READY_EMPTY."""
        raw = tmp_path / "raw"
        _make_m2_paper(
            raw,
            "2603-00036",
            {
                1: {
                    "main.tex": "\\documentclass{article}\\begin{document}\\section{S}Cite \\cite{k1}.\\bibliography{r}\\end{document}",
                    "r.bib": "@article{k1, title={Snap Ref}, author={Ada Lovelace}, year={2024}}\n",
                }
            },
        )
        _make_m2_paper(raw, "2603-00037", {1: {"main.tex": "\\documentclass{article}\\begin{document}\\section{S}No refs.\\end{document}"}})
        m2_out = tmp_path / "o"
        args = run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(m2_out), "--workers", "1", "--parquet"])
        assert run_m2.run(args) == 0
        m1_dir = tmp_path / "m1"
        _make_m1_stub_for_m2(
            m1_dir,
            {
                "2603.00036": {
                    "2501-00001": {
                        "title": "Snap Ref",
                        "authors": ["Ada Lovelace"],
                        "submission_date": "2024-01-01",
                        "semantic_scholar_id": "s2-1",
                        "publication_date": "2024-01-01",
                    }
                },
                "2603.00037": {},
            },
        )
        pack = stage_m1_m2_snapshot(m2_out, m1_dir, tmp_path / "pk")
        assert pack["contract_version"] == "m3-contract-1.0"
        assert pack["m1_readiness"]["2603.00036"] == "READY"
        assert pack["m1_readiness"]["2603.00037"] == "READY_EMPTY"

    def test_t1_matching_v2_features_v3_lbl(self) -> None:
        """[T1-37][STABLE] v2 cleaning/23-features + khanh-cascade-m3-v3 handle diacritics & formulas."""
        e = clean_entry(
            {
                "arxiv_id": "2606.10001",
                "citation_key": "k1",
                "entry_type": "article",
                "title": "Transport in $Bi_2Te_3$ Crystals",
                "authors": ["José García"],
                "year": 2024,
                "doi": "10.48550/arXiv.2401.00001",
                "journal": None,
                "url": "https://arxiv.org/html/2401.00001v2",
            },
            version="v2",
        )
        r = clean_reference(
            {
                "arxiv_id": "2606.10001",
                "ref_arxiv_id": "2401.00001",
                "ref_title": "Transport in Bi2Te3 Crystals",
                "ref_authors": ["Jose Garcia"],
                "ref_submission_date": "2024-01-01",
                "ref_s2_id": None,
            },
            version="v2",
        )
        feats = build_features([e], [r], feature_version="v2")
        assert len(feats) == 1
        assert set(FEATURE_COLUMNS_V2).issubset(feats[0].keys())
        lbl = suggest_label(e, [r], MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"))
        assert lbl["status"] == "MATCH"
        assert lbl["groundtruth_arxiv_id"] == "2401.00001"

    def test_t1_matching_run_pilot_models(self, tmp_path: Path) -> None:
        """[T1-38][STABLE] run_matching executes v2 features + extra_trees in pilot mode."""
        pack_dir, sel_dir, labels_path, tables = _build_m3_fixtures(tmp_path)
        out = tmp_path / "m"
        cfg = RunConfig(
            matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
            model=ModelConfig(kind="extra_trees", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
            random_state=42,
            allow_pilot=True,
            feature_version="v2",
        )
        res = run_matching(pack_dir, sel_dir, labels_path, out, cfg)
        assert res == out
        assert (out / "run_manifest.json").is_file()
        assert (out / "metrics.json").is_file()
        assert (out / "models" / "model.joblib").is_file()
        preds = pq.read_table(out / "predictions" / "predictions.parquet").to_pylist()
        validate_records("predictions", preds)
        assert len(preds) == len([r for r in tables["bibtex"] if r["arxiv_id"] != "2606.10003"])

    def test_t1_matching_stage_submission(self, tmp_path: Path) -> None:
        """[T1-39][STABLE] stage_submission_dataset stages and validates 6-table HF release."""
        pack_dir, sel_dir, labels_path, _ = _build_m3_fixtures(tmp_path)
        m3_out = tmp_path / "m"
        cfg = RunConfig(
            matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
            model=ModelConfig(kind="logistic_regression", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
            random_state=42,
            allow_pilot=True,
            feature_version="v2",
        )
        run_matching(pack_dir, sel_dir, labels_path, m3_out, cfg)
        staged = stage_submission_dataset(
            tmp_path / "st",
            pack_dir,
            m3_out / "predictions" / "predictions.parquet",
            selection_dir=sel_dir,
            labels_path=labels_path,
            allow_pilot=True,
            expected_corpus_scope=4,
            allow_missing_source_tables=False,
        )
        sm = json.loads((staged / "staging_manifest.json").read_text("utf-8"))
        assert sm["acceptance"]["schema_valid"] is True
        assert sm["acceptance"]["foreign_keys_valid"] is True
        assert sm["acceptance"]["predictions_coverage_valid"] is True
        assert set(sm["tables"]) == {"papers", "references", "elements", "hierarchy", "bibtex", "predictions"}
        assert (staged / "README.md").is_file()

    def test_t1_stage_m3_verify_handoff(self, tmp_path: Path) -> None:
        """[T1-40][STABLE] verify_prediction_handoff verifies matching hashes and rejects mismatch."""
        pack_dir, sel_dir, labels_path, _ = _build_m3_fixtures(tmp_path)
        m3_out = tmp_path / "m"
        cfg = RunConfig(
            matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
            model=ModelConfig(kind="logistic_regression", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
            random_state=42,
            allow_pilot=True,
            feature_version="v2",
        )
        run_matching(pack_dir, sel_dir, labels_path, m3_out, cfg)
        rm = json.loads((m3_out / "run_manifest.json").read_text("utf-8"))
        digest = verify_prediction_handoff(
            m3_out / "predictions" / "predictions.parquet",
            m3_out / "run_manifest.json",
            snapshot_id=rm["inputs"]["input_snapshot_id"],
            selection_hash=rm["inputs"]["selection_hash"],
            labels_sha256=rm["inputs"]["labels_hash"],
        )
        assert len(digest) == 64
        with pytest.raises(ValueError, match="snapshot"):
            verify_prediction_handoff(
                m3_out / "predictions" / "predictions.parquet",
                m3_out / "run_manifest.json",
                snapshot_id="bad-snapshot",
                selection_hash=rm["inputs"]["selection_hash"],
                labels_sha256=rm["inputs"]["labels_hash"],
            )

    # --- F-E2E-9: End-to-End Pipeline, Benchmarks & Validators ---

    def test_t1_e2e_m1m3(self, tmp_path: Path) -> None:
        """[T1-41][STABLE+ADOPTED-M2+ADOPTED-M3] Full M1->prep->M2->M3 chain on 3 papers."""
        ids = ["2603.00041", "2603.00042", "2603.00043"]
        srcs = {}
        for aid in ids:
            srcs[aid] = _make_tar_gz(
                {
                    "main.tex": (
                        "\\documentclass{article}\\begin{document}"
                        "\\section{Intro}We cite \\cite{ref1} and \\cite{neg1}.\\bibliography{refs}"
                        "\\end{document}"
                    ).encode("utf-8"),
                    "refs.bib": (
                        "@article{ref1, title={\\href{https://x.org}{Target Study}}, author={Ada Lovelace}, year={2024}}\n"
                        "@article{neg1, title={Negative Non Match}, author={Zed Zero}, year={2020}}\n"
                    ).encode("utf-8"),
                }
            )
        s2_map = {
            aid: [
                {
                    "paperId": f"s2-{aid}",
                    "title": "Target Study",
                    "authors": [{"name": "Ada Lovelace"}],
                    "externalIds": {"ArXiv": "2401.00001"},
                    "publicationDate": "2024-01-10",
                },
                {
                    "paperId": f"s2-neg-{aid}",
                    "title": "Unrelated Noise Paper",
                    "authors": [{"name": "Bob Builder"}],
                    "externalIds": {"ArXiv": "2401.00002"},
                    "publicationDate": "2024-02-10",
                },
            ]
            for aid in ids
        }
        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=_mock_m1_network(s2_refs_by_id=s2_map, source_bytes_by_id=srcs)), patch("time.sleep"):
            m1_res = run_pipeline(dict(mode="ids", ids=ids, start_id=None, end_id=None), corpus, policy=POLICY, resume=False)
        assert m1_res["status"] == "success"
        m1_manifest = load_manifest(corpus / "manifest.json")
        rep = tmp_path / "rep"
        rep.mkdir()
        (rep / "manifest.json").write_text(json.dumps(m1_manifest), encoding="utf-8")
        (rep / "run_summary.json").write_text(json.dumps(m1_res), encoding="utf-8")
        backup_run(corpus, rep, tmp_path / "b", run_id=m1_res["run_id"], work_dir=tmp_path / "bw")
        prep = tmp_path / "p"
        prep_sum = prepare_corpus(tmp_path / "b", prep)
        assert prep_sum["status"] == "ready"
        m2_out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(prep), "--output", str(m2_out), "--workers", "1", "--parquet"])) == 0
        pk = tmp_path / "pk"
        pack = stage_m1_m2_snapshot(m2_out, prep, pk)
        pubs = [
            {"arxiv_id": "2603.00041", "pool": "manual", "partition": "train", "annotator": "Danh", "reviewer": "Khanh", "status": "locked"},
            {"arxiv_id": "2603.00042", "pool": "manual", "partition": "valid", "annotator": "Danh", "reviewer": "Khanh", "status": "locked"},
            {"arxiv_id": "2603.00043", "pool": "automatic", "partition": "test", "annotator": "matcher", "reviewer": None, "status": "locked"},
        ]
        sel_dir = save_selection(tmp_path / "sl", pubs, metadata={"snapshot_id": pack["snapshot_id"]})
        lbls = []
        for aid in ids:
            is_auto = aid == "2603.00043"
            lbls.append(
                {
                    "arxiv_id": aid, "citation_key": "ref1", "status": "MATCH",
                    "groundtruth_arxiv_id": "2401.00001",
                    "label_source": "automatic" if is_auto else "manual",
                    "annotator": "khanh-cascade-m3-v3" if is_auto else "Danh",
                    "reviewer": None if is_auto else "Khanh",
                    "evidence": json.dumps({"rule": "exact"}),
                    "rule_version": "khanh-cascade-m3-v3" if is_auto else None,
                }
            )
            lbls.append(
                {
                    "arxiv_id": aid, "citation_key": "neg1", "status": "NO_MATCH",
                    "groundtruth_arxiv_id": None,
                    "label_source": "automatic" if is_auto else "manual",
                    "annotator": "khanh-cascade-m3-v3" if is_auto else "Danh",
                    "reviewer": None if is_auto else "Khanh",
                    "evidence": json.dumps({"rule": "none"}),
                    "rule_version": "khanh-cascade-m3-v3" if is_auto else None,
                }
            )
        lbls_path = tmp_path / "lb.jsonl"
        lbls_path.write_text("".join(json.dumps(r) + "\n" for r in lbls), encoding="utf-8")
        m3_out = tmp_path / "m"
        run_matching(
            pk, sel_dir, lbls_path, m3_out,
            RunConfig(
                matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
                model=ModelConfig(kind="logistic_regression", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
                random_state=42, allow_pilot=True, feature_version="v2",
            ),
        )
        preds = pq.read_table(m3_out / "predictions" / "predictions.parquet").to_pylist()
        assert len(preds) == 6

    def test_t1_validator_m1_nb_success(self, tmp_path: Path) -> None:
        """[T1-42][STABLE] tests/validate_notebook.py --scenario success exits 0 into tmp_path."""
        out = tmp_path / "vn1"
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_notebook.py"), "--scenario", "success", "--output", str(out)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout
        assert (out / "success.html").is_file()
        assert (out / "success.ipynb").is_file()

    def test_t1_val_m2nb(self, tmp_path: Path) -> None:
        """[T1-43][STABLE] tests/validate_m2_notebook.py passes on synthetic prepared snapshot."""
        broot = tmp_path / "b"
        _make_m1_backup(
            broot,
            "r1",
            {
                "2606.20274": {
                    "versions": [1],
                    "sources": {1: {"main.tex": b"\\documentclass{article}\\begin{document}\\section{S}Hi.\\end{document}"}},
                }
            },
        )
        prep = tmp_path / "p"
        prepare_corpus(broot, prep)
        out = tmp_path / "vm2"
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_m2_notebook.py"), "--raw", str(prep), "--output", str(out)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout
        assert (out / "tables" / "manifest.json").is_file()

    def test_t1_validator_m3_nb_synthetic(self) -> None:
        """[T1-44][STABLE] tests/validate_m3_notebook.py --mode synthetic exits 0."""
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_m3_notebook.py"), "--mode", "synthetic"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout
        assert "SUCCESS" in proc.stdout

    def test_t1_benchmark_cli_portable(self, tmp_path: Path) -> None:
        """[T1-45][ADOPTED-M4] Benchmark & compare CLIs accept argparse flags on Windows."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00045", {1: {"main.tex": "\\documentclass{article}\\begin{document}Hi.\\end{document}"}})
        o1, o2 = tmp_path / "o1", tmp_path / "o2"
        run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(o1), "--workers", "1"]))
        run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(o2), "--workers", "1"]))
        cmp_out = tmp_path / "cmp.json"
        p1 = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "run_corpus_benchmark_3way.py"), "--help"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert p1.returncode == 0, p1.stderr + p1.stdout
        assert "--input" in p1.stdout and "--output" in p1.stdout
        p2 = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "compare_all_artifacts.py"),
                "--base-dir",
                str(o1),
                "--new-dir",
                str(o2),
                "--output",
                str(cmp_out),
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert p2.returncode == 0, p2.stderr + p2.stdout
        assert cmp_out.is_file()
        cmp_data = json.loads(cmp_out.read_text("utf-8"))
        assert cmp_data["publications_compared"] == 1
        assert cmp_data["identical_artifacts_count"] == 3


# ===========================================================================
# TIER 2: BOUNDARY & CORNER CASES (45 CASES, T2-01..T2-45)
# ===========================================================================


class TestTier2Boundaries:
    """Tier 2: >= 5 boundary/corner cases per feature area F-E2E-1..F-E2E-9."""

    # --- F-E2E-1 ---

    def test_t2_m1_invalid_scope_rejected(self, tmp_path: Path) -> None:
        """[T2-01][STABLE] Rejects empty IDs and reversed range before network."""
        with patch("requests.get") as mock_get:
            with pytest.raises(ValueError, match="Invalid IDs scope"):
                run_pipeline(dict(mode="ids", ids=[], start_id=None, end_id=None), tmp_path / "c1", policy=POLICY)
            with pytest.raises(ValueError, match="Invalid range scope"):
                run_pipeline(dict(mode="range", ids=[], start_id="2603.00005", end_id="2603.00001"), tmp_path / "c2", policy=POLICY)
        mock_get.assert_not_called()

    def test_t2_m1_old_style_id_path(self, tmp_path: Path) -> None:
        """[T2-02][STABLE] Old-style arXiv ID hep-th/9901001 maps safely inside data_root."""
        pdir = paper_directory("hep-th/9901001", tmp_path)
        assert pdir.name == "hep-th-9901001"
        assert pdir.resolve().is_relative_to(tmp_path.resolve())

    def test_t2_m1_nonempty_cold_root_err(self, tmp_path: Path) -> None:
        """[T2-03][STABLE] resume=False rejects non-empty directory."""
        c = tmp_path / "c"
        c.mkdir()
        (c / "stray.txt").write_text("x", encoding="utf-8")
        with pytest.raises(ValueError, match="Cold run requires a new empty root"):
            run_pipeline(dict(mode="ids", ids=["2603.00001"], start_id=None, end_id=None), c, policy=POLICY, resume=False)

    def test_t2_m1_extra_roots_inside_root(self, tmp_path: Path) -> None:
        """[T2-04][STABLE] Rejects reference_dates_config paths inside data_root."""
        c = tmp_path / "c"
        with pytest.raises(ValueError, match="outside corpus backups"):
            run_pipeline(
                dict(mode="ids", ids=["2603.00001"], start_id=None, end_id=None),
                c,
                policy=POLICY,
                resume=False,
                reference_dates_config=dict(cache_dir=c / "inner_cache"),
            )

    def test_t2_m1_all_discovery_fail(self, tmp_path: Path) -> None:
        """[T2-05][STABLE] Permanent OAI failure across all IDs marks run failed and papers empty."""
        c = tmp_path / "c"
        with patch.object(OaiClient, "_request", side_effect=RuntimeError("OAI down")), patch("time.sleep"):
            res = run_pipeline(dict(mode="ids", ids=["2603.00001"], start_id=None, end_id=None), c, policy=POLICY, resume=False)
        assert res["status"] == "failed"
        manifest = load_manifest(c / "manifest.json")
        assert manifest["papers"] == {}
        assert manifest["discovery"]["scope_complete"] is False

    # --- F-E2E-2 ---

    def test_t2_m3_206_range_mismatch(self, tmp_path: Path) -> None:
        """[T2-06][ADOPTED-M3] Wrong 206 Content-Range offset restarts cleanly from byte 0."""
        full_tar = _make_tar_gz({"main.tex": b"\\documentclass{article}\\begin{document}Clean\\end{document}"})
        split = len(full_tar) // 2
        calls = 0
        seen_hdrs: list[dict] = []

        def fake_get(url, **kwargs):
            nonlocal calls
            calls += 1
            seen_hdrs.append(dict(kwargs.get("headers") or {}))
            if calls == 1:
                return FakeResponse(
                    body=full_tar[:split],
                    status_code=200,
                    headers={"Content-Length": str(len(full_tar)), "ETag": '"e1"', "Accept-Ranges": "bytes"},
                )
            if calls == 2:
                return FakeResponse(body=b"bad", status_code=206, headers={"Content-Range": f"bytes 999-{999+2}/{len(full_tar)}"})
            return FakeResponse(body=full_tar, status_code=200, headers={"Content-Length": str(len(full_tar))})

        vdir = tmp_path / "v1"
        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res = download_version("2603.00006", 1, vdir, policy=dict(POLICY, max_attempts=4))
        assert res["status"] == "success"
        assert calls == 3
        assert "Range" in seen_hdrs[1]
        assert "Range" not in seen_hdrs[2]
        assert "Clean" in (vdir / "main.tex").read_text("utf-8")

    def test_t2_m3_weak_etag_omits_if_range(self, tmp_path: Path) -> None:
        """[T2-07][ADOPTED-M3] Weak ETag W/\"...\" sends Range without If-Range."""
        full_tar = _make_tar_gz({"main.tex": b"\\documentclass{article}\\begin{document}Weak\\end{document}"})
        split = len(full_tar) // 2
        seen_hdrs: list[dict] = []

        def fake_get(url, **kwargs):
            seen_hdrs.append(dict(kwargs.get("headers") or {}))
            if len(seen_hdrs) == 1:
                return FakeResponse(
                    body=full_tar[:split],
                    status_code=200,
                    headers={"Content-Length": str(len(full_tar)), "ETag": 'W/"weak1"', "Accept-Ranges": "bytes"},
                )
            assert "Range" in seen_hdrs[-1]
            assert "If-Range" not in seen_hdrs[-1]
            return FakeResponse(body=full_tar, status_code=200, headers={"Content-Length": str(len(full_tar))})

        vdir = tmp_path / "v1"
        with patch("requests.get", side_effect=fake_get), patch("time.sleep"):
            res = download_version("2603.00007", 1, vdir, policy=dict(POLICY, max_attempts=3))
        assert res["status"] == "success"
        assert len(seen_hdrs) == 2

    def test_t2_m3_empty_headers_in_mock(self, tmp_path: Path) -> None:
        """[T2-08][ADOPTED-M3] Missing Content-Type header in mock Response does not crash."""
        gz = gzip.compress(b"\\documentclass{article}\\begin{document}NoHdr\\end{document}")
        vdir = tmp_path / "v1"
        with patch("requests.get", return_value=FakeResponse(body=gz, status_code=200, headers={})), patch("time.sleep"):
            res = download_version("2603.00008", 1, vdir, policy=POLICY)
        assert res["status"] == "success"

    def test_t2_m3_s2_batch_over_1000_get(self, tmp_path: Path) -> None:
        """[T2-09][ADOPTED-M3] >=1000 refs in POST /paper/batch falls back to paginated GET."""
        big_refs = [
            {
                "paperId": f"p-{i}",
                "title": f"Ref {i}",
                "authors": [{"name": "A. Author"}],
                "externalIds": {"ArXiv": f"2501.{i+1:05d}"} if i == 1004 else {},
                "publicationDate": "2025-01-01",
            }
            for i in range(1000)
        ]
        all_get_pages = [
            [{"citedPaper": r} for r in big_refs],
            [
                {
                    "citedPaper": {
                        "paperId": f"p-{i}",
                        "title": f"Ref {i}",
                        "authors": [{"name": "A. Author"}],
                        "externalIds": {"ArXiv": f"2501.{i+1:05d}"} if i == 1004 else {},
                        "publicationDate": "2025-01-01",
                    }
                }
                for i in range(1000, 1005)
            ],
        ]

        def fake_post(url, **kwargs):
            return FakeResponse(payload=[{"paperId": "s2-main", "externalIds": {"ArXiv": "2603.00009"}, "references": big_refs}])

        net = _mock_m1_network()

        def fake_get(url, **kwargs):
            if "semanticscholar" in url:
                offset = (kwargs.get("params") or {}).get("offset", 0)
                if offset == 0:
                    return FakeResponse(payload={"offset": 0, "next": 1000, "data": all_get_pages[0]})
                return FakeResponse(payload={"offset": 1000, "data": all_get_pages[1]})
            return net(url, **kwargs)

        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=fake_get), patch("requests.post", side_effect=fake_post), patch("time.sleep"):
            res = run_pipeline(dict(mode="ids", ids=["2603.00009"], start_id=None, end_id=None), corpus, policy=POLICY, resume=False)
        assert res["status"] == "success"
        saved = json.loads((corpus / "2603-00009" / "references_all.json").read_text("utf-8"))
        assert len(saved) >= 1005

    def test_t2_m3_disk_space_guard_stops(self, tmp_path: Path) -> None:
        """[T2-10][ADOPTED-M3] Low free disk space triggers disk guard and stops before next paper."""
        corpus = tmp_path / "c"
        Usage = type("Usage", (), {"total": 10**10, "used": 10**10 - 1024, "free": 1024})
        with (
            patch("requests.get", side_effect=_mock_m1_network()),
            patch("time.sleep"),
            patch("shutil.disk_usage", return_value=Usage()),
        ):
            res = run_pipeline(
                dict(mode="ids", ids=["2603.00010", "2603.00011"], start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=False,
            )
        assert res["status"] != "success"

    # --- F-E2E-3 ---

    def test_t2_p_trav(self, tmp_path: Path) -> None:
        """[T2-11][STABLE] prepare_corpus rejects archive path traversal and symlinks in audit."""
        b1 = tmp_path / "b1"
        _make_m1_backup(b1, "r1", {"2606.10001": {"versions": [1]}}, extra_entries={"../evil.tex": b"bad"})
        p1 = tmp_path / "p1"
        s1 = prepare_corpus(b1, p1)
        assert s1["status"] != "ready"
        a1 = (p1 / "backup_audit.jsonl").read_text("utf-8")
        assert "BACKUP_INVALID" in a1 and "Unsafe archive path" in a1

        b2 = tmp_path / "b2"
        folder = _make_m1_backup(b2, "r2", {"2606.10001": {"versions": [1]}})
        zpath = folder / "corpus.zip"
        with zipfile.ZipFile(zpath, "a") as zf:
            zi = zipfile.ZipInfo("2606-10001/sources/v1/sym.tex")
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, "target")
        rec = json.loads((folder / "backup_receipt.json").read_text("utf-8"))
        rec["archives"]["corpus"]["bytes"] = zpath.stat().st_size
        rec["archives"]["corpus"]["sha256"] = _sha256(zpath.read_bytes())
        (folder / "backup_receipt.json").write_text(json.dumps(rec), encoding="utf-8")
        p2 = tmp_path / "p2"
        s2 = prepare_corpus(b2, p2)
        assert s2["status"] != "ready"
        a2 = (p2 / "backup_audit.jsonl").read_text("utf-8")
        assert "BACKUP_INVALID" in a2 and "link" in a2

    def test_t2_p_conf(self, tmp_path: Path) -> None:
        """[T2-12][STABLE] Conflicting files_sha256 across backups blocks version with SOURCE_CONFLICT."""
        broot = tmp_path / "b"
        _make_m1_backup(broot, "r1", {"2606.10001": {"versions": [1], "sources": {1: {"main.tex": b"A"}}}}, run_id="r1")
        _make_m1_backup(broot, "r2", {"2606.10001": {"versions": [1], "sources": {1: {"main.tex": b"B"}}}}, run_id="r2")
        out = tmp_path / "p"
        s = prepare_corpus(broot, out)
        assert s["status"] == "partial"
        assert s["versions_blocked"] >= 1
        assert "SOURCE_CONFLICT" in (out / "blocked_versions.csv").read_text("utf-8")

    def test_t2_p_crc(self, tmp_path: Path) -> None:
        """[T2-13][STABLE] Corrupt corpus.zip fails SHA verification and logs BACKUP_INVALID."""
        broot = tmp_path / "b"
        folder = _make_m1_backup(broot, "r1", {"2606.10001": {"versions": [1]}})
        with (folder / "corpus.zip").open("ab") as fh:
            fh.write(b"corrupt")
        out = tmp_path / "p"
        s = prepare_corpus(broot, out)
        assert s["status"] != "ready"
        assert "BACKUP_INVALID" in (out / "backup_audit.jsonl").read_text("utf-8")

    def test_t2_p_ovlp(self, tmp_path: Path) -> None:
        """[T2-14][STABLE] Rejects output inside or equal to source."""
        broot = tmp_path / "b"
        _make_m1_backup(broot, "r1", {"2606.10001": {"versions": [1]}})
        with pytest.raises(ValueError, match="separate"):
            prepare_corpus(broot, broot / "sub")

    def test_t2_p_empty(self, tmp_path: Path) -> None:
        """[T2-15][STABLE] Rejects empty folder with no backup_receipt.json."""
        empty = tmp_path / "empty"
        empty.mkdir()
        with pytest.raises(ValueError, match="No backup_receipt.json"):
            prepare_corpus(empty, tmp_path / "p")

    # --- F-E2E-4 ---

    def test_t2_gather_rel_physics_missing(self, tmp_path: Path) -> None:
        """[T2-16][ADOPTED-M2] \\input{./physics} missing on disk is flagged in missing_files."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "main.tex").write_text("\\documentclass{article}\\begin{document}\\input{./physics}\\end{document}", encoding="utf-8")
        res = m2_gather.flatten(vdir)
        assert any("physics" in m for m in res.missing_files)

    def test_t2_gather_resource_suffix_ok(self, tmp_path: Path) -> None:
        """[T2-17][ADOPTED-M2] Missing preamble \\input{./macros}, fig1.tikz, and pdf_tex are non-blocking."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00017",
            {
                1: {
                    "main.tex": (
                        "\\documentclass{article}\\input{./macros}"
                        "\\begin{document}Hi \\input{fig1.tikz}\\input{d.pdf_tex}\\end{document}"
                    )
                }
            },
        )
        res = m2_gather.flatten(pdir / "v1")
        assert res.missing_files == []
        assert any("macros" in d for d in res.diagnostics)
        proc = run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        assert proc["export_ready"] is True

    def test_t2_gather_nested_conds(self, tmp_path: Path) -> None:
        """[T2-18][ADOPTED-M2] Nested \\iftrue/\\iffalse and \\ifthenelse evaluate properly."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "main.tex").write_text(
            "\\documentclass{article}\\begin{document}\n"
            "\\iftrue \\iffalse DropInner \\fi KeepOuter \\fi\n"
            "\\ifthenelse{\\boolean{flag}}{AltA}{AltB}\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        res = m2_gather.flatten(vdir)
        assert "KeepOuter" in res.text
        assert "DropInner" not in res.text

    def test_t2_gather_cyclic_and_no_tex(self, tmp_path: Path) -> None:
        """[T2-19][STABLE] Cyclic includes recorded; non-TeX directory yields root=None."""
        v1 = tmp_path / "v1"
        v1.mkdir()
        (v1 / "a.tex").write_text("\\documentclass{article}\\begin{document}\\input{b}\\end{document}", encoding="utf-8")
        (v1 / "b.tex").write_text("\\input{a}", encoding="utf-8")
        res = m2_gather.flatten(v1)
        assert res.cyclic_includes

        v2 = tmp_path / "v2"
        v2.mkdir()
        (v2 / "fig.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        assert m2_gather.flatten(v2).root is None

    def test_t2_gather_non_utf8_cp1252(self, tmp_path: Path) -> None:
        """[T2-20][STABLE] Decodes CP1252/Latin-1 bytes cleanly and records non_utf8_files."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "main.tex").write_bytes(
            "\\documentclass{article}\\begin{document}Café – test.\\end{document}".encode("cp1252")
        )
        res = m2_gather.flatten(vdir)
        assert "Café" in res.text
        assert "main.tex" in res.non_utf8_files

    # --- F-E2E-5 ---

    def test_t2_norm_alignat_star_nested(self) -> None:
        """[T2-21][ADOPTED-M2] alignat*{2} with nested braces preserves {2} in alignedat."""
        src = r"\begin{alignat*}{2} a &= \frac{1}{2} & b &= 3 \end{alignat*}"
        out = m2_normalize.normalize_math(src)
        assert r"\begin{equation}\begin{alignedat}{2}" in out

    def test_t2_norm_ctrl_word_digit_letter(self) -> None:
        """[T2-22][ADOPTED-M2] Control word spacing before letter vs digit stays valid."""
        out1 = m2_normalize.clean(r"\alpha\hspace{1em}x")
        out2 = m2_normalize.clean(r"\alpha\hspace{1em}1")
        assert r"\alpha x" in out1
        assert r"\alphax" not in out1
        assert r"\alpha" in out2 and "1" in out2

    def test_t2_norm_label_only_dropped(self, tmp_path: Path) -> None:
        """[T2-23][STABLE] Sentence with only \\label and \\vspace is dropped after cleanup."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00023b",
            {1: {"main.tex": "\\documentclass{article}\\begin{document}\\label{x}\\vspace{1mm}\n\nReal sentence.\\end{document}"}},
        )
        run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        elems = [json.loads(l) for l in (tmp_path / "o" / "2603-00023b" / "elements.jsonl").read_text("utf-8").splitlines()]
        sentences = [e["content"] for e in elems if e["kind"] == "sentence"]
        assert sentences == ["Real sentence."]

    def test_t2_store_repeated_same_version(self) -> None:
        """[T2-24][STABLE] Identical sentences inside same version get distinct ordinal IDs."""
        tree = m2_hierarchy.build_tree("\\begin{document}See text. See text.\\end{document}", m2_normalize.split_sentences)
        store = PublicationStore("2603.00024")
        store.add_version(1, tree)
        matched = [e for e in store.elements.values() if e.content == "See text."]
        assert len(matched) == 2
        assert matched[0].element_id != matched[1].element_id

    def test_t2_norm_unmatched_math_diag(self, tmp_path: Path) -> None:
        """[T2-25][STABLE] Unclosed macro math opener marks version partial and export_ready=False."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00025",
            {
                1: {
                    "main.tex": (
                        "\\documentclass{article}\n"
                        "\\newcommand{\\beq}{\\begin{equation}}\n"
                        "\\newcommand{\\eeq}{\\end{equation}}\n"
                        "\\begin{document}Broken \\beq math.\\end{document}"
                    )
                }
            },
        )
        res = run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        assert res["export_ready"] is False
        assert res["versions_partial"] == 1

    # --- F-E2E-6 ---

    def test_t2_bib_href_empty_and_nested(self) -> None:
        """[T2-26][ADOPTED-M2] Empty \\href{url}{} falls back to URL; nested braces & $ cleaned."""
        assert m2_bib.latex_to_text(r"\href{https://arxiv.org/abs/2401.00001}{}") == "https://arxiv.org/abs/2401.00001"
        assert m2_bib.latex_to_text(r"\href{https://x.org}{Title {A}}") == "Title A"
        assert m2_bib.latex_to_text(r"Cost \$5 and stray $ sign") == "Cost $5 and stray sign"
        assert m2_bib.latex_to_text(r"Spin $S=1/2$") == "Spin $S=1/2$"

    def test_t2_bib_biblatex_verb_doi(self, tmp_path: Path) -> None:
        """[T2-27][ADOPTED-M2] BibLaTeX \\entry with \\verb{doi} and no author parses cleanly."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "main.bbl").write_text(
            "\\entry{k2}{misc}{}\n"
            "  \\field{title}{No Author Work}\n"
            "  \\verb{doi}\n  \\verb 10.1234/noauth\n  \\endverb\n"
            "\\endentry\n",
            encoding="utf-8",
        )
        entries = m2_bib.extract(vdir, "\\documentclass{article}\\begin{document}\\cite{k2}\\end{document}")
        assert len(entries) == 1
        assert entries[0].doi == "10.1234/noauth"
        assert entries[0].authors == []

    def test_t2_bib_xdata_vs_crossref(self, tmp_path: Path) -> None:
        """[T2-28][ADOPTED-M2] xdata inherits full template while crossref isolates title/doi."""
        vdir = tmp_path / "v1"
        vdir.mkdir()
        (vdir / "refs.bib").write_text(
            "@xdata{xd1, journal={XData Journal}, year={2022}}\n"
            "@proceedings{p1, title={Proc Title}, doi={10.1/p}, year={2021}, booktitle={Proc Book}}\n"
            "@article{a1, title={Article One}, author={A. One}, xdata={xd1}}\n"
            "@inproceedings{c1, author={C. One}, crossref={p1}}\n",
            encoding="utf-8",
        )
        entries = {
            e.citation_key: e
            for e in m2_bib.extract(vdir, "\\documentclass{article}\\begin{document}\\cite{a1,c1}\\bibliography{refs}\\end{document}")
        }
        assert entries["a1"].journal == "XData Journal" and entries["a1"].year == 2022
        assert entries["c1"].title is None and entries["c1"].doi is None

    def test_t2_bib_multiline_and_dup_field(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        """[T2-29][ADOPTED-M2] Recovers multiline @article header and logs duplicate_field_conflict."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00029",
            {
                1: {
                    "main.tex": "\\documentclass{article}\\begin{document}\\cite{k1}\\bibliography{r}\\end{document}",
                    "r.bib": "@article\n{k1,\n title={First},\n title={Second},\n author={Doe, J.},\n year={2024}\n}\n",
                }
            },
        )
        with caplog.at_level(logging.WARNING):
            proc = run_m2.process_paper(str(pdir), str(tmp_path / "o"))
        assert proc["export_ready"] is True
        bibs = [json.loads(l) for l in (tmp_path / "o" / "2603-00029" / "bibtex.jsonl").read_text("utf-8").splitlines()]
        assert len(bibs) == 1
        assert bibs[0]["citation_key"] == "k1"
        assert bibs[0]["title"] in {"First", "Second"}
        assert bibs[0]["year"] == 2024
        stats = json.loads((tmp_path / "o" / "2603-00029" / "stats.json").read_text("utf-8"))
        gather_diags = [d for v in (stats.get("gather") or {}).values() for d in v.get("diagnostics", [])]
        assert (
            "duplicate_field_conflict" in caplog.text
            or bool(stats.get("bibtex_conflicts"))
            or any("duplicate_field_conflict" in str(d) for d in gather_diags)
        )

    def test_t2_bib_biber_exact_vs_bibtex_cf(self, tmp_path: Path) -> None:
        """[T2-30][STABLE] Biber enforces exact key case while BibTeX resolves unique casefold."""
        v1 = tmp_path / "biber"
        v1.mkdir()
        (v1 / "r.bib").write_text("@article{mykey, title={T}, author={A. B}, year={2020}}\n", encoding="utf-8")
        biber_tex = "\\documentclass{article}\\usepackage[backend=biber]{biblatex}\\addbibresource{r.bib}\\begin{document}\\cite{MyKey}\\end{document}"
        assert m2_bib.extract(v1, biber_tex) == []

        v2 = tmp_path / "bibtex"
        v2.mkdir()
        (v2 / "r.bib").write_text("@article{mykey, title={T}, author={A. B}, year={2020}}\n", encoding="utf-8")
        bibtex_tex = "\\documentclass{article}\\bibliographystyle{plain}\\begin{document}\\cite{MyKey}\\bibliography{r}\\end{document}"
        assert len(m2_bib.extract(v2, bibtex_tex)) == 1

    # --- F-E2E-7 ---

    def test_t2_run_m2_neg_workers_rejected(self, tmp_path: Path) -> None:
        """[T2-31][ADOPTED-M2] Negative --workers is rejected cleanly at argument/run validation."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00031b", {1: {"main.tex": "\\documentclass{article}\\begin{document}Hi.\\end{document}"}})
        with pytest.raises((SystemExit, ValueError)):
            args = run_m2.build_argument_parser().parse_args(
                ["--input", str(raw), "--output", str(tmp_path / "o"), "--workers", "-1"]
            )
            run_m2.run(args)

    def test_t2_run_m2_empty_handoff_parquet(self, tmp_path: Path) -> None:
        """[T2-32][STABLE] All-partial corpus writes 5 empty Parquet tables with exact schemas."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00032b", {1: {"main.tex": "\\documentclass{article}\\begin{document}Missing \\cite{none}.\\end{document}"}})
        out = tmp_path / "o"
        args = run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--parquet"])
        assert run_m2.run(args) == 0
        manifest = json.loads((out / "tables" / "manifest.json").read_text("utf-8"))
        assert manifest["publications_included"] == 0
        assert all(pq.read_table(out / "tables" / t / "part-00000.parquet").num_rows == 0 for t in manifest["rows"])

    def test_t2_run_m2_archive_inside_out_err(self, tmp_path: Path) -> None:
        """[T2-33][STABLE] Rejects --archive path inside --output directory."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00033b", {1: {"main.tex": "\\documentclass{article}\\begin{document}Hi.\\end{document}"}})
        out = tmp_path / "o"
        args = run_m2.build_argument_parser().parse_args(
            ["--input", str(raw), "--output", str(out), "--workers", "1", "--archive", str(out / "bad.tar.gz")]
        )
        with pytest.raises(ValueError, match="outside the output directory"):
            run_m2.run(args)

    def test_t2_export_log_missing_corrupt(self, tmp_path: Path) -> None:
        """[T2-34][STABLE] export_log emits WARNING and N/A on missing/corrupt files without raising."""
        out = tmp_path / "o"
        out.mkdir()
        (out / "m2_stats.json").write_text("{broken", encoding="utf-8")
        (out / "paper_stats.jsonl").write_text("not-json\n", encoding="utf-8")
        txt = m2_export_log.generate_txt_report(out)
        assert "WARNING:" in txt
        assert "N/A" in txt

    def test_t2_salvage_tampered_oversized(self, tmp_path: Path) -> None:
        """[T2-35][STABLE] Salvage rejects tampered SHA-256 and oversized Content-Length."""
        raw = tmp_path / "raw"
        tex = b"\\documentclass{article}\\begin{document}Hi.\\end{document}"
        pdir = raw / "2603-00035"
        (pdir / "sources" / "v1").mkdir(parents=True)
        (pdir / "sources" / "v1" / "main.tex").write_bytes(tex)
        (pdir / "metadata.json").write_text(json.dumps({"arxiv_id": "2603.00035", "versions": [{"version": "v1"}]}), encoding="utf-8")
        (pdir / "sources" / ".v1.receipt.json").write_text(
            json.dumps({"schema_version": "3.0", "files_sha256": {"main.tex": _sha256(tex)}, "result": {"status": "success"}}),
            encoding="utf-8",
        )
        bad_tar = _make_tar_gz({"main.tex": b"TAMPERED"})
        with patch("urllib.request.urlopen", return_value=FakeUrlOpenResp(bad_tar, {"Content-Length": str(len(bad_tar))})), patch("time.sleep"):
            r_bad = m2_salvage.fetch_version_archive("2603.00035", 1, raw, tmp_path / "c1")
        assert r_bad["status"] == "verification_failed"
        with patch("urllib.request.urlopen", return_value=FakeUrlOpenResp(b"x", {"Content-Length": str(200 * 1024 * 1024)})), patch("time.sleep"):
            r_big = m2_salvage.fetch_version_archive("2603.00035", 1, raw, tmp_path / "c2")
        assert r_big["status"] == "archive_too_large"
        assert (pdir / "sources" / "v1" / "main.tex").read_bytes() == tex

    # --- F-E2E-8 ---

    def test_t2_matching_norm_arxiv_variants(self) -> None:
        """[T2-36][STABLE] normalize_arxiv_id normalizes /html/, doi.org, and rejects evil host."""
        assert normalize_arxiv_id("https://arxiv.org/html/2401.00001v2.html") == "2401.00001"
        assert normalize_arxiv_id("https://doi.org/10.48550/arXiv.2401.00001") == "2401.00001"
        with pytest.raises(ValueError):
            normalize_arxiv_id("https://evil.example.com/2401.00001")

    def test_t2_matching_ready_empty_with_refs(self, tmp_path: Path) -> None:
        """[T2-37][STABLE] READY_EMPTY with non-empty references is rejected by exchange pack."""
        cases = make_development_cases()
        readiness = {
            "2606.10001": "READY_EMPTY",
            "2606.10002": "READY_EMPTY",
            "2606.10004": "READY",
            "2606.10005": "READY",
        }
        tables = {k: [r for r in v if r["arxiv_id"] in readiness] for k, v in cases["tables"].items()}
        with pytest.raises(ValueError, match="READY_EMPTY cannot contain candidates"):
            write_exchange_pack(tmp_path / "bad_pk", tables, readiness=readiness, synthetic=True, provenance={"kind": "bad"})

    def test_t2_matching_single_class_rejected(self, tmp_path: Path) -> None:
        """[T2-38][STABLE] Train partition with only one class raises ValueError."""
        pack_dir, sel_dir, labels_path, _ = _build_m3_fixtures(tmp_path)
        rows = [json.loads(l) for l in labels_path.read_text("utf-8").splitlines()]
        for r in rows:
            if r["arxiv_id"] == "2606.10001":
                r["status"] = "NO_MATCH"
                r["groundtruth_arxiv_id"] = None
        labels_path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        cfg = RunConfig(
            matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
            model=ModelConfig(kind="logistic_regression", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
            allow_pilot=True,
            feature_version="v2",
        )
        with pytest.raises(ValueError, match="only one class"):
            run_matching(pack_dir, sel_dir, labels_path, tmp_path / "m", cfg)

    def test_t2_matching_prod_blocks_synthetic(self, tmp_path: Path) -> None:
        """[T2-39][STABLE] allow_pilot=False rejects synthetic exchange pack."""
        pack_dir, sel_dir, labels_path, _ = _build_m3_fixtures(tmp_path)
        cfg = RunConfig(
            matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
            model=ModelConfig(kind="logistic_regression", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
            allow_pilot=False,
            feature_version="v2",
        )
        with pytest.raises(ValueError, match="synthetic exchange pack"):
            run_matching(pack_dir, sel_dir, labels_path, tmp_path / "m", cfg, allow_pilot=False)

    def test_t2_stage_sub_rejects_cand_gap_dup(self, tmp_path: Path) -> None:
        """[T2-40][STABLE] Duplicate cand_1==cand_2 or candidate gap is rejected."""
        with pytest.raises(ValueError):
            validate_records(
                "predictions",
                [
                    {
                        "arxiv_id": "2606.10001",
                        "citation_key": "k1",
                        "partition": "test",
                        "groundtruth_arxiv_id": None,
                        "cand_1": "2501.00001",
                        "cand_2": "2501.00001",
                        "cand_3": None,
                        "cand_4": None,
                        "cand_5": None,
                    }
                ],
            )
        with pytest.raises(ValueError):
            validate_records(
                "predictions",
                [
                    {
                        "arxiv_id": "2606.10001",
                        "citation_key": "k1",
                        "partition": "test",
                        "groundtruth_arxiv_id": None,
                        "cand_1": None,
                        "cand_2": "2501.00001",
                        "cand_3": None,
                        "cand_4": None,
                        "cand_5": None,
                    }
                ],
            )

    # --- F-E2E-9 ---

    def test_t2_e2e_m2_working_vs_handoff(self, tmp_path: Path) -> None:
        """[T2-41][STABLE] handoff excludes partial papers while working includes all _SUCCESS."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00041b", {1: {"main.tex": "\\documentclass{article}\\begin{document}Clean.\\end{document}"}})
        _make_m2_paper(raw, "2603-00042b", {1: {"main.tex": "\\documentclass{article}\\begin{document}Bad \\cite{missing}.\\end{document}"}})
        out = tmp_path / "o"
        run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1"]))
        h_dir = run_m2.export_parquet_tables(out, destination=tmp_path / "th", export_mode="handoff", run_id="run-handoff")
        w_dir = run_m2.export_parquet_tables(out, destination=tmp_path / "tw", export_mode="working", run_id="run-working")
        hm = json.loads((h_dir / "manifest.json").read_text("utf-8"))
        wm = json.loads((w_dir / "manifest.json").read_text("utf-8"))
        assert (hm["publications_included"], len(hm["excluded_publications"])) == (1, 1)
        assert wm["publications_included"] == 2

    def test_t2_e2e_reprocess_limit_conflict(self, tmp_path: Path) -> None:
        """[T2-42][STABLE] --limit with excluded --reprocess-papers raises ValueError."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00001", {1: {"main.tex": "\\documentclass{article}\\begin{document}A.\\end{document}"}})
        _make_m2_paper(raw, "2603-00002", {1: {"main.tex": "\\documentclass{article}\\begin{document}B.\\end{document}"}})
        args = run_m2.build_argument_parser().parse_args(
            ["--input", str(raw), "--output", str(tmp_path / "o"), "--workers", "1", "--limit", "1", "--reprocess-papers", "2603-00002"]
        )
        with pytest.raises(ValueError, match="excluded by --limit"):
            run_m2.run(args)

    def test_t2_e2e_validator_m2_existing_out(self, tmp_path: Path) -> None:
        """[T2-43][STABLE] validate_m2_notebook.py rejects an already-existing --output directory."""
        existing = tmp_path / "ex"
        existing.mkdir()
        proc = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_m2_notebook.py"), "--raw", str(tmp_path), "--output", str(existing)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert proc.returncode != 0
        assert "new output directory" in (proc.stderr + proc.stdout)

    def test_t2_e2e_corrupt_paired_manifest(self, tmp_path: Path) -> None:
        """[T2-44][STABLE] preparation.json without manifest.json raises ValueError in export."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00044b", {1: {"main.tex": "\\documentclass{article}\\begin{document}A.\\end{document}"}})
        out = tmp_path / "o"
        run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1"]))
        (raw / "preparation.json").write_text(json.dumps({"run_id": "x", "snapshot_id": "s"}), encoding="utf-8")
        with pytest.raises(ValueError, match="requires both preparation.json and manifest.json"):
            run_m2.export_parquet_tables(out, input_root=raw)

    def test_t2_win_path(self, tmp_path: Path) -> None:
        """[T2-45][STABLE] Deep _m1src/<64-hex>.tex & staging paths under tmp_path stay < 260 chars."""
        broot = tmp_path / "b"
        _make_m1_backup(
            broot,
            "r1",
            {
                "2606.10045": {
                    "versions": [1],
                    "sources": {1: {"con.tex": b"\\documentclass{article}\\begin{document}C\\end{document}"}},
                }
            },
        )
        prep = tmp_path / "p"
        prepare_corpus(broot, prep)
        mapped = list((prep / "2606-10045" / "sources" / "v1" / "_m1src").glob("*.tex"))
        assert len(mapped) == 1
        assert len(str(mapped[0])) < 260
        # Verify nested prepare_corpus staging path (<prep>/.prepare-work-<32>/version-<32>/prepared/_m1src/<64>.tex)
        assert len(str(prep)) + 173 < 260


# ===========================================================================
# TIER 3: CROSS-FEATURE PAIRWISE COMBINATIONS (12 CASES, T3-01..T3-12)
# ===========================================================================


class TestTier3Pairwise:
    """Tier 3: Pairwise feature-area interactions."""

    def test_t3_m1_range_plus_s2_batch_overlap(self, tmp_path: Path) -> None:
        """[T3-01][ADOPTED-M3] F-E2E-1 x F-E2E-2: 206 Range resume + S2 POST /paper/batch + ReferenceDates."""
        snap = tmp_path / "snap.jsonl"
        snap.write_text(
            json.dumps({"id": "1706.03762", "versions": [{"version": "v1", "created": "Mon, 12 Jun 2017 23:59:59 -0200"}]}) + "\n",
            encoding="utf-8",
        )
        full_tar = _make_tar_gz({"main.tex": b"\\documentclass{article}\\begin{document}Range+Batch\\end{document}"})
        split = len(full_tar) // 2
        src_calls = 0

        def fake_get(url, **kwargs):
            nonlocal src_calls
            if "oaipmh" in url:
                ident = kwargs["params"]["identifier"].split(":", 2)[-1]
                return FakeResponse(body=_make_oai_raw(ident, versions=1))
            if "export.arxiv.org/src/" in url:
                src_calls += 1
                if src_calls == 1:
                    return FakeResponse(
                        body=full_tar[:split],
                        status_code=200,
                        headers={"Content-Length": str(len(full_tar)), "ETag": '"e1"', "Accept-Ranges": "bytes"},
                    )
                return FakeResponse(
                    body=full_tar[split:],
                    status_code=206,
                    headers={"Content-Length": str(len(full_tar) - split), "Content-Range": f"bytes {split}-{len(full_tar)-1}/{len(full_tar)}"},
                )
            return FakeResponse(payload={"offset": 0, "data": []})

        def fake_post(url, **kwargs):
            return FakeResponse(
                payload=[
                    {
                        "paperId": "s2-m",
                        "externalIds": {"ArXiv": "2603.00051"},
                        "references": [
                            {
                                "paperId": "s2-r",
                                "title": "Attention",
                                "authors": [{"name": "A. Vaswani"}],
                                "externalIds": {"ArXiv": "1706.03762"},
                                "publicationDate": "2017-06-12",
                            }
                        ],
                    }
                ]
            )

        corpus = tmp_path / "c"
        date_cfg = dict(use_kaggle=True, index_store=tmp_path / "ix", local_dir=tmp_path / "wk", snapshot=snap, cache_dir=tmp_path / "dc")
        with patch("requests.get", side_effect=fake_get), patch("requests.post", side_effect=fake_post), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=["2603.00051"], start_id=None, end_id=None),
                corpus,
                policy=dict(POLICY, max_attempts=3),
                resume=False,
                reference_dates_config=date_cfg,
            )
        assert res["status"] == "success"
        assert src_calls == 2
        assert (corpus / "2603-00051" / "sources" / "v1" / "main.tex").is_file()
        assert json.loads((corpus / "2603-00051" / "references_all.json").read_text("utf-8"))

    def test_t3_p_res(self, tmp_path: Path) -> None:
        """[T3-02][STABLE] F-E2E-1 x F-E2E-3: M1 crawler -> backup_run -> prepare_corpus with reserved/case names."""
        tar_bytes = _make_tar_gz(
            {
                "aux.tex": b"\\def\\a{1}",
                "Main.tex": b"\\documentclass{article}\\begin{document}Upper\\end{document}",
                "main.tex": b"\\documentclass{article}\\begin{document}Lower\\end{document}",
            }
        )
        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=_mock_m1_network(source_bytes_by_id={"2603.00052": tar_bytes})), patch("time.sleep"):
            res = run_pipeline(dict(mode="ids", ids=["2603.00052"], start_id=None, end_id=None), corpus, policy=POLICY, resume=False)
        assert res["status"] == "success"
        manifest = load_manifest(corpus / "manifest.json")
        rep = tmp_path / "rep"
        rep.mkdir()
        (rep / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (rep / "run_summary.json").write_text(json.dumps(res), encoding="utf-8")
        backup_run(corpus, rep, tmp_path / "b", run_id=res["run_id"], work_dir=tmp_path / "bw")
        prep = tmp_path / "p"
        summary = prepare_corpus(tmp_path / "b", prep)
        assert summary["status"] == "ready"
        inv = source_paths.source_inventory(prep / "2603-00052" / "sources" / "v1")
        assert set(inv) == {"aux.tex", "Main.tex", "main.tex"}

    def test_t3_sr_prep(self, tmp_path: Path) -> None:
        """[T3-03][ADOPTED-M3] F-E2E-2 x F-E2E-3: STOP_RANGE partial M1 backup restores cleanly in prepare_corpus."""
        corpus = tmp_path / "c"
        net = _mock_m1_network()

        def stop_on_one(url, **kwargs):
            resp = net(url, **kwargs)
            if "2603.00053" in url and "/src/" in url:
                (corpus / "STOP_RANGE").write_text("halt\n", encoding="utf-8")
            return resp

        with patch("requests.get", side_effect=stop_on_one), patch("time.sleep"):
            res = run_pipeline(
                dict(mode="ids", ids=["2603.00053", "2603.00054"], start_id=None, end_id=None),
                corpus,
                policy=POLICY,
                resume=False,
            )
        manifest = load_manifest(corpus / "manifest.json")
        rep = tmp_path / "rep"
        rep.mkdir()
        (rep / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (rep / "run_summary.json").write_text(json.dumps(res), encoding="utf-8")
        backup_run(corpus, rep, tmp_path / "b", run_id=res["run_id"], work_dir=tmp_path / "bw")
        summary = prepare_corpus(tmp_path / "b", tmp_path / "p")
        assert summary["versions_ready_tex"] >= 1

    def test_t3_p_hint(self, tmp_path: Path) -> None:
        """[T3-04][ADOPTED-M2] F-E2E-3 x F-E2E-4: m2-input-1.0 title_hint + bare \\input{physics} -> export_ready."""
        _make_m1_backup(
            tmp_path / "b",
            "r1",
            {
                "2603.00055": {
                    "title": "Matched Main Paper",
                    "versions": [1],
                    "sources": {
                        1: {
                            "draft.tex": b"\\documentclass{article}\\title{Other}\\begin{document}Other.\\end{document}",
                            "paper.tex": b"\\documentclass{article}\\title{Matched Main Paper}\\input{physics}\\begin{document}\\section{S}Good.\\end{document}",
                        }
                    },
                }
            },
        )
        prep = tmp_path / "p"
        prepare_corpus(tmp_path / "b", prep)
        out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(prep), "--output", str(out), "--workers", "1"])) == 0
        stats = json.loads((out / "2603-00055" / "stats.json").read_text("utf-8"))
        assert stats["export_ready"] is True
        assert stats["gather"]["v1"]["root"] == "paper.tex"

    def test_t3_gather_ifnum_verb_alignat(self, tmp_path: Path) -> None:
        """[T3-05][ADOPTED-M2] F-E2E-4 x F-E2E-5: \\ifnum + verbatim protection feeds alignat & spacing norm."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00056",
            {
                1: {
                    "main.tex": (
                        "\\documentclass{article}\\begin{document}\n"
                        "\\ifnum 2>1 \\begin{alignat}{2} a &= b & c &= d \\end{alignat} \\fi\n"
                        "Text \\alpha\\hspace{1em}x.\n"
                        "\\begin{verbatim}\\end{alignat}\\end{verbatim}\n"
                        "\\end{document}\n"
                    )
                }
            },
        )
        out = tmp_path / "o"
        run_m2.process_paper(str(pdir), str(out))
        elems = [json.loads(l) for l in (out / "2603-00056" / "elements.jsonl").read_text("utf-8").splitlines()]
        assert any(e["kind"] == "formula" and "\\begin{alignedat}{2}" in e["content"] for e in elems)
        assert any(e["kind"] == "sentence" and "\\alpha x" in e["content"] for e in elems)

    def test_t3_mv_cite_rename_href_biblatex(self, tmp_path: Path) -> None:
        """[T3-06][ADOPTED-M2] F-E2E-5 x F-E2E-6: v1 .bib (\\href) + v2 BibLaTeX .bbl rename & dedup."""
        raw = tmp_path / "raw"
        pdir = _make_m2_paper(
            raw,
            "2603-00057",
            {
                1: {
                    "main.tex": "\\documentclass{article}\\begin{document}See \\cite{k_old}.\\bibliography{r}\\end{document}",
                    "r.bib": "@article{k_old, title={\\href{https://x.org}{True Unified Title}}, author={Doe, Jane}, doi={10.1000/t}, year={2024}}\n",
                },
                2: {
                    "main.tex": "\\documentclass{article}\\begin{document}See \\cite{k_new}.\\end{document}",
                    "main.bbl": (
                        "\\entry{k_new}{article}{}\n"
                        "  \\name{author}{1}{}{{family={Doe},given={Jane}}}{}\n"
                        "  \\field{title}{True Unified Title}\n"
                        "  \\field{year}{2024}\n"
                        "  \\verb{doi}\n  \\verb 10.1000/t\n  \\endverb\n"
                        "\\endentry\n"
                    ),
                },
            },
        )
        out = tmp_path / "o"
        res = run_m2.process_paper(str(pdir), str(out))
        assert res["export_ready"] is True
        bibs = [json.loads(l) for l in (out / "2603-00057" / "bibtex.jsonl").read_text("utf-8").splitlines()]
        assert len(bibs) == 1 and bibs[0]["citation_key"] == "k_new"
        assert bibs[0]["title"] == "True Unified Title"
        elems = [json.loads(l) for l in (out / "2603-00057" / "elements.jsonl").read_text("utf-8").splitlines()]
        assert any("\\cite{k_new}" in e["content"] for e in elems)

    def test_t3_salv_bib(self, tmp_path: Path) -> None:
        """[T3-07][ADOPTED-M2] F-E2E-6 x F-E2E-7: Salvaged BibLaTeX .bbl resolves cite in run_m2 --parquet."""
        tex = b"\\documentclass{article}\\begin{document}Cite \\cite{sal1}.\\end{document}\n"
        _make_m1_backup(
            tmp_path / "b",
            "r1",
            {"2603.00058": {"versions": [1], "sources": {1: {"main.tex": tex}}}},
        )
        raw = tmp_path / "p"
        prepare_corpus(tmp_path / "b", raw)
        bbl = (
            b"\\entry{sal1}{article}{}\n"
            b"  \\field{title}{Salvaged Biber Title}\n"
            b"  \\field{year}{2024}\n"
            b"\\endentry\n"
        )
        tar_bytes = _make_tar_gz({"main.tex": tex, "main.bbl": bbl})
        out = tmp_path / "o"
        run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1"]))
        bundle = tmp_path / "r"
        with patch("urllib.request.urlopen", return_value=FakeUrlOpenResp(tar_bytes, {"Content-Length": str(len(tar_bytes))})), patch("time.sleep"):
            m2_salvage.run_salvage(raw, bundle, cache_dir=tmp_path / "sc", stats_jsonl=out / "paper_stats.jsonl")
        rc = run_m2.run(
            run_m2.build_argument_parser().parse_args(
                ["--input", str(raw), "--output", str(out), "--workers", "1", "--recovery", str(bundle), "--parquet"]
            )
        )
        assert rc == 0
        assert (out / "2603-00058" / "_EXPORT_READY").is_file()
        bib_rows = pq.read_table(out / "tables" / "bibtex" / "part-00000.parquet").to_pylist()
        assert any(r["title"] == "Salvaged Biber Title" for r in bib_rows)

    def test_t3_m2_bib_fixes_feed_matching(self, tmp_path: Path) -> None:
        """[T3-08][ADOPTED-M2+STABLE] F-E2E-6 x F-E2E-8: \\href/crossref/2-block \\newblock feed M3 cascade v3."""
        raw = tmp_path / "raw"
        _make_m2_paper(
            raw,
            "2603-00059",
            {
                1: {
                    "main.tex": (
                        "\\documentclass{article}\\begin{document}"
                        "See \\cite{k1} and \\cite{k2} and \\cite{k3}.\\bibliography{r}"
                        "\\begin{thebibliography}{1}"
                        "\\bibitem{k3} \\newblock A. Smith. Two Block Quantum Match. \\newblock J. Phys. 2024."
                        "\\end{thebibliography}\\end{document}"
                    ),
                    "r.bib": (
                        "@proceedings{conf, title={Proceedings Noise}, doi={10.1/noise}, booktitle={Conf}, year={2024}}\n"
                        "@article{k1, title={\\href{https://x.org}{Href Clean Title}}, author={Ada Lovelace}, year={2024}}\n"
                        "@inproceedings{k2, title={Child Specific Title}, author={Grace Hopper}, crossref={conf}}\n"
                    ),
                }
            },
        )
        m2_out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(m2_out), "--workers", "1", "--parquet"])) == 0
        m1_dir = tmp_path / "m1"
        _make_m1_stub_for_m2(
            m1_dir,
            {
                "2603.00059": {
                    "2401-00001": {"title": "Href Clean Title", "authors": ["Ada Lovelace"], "submission_date": "2024-01-01", "semantic_scholar_id": "s1", "publication_date": "2024-01-01"},
                    "2401-00002": {"title": "Child Specific Title", "authors": ["Grace Hopper"], "submission_date": "2024-02-01", "semantic_scholar_id": "s2", "publication_date": "2024-02-01"},
                    "2401-00003": {"title": "Two Block Quantum Match", "authors": ["A. Smith"], "submission_date": "2024-03-01", "semantic_scholar_id": "s3", "publication_date": "2024-03-01"},
                }
            },
        )
        pack_dir = tmp_path / "pk"
        stage_m1_m2_snapshot(m2_out, m1_dir, pack_dir)
        cfg = MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic")
        bib_rows = pq.read_table(pack_dir / "tables" / "bibtex.parquet").to_pylist()
        ref_rows = pq.read_table(pack_dir / "tables" / "references.parquet").to_pylist()
        clean_refs = [clean_reference(r, version="v2") for r in ref_rows]
        labels = {e["citation_key"]: suggest_label(clean_entry(e, version="v2"), clean_refs, cfg) for e in bib_rows}
        assert labels["k1"]["groundtruth_arxiv_id"] == "2401.00001"
        assert labels["k2"]["groundtruth_arxiv_id"] == "2401.00002"
        assert labels["k3"]["groundtruth_arxiv_id"] == "2401.00003"

    def test_t3_m2_parquet_to_m3_id_canon(self, tmp_path: Path) -> None:
        """[T3-09][STABLE] F-E2E-7 x F-E2E-8: Dash IDs in M2 Parquet canonicalize to dot IDs in M3 pack."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00060", {1: {"main.tex": "\\documentclass{article}\\begin{document}\\section{S}Text.\\end{document}"}})
        m2_out = tmp_path / "o"
        run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(m2_out), "--workers", "1", "--parquet"]))
        m1_dir = tmp_path / "m1"
        _make_m1_stub_for_m2(m1_dir, {"2603.00060": {}})
        pack_dir = tmp_path / "pk"
        pack = stage_m1_m2_snapshot(m2_out, m1_dir, pack_dir)
        assert pack["m1_readiness"] == {"2603.00060": "READY_EMPTY"}
        elems = pq.read_table(pack_dir / "tables" / "elements.parquet").to_pylist()
        assert all(r["arxiv_id"] == "2603.00060" and r["element_id"].startswith("2603.00060#") for r in elems)

    def test_t3_m2_log_and_archive_roundtrip(self, tmp_path: Path) -> None:
        """[T3-10][STABLE] F-E2E-7 x F-E2E-9: --parquet --archive + export_log TXT match manifest rows."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00061", {1: {"main.tex": "\\documentclass{article}\\begin{document}\\section{S}Body.\\end{document}"}})
        out = tmp_path / "o"
        arch = tmp_path / "arch.tar.gz"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--parquet", "--archive", str(arch)])) == 0
        txt = m2_export_log.generate_txt_report(out, dataset_name="Round")
        manifest = json.loads((out / "tables" / "manifest.json").read_text("utf-8"))
        assert f"{manifest['rows']['papers']:,}" in txt
        ext = tmp_path / "ext"
        with tarfile.open(arch, "r:gz") as tf:
            tf.extractall(ext)
        assert any(ext.rglob("manifest.json"))

    def test_t3_matching_hist_gb_to_stage(self, tmp_path: Path) -> None:
        """[T3-11][STABLE] F-E2E-8 x F-E2E-9: hist_gradient + v2 features -> 6-table stage_submission_dataset."""
        pack_dir, sel_dir, labels_path, _ = _build_m3_fixtures(tmp_path)
        m3_out = tmp_path / "m"
        cfg = RunConfig(
            matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
            model=ModelConfig(kind="hist_gradient", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
            random_state=42,
            allow_pilot=True,
            feature_version="v2",
        )
        run_matching(pack_dir, sel_dir, labels_path, m3_out, cfg)
        staged = stage_submission_dataset(
            tmp_path / "st",
            pack_dir,
            m3_out / "predictions" / "predictions.parquet",
            selection_dir=sel_dir,
            labels_path=labels_path,
            allow_pilot=True,
            expected_corpus_scope=4,
            allow_missing_source_tables=False,
        )
        sm = json.loads((staged / "staging_manifest.json").read_text("utf-8"))
        assert sm["acceptance"]["schema_valid"] is True and sm["acceptance"]["foreign_keys_valid"] is True
        assert (staged / "README.md").is_file()

    def test_t3_m2_partial_vs_clean_handoff(self, tmp_path: Path) -> None:
        """[T3-12][ADOPTED-M2] F-E2E-4 x F-E2E-7: Bare \\input{xy} passes handoff while ./missing_sec is excluded."""
        raw = tmp_path / "raw"
        _make_m2_paper(raw, "2603-00062", {1: {"main.tex": "\\documentclass{article}\\input{xy}\\begin{document}Clean.\\end{document}"}})
        _make_m2_paper(raw, "2603-00063", {1: {"main.tex": "\\documentclass{article}\\begin{document}Intro sentence. \\input{./missing_sec}\\end{document}"}})
        out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--parquet"])) == 0
        manifest = json.loads((out / "tables" / "manifest.json").read_text("utf-8"))
        assert manifest["publications_included"] == 1
        assert len(manifest["excluded_publications"]) == 1
        txt = m2_export_log.generate_txt_report(out)
        assert "partial" in txt and "2603-00062" in txt


# ===========================================================================
# TIER 4: REAL-WORLD APPLICATION SCENARIOS (6 CASES, T4-01..T4-06)
# ===========================================================================


class TestTier4Scenarios:
    """Tier 4: Multi-paper/multi-version end-to-end real-world scenarios."""

    def test_t4_mv_e2e(self, tmp_path: Path) -> None:
        """[T4-01][STABLE+ADOPTED-M2+ADOPTED-M3] Multi-version P1/P2/P3 full M1->prep->M2->M3->staging."""
        ids = ["2603.00101", "2603.00102", "2603.00103"]
        p1_v1 = _make_tar_gz(
            {
                "main.tex": (
                    "\\documentclass{article}\\begin{document}"
                    "\\section{Intro}Shared sentence. See \\cite{old_ref}."
                    "\\bibliography{r}\\end{document}"
                ).encode("utf-8"),
                "r.bib": "@article{old_ref, title={\\href{https://x.org}{Alpha Target}}, author={Ada Lovelace}, doi={10.1/a}, year={2024}}\n".encode("utf-8"),
            }
        )
        p1_v2 = _make_tar_gz(
            {
                "main.tex": (
                    "\\documentclass{article}\\begin{document}"
                    "\\section{Intro}Shared sentence. See \\cite{new_ref} and \\cite{neg_ref}."
                    "\\begin{alignat}{2} x &= 1 & y &= 2 \\end{alignat}"
                    "\\bibliography{r}\\end{document}"
                ).encode("utf-8"),
                "r.bib": (
                    "@article{new_ref, title={Alpha Target}, author={Ada Lovelace}, doi={10.1/a}, year={2024}}\n"
                    "@article{neg_ref, title={Unrelated Non Match}, author={Zed Zero}, year={2020}}\n"
                ).encode("utf-8"),
            }
        )
        p1_v3_pdf = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\nstartxref\n0\n%%EOF\n"
        p2_v1 = _make_tar_gz(
            {
                "main.tex": (
                    "\\documentclass{article}\\begin{document}"
                    "\\ifnum 3>1 \\section{S}Beta work \\cite{b1}. \\fi"
                    "\\end{document}"
                ).encode("utf-8"),
                "main.bbl": (
                    "\\entry{b1}{article}{}\n"
                    "  \\name{author}{1}{}{{family={Hopper},given={Grace}}}{}\n"
                    "  \\field{title}{Beta Compiler Study}\n"
                    "  \\field{year}{2023}\n"
                    "\\endentry\n"
                ).encode("utf-8"),
            }
        )
        p3_v1 = _make_tar_gz(
            {
                "alt.tex": b"\\documentclass{article}\\title{Draft}\\begin{document}Wrong.\\end{document}",
                "main.tex": (
                    "\\documentclass{article}\\title{Paper Three Title}\\begin{document}"
                    "\\section{S}Gamma work \\cite{g1}.\\bibliography{r}\\end{document}"
                ).encode("utf-8"),
                "r.bib": "@article{g1, title={Gamma Study}, author={Alan Turing}, year={2022}}\n".encode("utf-8"),
            }
        )

        def fake_get(url, **kwargs):
            if "oaipmh" in url:
                ident = kwargs["params"]["identifier"].split(":", 2)[-1]
                v = 3 if ident == "2603.00101" else 1
                t = {"2603.00101": "Paper One", "2603.00102": "Paper Two", "2603.00103": "Paper Three Title"}.get(ident, f"Ref {ident}")
                return FakeResponse(body=_make_oai_raw(ident, versions=v, title=t))
            if "export.arxiv.org/src/" in url:
                tail = url.rsplit("/", 1)[-1]
                if tail == "2603.00101v1":
                    return FakeResponse(body=p1_v1)
                if tail == "2603.00101v2":
                    return FakeResponse(body=p1_v2)
                if tail == "2603.00101v3":
                    return FakeResponse(body=p1_v3_pdf)
                if tail == "2603.00102v1":
                    return FakeResponse(body=p2_v1)
                return FakeResponse(body=p3_v1)
            return FakeResponse(payload={"offset": 0, "data": []})

        def fake_post(url, **kwargs):
            return FakeResponse(
                payload=[
                    {
                        "paperId": "s2-p1",
                        "externalIds": {"ArXiv": "2603.00101"},
                        "references": [
                            {"paperId": "r1", "title": "Alpha Target", "authors": [{"name": "Ada Lovelace"}], "externalIds": {"ArXiv": "2401.00001"}, "publicationDate": "2024-01-01"},
                            {"paperId": "r1n", "title": "Decoy Alpha", "authors": [{"name": "Other"}], "externalIds": {"ArXiv": "2401.00099"}, "publicationDate": "2024-01-01"},
                        ],
                    },
                    {
                        "paperId": "s2-p2",
                        "externalIds": {"ArXiv": "2603.00102"},
                        "references": [
                            {"paperId": "r2", "title": "Beta Compiler Study", "authors": [{"name": "Grace Hopper"}], "externalIds": {"ArXiv": "2301.00002"}, "publicationDate": "2023-01-01"},
                        ],
                    },
                    {
                        "paperId": "s2-p3",
                        "externalIds": {"ArXiv": "2603.00103"},
                        "references": [
                            {"paperId": "r3", "title": "Gamma Study", "authors": [{"name": "Alan Turing"}], "externalIds": {"ArXiv": "2201.00003"}, "publicationDate": "2022-01-01"},
                        ],
                    },
                ]
            )

        corpus = tmp_path / "c"
        with patch("requests.get", side_effect=fake_get), patch("requests.post", side_effect=fake_post), patch("time.sleep"):
            m1_res = run_pipeline(dict(mode="ids", ids=ids, start_id=None, end_id=None), corpus, policy=POLICY, resume=False)
        assert m1_res["status"] == "success"
        m1_manifest = load_manifest(corpus / "manifest.json")
        rep = tmp_path / "rep"
        rep.mkdir()
        (rep / "manifest.json").write_text(json.dumps(m1_manifest), encoding="utf-8")
        (rep / "run_summary.json").write_text(json.dumps(m1_res), encoding="utf-8")
        backup_run(corpus, rep, tmp_path / "b", run_id=m1_res["run_id"], work_dir=tmp_path / "bw")
        prep = tmp_path / "p"
        assert prepare_corpus(tmp_path / "b", prep)["status"] == "ready"
        m2_out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(prep), "--output", str(m2_out), "--workers", "1", "--parquet"])) == 0
        bundle = tmp_path / "r"
        with patch("urllib.request.urlopen", return_value=FakeUrlOpenResp(p2_v1, {"Content-Length": str(len(p2_v1))})), patch("time.sleep"):
            salv = m2_salvage.run_salvage(prep, bundle, cache_dir=tmp_path / "sc", stats_jsonl=m2_out / "paper_stats.jsonl")
        assert salv["versions_verified"] == 1
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(prep), "--output", str(m2_out), "--workers", "1", "--recovery", str(bundle), "--parquet"])) == 0
        p1_stats = json.loads((m2_out / "2603-00101" / "stats.json").read_text("utf-8"))
        assert p1_stats["version_status"] == {"1": "parsed", "2": "parsed", "3": "empty_no_tex"}
        assert p1_stats["export_ready"] is True
        p2_stats = json.loads((m2_out / "2603-00102" / "stats.json").read_text("utf-8"))
        assert p2_stats["export_ready"] is True
        assert json.loads((m2_out / "tables" / "manifest.json").read_text("utf-8"))["publications_included"] == 3
        m2_export_log.generate_txt_report(m2_out, dataset_name="T4")
        pk = tmp_path / "pk"
        pack = stage_m1_m2_snapshot(m2_out, prep, pk)
        pubs = [
            {"arxiv_id": "2603.00101", "pool": "manual", "partition": "train", "annotator": "Danh", "reviewer": "Khanh", "status": "locked"},
            {"arxiv_id": "2603.00102", "pool": "manual", "partition": "valid", "annotator": "Danh", "reviewer": "Khanh", "status": "locked"},
            {"arxiv_id": "2603.00103", "pool": "automatic", "partition": "test", "annotator": "matcher", "reviewer": None, "status": "locked"},
        ]
        sel_dir = save_selection(tmp_path / "sl", pubs, metadata={"snapshot_id": pack["snapshot_id"]})
        lbls_path = tmp_path / "lb.jsonl"
        lbls = [
            {"arxiv_id": "2603.00101", "citation_key": "new_ref", "status": "MATCH", "groundtruth_arxiv_id": "2401.00001", "label_source": "manual", "annotator": "Danh", "reviewer": "Khanh", "evidence": json.dumps({"rule": "exact"}), "rule_version": None},
            {"arxiv_id": "2603.00101", "citation_key": "neg_ref", "status": "NO_MATCH", "groundtruth_arxiv_id": None, "label_source": "manual", "annotator": "Danh", "reviewer": "Khanh", "evidence": json.dumps({"rule": "none"}), "rule_version": None},
            {"arxiv_id": "2603.00102", "citation_key": "b1", "status": "MATCH", "groundtruth_arxiv_id": "2301.00002", "label_source": "manual", "annotator": "Danh", "reviewer": "Khanh", "evidence": json.dumps({"rule": "exact"}), "rule_version": None},
            {"arxiv_id": "2603.00103", "citation_key": "g1", "status": "MATCH", "groundtruth_arxiv_id": "2201.00003", "label_source": "automatic", "annotator": "khanh-cascade-m3-v3", "reviewer": None, "evidence": json.dumps({"rule": "exact"}), "rule_version": "khanh-cascade-m3-v3"},
        ]
        lbls_path.write_text("".join(json.dumps(r) + "\n" for r in lbls), encoding="utf-8")
        m3_out = tmp_path / "m"
        run_matching(
            pk,
            sel_dir,
            lbls_path,
            m3_out,
            RunConfig(
                matcher=MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic"),
                model=ModelConfig(kind="extra_trees", feature_columns=FEATURE_COLUMNS_V2, random_state=42),
                random_state=42,
                allow_pilot=True,
                feature_version="v2",
            ),
        )
        staged = stage_submission_dataset(
            tmp_path / "st",
            pk,
            m3_out / "predictions" / "predictions.parquet",
            selection_dir=sel_dir,
            labels_path=lbls_path,
            allow_pilot=True,
            expected_corpus_scope=3,
            allow_missing_source_tables=False,
        )
        preds = pq.read_table(staged / "data" / "predictions" / "part-00000.parquet").to_pylist()
        assert len(preds) == 4

    def test_t4_salvage(self, tmp_path: Path) -> None:
        """[T4-02][STABLE+ADOPTED-M2] P1 cached skip + P2 salvaged main.bbl (supp.bbl ignored)."""
        p1_tex = b"\\documentclass{article}\\begin{document}P1 \\cite{k1}.\\bibliography{r}\\end{document}"
        p1_bib = b"@article{k1, title={Clean One}, author={A. B}, year={2024}}\n"
        p2_tex = b"\\documentclass{article}\\begin{document}P2 \\cite{Sal24}.\\end{document}\n"
        _make_m1_backup(
            tmp_path / "b",
            "r1",
            {
                "2603.00201": {"versions": [1], "sources": {1: {"main.tex": p1_tex, "r.bib": p1_bib}}},
                "2603.00202": {"versions": [1], "sources": {1: {"main.tex": p2_tex}}},
            },
        )
        raw = tmp_path / "p"
        prepare_corpus(tmp_path / "b", raw)
        out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--parquet"])) == 0
        m_first = json.loads((out / "tables" / "manifest.json").read_text("utf-8"))
        assert m_first["publications_included"] == 1

        salv_tar = _make_tar_gz(
            {
                "main.tex": p2_tex,
                "main.bbl": b"\\begin{thebibliography}{1}\\bibitem{Sal24} A. Sal, Main Salvaged, J. X 2024.\\end{thebibliography}",
                "supp.bbl": b"\\begin{thebibliography}{1}\\bibitem{SuppOnly} B. Sup, Supplement, J. Y 2024.\\end{thebibliography}",
            }
        )
        bundle = tmp_path / "r"
        with patch("urllib.request.urlopen", return_value=FakeUrlOpenResp(salv_tar, {"Content-Length": str(len(salv_tar))})), patch("time.sleep"):
            m2_salvage.run_salvage(raw, bundle, cache_dir=tmp_path / "sc", stats_jsonl=out / "paper_stats.jsonl")
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--recovery", str(bundle), "--parquet"])) == 0
        m_second = json.loads((out / "tables" / "manifest.json").read_text("utf-8"))
        assert m_second["publications_included"] == 2
        bib_keys = {r["citation_key"] for r in pq.read_table(out / "tables" / "bibtex" / "part-00000.parquet").to_pylist()}
        assert "Sal24" in bib_keys and "SuppOnly" not in bib_keys

    def test_t4_res_m2(self, tmp_path: Path) -> None:
        """[T4-03][ADOPTED-M3+STABLE] 429 + STOP_RANGE -> resume -> backup -> prepare -> M2 Parquet."""
        runtime_model = importlib.import_module("src.crawling.runtime_model")
        ids = ["2603.00301", "2603.00302", "2603.00303"]
        corpus = tmp_path / "c"
        hit_429 = False
        net = _mock_m1_network()

        def phase1(url, **kwargs):
            nonlocal hit_429
            if "2603.00302" in url and "/src/" in url and not hit_429:
                hit_429 = True
                return FakeResponse(status_code=429, headers={"Retry-After": "1"})
            resp = net(url, **kwargs)
            if "2603.00302" in url and "/src/" in url:
                (corpus / "STOP_RANGE").write_text("pause\n", encoding="utf-8")
            return resp

        with patch("requests.get", side_effect=phase1), patch("time.sleep"):
            run_pipeline(dict(mode="ids", ids=ids, start_id=None, end_id=None), corpus, policy=dict(POLICY, max_attempts=3), resume=False)
        (corpus / "STOP_RANGE").unlink(missing_ok=True)
        with patch("requests.get", side_effect=_mock_m1_network()), patch("time.sleep"):
            res2 = run_pipeline(dict(mode="ids", ids=ids, start_id=None, end_id=None), corpus, policy=dict(POLICY, max_attempts=3), resume=True)
        assert res2["status"] == "success"
        assert (corpus / "manifests" / "requests.jsonl").is_file()
        assert (corpus / "manifests" / "http-events.jsonl").is_file()
        assert (corpus / "manifests" / "timings.jsonl").is_file()
        reqs = runtime_model.read_jsonl(corpus / "manifests" / "requests.jsonl")
        timings = runtime_model.read_jsonl(corpus / "manifests" / "timings.jsonl")
        report = runtime_model.check_run(reqs, timings)
        assert report["publications_visited"] >= 3
        assert any(r.get("status") == 429 for r in reqs)
        m1_manifest = load_manifest(corpus / "manifest.json")
        rep = tmp_path / "rep"
        rep.mkdir()
        (rep / "manifest.json").write_text(json.dumps(m1_manifest), encoding="utf-8")
        (rep / "run_summary.json").write_text(json.dumps(res2), encoding="utf-8")
        backup_run(corpus, rep, tmp_path / "b", run_id=res2["run_id"], work_dir=tmp_path / "bw")
        prep = tmp_path / "p"
        assert prepare_corpus(tmp_path / "b", prep)["status"] == "ready"
        m2_out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(prep), "--output", str(m2_out), "--workers", "1", "--parquet"])) == 0
        assert json.loads((m2_out / "tables" / "manifest.json").read_text("utf-8"))["publications_included"] == 3

    def test_t4_win_m3(self, tmp_path: Path) -> None:
        """[T4-04][STABLE+ADOPTED-M2] Reserved aux.tex + case-collision + crossref + 2-blk newblock + NFKD."""
        _make_m1_backup(
            tmp_path / "b",
            "r1",
            {
                "2603.00401": {
                    "versions": [1],
                    "sources": {
                        1: {
                            "aux.tex": b"\\def\\auxm{ok}",
                            "Defs.tex": b"\\def\\capd{1}",
                            "defs.tex": b"\\def\\lowd{1}",
                            "main.tex": (
                                "\\documentclass{article}\\begin{document}"
                                "\\section{S}See \\cite{cr1} and \\cite{nb1}."
                                "\\bibliography{r}"
                                "\\begin{thebibliography}{1}"
                                "\\bibitem{nb1} \\newblock J. García, Accented Quantum Dynamics. \\newblock J. Phys. 2024."
                                "\\end{thebibliography}\\end{document}"
                            ).encode("utf-8"),
                            "r.bib": (
                                "@proceedings{p1, title={Proc Noise}, doi={10.1/pn}, year={2024}, booktitle={Conf}}\n"
                                "@inproceedings{cr1, title={Isolated Diacritic Study}, author={Müller, Hans}, crossref={p1}}\n"
                            ).encode("utf-8"),
                        }
                    },
                }
            },
        )
        prep = tmp_path / "p"
        assert prepare_corpus(tmp_path / "b", prep)["status"] == "ready"
        inv = source_paths.source_inventory(prep / "2603-00401" / "sources" / "v1")
        assert set(inv) == {"aux.tex", "Defs.tex", "defs.tex", "main.tex", "r.bib"}
        m2_out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(prep), "--output", str(m2_out), "--workers", "1", "--parquet"])) == 0
        m1_dir = tmp_path / "m1"
        _make_m1_stub_for_m2(
            m1_dir,
            {
                "2603.00401": {
                    "2401-00010": {"title": "Isolated Diacritic Study", "authors": ["Hans Muller"], "submission_date": "2024-01-01", "semantic_scholar_id": "s1", "publication_date": "2024-01-01"},
                    "2401-00011": {"title": "Accented Quantum Dynamics", "authors": ["Jose Garcia"], "submission_date": "2024-01-01", "semantic_scholar_id": "s2", "publication_date": "2024-01-01"},
                }
            },
        )
        pk = tmp_path / "pk"
        stage_m1_m2_snapshot(m2_out, m1_dir, pk)
        bibs = pq.read_table(pk / "tables" / "bibtex.parquet").to_pylist()
        refs = [clean_reference(r, version="v2") for r in pq.read_table(pk / "tables" / "references.parquet").to_pylist()]
        cfg = MatcherConfig("khanh-cascade-m3-v3", 0.90, "ignore", "automatic")
        lbls = {e["citation_key"]: suggest_label(clean_entry(e, version="v2"), refs, cfg) for e in bibs}
        assert lbls["cr1"]["groundtruth_arxiv_id"] == "2401.00010"
        assert lbls["nb1"]["groundtruth_arxiv_id"] == "2401.00011"

    def test_t4_pilot_reprocess_handoff_log(self, tmp_path: Path) -> None:
        """[T4-05][STABLE+ADOPTED-M2] --limit 2 subset -> full -> --reprocess-papers -> archive + log."""
        raw = tmp_path / "raw"
        for i in range(1, 5):
            _make_m2_paper(raw, f"2603-0050{i}", {1: {"main.tex": f"\\documentclass{{article}}\\begin{{document}}Paper {i}.\\end{{document}}"}})
        out = tmp_path / "o"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1", "--limit", "2"])) == 0
        s1 = json.loads((out / "m2_stats.json").read_text("utf-8"))
        assert s1["last_run"]["run_scope"] == "subset"
        assert run_m2.run(run_m2.build_argument_parser().parse_args(["--input", str(raw), "--output", str(out), "--workers", "1"])) == 0
        s2 = json.loads((out / "m2_stats.json").read_text("utf-8"))
        assert s2["last_run"]["run_scope"] == "full_corpus"
        arch = tmp_path / "final.tar.gz"
        assert run_m2.run(
            run_m2.build_argument_parser().parse_args(
                ["--input", str(raw), "--output", str(out), "--workers", "1", "--reprocess-papers", "2603-00503", "--parquet", "--archive", str(arch)]
            )
        ) == 0
        tm = json.loads((out / "tables" / "manifest.json").read_text("utf-8"))
        assert tm["publications_included"] == 4
        assert tm["code_revision"] != "unknown"
        assert arch.is_file()
        assert "2603-00503" in m2_export_log.generate_txt_report(out)

    def test_t4_val_cli(self, tmp_path: Path) -> None:
        """[T4-06][STABLE+ADOPTED-M4] M1/M2/M2-legacy/M3 notebook validators + portable compare_all_artifacts CLI."""
        v1 = tmp_path / "v1"
        p_m1 = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_notebook.py"), "--scenario", "success", "--output", str(v1)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
        assert p_m1.returncode == 0, p_m1.stderr + p_m1.stdout

        _make_m1_backup(tmp_path / "b", "r1", {"2606.20274": {"versions": [1]}})
        prep = tmp_path / "p"
        prepare_corpus(tmp_path / "b", prep)
        v2 = tmp_path / "v2"
        p_m2 = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_m2_notebook.py"), "--raw", str(prep), "--output", str(v2)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert p_m2.returncode == 0, p_m2.stderr + p_m2.stdout

        v2_leg = tmp_path / "v2_leg"
        p_m2_leg = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_m2_legacy_notebook.py"), "--raw", str(prep), "--output", str(v2_leg)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert p_m2_leg.returncode == 0, p_m2_leg.stderr + p_m2_leg.stdout

        p_m3 = subprocess.run(
            [sys.executable, str(REPO_ROOT / "tests" / "validate_m3_notebook.py"), "--mode", "synthetic"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=240,
            check=False,
        )
        assert p_m3.returncode == 0, p_m3.stderr + p_m3.stdout

        cmp_out = tmp_path / "diff.json"
        p_cmp = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "compare_all_artifacts.py"), "--base-dir", str(v2), "--new-dir", str(v2), "--output", str(cmp_out)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert p_cmp.returncode == 0, p_cmp.stderr + p_cmp.stdout
        assert cmp_out.is_file()
