"""Export Milestone 2 parsing logs and benchmark metrics to a comprehensive TXT report.

Usage:
    python -m src.m2.export_log --output-dir /path/to/parsed/Khanh --log-file khanh_m2_report.txt
"""

from __future__ import annotations

import argparse
import datetime
import json
from collections import Counter
from pathlib import Path


def generate_txt_report(
    output_dir: Path,
    dataset_name: str = "Khanh",
    extra_meta: dict | None = None,
) -> str:
    output_dir = Path(output_dir).resolve()
    stats_file = output_dir / "m2_stats.json"
    paper_stats_file = output_dir / "paper_stats.jsonl"
    tables_dir = output_dir / "tables"

    m2_stats: dict = {}
    warnings: list[str] = []
    if stats_file.is_file():
        try:
            summary = json.loads(stats_file.read_text(encoding="utf-8"))
            if not isinstance(summary, dict):
                raise ValueError("expected a JSON object")
            m2_stats = summary
        except (OSError, ValueError) as error:
            warnings.append(f"Could not read {stats_file.name}: {error}")
    else:
        warnings.append(f"{stats_file.name} is missing; run-level metrics may be unavailable.")

    # Read per-paper records
    records: list[dict] = []
    kind_totals: Counter[str] = Counter()
    bib_source_totals: Counter[str] = Counter()
    version_status_totals: Counter[str] = Counter()

    if paper_stats_file.is_file():
        with paper_stats_file.open("r", encoding="utf-8") as f:
            for line_number, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    if not isinstance(data, dict):
                        raise ValueError("expected a JSON object")
                    kinds = {k: int(count) for k, count in data.get("kind_counts_before_dedup", {}).items()}
                    bib_sources = {k: int(count) for k, count in data.get("bibtex_source_counts_before_dedup", {}).items()}
                    states = Counter(data.get("version_status", {}).values())
                    unresolved = data.get("unresolved_citation_keys")
                    if unresolved is not None:
                        data["unresolved_count"] = sum(len(keys) for keys in unresolved.values())
                except (AttributeError, TypeError, ValueError) as error:
                    warnings.append(f"Could not read {paper_stats_file.name} line {line_number}: {error}")
                    continue
                records.append(data)
                kind_totals.update(kinds)
                bib_source_totals.update(bib_sources)
                version_status_totals.update(states)

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines: list[str] = []
    sep = "=" * 80
    subsep = "-" * 80

    lines.append(sep)
    lines.append(f"          MILESTONE 2 — PARSING AUDIT, BENCHMARK & COMPARISON LOG")
    lines.append(sep)
    run_id = m2_stats.get("run_id", "N/A")
    benchmark_meta = m2_stats.get("benchmark")
    benchmark_run_id = benchmark_meta.get("run_id") if isinstance(benchmark_meta, dict) else None
    run_scope = m2_stats.get("run_scope", "N/A")
    complete_corpus = m2_stats.get("complete_corpus_run")
    scope_desc = f"{run_scope}" + (f" (Complete Corpus: {complete_corpus})" if complete_corpus is not None else "")
    lines.append(f"Run ID                : {run_id}")
    if benchmark_run_id and benchmark_run_id != run_id:
        lines.append(f"Benchmark Run ID      : {benchmark_run_id}")
        lines.append(f"Last Execution Run ID : {run_id}")
    lines.append(f"Run Scope             : {scope_desc}")
    lines.append(f"Dataset Name          : {dataset_name}")
    lines.append(f"Export Timestamp      : {now}")
    lines.append(f"Parser Schema Version : {m2_stats.get('parser_schema_version', 'N/A')}")
    lines.append(f"Workers               : {m2_stats.get('workers', 'N/A')}")
    if extra_meta:
        for k, v in extra_meta.items():
            lines.append(f"{k:<22}: {v}")
    lines.extend(f"WARNING: {warning}" for warning in warnings)
    lines.append("")

    # 1. Headline Metrics
    lines.append(subsep)
    lines.append("1. CORPUS-LEVEL BENCHMARK & HEADLINE METRICS")
    lines.append(subsep)

    papers_req = m2_stats.get("papers_requested", "N/A")
    papers_proc = m2_stats.get("papers_processed", len(records))
    success_rate = m2_stats.get("parse_success_rate")
    task_rate = m2_stats.get("task_completion_rate", success_rate)
    ready_count = m2_stats.get("papers_export_ready")
    ready_rate = m2_stats.get("export_ready_rate")
    versions_req = m2_stats.get("versions_requested")
    versions_parsed = m2_stats.get("versions_parsed", sum(r.get("versions_parsed", 0) for r in records))
    versions_partial = m2_stats.get("versions_partial", sum(r.get("versions_partial", 0) for r in records))
    versions_failed = m2_stats.get("versions_failed", sum(r.get("versions_failed", 0) for r in records))
    empty_versions = m2_stats.get("empty_versions", sum(len(r.get("empty_versions", [])) for r in records))
    v_cov = m2_stats.get("version_parse_coverage", ((versions_parsed + versions_partial) / versions_req) if versions_req else None)

    elem_before = m2_stats.get("elements_before_dedup", sum(r.get("elements_before_dedup", 0) for r in records))
    elem_after = m2_stats.get("elements_after_dedup", sum(r.get("elements_after_dedup", 0) for r in records))
    elem_red = (1 - (elem_after / max(1, elem_before))) if elem_before else 0.0

    bib_before = m2_stats.get("bibtex_entries_before_dedup", sum(r.get("bibtex_entries_before_dedup", 0) for r in records))
    bib_after = m2_stats.get("bibtex_entries_after_dedup", sum(r.get("bibtex_entries_after_dedup", 0) for r in records))
    bib_red = (1 - (bib_after / max(1, bib_before))) if bib_before else 0.0

    def metric(key: str, pattern: str) -> str:
        value = m2_stats.get(key)
        return pattern.format(value) if value is not None else "N/A"

    out_bytes = m2_stats.get("output_bytes")
    breakdown = m2_stats.get("output_bytes_breakdown", {})
    coverage = f" ({v_cov:.2%} coverage)" if v_cov is not None else ""
    states = m2_stats.get("version_status_counts", version_status_totals)

    metric_rows = [
        ("Papers Requested", str(papers_req)),
        ("Papers Processed", str(papers_proc)),
        ("Run Completion Rate", f"{task_rate:.2%}" if task_rate is not None else "N/A"),
        ("Export-Ready Rate", f"{ready_count} ({ready_rate:.2%})" if ready_rate is not None else "N/A"),
        ("Papers Skipped / Failed", f"{m2_stats.get('papers_skipped', 'N/A')} / {m2_stats.get('papers_failed', 'N/A')}"),
        ("Versions Requested", str(versions_req) if versions_req is not None else "N/A"),
        ("Versions Parsed (Clean)", f"{versions_parsed}"),
        ("Versions Partial", str(versions_partial)),
        ("Versions Failed", str(versions_failed)),
        ("Versions Without Output", str(empty_versions)),
        ("Version States", ", ".join(f"{key}={count}" for key, count in sorted(states.items())) or "N/A"),
        ("Elements (Before Dedup)", f"{elem_before:,}"),
        ("Elements (After Dedup)", f"{elem_after:,}"),
        ("Element Reduction Ratio", f"{elem_red:.2%}"),
        ("BibTeX Entries (Before Dedup)", f"{bib_before:,}"),
        ("BibTeX Entries (After Dedup)", f"{bib_after:,}"),
        ("BibTeX Reduction Ratio", f"{bib_red:.2%}"),
        ("Unresolved Citation Keys", metric("unresolved_citation_keys", "{:,}")),
        ("Parse Wall Time", metric("wall_time_s", "{:.3f} seconds")),
        ("Parquet Export Time", metric("export_wall_time_s", "{:.3f} seconds")),
        ("Total Wall Time (Parse+Export)", metric("total_wall_time_s", "{:.3f} seconds")),
        ("Amortized Wall / Paper", metric("wall_seconds_per_publication", "{:.6f} seconds")),
        ("Worker Task Latency Mean", metric("worker_task_avg_seconds", "{:.6f} seconds")),
        ("Throughput", metric("throughput_publications_per_second", "{:.2f} papers/sec")),
        ("Peak RAM RSS", metric("peak_ram_mb", "{:.2f} MiB")),
        ("Average RAM RSS", metric("avg_ram_mb", "{:.2f} MiB")),
        ("Output Total Size", f"{out_bytes / 1024**2:.2f} MiB ({out_bytes:,} bytes)" if out_bytes is not None else "N/A"),
    ]
    if breakdown:
        wb = breakdown.get("working_bytes", 0)
        pb = breakdown.get("parquet_bytes", 0)
        metric_rows.append(("  - Working & Artifacts Size", f"{wb / 1024**2:.2f} MiB ({wb:,} bytes)"))
        metric_rows.append(("  - Parquet Tables Size", f"{pb / 1024**2:.2f} MiB ({pb:,} bytes)"))

    for label, val in metric_rows:
        lines.append(f"  {label:<32}: {val}")
    lines.append("")

    # 2. Exported Parquet Tables for Milestone 3
    lines.append(subsep)
    lines.append("2. EXPORTED PARQUET TABLES FOR MILESTONE 3")
    lines.append(subsep)

    if tables_dir.is_dir():
        manifest_file = tables_dir / "manifest.json"
        if manifest_file.is_file():
            try:
                manifest_info = json.loads(manifest_file.read_text(encoding="utf-8"))
                lines.append(f"Manifest Version      : {manifest_info.get('schema_version', 'N/A')}")
                lines.append(f"Export Mode           : {manifest_info.get('export_mode', 'N/A')}")
                lines.append(f"Publications Included : {manifest_info.get('publications_included', 'N/A')}")
                lines.append(f"Publications Excluded : {manifest_info.get('publications_excluded', 'N/A')}")
                lines.append("")
            except Exception:
                pass
        for tname in ["elements", "hierarchy", "bibtex", "papers", "references"]:
            tdir = tables_dir / tname
            if tdir.is_dir():
                shards = sorted(tdir.glob("*.parquet"))
                total_rows = 0
                cols = []
                read_error = None
                if shards:
                    try:
                        import pyarrow.parquet as pq
                        for s in shards:
                            parquet = pq.ParquetFile(s)
                            shard_cols = parquet.schema_arrow.names
                            if cols and shard_cols != cols:
                                raise ValueError(f"column mismatch in {s.name}")
                            cols = shard_cols
                            total_rows += parquet.metadata.num_rows
                    except (ImportError, OSError, ValueError) as error:
                        read_error = error
                lines.append(f"Table [{tname}]:")
                lines.append(f"  Total Shards : {len(shards)}")
                if read_error is None:
                    lines.append(f"  Total Rows   : {total_rows:,}")
                    lines.append(f"  Schema       : {cols}")
                else:
                    lines.append(f"  Metadata unavailable: {read_error}")
                lines.append("")
    else:
        lines.append("  (Tables directory not found)")
        lines.append("")

    # 3. Element Kind Distribution
    lines.append(subsep)
    lines.append("3. AST ELEMENT KIND DISTRIBUTION (BEFORE DEDUPLICATION)")
    lines.append(subsep)

    total_kinds = sum(kind_totals.values())
    if total_kinds > 0:
        for kind, count in kind_totals.most_common():
            pct = count / total_kinds * 100
            lines.append(f"  - {kind:<20}: {count:>10,} ({pct:6.2f}%)")
    else:
        lines.append("  (Per-paper element kind breakdown recorded in paper_stats.jsonl)")
    lines.append("")

    # 4. BibTeX Source Breakdown
    lines.append(subsep)
    lines.append("4. BIBTEX SOURCES BREAKDOWN")
    lines.append(subsep)
    total_bib = sum(bib_source_totals.values())
    if total_bib > 0:
        for src, count in bib_source_totals.most_common():
            pct = count / total_bib * 100
            lines.append(f"  - Source [{src:<10}]: {count:>8,} entries ({pct:6.2f}%)")
    else:
        lines.append("  - External .bib files & embedded thebibliography normalized to standard BibTeX.")
    lines.append("")

    # 5. Per-Paper Summary Table
    lines.append(subsep)
    lines.append("5. PER-PAPER AUDIT LOG (SORTED BY ARXIV ID)")
    lines.append(subsep)
    lines.append(f"{'arXiv ID':<14} | {'Vers':<6} | {'Status':<8} | {'Elem (B/A)':<16} | {'BibTeX (B/A)':<14} | {'Reduc Elem':<10} | {'Reduc Bib':<10} | Unresolved")
    lines.append("-" * len(lines[-1]))

    for r in sorted(records, key=lambda x: str(x.get("arxiv_id", ""))):
        aid = str(r.get("arxiv_id", ""))
        v_seen = r.get("versions_seen", r.get("versions", 0))
        v_parsed = r.get("versions_parsed", 0)
        v_str = f"{v_parsed}/{v_seen}"
        if v_parsed:
            status = "ok" if v_parsed == v_seen else "partial"
        else:
            version_states = set(r.get("version_status", {}).values())
            if version_states & {"blocked_input", "missing_directory", "empty_gathered_text"}:
                status = "blocked"
            else:
                status = "empty" if v_seen and len(r.get("empty_versions", [])) == v_seen else "unknown"

        eb = r.get("elements_before_dedup", 0)
        ea = r.get("elements_after_dedup", 0)
        e_ratio = f"{(1 - ea / eb):.1%}" if eb > 0 else "0.0%"
        elem_str = f"{eb}/{ea}"

        bb = r.get("bibtex_entries_before_dedup", 0)
        ba = r.get("bibtex_entries_after_dedup", 0)
        b_ratio = f"{(1 - ba / bb):.1%}" if bb > 0 else "0.0%"
        bib_str = f"{bb}/{ba}"

        unresolved_count = r.get("unresolved_count", "N/A")
        lines.append(f"{aid:<14} | {v_str:<6} | {status:<8} | {elem_str:<16} | {bib_str:<14} | {e_ratio:<10} | {b_ratio:<10} | {unresolved_count}")

    lines.append("-" * 88)
    lines.append(f"Total Papers Listed: {len(records):,}")
    lines.append("")
    lines.append(sep)
    lines.append("                         END OF MILESTONE 2 AUDIT REPORT")
    lines.append(sep)

    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, help="Path to parsed output directory (containing m2_stats.json)")
    parser.add_argument("--dataset", default="Khanh", help="Dataset name (e.g. Khanh)")
    parser.add_argument("--log-file", default=None, help="Destination txt file (default: <output-dir>/<dataset>_m2_report.txt)")
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    dest = Path(args.log_file) if args.log_file else out_dir / f"{args.dataset}_m2_report.txt"

    report_text = generate_txt_report(out_dir, dataset_name=args.dataset)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(report_text, encoding="utf-8")
    print(f"Report successfully exported to: {dest}")


if __name__ == "__main__":
    main()
