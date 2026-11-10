"""Parallel, resumable end-to-end Milestone 2 runner."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
import threading
import time
import traceback
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from .hierarchy import build_tree
from .models import Node
from .store import PublicationStore, normalize_arxiv_id

PARSER_SCHEMA_VERSION = 4
BIBTEX_COLUMNS = (
    "arxiv_id",
    "citation_key",
    "entry_type",
    "title",
    "authors",
    "year",
    "doi",
    "journal",
    "url",
)


def _version_number(value: str | int) -> int:
    return int(str(value).lower().removeprefix("v"))


def discover_papers(input_root: Path) -> list[Path]:
    """Discover all paper directories in input_root.

    Supports both flat corpora (<input_root>/<paper_dir>) and corpora
    described by manifest.json (from preparationM2).
    """
    input_root = input_root.resolve()
    manifest_path = input_root / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            papers_dict = manifest.get("papers")
            if isinstance(papers_dict, dict) and papers_dict:
                discovered: list[Path] = []
                for aid, pinfo in papers_dict.items():
                    mpath = pinfo.get("metadata_path") if isinstance(pinfo, dict) else None
                    if mpath:
                        pdir = input_root / Path(mpath).parent
                        if pdir.is_dir() and (pdir / "metadata.json").is_file():
                            discovered.append(pdir)
                            continue
                    escaped = aid.replace(".", "-")
                    for cand in (input_root / escaped, input_root / aid):
                        if cand.is_dir() and (cand / "metadata.json").is_file():
                            discovered.append(cand)
                            break
                if discovered:
                    return sorted(set(discovered), key=lambda p: p.name)
        except Exception:
            pass

    return sorted(
        (
            path
            for path in input_root.iterdir()
            if path.is_dir() and (path / "metadata.json").is_file()
        ),
        key=lambda path: path.name,
    )


def load_version_specs(paper_dir: Path) -> tuple[str, list[dict[str, Any]]]:
    """Load paper version specifications.

    Supports:
    1. Direct metadata.json with 'versions' list.
    2. Parent manifest.json with 'record.versions' and 'version_states'.
    3. Filesystem scan of <paper_dir>/sources/v* and <paper_dir>/v*.
    """
    metadata = json.loads((paper_dir / "metadata.json").read_text(encoding="utf-8"))
    arxiv_id = normalize_arxiv_id(str(metadata.get("arxiv_id") or paper_dir.name))

    # Check manifest.json in corpus root if present
    manifest_path = paper_dir.parent / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            dotted = arxiv_id.replace("-", ".")
            paper_info = manifest.get("papers", {}).get(dotted) or manifest.get("papers", {}).get(arxiv_id)
            if paper_info:
                versions = paper_info.get("record", {}).get("versions", [])
                states = paper_info.get("version_states", {})
                specs = []
                for v in versions:
                    st = states.get(str(v), "unknown")
                    source_status = "ok" if st == "ready_tex" else st
                    specs.append({"version": v, "source_status": source_status})
                if specs:
                    return arxiv_id, sorted(specs, key=lambda item: _version_number(item["version"]))
        except Exception:
            pass

    specs = metadata.get("versions") or []
    if specs and isinstance(specs[0], dict):
        return arxiv_id, sorted(specs, key=lambda item: _version_number(item["version"]))

    # Scan directories: check sources/v* and v*
    sources_dir = paper_dir / "sources"
    search_dirs = [sources_dir, paper_dir] if sources_dir.is_dir() else [paper_dir]
    found_versions: set[int] = set()
    scanned_specs: list[dict[str, Any]] = []

    for sdir in search_dirs:
        for child in sdir.iterdir():
            if child.is_dir() and child.name.lower().startswith("v") and child.name[1:].isdigit():
                v_num = int(child.name[1:])
                if v_num not in found_versions:
                    found_versions.add(v_num)
                    receipt = sdir / f".{child.name}.receipt.json"
                    status = "ok"
                    if receipt.is_file():
                        try:
                            rdata = json.loads(receipt.read_text(encoding="utf-8"))
                            if rdata.get("status") in ("empty_no_tex", "error"):
                                status = rdata.get("status")
                        except Exception:
                            pass
                    elif not any(child.rglob("*.tex")):
                        status = "empty"
                    scanned_specs.append({"version": v_num, "source_status": status})

    return arxiv_id, sorted(scanned_specs, key=lambda item: _version_number(item["version"]))


def inventory(input_root: Path) -> dict[str, Any]:
    papers = discover_papers(input_root)
    status_counts: dict[str, int] = {}
    missing_version_dirs: list[str] = []
    versions = 0
    tex_files = 0
    bib_files = 0
    for paper_dir in papers:
        arxiv_id, specs = load_version_specs(paper_dir)
        versions += len(specs)
        for spec in specs:
            status = str(spec.get("source_status") or "unknown")
            status_counts[status] = status_counts.get(status, 0) + 1
            number = _version_number(spec["version"])
            version_dir = paper_dir / f"v{number}"
            if not version_dir.is_dir():
                version_dir = paper_dir / "sources" / f"v{number}"
            if not version_dir.is_dir():
                missing_version_dirs.append(f"{arxiv_id}/v{number}")
                continue
            tex_files += sum(1 for _ in version_dir.rglob("*.tex"))
            bib_files += sum(1 for _ in version_dir.rglob("*.bib"))
    return {
        "papers": len(papers),
        "versions": versions,
        "version_status_counts": dict(sorted(status_counts.items())),
        "missing_version_directories": missing_version_dirs,
        "tex_files": tex_files,
        "bib_files": bib_files,
    }


def _load_tv2_modules() -> tuple[Any, Any, Any]:
    try:
        from . import gather, normalize, bib
        return gather, normalize, bib
    except ImportError:
        package = __package__ or "src.m2"
        gather = importlib.import_module(f"{package}.gather")
        normalize = importlib.import_module(f"{package}.normalize")
        bib = importlib.import_module(f"{package}.bib")
        return gather, normalize, bib


def _entry_to_dict(entry: Any, arxiv_id: str) -> dict[str, Any]:
    if is_dataclass(entry):
        row = asdict(entry)
    elif isinstance(entry, dict):
        row = dict(entry)
    else:
        row = dict(vars(entry))
    row["arxiv_id"] = arxiv_id
    return row


class MemorySampler:
    """Periodically sample RSS for the runner and all worker descendants."""

    def __init__(self, interval_s: float = 0.25) -> None:
        self.interval_s = interval_s
        self.samples_mb: list[float] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        try:
            import psutil  # type: ignore

            self._psutil = psutil
        except ImportError:
            self._psutil = None

    def _sample_once(self) -> float:
        if self._psutil is None:
            return 0.0
        process = self._psutil.Process(os.getpid())
        processes = [process]
        try:
            processes.extend(process.children(recursive=True))
        except self._psutil.Error:
            pass
        total = 0
        for child in processes:
            try:
                total += child.memory_info().rss
            except self._psutil.Error:
                continue
        return total / (1024 * 1024)

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            self.samples_mb.append(self._sample_once())

    def start(self) -> None:
        if self._psutil is None:
            return
        self.samples_mb.append(self._sample_once())
        self._thread = threading.Thread(target=self._run, name="rss-sampler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=max(1.0, self.interval_s * 4))
        self.samples_mb.append(self._sample_once())

    @property
    def peak_mb(self) -> float | None:
        return round(max(self.samples_mb), 3) if self.samples_mb else None

    @property
    def average_mb(self) -> float | None:
        return round(sum(self.samples_mb) / len(self.samples_mb), 3) if self.samples_mb else None


def _normalize_tree(node: Node, normalize_module: Any, rename_map: dict[str, str]) -> None:
    content = node.content
    content = normalize_module.rename_cites(content, rename_map)
    content = normalize_module.normalize_math(content)
    content = normalize_module.clean(content)
    node.content = content
    for child in node.children:
        _normalize_tree(child, normalize_module, rename_map)
    node.children = [
        child for child in node.children if child.kind != "sentence" or child.content.strip()
    ]


def _rename_map_for_version(rename_maps: Any, version: int) -> dict[str, str]:
    if not isinstance(rename_maps, dict):
        return {}
    per_version = rename_maps.get(version) or rename_maps.get(f"v{version}")
    if isinstance(per_version, dict):
        return per_version
    if all(isinstance(value, str) for value in rename_maps.values()):
        return rename_maps
    return {}


def process_paper(
    paper_dir_text: str,
    output_root_text: str,
    force: bool = False,
) -> dict[str, Any]:
    started = time.perf_counter()
    paper_dir = Path(paper_dir_text)
    output_root = Path(output_root_text)
    arxiv_id, specs = load_version_specs(paper_dir)
    publication_dir = output_root / arxiv_id
    if (publication_dir / "_SUCCESS").is_file() and not force:
        previous: dict[str, Any] | None = None
        try:
            previous = json.loads((publication_dir / "stats.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            pass
        else:
            if not isinstance(previous, dict):
                previous = None
            elif (previous.get("parser_schema_version") != PARSER_SCHEMA_VERSION
                  or not isinstance(previous.get("version_status"), dict)):
                previous = None
        if previous is not None:
            unresolved = previous.get("unresolved_citation_keys") or {}
            return {
                "arxiv_id": arxiv_id,
                "status": "skipped",
                "seconds": 0.0,
                "versions": int(previous.get("versions_seen", len(specs))),
                "versions_parsed": int(previous.get("versions_parsed", 0)),
                "empty_versions": len(previous.get("empty_versions") or []),
                "version_status_counts": dict(Counter(previous["version_status"].values())),
                "elements_before_dedup": int(previous.get("elements_before_dedup", 0)),
                "elements_after_dedup": int(previous.get("elements_after_dedup", 0)),
                "bibtex_entries_before_dedup": int(
                    previous.get("bibtex_entries_before_dedup", 0)
                ),
                "bibtex_entries_after_dedup": int(
                    previous.get("bibtex_entries_after_dedup", 0)
                ),
                "unresolved_citation_keys": (
                    sum(len(keys) for keys in unresolved.values())
                    if isinstance(unresolved, dict)
                    else int(unresolved)
                ),
            }

    gather_module, normalize_module, bib_module = _load_tv2_modules()
    gathered: dict[int, Any] = {}
    entries_by_version: dict[int, Any] = {}
    version_status: dict[int, str] = {}

    for spec in specs:
        version = _version_number(spec["version"])
        status = str(spec.get("source_status") or "unknown")
        version_dir = paper_dir / f"v{version}"
        if not version_dir.is_dir():
            version_dir = paper_dir / "sources" / f"v{version}"

        has_tex = version_dir.is_dir() and any(version_dir.rglob("*.tex"))
        if not has_tex:
            version_status[version] = (
                "empty_no_tex" if status in ("empty", "empty_no_tex", "pdf_only") else "blocked_input"
            )
            continue

        result = gather_module.flatten(version_dir)
        if not getattr(result, "text", "").strip():
            version_status[version] = "empty_gathered_text"
            continue
        gathered[version] = result
        entries_by_version[version] = bib_module.extract(version_dir, result.text)
        version_status[version] = "gathered"

    unified_entries, rename_maps = bib_module.dedup(entries_by_version)
    if isinstance(unified_entries, dict):
        unified_entries = list(unified_entries.values())

    bibtex_rows = [
        {col: _entry_to_dict(entry, arxiv_id).get(col) for col in BIBTEX_COLUMNS}
        for entry in unified_entries
    ]
    unified_keys = {
        str(row.get("citation_key"))
        for row in bibtex_rows
        if row.get("citation_key") is not None
    }
    cite_keys = getattr(normalize_module, "cite_keys", None)
    unresolved_citation_keys: dict[str, list[str]] = {}
    store = PublicationStore(arxiv_id)
    gather_stats: dict[str, Any] = {}

    for spec in specs:
        version = _version_number(spec["version"])
        if version not in gathered:
            store.record_empty_version(version)
            continue
        result = gathered[version]
        tree = build_tree(result.text, normalize_module.split_sentences)
        _normalize_tree(tree, normalize_module, _rename_map_for_version(rename_maps, version))
        if callable(cite_keys):
            cited = {
                key
                for node, _ in tree.walk()
                for key in cite_keys(node.content)
            }
            missing = sorted(key for key in cited if key != "*" and key not in unified_keys)
            if missing:
                unresolved_citation_keys[f"v{version}"] = missing
        store.add_version(version, tree)
        gather_stats[f"v{version}"] = {
            "root": result.root,
            "used_files": [str(path) for path in result.used_files],
            "unused_files": [str(path) for path in result.unused_files],
            "used_file_count": len(result.used_files),
            "unused_file_count": len(result.unused_files),
            "missing_files": list(getattr(result, "missing_files", [])),
            "cyclic_includes": list(getattr(result, "cyclic_includes", [])),
            "non_utf8_files": list(getattr(result, "non_utf8_files", [])),
            "root_candidates": list(getattr(result, "root_candidates", [])),
        }
        version_status[version] = "parsed"

    entries_before_dedup = sum(len(entries) for entries in entries_by_version.values())
    source_counter = getattr(bib_module, "source_counts", None)
    bibtex_source_counts = source_counter(entries_by_version) if callable(source_counter) else {}

    store.write(
        output_root,
        bibtex_rows,
        {
            "parser_schema_version": PARSER_SCHEMA_VERSION,
            "version_status": version_status,
            "gather": gather_stats,
            "bibtex_entries_before_dedup": entries_before_dedup,
            "bibtex_entries_after_dedup": len(bibtex_rows),
            "bibtex_source_counts_before_dedup": bibtex_source_counts,
            "unresolved_citation_keys": unresolved_citation_keys,
        },
    )
    return {
        "arxiv_id": arxiv_id,
        "status": "ok",
        "seconds": round(time.perf_counter() - started, 6),
        "versions": len(specs),
        "versions_parsed": store.stats.versions_parsed,
        "empty_versions": len(store.stats.empty_versions),
        "version_status_counts": dict(Counter(version_status.values())),
        "elements_before_dedup": store.stats.elements_before_dedup,
        "elements_after_dedup": len(store.elements),
        "bibtex_entries_before_dedup": entries_before_dedup,
        "bibtex_entries_after_dedup": len(bibtex_rows),
        "unresolved_citation_keys": sum(
            len(keys) for keys in unresolved_citation_keys.values()
        ),
    }


def _directory_size(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _write_paper_stats_jsonl(output_root: Path, arxiv_ids: list[str]) -> int:
    """Collect every completed publication's full ``stats.json`` into one file."""
    destination = output_root / "paper_stats.jsonl"
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    records = 0
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        for arxiv_id in sorted(set(arxiv_ids)):
            source = output_root / arxiv_id / "stats.json"
            try:
                stats = json.loads(source.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            handle.write(json.dumps(stats, ensure_ascii=False) + "\n")
            records += 1
    os.replace(temporary, destination)
    return records


def export_parquet_tables(
    output_root: Path,
    input_root: Path | None = None,
    destination: Path | None = None,
    shard_size: int = 50,
) -> Path:
    """Publish verified Parquet tables from completed M2 runs.

    Exports the 3 core Milestone 2 tables (elements, hierarchy, bibtex)
    and, if input_root contains M1 metadata, also papers and references.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    output_root = output_root.resolve()
    dest = (destination or (output_root / "tables")).resolve()
    dest.mkdir(parents=True, exist_ok=True)

    completed_ids = sorted([
        p.name for p in output_root.iterdir()
        if p.is_dir() and (p / "_SUCCESS").is_file()
    ])

    string, strings, integer = pa.string(), pa.list_(pa.string()), pa.int64()
    arxiv_id_field = pa.field("arxiv_id", string, nullable=False)
    element_id_field = pa.field("element_id", string, nullable=False)

    schemas = {
        "elements": pa.schema([
            element_id_field,
            arxiv_id_field,
            ("kind", string),
            ("content", string),
        ]),
        "hierarchy": pa.schema([
            arxiv_id_field,
            ("version", integer),
            element_id_field,
            pa.field("parent_id", string, nullable=False),
        ]),
        "bibtex": pa.schema([
            arxiv_id_field,
            pa.field("citation_key", string, nullable=False),
            ("entry_type", string),
            ("title", string),
            ("authors", strings),
            ("year", integer),
            ("doi", string),
            ("journal", string),
            ("url", string),
        ]),
    }

    total_rows: dict[str, int] = dict.fromkeys(schemas, 0)

    for table_name, schema in schemas.items():
        table_dir = dest / table_name
        table_dir.mkdir(parents=True, exist_ok=True)

        for shard_idx, start in enumerate(range(0, max(1, len(completed_ids)), shard_size)):
            shard_ids = completed_ids[start:start + shard_size]
            rows: list[dict[str, Any]] = []
            for cid in shard_ids:
                jsonl_file = output_root / cid / f"{table_name}.jsonl"
                if not jsonl_file.is_file():
                    continue
                with jsonl_file.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            rows.append(json.loads(line))

            part_file = table_dir / f"part-{shard_idx:05d}.parquet"
            if rows:
                pydict = {field.name: [r.get(field.name) for r in rows] for field in schema}
                table = pa.Table.from_pydict(pydict, schema=schema)
                pq.write_table(table, part_file)
                total_rows[table_name] += len(rows)
            else:
                empty_dict = {field.name: [] for field in schema}
                table = pa.Table.from_pydict(empty_dict, schema=schema)
                pq.write_table(table, part_file)

    manifest = {
        "schema_version": "m2-published-tables-1.0",
        "publications_included": len(completed_ids),
        "tables": {name: {"rows": total_rows[name]} for name in schemas},
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return dest


def run(args: argparse.Namespace) -> int:
    input_root = Path(args.input).resolve()
    if not input_root.is_dir():
        raise FileNotFoundError(f"Input directory does not exist: {input_root}")

    if args.inventory:
        result = inventory(input_root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    _load_tv2_modules()
    output_root = Path(args.output).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    stats_path = output_root / "m2_stats.json"
    try:
        previous_summary = json.loads(stats_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        previous_summary = {}
    papers = discover_papers(input_root)
    if args.limit is not None:
        papers = papers[: args.limit]
    versions_requested = sum(len(load_version_specs(paper)[1]) for paper in papers)

    started = time.perf_counter()
    memory = MemorySampler()
    memory.start()
    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    workers = args.workers or max(1, (os.cpu_count() or 2) - 1)

    try:
        if workers == 1:
            for index, paper in enumerate(papers, start=1):
                try:
                    result = process_paper(str(paper), str(output_root), args.force)
                    results.append(result)
                    print(f"[{index}/{len(papers)}] {result['arxiv_id']}: {result['status']}")
                except Exception as error:
                    record = {
                        "paper": paper.name,
                        "error": f"{type(error).__name__}: {error}",
                        "traceback": traceback.format_exc(),
                    }
                    errors.append(record)
                    print(f"[{index}/{len(papers)}] {paper.name}: ERROR {error}", file=sys.stderr)
        else:
            with ProcessPoolExecutor(max_workers=workers) as executor:
                futures = {
                    executor.submit(process_paper, str(paper), str(output_root), args.force): paper
                    for paper in papers
                }
                for index, future in enumerate(as_completed(futures), start=1):
                    paper = futures[future]
                    try:
                        result = future.result()
                        results.append(result)
                        print(f"[{index}/{len(futures)}] {result['arxiv_id']}: {result['status']}")
                    except Exception as error:
                        record = {
                            "paper": paper.name,
                            "error": f"{type(error).__name__}: {error}",
                            "traceback": traceback.format_exc(),
                        }
                        errors.append(record)
                        print(f"[{index}/{len(futures)}] {paper.name}: ERROR {error}", file=sys.stderr)
    finally:
        memory.stop()

    wall_time = time.perf_counter() - started
    freshly_processed = [row for row in results if row["status"] == "ok"]
    completed = [row for row in results if row["status"] in {"ok", "skipped"}]
    skipped = [row for row in results if row["status"] == "skipped"]
    paper_stats_records = _write_paper_stats_jsonl(
        output_root, [str(row["arxiv_id"]) for row in completed]
    )
    last_run = {
        "wall_time_s": round(wall_time, 3),
        "avg_seconds_per_processed_paper": (
            round(
                sum(row["seconds"] for row in freshly_processed) / len(freshly_processed),
                6,
            )
            if freshly_processed
            else None
        ),
        "peak_ram_mb": memory.peak_mb,
        "avg_ram_mb": memory.average_mb,
        "workers": workers,
        "papers_freshly_processed": len(freshly_processed),
        "papers_skipped": len(skipped),
    }
    full_benchmark = len(freshly_processed) == len(papers) and not errors
    previous_benchmark = previous_summary.get("benchmark")
    if not isinstance(previous_benchmark, dict) and previous_summary:
        previous_benchmark = {
            "complete_corpus_run": (
                previous_summary.get("papers_processed")
                == previous_summary.get("papers_requested")
                and previous_summary.get("papers_failed", 0) == 0
            ),
            "wall_time_s": previous_summary.get("wall_time_s"),
            "avg_seconds_per_processed_paper": previous_summary.get(
                "avg_seconds_per_processed_paper"
            ),
            "peak_ram_mb": previous_summary.get("peak_ram_mb"),
            "avg_ram_mb": previous_summary.get("avg_ram_mb"),
            "workers": previous_summary.get("workers"),
            "papers_requested": previous_summary.get("papers_requested"),
            "versions_requested": previous_summary.get("versions_requested"),
        }
    if isinstance(previous_benchmark, dict) and (
        previous_benchmark.get("papers_requested", len(papers)) != len(papers)
        or previous_benchmark.get("versions_requested", versions_requested)
        != versions_requested
    ):
        previous_benchmark = None
    if full_benchmark or not isinstance(previous_benchmark, dict):
        benchmark = {
            "complete_corpus_run": full_benchmark,
            "papers_requested": len(papers),
            "versions_requested": versions_requested,
            **{
                key: last_run[key]
                for key in (
                    "wall_time_s",
                    "avg_seconds_per_processed_paper",
                    "peak_ram_mb",
                    "avg_ram_mb",
                    "workers",
                )
            },
        }
    else:
        benchmark = previous_benchmark

    versions_parsed = sum(row.get("versions_parsed", 0) for row in completed)
    version_status_counts: Counter[str] = Counter()
    for row in completed:
        version_status_counts.update(row["version_status_counts"])
    summary = {
        "parser_schema_version": PARSER_SCHEMA_VERSION,
        "papers_requested": len(papers),
        "papers_processed": len(completed),
        "papers_freshly_processed": len(freshly_processed),
        "papers_skipped": len(skipped),
        "papers_failed": len(errors),
        "parse_success_rate": len(completed) / len(papers) if papers else 0.0,
        "versions_requested": versions_requested,
        "version_parse_coverage": (
            versions_parsed / versions_requested
            if versions_requested
            else 0.0
        ),
        "versions_parsed": versions_parsed,
        "empty_versions": sum(row.get("empty_versions", 0) for row in completed),
        "version_status_counts": dict(sorted(version_status_counts.items())),
        "elements_before_dedup": sum(
            row.get("elements_before_dedup", 0) for row in completed
        ),
        "elements_after_dedup": sum(
            row.get("elements_after_dedup", 0) for row in completed
        ),
        "bibtex_entries_before_dedup": sum(
            row.get("bibtex_entries_before_dedup", 0) for row in completed
        ),
        "bibtex_entries_after_dedup": sum(
            row.get("bibtex_entries_after_dedup", 0) for row in completed
        ),
        "unresolved_citation_keys": sum(
            row.get("unresolved_citation_keys", 0) for row in completed
        ),
        "paper_stats_file": "paper_stats.jsonl",
        "paper_stats_records": paper_stats_records,
        "wall_time_s": benchmark.get("wall_time_s"),
        "avg_seconds_per_processed_paper": benchmark.get(
            "avg_seconds_per_processed_paper"
        ),
        "peak_ram_mb": benchmark.get("peak_ram_mb"),
        "avg_ram_mb": benchmark.get("avg_ram_mb"),
        "output_bytes": _directory_size(output_root),
        "workers": benchmark.get("workers"),
        "benchmark": benchmark,
        "last_run": last_run,
    }
    temporary_stats = stats_path.with_suffix(".json.tmp")
    temporary_stats.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    os.replace(temporary_stats, stats_path)
    with (output_root / "errors.jsonl").open("w", encoding="utf-8") as handle:
        for error in errors:
            handle.write(json.dumps(error, ensure_ascii=False) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if errors:
        return 1

    if args.parquet:
        try:
            parquet_dest = export_parquet_tables(output_root, input_root=input_root)
            print(f"Parquet tables exported to: {parquet_dest}")
        except Exception as p_err:
            print(f"Parquet export failed: {p_err}", file=sys.stderr)
            return 1

    if args.archive:
        archive = archive_output(output_root, None if args.archive == "auto" else Path(args.archive))
        print(f"Archive written: {archive} ({archive.stat().st_size / 1e6:.1f} MB)")

    return 0


def archive_output(output_root: Path, archive_path: Path | None = None) -> Path:
    """Pack ``output_root`` into ``<output>.tar.gz`` for sharing (Drive, M3)."""
    import tarfile

    output_root = output_root.resolve()
    if archive_path is None:
        archive_path = output_root.parent / f"{output_root.name}.tar.gz"
    archive_path = archive_path.resolve()
    if output_root in archive_path.parents:
        raise ValueError(f"Archive must be outside the output directory: {archive_path}")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = archive_path.with_name(archive_path.name + ".part")
    with tarfile.open(temporary, "w:gz", compresslevel=6) as tar:
        tar.add(output_root, arcname=output_root.name)
    os.replace(temporary, archive_path)
    return archive_path


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="M1 raw directory")
    parser.add_argument("--output", default="processed", help="M2 output directory")
    parser.add_argument("--workers", type=int, default=None)
    parser.add_argument("--limit", type=int, default=None, help="Process the first N papers")
    parser.add_argument("--force", action="store_true", help="Reprocess completed papers")
    parser.add_argument(
        "--parquet",
        action="store_true",
        help="Export Parquet tables (elements, hierarchy, bibtex) after parsing",
    )
    parser.add_argument(
        "--archive",
        nargs="?",
        const="auto",
        default=None,
        metavar="PATH",
        help="After the run, also pack the output folder into a .tar.gz "
        "(default: <output>.tar.gz next to the output folder)",
    )
    parser.add_argument(
        "--inventory",
        action="store_true",
        help="Inspect M1 data without requiring the teammate modules",
    )
    return parser


def main() -> int:
    return run(build_argument_parser().parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
