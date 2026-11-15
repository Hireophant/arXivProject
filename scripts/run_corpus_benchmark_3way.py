import os
import sys
import json
import time
import subprocess
import statistics
import hashlib
from pathlib import Path

PYTHON_BIN = "/opt/miniconda3/envs/arxiv-project/bin/python"
INPUT_DIR = "/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_stage_audit_20261108/restaged-raw"

REPOS = {
    18: ("/private/tmp/m2_baseline_schema18_repo", "Baseline 18"),
    19: ("/private/tmp/m2_snapshot_schema19_baseline", "Snapshot 19"),
    20: ("/Users/danhtruongnguyenthanh/Documents/arXivProject", "Schema 20")
}

BENCHMARK_OUTPUT_DIR = Path("/Users/danhtruongnguyenthanh/Documents/arXivProject/output/benchmark")
BENCHMARK_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

def get_env_info(repo_dir: str):
    code = """
import os, hashlib, json
from pathlib import Path
from src.m2.run_m2 import PARSER_SCHEMA_VERSION, __file__ as run_m2_file

repo = Path.cwd()
files = ["src/m2/run_m2.py", "src/m2/bib.py", "src/m2/gather.py", "src/m2/macros.py"]
hashes = {}
for f in files:
    fp = repo / f
    if fp.exists():
        hashes[f] = hashlib.sha256(fp.read_bytes()).hexdigest()

print(json.dumps({
    "file": run_m2_file,
    "schema": PARSER_SCHEMA_VERSION,
    "hashes": hashes
}))
"""
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["TMPDIR"] = "/private/tmp"
    p = subprocess.run([PYTHON_BIN, "-c", code], cwd=repo_dir, env=env, capture_output=True, text=True, check=True)
    return json.loads(p.stdout.strip())

def run_bench(schema: int, repo_dir: str, vname: str, pair_idx: int, out_dir: str) -> dict:
    env_info = get_env_info(repo_dir)
    assert env_info["schema"] == schema, f"Schema mismatch for {vname}: expected {schema}, got {env_info['schema']}"
    assert env_info["file"].startswith(repo_dir), f"Module mismatch: {env_info['file']} does not start with {repo_dir}"

    cmd = [
        PYTHON_BIN,
        "-m", "src.m2.run_m2",
        "--input", INPUT_DIR,
        "--output", out_dir,
        "--workers", "8",
        "--force",
        "--parquet"
    ]
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["TMPDIR"] = "/private/tmp"

    t0 = time.perf_counter()
    res = subprocess.run(cmd, cwd=repo_dir, env=env, capture_output=True, text=True)
    t1 = time.perf_counter()
    if res.returncode != 0:
        raise RuntimeError(f"Command failed with code {res.returncode}:\n{res.stderr}\n{res.stdout}")

    receipt_file = Path(out_dir) / "benchmark" / "benchmark_receipt.json"
    if not receipt_file.is_file():
        # Look for run-specific receipt
        candidates = list((Path(out_dir) / "benchmark").glob("benchmark_receipt_*.json"))
        if candidates:
            receipt_file = candidates[0]
        else:
            raise FileNotFoundError(f"benchmark_receipt.json not found in {out_dir}/benchmark")

    receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    
    # Save per-pair receipt copy
    receipt_copy = BENCHMARK_OUTPUT_DIR / f"receipt_pair_{pair_idx}_{vname.lower().replace(' ', '')}.json"
    receipt_copy.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    metrics = receipt.get("metrics", {})
    return {
        "pair": f"Pair {pair_idx}",
        "variant": vname,
        "schema_version": schema,
        "repo_dir": repo_dir,
        "env_info": env_info,
        "parse_wall_time_s": metrics.get("wall_time_s", 0.0),
        "export_wall_time_s": metrics.get("export_wall_time_s", 0.0),
        "total_wall_time_s": metrics.get("total_wall_time_s", t1 - t0),
        "peak_ram_mb": metrics.get("peak_ram_mb", 0.0),
        "avg_ram_mb": metrics.get("avg_ram_mb", 0.0),
        "throughput": metrics.get("throughput_publications_per_second", 0.0),
        "measured_wall_time_s": t1 - t0
    }

def main():
    orders = [
        [18, 19, 20],
        [20, 19, 18],
        [19, 20, 18]
    ]

    all_runs = []
    print("Starting 3-way alternating full corpus benchmark...", flush=True)

    for pair_idx, order in enumerate(orders, 1):
        print(f"\n=================== PAIR {pair_idx} ===================", flush=True)
        for schema in order:
            repo_dir, vname = REPOS[schema]
            out_dir = f"/private/tmp/m2_bench_3way_p{pair_idx}_s{schema}"
            print(f"Running {vname} (Schema {schema}) in {repo_dir}...", flush=True)
            res = run_bench(schema, repo_dir, vname, pair_idx, out_dir)
            all_runs.append(res)
            print(f"  -> Parse: {res['parse_wall_time_s']:.3f}s, Export: {res['export_wall_time_s']:.3f}s, Total: {res['total_wall_time_s']:.3f}s, Peak RAM: {res['peak_ram_mb']:.1f}MB, Throughput: {res['throughput']:.1f} pub/s", flush=True)

    # Load selector benchmark medians
    selector_bench_path = BENCHMARK_OUTPUT_DIR / "selector_benchmark_3way.json"
    if selector_bench_path.is_file():
        selector_data = json.loads(selector_bench_path.read_text())
        selector_medians = selector_data.get("medians", {})
    else:
        selector_medians = {}

    summary = {
        "pairs_count": len(orders),
        "runs_count": len(all_runs),
        "baseline18": {
            "parse_wall_time_s_median": statistics.median(r["parse_wall_time_s"] for r in all_runs if r["schema_version"] == 18),
            "export_wall_time_s_median": statistics.median(r["export_wall_time_s"] for r in all_runs if r["schema_version"] == 18),
            "total_wall_time_s_median": statistics.median(r["total_wall_time_s"] for r in all_runs if r["schema_version"] == 18),
            "peak_ram_mb_median": statistics.median(r["peak_ram_mb"] for r in all_runs if r["schema_version"] == 18),
            "avg_ram_mb_median": statistics.median(r["avg_ram_mb"] for r in all_runs if r["schema_version"] == 18),
            "selector_wall_time_s_median": selector_medians.get("18"),
            "runs": [r for r in all_runs if r["schema_version"] == 18]
        },
        "schema19": {
            "parse_wall_time_s_median": statistics.median(r["parse_wall_time_s"] for r in all_runs if r["schema_version"] == 19),
            "export_wall_time_s_median": statistics.median(r["export_wall_time_s"] for r in all_runs if r["schema_version"] == 19),
            "total_wall_time_s_median": statistics.median(r["total_wall_time_s"] for r in all_runs if r["schema_version"] == 19),
            "peak_ram_mb_median": statistics.median(r["peak_ram_mb"] for r in all_runs if r["schema_version"] == 19),
            "avg_ram_mb_median": statistics.median(r["avg_ram_mb"] for r in all_runs if r["schema_version"] == 19),
            "selector_wall_time_s_median": selector_medians.get("19"),
            "runs": [r for r in all_runs if r["schema_version"] == 19]
        },
        "schema20": {
            "parse_wall_time_s_median": statistics.median(r["parse_wall_time_s"] for r in all_runs if r["schema_version"] == 20),
            "export_wall_time_s_median": statistics.median(r["export_wall_time_s"] for r in all_runs if r["schema_version"] == 20),
            "total_wall_time_s_median": statistics.median(r["total_wall_time_s"] for r in all_runs if r["schema_version"] == 20),
            "peak_ram_mb_median": statistics.median(r["peak_ram_mb"] for r in all_runs if r["schema_version"] == 20),
            "avg_ram_mb_median": statistics.median(r["avg_ram_mb"] for r in all_runs if r["schema_version"] == 20),
            "selector_wall_time_s_median": selector_medians.get("20"),
            "runs": [r for r in all_runs if r["schema_version"] == 20]
        }
    }

    comp_file = BENCHMARK_OUTPUT_DIR / "benchmark_comparison.json"
    comp_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nSaved benchmark comparison to:", comp_file)

    # Copy the latest schema 20 receipt to output/benchmark/benchmark_receipt.json
    s20_latest_receipt = BENCHMARK_OUTPUT_DIR / "receipt_pair_3_schema20.json"
    if s20_latest_receipt.is_file():
        (BENCHMARK_OUTPUT_DIR / "benchmark_receipt.json").write_text(s20_latest_receipt.read_text(encoding="utf-8"), encoding="utf-8")
        print("Updated benchmark_receipt.json from latest Schema 20 run.")

    print("\n================ BENCHMARK MEDIANS SUMMARY ================")
    for k in ["baseline18", "schema19", "schema20"]:
        d = summary[k]
        print(f"{k.upper()}:")
        print(f"  Parse Wall Time Median:  {d['parse_wall_time_s_median']:.3f}s")
        print(f"  Export Wall Time Median: {d['export_wall_time_s_median']:.3f}s")
        print(f"  Total Wall Time Median:  {d['total_wall_time_s_median']:.3f}s")
        print(f"  Peak RAM Median:         {d['peak_ram_mb_median']:.1f} MB")
        print(f"  Selector Wall Time:      {d['selector_wall_time_s_median']:.4f}s")

if __name__ == "__main__":
    main()
