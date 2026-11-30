"""Rebuild M1 references from saved references_all.json with strict DOI fallback and verified v1 dates."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import shutil
import time
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq

from src.crawling.dates import HYBRID_SOURCE, ReferenceDates, prepare_index, validate_evidence
from src.crawling.discover import OaiClient
from src.crawling.references import (
    _arxiv_id_from_doi,
    _cached_result,
    _validate_arxiv_id,
    rebuild_references_from_saved,
)
from src.matching.contracts import normalize_arxiv_id, parquet_schema, validate_records
from src.matching.export import check_parquet_schema
from src.matching.inputs import _snapshot

ACCOUNTS = (
    ("Danh-acc01", "danh-acc01.zip"),
    ("Danh-acc02", None),
    ("Danh-acc03", "danh-acc03.zip"),
    ("Khang-acc01", "khang-acc01.zip"),
    ("Khang-acc02", "khang-acc02.zip"),
    ("Khang-acc03", "khang-acc03.zip"),
    ("Khanh-acc01", "khanh-acc01.zip"),
    ("Khanh-acc02", "khanh-acc02.zip"),
    ("Khanh-acc03", "khanh-acc03.zip"),
    ("Nguyen-acc01", "nguyen-acc01.zip"),
    ("Nguyen-acc02", "nguyen-acc02.zip"),
    ("Nguyen-acc03", "nguyen-acc03.zip"),
)

DEFAULT_POLICY = {
    "timeout_seconds": 15.0,
    "max_attempts": 2,
    "arxiv_delay_seconds": 3.1,
    "s2_delay_seconds": 3.1,
    "backoff_cap_seconds": 2.0,
    "user_agent": "arXivProject-M1-DOI-Rebuild/1.0",
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_drive_zip(zip_path: Path) -> str:
    receipt_path = zip_path.with_suffix(".receipt.json")
    if not receipt_path.is_file():
        raise FileNotFoundError(f"Missing receipt for {zip_path}")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    actual = _sha256(zip_path)
    if actual != receipt.get("sha256"):
        raise ValueError(f"SHA-256 mismatch for {zip_path}: {actual} != {receipt.get('sha256')}")
    return actual


def _paper_needs_rebuild(all_rows: list[dict], ref_res: dict) -> tuple[bool, bool]:
    """Return (has_doi_recovery_or_conflict, missing_existing_date)."""
    has_doi = False
    for row in all_rows:
        if not isinstance(row, dict):
            continue
        ext = row.get("external_ids")
        if not isinstance(ext, dict):
            continue
        doi_id = _arxiv_id_from_doi(ext.get("DOI"))
        if doi_id is None:
            continue
        arx_id = _validate_arxiv_id(ext.get("ArXiv"))
        if arx_id is None or arx_id != doi_id or row.get("arxiv_id") is None:
            has_doi = True
            break
    missing_date = any(
        not (meta.get("submission_date") or "").strip()
        for meta in (ref_res.get("references") or {}).values()
    )
    return has_doi, missing_date


def _key_to_arxiv_id(key: str) -> str:
    return key if "/" in key else key.replace("-", ".")


def _reference_rows_from_result(paper_arxiv_id: str, result: dict) -> list[dict]:
    rows = []
    for key, item in sorted((result.get("references") or {}).items()):
        rows.append(
            {
                "arxiv_id": normalize_arxiv_id(paper_arxiv_id),
                "ref_arxiv_id": normalize_arxiv_id(_key_to_arxiv_id(key)),
                "ref_title": item.get("title") or "",
                "ref_authors": item.get("authors") or [],
                "ref_submission_date": item.get("submission_date") or "",
                "ref_s2_id": item.get("semantic_scholar_id") or "",
            }
        )
    return rows


def rebuild_all_accounts(
    *,
    base_corpus: Path,
    drive_zips_dir: Path,
    danh_acc02_dir: Path,
    index_store: Path,
    index_work: Path,
    oai_cache_dir: Path,
    staging_root: Path,
    experimental_doi_corpus: Path | None = None,
) -> dict:
    started = time.perf_counter()
    staging_root.mkdir(parents=True, exist_ok=True)
    rebuilt_papers_dir = staging_root / "rebuilt_papers"
    if rebuilt_papers_dir.exists():
        shutil.rmtree(rebuilt_papers_dir)
    rebuilt_papers_dir.mkdir(parents=True)

    staging_corpus = staging_root / "corpus"
    if staging_corpus.exists():
        shutil.rmtree(staging_corpus)
    shutil.copytree(base_corpus, staging_corpus)
    base_inv = base_corpus.parent / "common_inventory.csv"
    if base_inv.is_file():
        shutil.copy2(base_inv, staging_root / "common_inventory.csv")

    idx_path, idx_receipt, idx_stats = prepare_index(index_store, index_work, policy=DEFAULT_POLICY)
    oai = OaiClient(policy=DEFAULT_POLICY, cache_dir=oai_cache_dir, use_cache=True)
    # Keep cache_dir=None so 205k SQLite hits stay in memory (avoids 205k fsyncs) while OAI cache uses oai_cache_dir.
    resolver = ReferenceDates(oai, index=idx_path, snapshot=idx_receipt, cache_dir=None)

    base_manifest = json.loads((base_corpus / "manifest.json").read_text(encoding="utf-8"))
    exp_manifest = (
        json.loads((experimental_doi_corpus / "manifest.json").read_text(encoding="utf-8"))
        if experimental_doi_corpus and (experimental_doi_corpus / "manifest.json").is_file()
        else None
    )

    schema = parquet_schema("references")
    manifest_files_by_path = {f["path"]: f for f in base_manifest["files"]}
    new_readiness = dict(base_manifest["m1_readiness"])
    upgraded_ready_empty = []
    skipped_missing_m1_with_doi = []
    account_reports = {}
    all_conflicts = []
    total_before_edges = 0
    total_after_edges = 0
    total_added_edges = 0
    total_added_with_verified_date = 0
    total_added_missing_date = 0
    total_lost_edges = 0
    papers_rebuilt = 0
    papers_with_added_edges = 0
    recovered_id_sources = Counter()
    all_target_ids_verified = set()
    missing_date_details = []

    try:
        for acc_name, zip_name in ACCOUNTS:
            acc_started = time.perf_counter()
            shard_rel = f"tables/references/{acc_name}.parquet"
            base_shard = base_corpus / shard_rel
            base_rows = pq.read_table(base_shard).to_pylist()
            base_by_pid = defaultdict(dict)
            for row in base_rows:
                base_by_pid[row["arxiv_id"]][row["ref_arxiv_id"]] = row

            exp_by_pid = defaultdict(dict)
            if exp_manifest:
                exp_shard = experimental_doi_corpus / shard_rel
                if exp_shard.is_file():
                    for row in pq.read_table(exp_shard).to_pylist():
                        exp_by_pid[row["arxiv_id"]][row["ref_arxiv_id"]] = row

            # Read account raw paper reference files
            paper_sources: dict[str, tuple[dict, list[dict], dict]] = {}
            if zip_name is None:
                for pdir in sorted(danh_acc02_dir.iterdir()):
                    if not pdir.is_dir():
                        continue
                    meta_f = pdir / "metadata.json"
                    res_f = pdir / "reference_result.json"
                    all_f = pdir / "references_all.json"
                    if meta_f.is_file() and res_f.is_file() and all_f.is_file():
                        meta = json.loads(meta_f.read_text(encoding="utf-8"))
                        pid = normalize_arxiv_id(meta.get("arxiv_id") or pdir.name)
                        paper_sources[pid] = (
                            meta,
                            json.loads(all_f.read_text(encoding="utf-8")),
                            json.loads(res_f.read_text(encoding="utf-8")),
                        )
            else:
                zp = drive_zips_dir / zip_name
                _verify_drive_zip(zp)
                with zipfile.ZipFile(zp) as z:
                    names = set(z.namelist())
                    paper_dirs = sorted({n.split("/")[0] for n in names if n.endswith("/reference_result.json")})
                    for pkey in paper_dirs:
                        meta = json.loads(z.read(f"{pkey}/metadata.json"))
                        pid = normalize_arxiv_id(meta.get("arxiv_id") or pkey)
                        paper_sources[pid] = (
                            meta,
                            json.loads(z.read(f"{pkey}/references_all.json")),
                            json.loads(z.read(f"{pkey}/reference_result.json")),
                        )

            acc_rows_after = []
            acc_added = 0
            acc_added_verified_date = 0
            acc_added_missing_date = 0
            acc_lost = 0
            acc_rebuilt_papers = 0
            acc_papers_added = 0
            acc_conflicts = 0

            # Pre-check every paper in this account against base_manifest m1_readiness
            missing_exported = set(base_by_pid) - set(paper_sources)
            if missing_exported:
                raise KeyError(f"{acc_name}: papers {sorted(missing_exported)[:5]} missing from raw pack")

            for pid in sorted(paper_sources):
                meta, all_rows, prior_res = paper_sources[pid]
                readiness_status = new_readiness.get(pid)
                has_doi, has_missing_date = _paper_needs_rebuild(all_rows, prior_res)
                if readiness_status == "MISSING_M1":
                    if has_doi:
                        skipped_missing_m1_with_doi.append((acc_name, pid))
                    continue
                old_map = base_by_pid.get(pid, {})
                if has_doi or has_missing_date:
                    acc_rebuilt_papers += 1
                    papers_rebuilt += 1
                    pdir = rebuilt_papers_dir / acc_name / pid.replace(".", "-")
                    pdir.mkdir(parents=True, exist_ok=True)
                    (pdir / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                    (pdir / "references_all.json").write_text(json.dumps(all_rows, ensure_ascii=False, indent=2), encoding="utf-8")
                    (pdir / "reference_result.json").write_text(json.dumps(prior_res, ensure_ascii=False, indent=2), encoding="utf-8")
                    rebuilt = rebuild_references_from_saved(pid, pdir, resolver, write_reference_result=True)
                    # Verify receipt + cached result offline audit passes for success papers
                    if rebuilt["status"] == "success":
                        if _cached_result(pid, pdir, require_fresh=False) is None:
                            raise ValueError(f"{acc_name}/{pid}: rebuilt receipt failed _cached_result verification")
                    for c in rebuilt.get("id_conflicts", []):
                        acc_conflicts += 1
                        all_conflicts.append({"account": acc_name, "paper_id": pid, **c})
                    new_rows = _reference_rows_from_result(pid, rebuilt)
                    if readiness_status == "READY_EMPTY" and new_rows:
                        new_readiness[pid] = "READY"
                        upgraded_ready_empty.append((acc_name, pid, [r["ref_arxiv_id"] for r in new_rows]))
                    for r in new_rows:
                        all_target_ids_verified.add(r["ref_arxiv_id"])
                        src = rebuilt.get("id_sources", {}).get(r["ref_arxiv_id"], "unknown")
                        if r["ref_arxiv_id"] not in old_map:
                            recovered_id_sources[src] += 1
                    # Verify existing edges weren't lost
                    new_map = {r["ref_arxiv_id"]: r for r in new_rows}
                    lost_ids = set(old_map) - set(new_map)
                    added_ids = set(new_map) - set(old_map)
                    if lost_ids:
                        acc_lost += len(lost_ids)
                        raise ValueError(f"{acc_name}/{pid}: lost old edges {sorted(lost_ids)}")
                    if added_ids:
                        acc_papers_added += 1
                        papers_with_added_edges += 1
                    for aid in added_ids:
                        acc_added += 1
                        if new_map[aid]["ref_submission_date"]:
                            acc_added_verified_date += 1
                        else:
                            acc_added_missing_date += 1
                            missing_date_details.append({"account": acc_name, "paper_id": pid, "ref_arxiv_id": aid})
                    acc_rows_after.extend(new_rows)
                else:
                    # Still verify existing reference IDs & dates via resolver + validate_evidence
                    existing_ids = list(old_map.keys())
                    if existing_ids:
                        lookup = resolver(existing_ids)
                        for rid, old_row in old_map.items():
                            ev = lookup["evidence"].get(rid)
                            vdate = lookup["dates"].get(rid)
                            if not vdate or not validate_evidence(ev, rid, vdate):
                                raise ValueError(f"{acc_name}/{pid}->{rid}: failed date/evidence validation")
                            all_target_ids_verified.add(rid)
                    acc_rows_after.extend(old_map[rid] for rid in sorted(old_map))

            # Sort deterministically and validate
            acc_rows_after.sort(key=lambda r: (r["arxiv_id"], r["ref_arxiv_id"]))
            validate_records("references", acc_rows_after)
            out_shard = staging_corpus / shard_rel
            pydict = {f.name: [r.get(f.name) for r in acc_rows_after] for f in schema}
            tbl = pa.Table.from_pydict(pydict, schema=schema)
            pq.write_table(tbl, out_shard, compression="zstd", use_dictionary=False)
            with pq.ParquetFile(out_shard) as pf:
                check_parquet_schema(pf.schema_arrow, schema, "references", out_shard.name)
                if pf.metadata.num_rows != len(acc_rows_after):
                    raise ValueError(f"{acc_name}: parquet row mismatch")

            file_entry = manifest_files_by_path[shard_rel]
            file_entry["rows"] = len(acc_rows_after)
            file_entry["sha256"] = _sha256(out_shard)

            total_before_edges += len(base_rows)
            total_after_edges += len(acc_rows_after)
            total_added_edges += acc_added
            total_added_with_verified_date += acc_added_verified_date
            total_added_missing_date += acc_added_missing_date
            total_lost_edges += acc_lost

            # Check parity with experimental snapshot if supplied
            exp_diff = None
            if exp_manifest:
                exp_rows_count = sum(len(v) for v in exp_by_pid.values())
                exp_diff = len(acc_rows_after) - exp_rows_count

            account_reports[acc_name] = {
                "before_edges": len(base_rows),
                "after_edges": len(acc_rows_after),
                "added_edges": acc_added,
                "added_verified_date": acc_added_verified_date,
                "added_missing_date": acc_added_missing_date,
                "lost_edges": acc_lost,
                "papers_rebuilt": acc_rebuilt_papers,
                "papers_with_added_edges": acc_papers_added,
                "doi_arxiv_conflicts": acc_conflicts,
                "edge_diff_vs_experimental": exp_diff,
                "elapsed_seconds": round(time.perf_counter() - acc_started, 3),
            }
            print(
                f"{acc_name}: {len(base_rows)} -> {len(acc_rows_after)} (+{acc_added}, "
                f"verified_date={acc_added_verified_date}, conflicts={acc_conflicts}) in {account_reports[acc_name]['elapsed_seconds']}s",
                flush=True,
            )

        # Verify staging manifest & snapshot_id
        new_manifest = dict(base_manifest)
        new_manifest["m1_readiness"] = new_readiness
        new_manifest["files"] = [manifest_files_by_path[f["path"]] for f in base_manifest["files"]]
        new_manifest["snapshot_id"] = _snapshot(new_manifest)
        if new_manifest["snapshot_id"] != _snapshot(new_manifest):
            raise ValueError("Snapshot digest check failed")
        (staging_corpus / "manifest.json").write_text(
            json.dumps(new_manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        # Idempotency check on a sample paper with DOI recovery + conflict
        idempotency_ok = True
        sample_checked = 0
        for acc_dir in sorted(rebuilt_papers_dir.iterdir()):
            for pdir in sorted(acc_dir.iterdir()):
                if sample_checked >= 20:
                    break
                meta = json.loads((pdir / "metadata.json").read_text(encoding="utf-8"))
                pid = normalize_arxiv_id(meta["arxiv_id"])
                r1 = json.loads((pdir / "reference_result.json").read_text(encoding="utf-8"))
                r2 = rebuild_references_from_saved(pid, pdir, resolver, write_reference_result=True)
                if r1["references"] != r2["references"] or r1["all_references"] != r2["all_references"]:
                    idempotency_ok = False
                    raise ValueError(f"Idempotency mismatch on {pid}")
                sample_checked += 1

        report = {
            "status": "success" if total_added_missing_date == 0 and total_lost_edges == 0 else "partial",
            "base_snapshot_id": base_manifest["snapshot_id"],
            "new_snapshot_id": new_manifest["snapshot_id"],
            "staging_corpus": str(staging_corpus),
            "rebuilt_papers_dir": str(rebuilt_papers_dir),
            "total_before_edges": total_before_edges,
            "total_after_edges": total_after_edges,
            "total_added_edges": total_added_edges,
            "total_added_with_verified_date": total_added_with_verified_date,
            "total_added_missing_date": total_added_missing_date,
            "total_lost_edges": total_lost_edges,
            "papers_rebuilt": papers_rebuilt,
            "papers_with_added_edges": papers_with_added_edges,
            "upgraded_ready_empty": upgraded_ready_empty,
            "skipped_missing_m1_with_doi": skipped_missing_m1_with_doi,
            "unique_verified_target_ids": len(all_target_ids_verified),
            "recovered_id_sources": dict(recovered_id_sources),
            "doi_arxiv_conflicts_count": len(all_conflicts),
            "doi_arxiv_conflicts": all_conflicts,
            "missing_date_details": missing_date_details,
            "date_resolver_counts": dict(resolver.counts),
            "date_metadata_source": HYBRID_SOURCE,
            "kaggle_index_sha256": idx_receipt["index_sha256"],
            "kaggle_valid_ids": idx_receipt["valid_ids"],
            "oai_cache_entries": len(oai._records),
            "idempotency_checked_papers": sample_checked,
            "idempotency_ok": idempotency_ok,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "accounts": account_reports,
        }
        (staging_root / "rebuild_manifest.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        return report
    finally:
        resolver.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-corpus", type=Path, default=Path("/tmp/m3_snapshot_base/corpus"))
    parser.add_argument("--drive-zips-dir", type=Path, default=Path("/tmp/m3-pool-trace-drive"))
    parser.add_argument("--danh-acc02-dir", type=Path, default=Path("/tmp/m2_audit_danh_acc02/raw"))
    parser.add_argument("--index-store", type=Path, default=Path("/tmp/m1_metadata_index"))
    parser.add_argument("--index-work", type=Path, default=Path("/tmp/m1_metadata_work"))
    parser.add_argument("--oai-cache-dir", type=Path, default=Path("/tmp/m1_oai_cache"))
    parser.add_argument("--staging-root", type=Path, default=Path("/tmp/m3_doi_staging_v2"))
    parser.add_argument("--experimental-doi-corpus", type=Path, default=Path("/tmp/m3_snapshot_doi/corpus"))
    args = parser.parse_args()
    report = rebuild_all_accounts(
        base_corpus=args.base_corpus,
        drive_zips_dir=args.drive_zips_dir,
        danh_acc02_dir=args.danh_acc02_dir,
        index_store=args.index_store,
        index_work=args.index_work,
        oai_cache_dir=args.oai_cache_dir,
        staging_root=args.staging_root,
        experimental_doi_corpus=args.experimental_doi_corpus,
    )
    print(
        f"DONE: {report['total_before_edges']} -> {report['total_after_edges']} "
        f"(+{report['total_added_edges']}, verified_date={report['total_added_with_verified_date']}, "
        f"missing_date={report['total_added_missing_date']}), snapshot_id={report['new_snapshot_id']}"
    )


if __name__ == "__main__":
    main()
