"""Targeted salvage utility to recover missing .bbl and .bib files from arXiv.

This script does NOT modify Milestone 1 core code or crawl artifacts.
It specifically inspects papers that are not export-ready due to missing
bibliography files, fetches their source archives from arXiv respecting
arXiv's 3-second polite rate limit, and extracts .bbl and valid .bib files
into the corresponding version directories.
"""
from __future__ import annotations

import io
import json
import logging
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("salvage_sources")

ARXIV_SRC_URL = "https://export.arxiv.org/src/{arxiv_id}v{version}"
USER_AGENT = "arXivResearchSalvageBot/1.0 (academic research; mailto:research@arxiv.local)"
RATE_LIMIT_DELAY = 3.0  # Polite arXiv rate limit in seconds


def find_missing_bib_papers(
    staged_root: Path,
    stats_jsonl: Path,
) -> list[dict[str, Any]]:
    """Identify papers that are not export-ready and have 0 bib entries."""
    candidates = []
    if not stats_jsonl.is_file():
        logger.error("stats_jsonl not found: %s", stats_jsonl)
        return []

    for line in stats_jsonl.read_text(encoding="utf-8").splitlines():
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
                    "arxiv_id": arxiv_id,
                    "versions": [int(k) for k in (stat.get("version_status") or {}).keys()],
                    "unresolved_cites": sum(len(v) for v in (stat.get("unresolved_citation_keys") or {}).values()),
                })
    return candidates


def fetch_and_extract_bbl(
    arxiv_id: str,
    version: int,
    target_version_dir: Path,
) -> list[str]:
    """Fetch source archive for one version and extract .bbl or missed .bib files.
    
    Includes retry with exponential backoff for HTTP 429/503/temporary network hiccups.
    """
    dotted_id = arxiv_id.replace("-", ".")
    url = ARXIV_SRC_URL.format(arxiv_id=dotted_id, version=version)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    data: bytes | None = None
    for attempt in range(1, 4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
                break
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503):
                wait = 15 * attempt
                logger.warning("[%s v%d] Rate limit / server busy (%d). Backing off %ds...", arxiv_id, version, exc.code, wait)
                time.sleep(wait)
            elif exc.code == 404:
                logger.info("[%s v%d] Source not found on arXiv (HTTP 404).", arxiv_id, version)
                return []
            else:
                logger.warning("[%s v%d] HTTP %d: %s", arxiv_id, version, exc.code, exc.reason)
                return []
        except Exception as exc:
            if attempt < 3:
                time.sleep(5 * attempt)
            else:
                logger.warning("[%s v%d] Network error after retries: %s", arxiv_id, version, exc)
                return []

    if not data:
        return []

    recovered_files = []
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as tf:
            for member in tf.getmembers():
                if not member.isreg():
                    continue
                lower_name = member.name.lower()
                suffix = Path(lower_name).suffix
                if suffix in (".bbl", ".bib"):
                    # Preserve relative path structure inside version directory
                    safe_rel = Path(member.name)
                    # Avoid absolute or path-traversal names
                    safe_parts = [p for p in safe_rel.parts if p not in ("..", "/", "\\") and not p.startswith(".")]
                    if not safe_parts:
                        safe_parts = [safe_rel.name]
                    dest = target_version_dir.joinpath(*safe_parts)
                    dest.parent.mkdir(parents=True, exist_ok=True)

                    if not dest.exists():
                        f = tf.extractfile(member)
                        if f is not None:
                            content = f.read()
                            dest.write_bytes(content)
                            recovered_files.append(str(dest.relative_to(target_version_dir)))
                            logger.info(
                                "[%s v%d] Recovered %s (%d bytes)",
                                arxiv_id,
                                version,
                                dest.name,
                                len(content),
                            )
    except Exception as exc:
        logger.debug("[%s v%d] Not a tar archive or extract error: %s", arxiv_id, version, exc)

    return recovered_files


def run_salvage(
    staged_root: Path,
    stats_jsonl: Path,
    output_dir: Path | None = None,
    limit: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute salvage process for unready papers missing bibliography."""
    candidates = find_missing_bib_papers(staged_root, stats_jsonl)
    logger.info("Found %d papers missing bibliography", len(candidates))
    if limit is not None and limit > 0:
        candidates = candidates[:limit]
        logger.info("Limiting salvage run to %d papers", limit)

    checkpoint_file = staged_root.parent / "salvage_bbl_checkpoint.json"
    done_ids: set[str] = set()
    if checkpoint_file.is_file():
        try:
            done_ids = set(json.loads(checkpoint_file.read_text(encoding="utf-8")))
        except Exception:
            pass

    recovered_count = 0
    results: list[dict[str, Any]] = []

    for idx, cand in enumerate(candidates, 1):
        arxiv_id = cand["arxiv_id"]
        if arxiv_id in done_ids:
            logger.info("[%d/%d] Skipping %s (already in checkpoint)", idx, len(candidates), arxiv_id)
            continue

        paper_dir = staged_root / arxiv_id
        if not paper_dir.is_dir():
            logger.warning("[%d/%d] Directory not found for %s", idx, len(candidates), arxiv_id)
            continue

        paper_recovered = 0
        for version in cand["versions"]:
            vdir = paper_dir / f"v{version}"
            if not vdir.is_dir():
                vdir = paper_dir / "sources" / f"v{version}"
            if not vdir.is_dir():
                continue

            has_bib = any(p.suffix.lower() in (".bbl", ".bib") for p in vdir.rglob("*") if p.is_file())
            if has_bib:
                continue

            if dry_run:
                logger.info("[DRY RUN] Would fetch arXiv source for %s v%d", arxiv_id, version)
                continue

            files = fetch_and_extract_bbl(arxiv_id, version, vdir)
            if files:
                paper_recovered += len(files)
            time.sleep(RATE_LIMIT_DELAY)

        if paper_recovered > 0:
            recovered_count += 1
            logger.info("--> %s: Recovered %d files", arxiv_id, paper_recovered)

        done_ids.add(arxiv_id)
        if not dry_run:
            checkpoint_file.write_text(json.dumps(sorted(done_ids)), encoding="utf-8")

        results.append({"arxiv_id": arxiv_id, "recovered": paper_recovered})

    logger.info("Salvage completed. Recovered bibliography for %d/%d papers", recovered_count, len(candidates))
    return {
        "total_candidates": len(candidates),
        "papers_with_recovered_files": recovered_count,
        "results": results,
    }


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Salvage missing .bbl/.bib files from arXiv.")
    parser.add_argument(
        "--staged-dir",
        type=Path,
        default=Path("data/milestone2-dev/nguyen/staged_raw_full"),
        help="Path to staged raw directory",
    )
    parser.add_argument(
        "--stats-file",
        type=Path,
        default=Path("data/milestone2-dev/nguyen/test_tmp/schema21_full_salvage_final_20261116/paper_stats.jsonl"),
        help="Path to paper_stats.jsonl",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/milestone2-dev/nguyen/test_tmp/schema21_full_salvage_final_20261116"),
        help="Path to parser output directory",
    )
    parser.add_argument("--limit", type=int, default=None, help="Limit number of papers to process")
    parser.add_argument("--dry-run", action="store_true", help="Dry run without downloading or writing files")
    args = parser.parse_args()

    run_salvage(
        staged_root=args.staged_dir,
        stats_jsonl=args.stats_file,
        output_dir=args.output_dir,
        limit=args.limit,
        dry_run=args.dry_run,
    )

