"""Targeted salvage utility to recover verified bibliography supplements for arXiv.

This script never modifies the prepared M1 input snapshot or M1 receipts.
It identifies unready publications missing bibliography, fetches their original
source archives from arXiv respecting arXiv's >=3.2-second rate limit, verifies
the manuscript bytes against M1 receipts, and builds an offline recovery bundle
with an immutable manifest.json conforming to m2-bibliography-recovery-1.0.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any

try:
    from ..parsing.recovery import (
        archive_members,
        build_recovery_manifest,
        load_recovery,
        verify_manuscript,
    )
    from ..parsing.inputs import load_publications
except ImportError:
    from parsing.recovery import (
        archive_members,
        build_recovery_manifest,
        load_recovery,
        verify_manuscript,
    )
    from parsing.inputs import load_publications

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("salvage_sources")

ARXIV_SRC_URL = "https://export.arxiv.org/src/{key}"
USER_AGENT = "arXivResearchSalvageBot/1.0 (academic research; mailto:research@arxiv.local)"
RATE_LIMIT_DELAY = 3.2  # Polite arXiv rate limit in seconds
MAX_ARCHIVE_BYTES = 128 * 1024 * 1024  # 128 MB max archive size
MAX_MEMBER_BYTES = 32 * 1024 * 1024  # 32 MB max single member size


def find_missing_bib_papers(
    staged_root: Path,
    stats_jsonl: Path | None = None,
) -> list[dict[str, Any]]:
    """Identify papers that are not export-ready and lack bibliography entries."""
    staged_root = Path(staged_root).resolve()
    candidates: list[dict[str, Any]] = []

    if stats_jsonl and Path(stats_jsonl).is_file():
        logger.info("Scanning candidates from stats file: %s", stats_jsonl)
        for line in Path(stats_jsonl).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                stat = json.loads(line)
            except json.JSONDecodeError:
                continue

            if not stat.get("export_ready") and stat.get("bibtex_entries_after_dedup", 0) == 0:
                arxiv_id = stat.get("arxiv_id")
                if arxiv_id:
                    candidates.append({
                        "arxiv_id": str(arxiv_id),
                        "versions": [int(k) for k in (stat.get("version_status") or {}).keys()],
                        "unresolved_cites": sum(
                            len(v) for v in (stat.get("unresolved_citation_keys") or {}).values()
                        ),
                    })
        return candidates

    logger.info("Scanning candidates directly from corpus: %s", staged_root)
    pubs = []
    try:
        pubs = load_publications(staged_root)
    except Exception:
        pubs = []

    if pubs:
        for pub in pubs:
            missing_versions = []
            for ver in pub.versions:
                if ver.source_status != "tex" or not ver.source_dir:
                    continue
                has_bbl_or_bib = any(
                    p.suffix.lower() in (".bbl", ".bib") for p in ver.source_dir.rglob("*") if p.is_file()
                )
                if not has_bbl_or_bib:
                    missing_versions.append(ver.version)
            if missing_versions:
                candidates.append({
                    "arxiv_id": pub.arxiv_id,
                    "versions": missing_versions,
                    "unresolved_cites": 0,
                })
    else:
        for paper_dir in sorted(staged_root.iterdir()):
            if not paper_dir.is_dir() or paper_dir.name.startswith("."):
                continue
            meta_file = paper_dir / "metadata.json"
            arxiv_id = paper_dir.name
            if meta_file.is_file():
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    arxiv_id = str(meta.get("arxiv_id") or arxiv_id)
                except Exception:
                    pass
            missing_versions = []
            sources_dir = paper_dir / "sources"
            scan_root = sources_dir if sources_dir.is_dir() else paper_dir
            for vdir in sorted(scan_root.glob("v*")):
                if vdir.is_dir():
                    try:
                        vnum = int(vdir.name[1:])
                    except ValueError:
                        continue
                    has_bbl_or_bib = any(
                        p.suffix.lower() in (".bbl", ".bib") for p in vdir.rglob("*") if p.is_file()
                    )
                    if not has_bbl_or_bib:
                        missing_versions.append(vnum)
            if missing_versions:
                candidates.append({
                    "arxiv_id": arxiv_id,
                    "versions": missing_versions,
                    "unresolved_cites": 0,
                })
    return candidates


def fetch_version_archive(
    arxiv_id: str,
    version: int,
    raw_root: Path,
    cache_dir: Path,
    max_archive_bytes: int = MAX_ARCHIVE_BYTES,
) -> dict[str, Any]:
    """Fetch and verify one original arXiv source archive.
    
    Verifies downloaded archive against M1 receipts before saving to cache.
    Never modifies raw_root or staged inputs.
    """
    raw_root = Path(raw_root).resolve()
    cache_dir = Path(cache_dir).resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)

    dotted_id = arxiv_id.replace("-", ".")
    key = f"{dotted_id}v{version}"
    target = cache_dir / f"{key}.source"

    # Find M1 receipt
    norm_id = dotted_id
    receipt_file = raw_root / norm_id / "sources" / f".v{version}.receipt.json"
    if not receipt_file.is_file():
        receipt_file = raw_root / norm_id.replace(".", "-") / "sources" / f".v{version}.receipt.json"
    if not receipt_file.is_file():
        receipt_file = raw_root / norm_id / f".v{version}.receipt.json"
    if not receipt_file.is_file():
        receipt_file = raw_root / norm_id.replace(".", "-") / f".v{version}.receipt.json"

    if not receipt_file.is_file():
        return {"key": key, "status": "receipt_not_found", "error": f"Receipt missing: {receipt_file}"}

    try:
        receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
        source_hashes = receipt["files_sha256"]
        source_paths = receipt.get("result", {}).get("source_paths")
        fingerprint = hashlib.sha256(
            json.dumps(dict(status="success", files=source_hashes),
                       ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
        ).hexdigest()
    except Exception as exc:
        return {"key": key, "status": "invalid_receipt", "error": str(exc)}

    # If already cached and valid, reuse
    if target.is_file():
        try:
            cached_data = target.read_bytes()
            members = archive_members(cached_data)
            verify_manuscript(members, source_hashes, fingerprint, source_paths)
            return {"key": key, "status": "verified_cached", "bytes": len(cached_data)}
        except Exception as exc:
            logger.warning("[%s] Cached archive failed verification: %s. Re-fetching...", key, exc)
            target.unlink(missing_ok=True)

    url = ARXIV_SRC_URL.format(key=key)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "identity",
        },
    )

    data: bytes | None = None
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                content_length = resp.headers.get("Content-Length")
                if content_length and int(content_length) > max_archive_bytes:
                    return {"key": key, "status": "archive_too_large", "bytes": int(content_length)}

                chunks = []
                total = 0
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_archive_bytes:
                        return {"key": key, "status": "archive_too_large", "bytes": total}
                    chunks.append(chunk)
                data = b"".join(chunks)
                break
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503):
                wait = 15 * attempt
                logger.warning("[%s] HTTP %d. Backing off %ds...", key, exc.code, wait)
                time.sleep(wait)
            elif exc.code == 404:
                return {"key": key, "status": "not_found_404", "error": "HTTP 404 on arXiv"}
            else:
                return {"key": key, "status": f"http_error_{exc.code}", "error": str(exc)}
        except Exception as exc:
            if attempt < 3:
                time.sleep(5 * attempt)
            else:
                return {"key": key, "status": "network_error", "error": str(exc)}

    if not data:
        return {"key": key, "status": "empty_download", "error": "No data received"}

    try:
        members = archive_members(data)
        verify_manuscript(members, source_hashes, fingerprint, source_paths)
    except Exception as exc:
        return {"key": key, "status": "verification_failed", "error": str(exc)}

    # Write verified archive safely
    part_target = target.with_suffix(".part")
    part_target.write_bytes(data)
    part_target.replace(target)
    return {"key": key, "status": "verified", "bytes": len(data)}


def run_salvage(
    raw_root: Path,
    output_bundle: Path,
    cache_dir: Path | None = None,
    stats_jsonl: Path | None = None,
    limit: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute verified bibliography salvage and generate offline recovery bundle."""
    raw_root = Path(raw_root).resolve()
    output_bundle = Path(output_bundle).resolve()
    if cache_dir is None:
        cache_dir = output_bundle.parent / "source_cache"
    cache_dir = Path(cache_dir).resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)

    candidates = find_missing_bib_papers(raw_root, stats_jsonl)
    logger.info("Found %d candidate papers missing bibliography", len(candidates))

    checkpoint_file = cache_dir / "salvage_checkpoint.json"
    checkpoint: dict[str, str] = {}
    if checkpoint_file.is_file():
        try:
            checkpoint = json.loads(checkpoint_file.read_text(encoding="utf-8"))
        except Exception:
            checkpoint = {}

    completed_versions = 0
    attempted_versions = 0
    results: list[dict[str, Any]] = []

    for idx, cand in enumerate(candidates, 1):
        arxiv_id = cand["arxiv_id"]
        for version in cand["versions"]:
            key = f"{arxiv_id.replace('-', '.')}v{version}"
            prev_status = checkpoint.get(key)
            if prev_status in ("verified", "verified_cached"):
                logger.debug("[%s] Already verified in checkpoint", key)
                continue
            if prev_status == "not_found_404":
                logger.debug("[%s] Previous attempt was 404, skipping", key)
                continue

            if limit is not None and attempted_versions >= limit:
                logger.info("Reached limit of %d versions. Stopping fetch loop.", limit)
                break

            if dry_run:
                logger.info("[DRY RUN] Would fetch and verify %s", key)
                attempted_versions += 1
                continue

            logger.info("[%d/%d] Fetching %s...", idx, len(candidates), key)
            attempted_versions += 1
            res = fetch_version_archive(arxiv_id, version, raw_root, cache_dir)
            checkpoint[key] = res["status"]
            checkpoint_file.write_text(json.dumps(checkpoint, indent=2, sort_keys=True), encoding="utf-8")
            results.append(res)

            if res["status"] in ("verified", "verified_cached"):
                completed_versions += 1
                logger.info("--> %s: %s (%d bytes)", key, res["status"], res.get("bytes", 0))
            else:
                logger.warning("--> %s: %s (%s)", key, res["status"], res.get("error", ""))

            time.sleep(RATE_LIMIT_DELAY)

        if limit is not None and attempted_versions >= limit:
            break

    # Build or update offline recovery manifest
    manifest_path: Path | None = None
    if not dry_run and any(cache_dir.glob("*.source")):
        logger.info("Building offline recovery bundle at: %s", output_bundle)
        temp_bundle = output_bundle.parent / f".tmp_{output_bundle.name}_{int(time.time())}"
        try:
            manifest_path = build_recovery_manifest(raw_root, cache_dir, temp_bundle)
            if output_bundle.exists():
                shutil.rmtree(output_bundle)
            temp_bundle.rename(output_bundle)
            manifest_path = output_bundle / "manifest.json"
            logger.info("Verified recovery manifest created: %s", manifest_path)
        except Exception as exc:
            logger.error("Failed building recovery manifest: %s", exc)
            if temp_bundle.exists():
                shutil.rmtree(temp_bundle, ignore_errors=True)

    summary = {
        "candidate_papers": len(candidates),
        "versions_attempted": attempted_versions,
        "versions_verified": completed_versions,
        "cache_dir": str(cache_dir),
        "output_bundle": str(output_bundle),
        "manifest_path": str(manifest_path) if manifest_path else None,
    }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", "--staged-dir", dest="raw_dir", required=True, type=Path,
                        help="Path to prepared raw corpus root")
    parser.add_argument("--output", "--output-bundle", dest="output_bundle", required=True, type=Path,
                        help="Path to output recovery bundle directory")
    parser.add_argument("--cache", "--cache-dir", dest="cache_dir", type=Path, default=None,
                        help="Path to cache directory for .source archives")
    parser.add_argument("--stats-file", type=Path, default=None,
                        help="Path to paper_stats.jsonl to filter candidates")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of versions to fetch")
    parser.add_argument("--dry-run", action="store_true", help="Dry run without downloading")
    args = parser.parse_args()

    summary = run_salvage(
        raw_root=args.raw_dir,
        output_bundle=args.output_bundle,
        cache_dir=args.cache_dir,
        stats_jsonl=args.stats_file,
        limit=args.limit,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
