"""Prepare Khang's review copy from Khanh's verified November corpus."""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import tempfile

import pyarrow.parquet as pq

from src.matching.contracts import validate_records
from src.matching.inputs import _read_table, _safe_file, _snapshot, compute_content_sha256
from src.matching.splitting import _selection_hash, create_selection, save_selection, create_manual_annotation_template

SNAPSHOT = "30c898493f57759ce87a44686c681cda23a2866a2db699143930f68af727f3b1"
INVENTORY_HASH = "95de12e24b0957bbe000fd04bfd4a916208a0f950a159f236c52a40aab079075"
SEED = "m3-khang-20261120-v1"


def ordered(keys, domain):
    def priority(key):
        return hashlib.sha256(f"{SEED}|{domain}|{key}".encode()).digest()
    return sorted(keys, key=priority)


def prepare(source, output, accepted_draft_hash=None):
    if output.exists():
        raise FileExistsError(output)
    inventory = source / "common_inventory.csv"
    corpus = source / "corpus"
    manifest = json.loads((corpus / "manifest.json").read_text("utf-8"))
    if compute_content_sha256(inventory) != INVENTORY_HASH or manifest["snapshot_id"] != SNAPSHOT or _snapshot(manifest) != SNAPSHOT:
        raise ValueError("Unexpected snapshot or inventory digest")
    with inventory.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    by_id = {r["arxiv_id"]: r for r in rows}
    if len(rows) != 20000 or len(by_id) != len(rows):
        raise ValueError("Expected the complete, unique 20,000 assigned IDs")
    counts = Counter()
    for item in manifest["files"]:
        path = _safe_file(corpus, item["path"])
        if compute_content_sha256(path) != item["sha256"] or pq.ParquetFile(path).metadata.num_rows != item["rows"]:
            raise ValueError(f"Shard mismatch: {path}")
        counts[item["table"]] += 1
    if counts != dict.fromkeys(("papers","references","bibtex","elements","hierarchy"), 12):
        raise ValueError(f"Unexpected shard counts: {counts}")

    eligible = {p for p,r in by_id.items() if r["m1_status"] in ("READY","READY_EMPTY")
                and r["m2_status"] == "EXPORT_READY" and int(r["bibtex_entries"]) > 0}
    def pilot_account(pid):
        return (by_id[pid]["owner"], by_id[pid]["account"]) == ("Danh","acc01")
    manual_candidates = [p for p in eligible if by_id[p]["manual_eligible_min20_entries"] == "1"]
    manual = ordered(manual_candidates, "manual")[:20]
    automatic = ordered(eligible.difference(manual), "automatic")[:1998]
    partitions = {}
    for pool in (manual, automatic):
        heldout = ordered([p for p in pool if not pilot_account(p)], "split")[:8]
        if len(heldout) != 8:
            raise ValueError("Insufficient non-development publications")
        partitions.update(dict.fromkeys(heldout[:4], "valid"))
        partitions.update(dict.fromkeys(heldout[4:], "test"))
    selection = create_selection(manual, automatic, partitions, status="provisional",
                                 reviewers=dict.fromkeys(manual))
    if len(selection) != 2018:
        raise ValueError("Insufficient eligible publications")
    entries = defaultdict(list)
    candidates = defaultdict(list)
    for table, groups in (("bibtex", entries), ("references", candidates)):
        records = _read_table(corpus, manifest, table, filter_pids=set(manual))
        validate_records(table, records)
        for row in records:
            groups[row["arxiv_id"]].append(row)

    manual_entries, context, keys = [], [], []
    for pid in sorted(manual):
        raw = {r["citation_key"]: r for r in entries[pid]}
        if len(raw) != int(by_id[pid]["bibtex_entries"]) or len(candidates[pid]) != int(by_id[pid]["arxiv_reference_candidates"]):
            raise ValueError(f"Inventory mismatch for {pid}")
        usable = [k for k,r in raw.items() if r["title"] or r["authors"] or r["url"] or r["doi"]]
        chosen = ordered(usable, pid)[:20]
        if len(chosen) != 20:
            raise ValueError(f"Insufficient entries with metadata for {pid}")
        manual_entries.extend(raw[k] for k in chosen)
        keys.extend(dict(arxiv_id=pid, citation_key=k) for k in chosen)
        context.append(dict(arxiv_id=pid, entries=[raw[k] for k in chosen],
                            candidates=sorted(candidates[pid], key=lambda r:r["ref_arxiv_id"])))
    draft_hash = _selection_hash(selection, keys)
    status = "REVIEW_REQUIRED"
    if accepted_draft_hash is not None:
        if accepted_draft_hash != draft_hash:
            raise ValueError("Approved hash differs from the reproduced draft")
        for pub in selection:
            pub["status"] = "locked"
        status = "locked"
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        dest = Path(tmp) / "draft"
        save_selection(dest, selection, keys, metadata=dict(version=1, snapshot_id=SNAPSHOT,
                       inventory_sha256=INVENTORY_HASH, seed=SEED, status=status, approved_draft_hash=accepted_draft_hash,
                       corpus_count=len(rows), policy="Eligible M1/M2 with entries. Seeded hash sampling before scoring. Danh acc01 train-only (previous development scope)."))
        selection_hash = json.loads((dest / "selection_manifest.json").read_text("utf-8"))["selection_hash"]
        create_manual_annotation_template(selection, manual_entries, dest / "manual_template.csv")
        with (dest / "annotation_context.jsonl").open("w", encoding="utf-8", newline="\n") as f:
            for row in context:
                f.write(json.dumps(dict(snapshot_id=SNAPSHOT, selection_hash=selection_hash, **row), ensure_ascii=False) + "\n")
        with (dest / "exceptions.csv").open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["arxiv_id","owner","account","m1_status","m1_issue","m2_status","m2_exclusion_reason"], extrasaction="ignore")
            writer.writeheader()
            writer.writerows(r for r in rows if r["m1_status"] == "MISSING_M1" or r["m2_status"] == "EXCLUDED")
        dest.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Extracted inventory and corpus directory")
    parser.add_argument("output", type=Path, help="New review directory")
    parser.add_argument("--accepted-draft-hash", help="Use after joint review to lock that exact draft in a new directory")
    args = parser.parse_args()
    prepare(args.source, args.output, args.accepted_draft_hash)
