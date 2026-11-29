"""Replay M1 transport faults and benchmark M2 on a prepared, local M1 snapshot."""
import argparse
from collections import Counter
from contextlib import ExitStack
from dataclasses import asdict
import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import requests

from src.crawling.download import download_version
from src.m2 import gather, run_m2


def crawl_sample(payload):
    cases = {
        "complete": [(200, payload)],
        "short_then_complete": [(200, payload[:100]), (200, payload)],
        "short_twice": [(200, payload[:100])] * 2,
        "html_then_complete": [(200, b"<!DOCTYPE html><html>temporarily unavailable</html>"), (200, payload)],
        "server_error_then_complete": [(503, b""), (200, payload)],
        "missing": [(404, b"")],
    }
    policy = dict(timeout_seconds=10, max_attempts=2, arxiv_delay_seconds=3.1,
                  s2_delay_seconds=1, backoff_cap_seconds=10, user_agent="offline-replay")
    results = {}
    for name, trace in cases.items():
        responses = []
        for status, body in trace:
            response = requests.Response()
            response.status_code = status
            response.headers["Content-Length"] = str(len(payload) if body == payload[:100] else len(body))
            response.raw = BytesIO(body)
            responses.append(response)
        with TemporaryDirectory() as temp, ExitStack() as stack:
            dest = Path(temp) / "v1"
            stack.enter_context(patch("src.crawling.download.requests.get", side_effect=responses))
            stack.enter_context(patch("src.crawling.download.time.sleep"))
            row = download_version("2609.02834", 1, dest, policy=policy)
            files = list(dest.rglob("*.tex"))
            results[name] = dict(status=row["status"], attempts=row["attempts"],
                                 exact_bytes=len(files) == 1 and files[0].read_bytes() == payload)
    return results


def parser_sample(root, rounds):
    papers = sorted(p for p in root.iterdir() if (p / "metadata.json").is_file())[:20]
    versions = [v for p in papers for v in sorted((p / "sources").glob("v*")) if v.is_dir()]
    digest = hashlib.sha256()
    seconds = []
    for turn in range(rounds):
        elapsed = 0
        for version in versions:
            start = perf_counter()
            result = gather.flatten(version)
            elapsed += perf_counter() - start
            if turn == 0:
                digest.update(json.dumps(asdict(result), sort_keys=True).encode())
        seconds.append(round(elapsed, 4))
    totals = Counter()
    tables = hashlib.sha256()
    with TemporaryDirectory() as temp:
        for paper in papers:
            row = run_m2.process_paper(str(paper), temp)
            for key in ("export_ready", "versions_parsed", "unresolved_citation_keys",
                        "elements_after_dedup", "bibtex_entries_after_dedup"):
                totals[key] += row[key]
            for name in ("elements", "hierarchy", "bibtex"):
                path = Path(temp) / paper.name / (name + ".jsonl")
                tables.update(hashlib.sha256(path.read_bytes()).digest())
    return dict(papers=len(papers), versions=len(versions), gather_seconds=seconds,
                gather_sha256=digest.hexdigest(), tables_sha256=tables.hexdigest(), **totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--m2-only", action="store_true", help="Use any prepared account snapshot")
    args = parser.parse_args()
    results = {}
    if not args.m2_only:
        source = args.input / "2609-02834/sources/v1/dualalgebraic.tex"
        results["m1"] = crawl_sample(source.read_bytes())
    results["m2"] = parser_sample(args.input, args.rounds)
    print(json.dumps(results, indent=2))
