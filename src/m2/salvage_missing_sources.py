"""Targeted salvage utility to recover verified bibliography supplements for arXiv.

This script never modifies the prepared M1 input snapshot or M1 receipts.
It identifies unready publications missing bibliography, fetches their original
source archives from arXiv respecting arXiv's >=3.2-second rate limit, verifies
the manuscript bytes against M1 receipts, and builds an offline recovery bundle
with an immutable manifest.json conforming to m2-bibliography-recovery-1.0.
"""
from __future__ import annotations

import argparse
import datetime
import email.utils
import hashlib
import io
import json
import logging
import os
import re
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
import uuid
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

_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
_RETRY_AFTER_MAX = 900.0
_MAX_FAILURES = 4
_MAX_ATTEMPTS = 60
_CONTENT_RANGE_RE = re.compile(r"^bytes\s+(\d+)-(\d+)/(\d+|\*)$", re.IGNORECASE)
_WARNED_NO_CONTACT_EMAIL = False


def _get_user_agent() -> str:
    global _WARNED_NO_CONTACT_EMAIL
    email = os.environ.get("CONTACT_EMAIL", "").strip()
    if email:
        return f"arXivResearchSalvageBot/1.0 (academic research; mailto:{email})"
    if not _WARNED_NO_CONTACT_EMAIL:
        logger.warning("CONTACT_EMAIL is not set; using default salvage User-Agent")
        _WARNED_NO_CONTACT_EMAIL = True
    return USER_AGENT


def _parse_retry_after(headers: Any) -> float | None:
    if not headers:
        return None
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if not raw:
        return None
    text = str(raw).strip()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(text)
    except (ValueError, TypeError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    delta = (dt - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
    return max(0.0, delta)


def _is_strong_etag(etag: str | None) -> bool:
    return bool(etag and not etag.strip().startswith("W/"))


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
        cached_data = b""
        try:
            cached_data = target.read_bytes()
            members = archive_members(cached_data)
            verify_manuscript(members, source_hashes, fingerprint, source_paths)
            return {"key": key, "status": "verified_cached", "bytes": len(cached_data)}
        except tarfile.TarError as exc:
            target.unlink(missing_ok=True)
            if cached_data.startswith(b"\x1f\x8b"):
                return {
                    "key": key,
                    "status": "archive_not_tar",
                    "bytes": len(cached_data),
                    "error": str(exc),
                }
            logger.warning("[%s] Cached archive tar error: %s. Re-fetching...", key, exc)
        except Exception as exc:
            logger.warning("[%s] Cached archive failed verification: %s. Re-fetching...", key, exc)
            target.unlink(missing_ok=True)

    url = ARXIV_SRC_URL.format(key=key)
    part_target = target.with_suffix(".part")
    buf = bytearray()
    etag: str | None = None
    can_range = False
    expected_total: int | None = None
    failures = 0
    attempt = 0
    data: bytes | None = None

    while attempt < _MAX_ATTEMPTS:
        attempt += 1
        req_headers = {
            "User-Agent": _get_user_agent(),
            "Accept-Encoding": "identity",
        }
        if can_range and len(buf) > 0:
            req_headers["Range"] = f"bytes={len(buf)}-"
            if _is_strong_etag(etag):
                req_headers["If-Range"] = etag.strip()
        req = urllib.request.Request(url, headers=req_headers)
        progress_before = len(buf)

        try:
            with urllib.request.urlopen(req, timeout=45) as resp:
                status_code = getattr(resp, "status", None)
                if status_code is None:
                    status_code = 200
                resp_headers = getattr(resp, "headers", None) or {}
                ctype = str(resp_headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if ctype in ("text/html", "application/json"):
                    part_target.unlink(missing_ok=True)
                    return {
                        "key": key,
                        "status": "invalid_content_type",
                        "error": f"Unexpected Content-Type: {ctype}",
                    }
                accept_ranges = str(resp_headers.get("Accept-Ranges") or "").lower()
                if "bytes" in accept_ranges:
                    can_range = True
                resp_etag = resp_headers.get("ETag")
                if resp_etag:
                    etag = str(resp_etag)

                if status_code == 206:
                    cr = str(resp_headers.get("Content-Range") or "").strip()
                    m_cr = _CONTENT_RANGE_RE.match(cr)
                    if not m_cr or int(m_cr.group(1)) != len(buf):
                        buf.clear()
                        can_range = False
                        expected_total = None
                        failures += 1
                        if failures >= _MAX_FAILURES:
                            part_target.unlink(missing_ok=True)
                            return {
                                "key": key,
                                "status": "range_mismatch",
                                "error": f"Invalid Content-Range: {cr}",
                            }
                        continue
                    total_str = m_cr.group(3)
                    if total_str != "*":
                        cr_total = int(total_str)
                        if cr_total > max_archive_bytes:
                            part_target.unlink(missing_ok=True)
                            return {"key": key, "status": "archive_too_large", "bytes": cr_total}
                        if expected_total is not None and cr_total != expected_total:
                            buf.clear()
                            can_range = False
                            expected_total = None
                            failures += 1
                            if failures >= _MAX_FAILURES:
                                part_target.unlink(missing_ok=True)
                                return {
                                    "key": key,
                                    "status": "range_mismatch",
                                    "error": f"Content-Range total mismatch: {cr_total} != {expected_total}",
                                }
                            continue
                        expected_total = cr_total
                else:
                    buf.clear()
                    progress_before = 0
                    content_length = resp_headers.get("Content-Length")
                    if content_length is not None:
                        cl = int(content_length)
                        if cl > max_archive_bytes:
                            part_target.unlink(missing_ok=True)
                            return {"key": key, "status": "archive_too_large", "bytes": cl}
                        expected_total = cl
                    else:
                        expected_total = None

                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    if len(buf) + len(chunk) > max_archive_bytes:
                        part_target.unlink(missing_ok=True)
                        return {
                            "key": key,
                            "status": "archive_too_large",
                            "bytes": len(buf) + len(chunk),
                        }
                    buf.extend(chunk)

                if expected_total is not None and len(buf) < expected_total:
                    if buf:
                        part_target.write_bytes(buf)
                    if len(buf) > progress_before:
                        failures = 0
                    else:
                        failures += 1
                    if failures >= _MAX_FAILURES:
                        part_target.unlink(missing_ok=True)
                        return {
                            "key": key,
                            "status": "network_error",
                            "error": f"Truncated stream ({len(buf)}/{expected_total})",
                        }
                    if failures > 0:
                        time.sleep(min(5.0 * failures, 30.0))
                    continue

                data = bytes(buf)
                break
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                part_target.unlink(missing_ok=True)
                return {"key": key, "status": "not_found_404", "error": f"HTTP {exc.code} on arXiv"}
            if exc.code in _RETRY_STATUSES:
                retry_after = _parse_retry_after(getattr(exc, "headers", None))
                if retry_after is not None and retry_after > _RETRY_AFTER_MAX:
                    part_target.unlink(missing_ok=True)
                    return {
                        "key": key,
                        "status": "rate_limited",
                        "error": f"Retry-After {retry_after:.1f}s exceeds max {_RETRY_AFTER_MAX:.0f}s",
                    }
                failures += 1
                if failures >= _MAX_FAILURES:
                    part_target.unlink(missing_ok=True)
                    return {"key": key, "status": f"http_error_{exc.code}", "error": str(exc)}
                wait = retry_after if retry_after is not None else min(15.0 * failures, _RETRY_AFTER_MAX)
                logger.warning("[%s] HTTP %d. Backing off %.1fs...", key, exc.code, wait)
                time.sleep(wait)
            else:
                part_target.unlink(missing_ok=True)
                return {"key": key, "status": f"http_error_{exc.code}", "error": str(exc)}
        except Exception as exc:
            if buf:
                part_target.write_bytes(buf)
            if len(buf) > progress_before:
                failures = 0
            else:
                failures += 1
            if failures >= _MAX_FAILURES:
                part_target.unlink(missing_ok=True)
                return {"key": key, "status": "network_error", "error": str(exc)}
            if failures > 0:
                time.sleep(min(5.0 * failures, 30.0))

    if not data:
        part_target.unlink(missing_ok=True)
        return {"key": key, "status": "empty_download", "error": "No data received"}

    try:
        members = archive_members(data)
        verify_manuscript(members, source_hashes, fingerprint, source_paths)
    except tarfile.TarError as exc:
        part_target.unlink(missing_ok=True)
        if data.startswith(b"\x1f\x8b"):
            # arXiv serves single-file TeX submissions as bare gzip (not tar),
            # which contain no .bib/.bbl supplement to recover.
            return {"key": key, "status": "archive_not_tar", "bytes": len(data), "error": str(exc)}
        return {"key": key, "status": "verification_failed", "error": str(exc)}
    except Exception as exc:
        part_target.unlink(missing_ok=True)
        return {"key": key, "status": "verification_failed", "error": str(exc)}

    # Write verified archive safely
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
            if prev_status in ("not_found_404", "archive_not_tar"):
                logger.debug("[%s] Previous attempt was %s, skipping", key, prev_status)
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
            tmp_cp = checkpoint_file.with_suffix(".json.tmp")
            tmp_cp.write_text(json.dumps(checkpoint, indent=2, sort_keys=True), encoding="utf-8")
            os.replace(tmp_cp, checkpoint_file)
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
        suffix_id = uuid.uuid4().hex[:8]
        temp_bundle = output_bundle.parent / f".tmp_{output_bundle.name}_{suffix_id}"
        backup_bundle = output_bundle.parent / f".prev_{output_bundle.name}_{suffix_id}"
        moved_old = False
        try:
            manifest_path = build_recovery_manifest(raw_root, cache_dir, temp_bundle)
            if output_bundle.exists():
                output_bundle.rename(backup_bundle)
                moved_old = True
            temp_bundle.rename(output_bundle)
            manifest_path = output_bundle / "manifest.json"
            if moved_old and backup_bundle.exists():
                shutil.rmtree(backup_bundle, ignore_errors=True)
            logger.info("Verified recovery manifest created: %s", manifest_path)
        except Exception as exc:
            logger.error("Failed building recovery manifest: %s", exc)
            if moved_old and backup_bundle.exists() and not output_bundle.exists():
                try:
                    backup_bundle.rename(output_bundle)
                except OSError:
                    pass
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
