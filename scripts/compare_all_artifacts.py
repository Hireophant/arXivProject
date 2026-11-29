import argparse
import os
import sys
import json
import hashlib
from pathlib import Path
import tempfile

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Compare M2 artifacts between two output directories.")
    tmp_root = Path(tempfile.gettempdir())
    parser.add_argument("--base-dir", type=Path, default=tmp_root / "true_bench_base_1", help="Baseline output directory")
    parser.add_argument("--new-dir", type=Path, default=tmp_root / "m2_full_corpus_schema20", help="New output directory")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path.cwd() / "output" / "artifact_diff_summary.json",
        help="Output JSON summary path",
    )
    return parser.parse_args(argv)

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()

def main(argv=None):
    args = parse_args(argv)
    base_dir = args.base_dir
    new_dir = args.new_dir
    base_papers = sorted([p.name for p in base_dir.iterdir() if p.is_dir() and (p / "stats.json").is_file()])
    new_papers = sorted([p.name for p in new_dir.iterdir() if p.is_dir() and (p / "stats.json").is_file()])

    assert base_papers == new_papers, f"Mismatch in publications: len(base)={len(base_papers)}, len(new)={len(new_papers)}"
    print(f"Comparing {len(base_papers)} publications across base and new...")

    total_artifacts = 0
    identical_artifacts = 0
    differing_artifacts = []

    gate_changes = []

    for pid in base_papers:
        b_pdir = base_dir / pid
        n_pdir = new_dir / pid

        # Compare stats / gate
        b_st = json.loads((b_pdir / "stats.json").read_text(encoding="utf-8"))
        n_st = json.loads((n_pdir / "stats.json").read_text(encoding="utf-8"))

        b_ready = b_st.get("export_ready", False)
        n_ready = n_st.get("export_ready", False)
        b_status = b_st.get("status")
        n_status = n_st.get("status")

        if (b_ready, b_status) != (n_ready, n_status):
            gate_changes.append({
                "paper_id": pid,
                "base": {"export_ready": b_ready, "status": b_status},
                "new": {"export_ready": n_ready, "status": n_status}
            })

        for art in ["elements.jsonl", "hierarchy.jsonl", "bibtex.jsonl"]:
            total_artifacts += 1
            b_file = b_pdir / art
            n_file = n_pdir / art

            if not b_file.is_file() or not n_file.is_file():
                differing_artifacts.append({
                    "paper_id": pid,
                    "artifact": art,
                    "reason": f"file_missing (base={b_file.is_file()}, new={n_file.is_file()})"
                })
                continue

            b_hash = sha256_file(b_file)
            n_hash = sha256_file(n_file)

            if b_hash == n_hash:
                identical_artifacts += 1
            else:
                differing_artifacts.append({
                    "paper_id": pid,
                    "artifact": art,
                    "base_bytes": b_file.stat().st_size,
                    "new_bytes": n_file.stat().st_size,
                    "base_hash": b_hash,
                    "new_hash": n_hash
                })

    report = {
        "publications_compared": len(base_papers),
        "total_artifacts_checked": total_artifacts,
        "identical_artifacts_count": identical_artifacts,
        "differing_artifacts_count": len(differing_artifacts),
        "differing_artifacts": differing_artifacts,
        "gate_changes_count": len(gate_changes),
        "gate_changes": gate_changes
    }

    out_file = args.output
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Artifact Comparison Complete:")
    print(f"  Total JSONL artifacts checked: {total_artifacts}")
    print(f"  Identical: {identical_artifacts}")
    print(f"  Differing: {len(differing_artifacts)}")
    print(f"  Gate changes: {len(gate_changes)}")
    for gc in gate_changes:
        print(f"    {gc['paper_id']}: base={gc['base']} -> new={gc['new']}")
    for diff in differing_artifacts:
        print(f"    Diff: {diff['paper_id']} / {diff['artifact']} (base={diff.get('base_bytes')}B vs new={diff.get('new_bytes')}B)")

if __name__ == "__main__":
    main()
