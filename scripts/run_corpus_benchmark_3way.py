import argparse
import os
import sys
import json
import time
import subprocess
import statistics
import hashlib
import tempfile
from pathlib import Path

def parse_args(argv=None):
    repo_root = Path.cwd()
    tmp_root = Path(tempfile.gettempdir())
    parser = argparse.ArgumentParser(description="Run 3-way alternating M2 corpus benchmark.")
    parser.add_argument("--python-bin", default=sys.executable, help="Python executable path")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=repo_root / "data" / "m2_stage_audit_20261108" / "restaged-raw",
        help="Input raw publications directory",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=repo_root / "output" / "benchmark",
        help="Benchmark output directory",
    )
    parser.add_argument("--repo-18", default=str(tmp_root / "m2_baseline_schema18_repo"), help="Repo path for baseline schema (default 18)")
    parser.add_argument("--repo-19", default=str(tmp_root / "m2_snapshot_schema19_baseline"), help="Repo path for snapshot schema (default 19)")
    parser.add_argument("--repo-20", default=str(repo_root), help="Repo path for target schema (20 or 21)")
    parser.add_argument("--schema-18", type=int, default=18, help="Expected PARSER_SCHEMA_VERSION for --repo-18 (default 18)")
    parser.add_argument("--schema-19", type=int, default=19, help="Expected PARSER_SCHEMA_VERSION for --repo-19 (default 19)")
    parser.add_argument(
        "--target-schema",
        type=int,
        default=None,
        help="Expected PARSER_SCHEMA_VERSION for --repo-20 (defaults to detected version, e.g. 20 or 21)",
    )
    parser.add_argument("--workers", type=int, default=8, help="Number of worker processes")
    return parser.parse_args(argv)

def get_env_info(repo_dir: str, python_bin: str):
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
    env["TMPDIR"] = tempfile.gettempdir()
    p = subprocess.run([python_bin, "-c", code], cwd=repo_dir, env=env, capture_output=True, text=True, check=True)
    return json.loads(p.stdout.strip())

def run_bench(
    schema: int,
    repo_dir: str,
    vname: str,
    pair_idx: int,
    out_dir: str,
    python_bin: str,
    input_dir: str,
    benchmark_output_dir: Path,
    workers: int,
) -> dict:
    env_info = get_env_info(repo_dir, python_bin)
    assert env_info["schema"] == schema, f"Schema mismatch for {vname}: expected {schema}, got {env_info['schema']}"
    assert os.path.normcase(os.path.abspath(env_info["file"])).startswith(os.path.normcase(os.path.abspath(repo_dir))), (
        f"Module mismatch: {env_info['file']} does not start with {repo_dir}"
    )

    cmd = [
        python_bin,
        "-m", "src.m2.run_m2",
        "--input", input_dir,
        "--output", out_dir,
        "--workers", str(workers),
        "--force",
        "--parquet"
    ]
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["TMPDIR"] = tempfile.gettempdir()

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
    receipt_copy = benchmark_output_dir / f"receipt_pair_{pair_idx}_{vname.lower().replace(' ', '')}.json"
    receipt_copy.write_text(json.dumps(receipt, indent=2), encoding="utf-8")

    metrics = receipt.get("metrics", {})
    return {
        "pair": f"Pair {pair_idx}",
        "variant": vname,
        "schema_version": schema,
        "repo_dir": repo_dir,
        "env_info": env_info,
        "parse_wall_time_s": float(metrics.get("wall_time_s") or 0.0),
        "export_wall_time_s": float(metrics.get("export_wall_time_s") or 0.0),
        "total_wall_time_s": float(metrics.get("total_wall_time_s") if metrics.get("total_wall_time_s") is not None else (t1 - t0)),
        "peak_ram_mb": float(metrics.get("peak_ram_mb") or 0.0),
        "avg_ram_mb": float(metrics.get("avg_ram_mb") or 0.0),
        "throughput": float(metrics.get("throughput_publications_per_second") or 0.0),
        "measured_wall_time_s": t1 - t0
    }

def _fmt_metric(value, fmt: str, suffix: str = "") -> str:
    if isinstance(value, (int, float)):
        return f"{value:{fmt}}{suffix}"
    return "n/a"

def main(argv=None):
    args = parse_args(argv)
    benchmark_output_dir = args.output_dir
    benchmark_output_dir.mkdir(parents=True, exist_ok=True)
    schema_18 = args.schema_18
    schema_19 = args.schema_19
    target_schema = args.target_schema
    if target_schema is None:
        target_schema = int(get_env_info(args.repo_20, args.python_bin)["schema"])
    if len({schema_18, schema_19, target_schema}) != 3:
        raise ValueError(
            f"Benchmark schemas must be distinct, got {(schema_18, schema_19, target_schema)}"
        )
    key_18 = "baseline18" if schema_18 == 18 else f"baseline{schema_18}"
    key_19 = f"schema{schema_19}"
    target_key = f"schema{target_schema}"
    repos = {
        schema_18: (args.repo_18, f"Baseline {schema_18}"),
        schema_19: (args.repo_19, f"Snapshot {schema_19}"),
        target_schema: (args.repo_20, f"Schema {target_schema}"),
    }
    orders = [
        [schema_18, schema_19, target_schema],
        [target_schema, schema_19, schema_18],
        [schema_19, target_schema, schema_18]
    ]

    all_runs = []
    print("Starting 3-way alternating full corpus benchmark...", flush=True)

    with tempfile.TemporaryDirectory(prefix="m2_bench_3way_") as bench_tmp_dir:
        bench_tmp_root = Path(bench_tmp_dir)
        for pair_idx, order in enumerate(orders, 1):
            print(f"\n=================== PAIR {pair_idx} ===================", flush=True)
            for schema in order:
                repo_dir, vname = repos[schema]
                out_dir = str(bench_tmp_root / f"p{pair_idx}_s{schema}")
                print(f"Running {vname} (Schema {schema}) in {repo_dir}...", flush=True)
                res = run_bench(
                    schema,
                    repo_dir,
                    vname,
                    pair_idx,
                    out_dir,
                    args.python_bin,
                    str(args.input_dir),
                    benchmark_output_dir,
                    args.workers,
                )
                all_runs.append(res)
                print(f"  -> Parse: {res['parse_wall_time_s']:.3f}s, Export: {res['export_wall_time_s']:.3f}s, Total: {res['total_wall_time_s']:.3f}s, Peak RAM: {res['peak_ram_mb']:.1f}MB, Throughput: {res['throughput']:.1f} pub/s", flush=True)

    # Load selector benchmark medians
    selector_bench_path = benchmark_output_dir / "selector_benchmark_3way.json"
    if selector_bench_path.is_file():
        selector_data = json.loads(selector_bench_path.read_text(encoding="utf-8"))
        selector_medians = selector_data.get("medians", {})
    else:
        selector_medians = {}

    summary = {
        "pairs_count": len(orders),
        "runs_count": len(all_runs),
        "target_schema": target_schema,
        key_18: {
            "parse_wall_time_s_median": statistics.median(r["parse_wall_time_s"] for r in all_runs if r["schema_version"] == schema_18),
            "export_wall_time_s_median": statistics.median(r["export_wall_time_s"] for r in all_runs if r["schema_version"] == schema_18),
            "total_wall_time_s_median": statistics.median(r["total_wall_time_s"] for r in all_runs if r["schema_version"] == schema_18),
            "peak_ram_mb_median": statistics.median(r["peak_ram_mb"] for r in all_runs if r["schema_version"] == schema_18),
            "avg_ram_mb_median": statistics.median(r["avg_ram_mb"] for r in all_runs if r["schema_version"] == schema_18),
            "selector_wall_time_s_median": selector_medians.get(str(schema_18)),
            "runs": [r for r in all_runs if r["schema_version"] == schema_18]
        },
        key_19: {
            "parse_wall_time_s_median": statistics.median(r["parse_wall_time_s"] for r in all_runs if r["schema_version"] == schema_19),
            "export_wall_time_s_median": statistics.median(r["export_wall_time_s"] for r in all_runs if r["schema_version"] == schema_19),
            "total_wall_time_s_median": statistics.median(r["total_wall_time_s"] for r in all_runs if r["schema_version"] == schema_19),
            "peak_ram_mb_median": statistics.median(r["peak_ram_mb"] for r in all_runs if r["schema_version"] == schema_19),
            "avg_ram_mb_median": statistics.median(r["avg_ram_mb"] for r in all_runs if r["schema_version"] == schema_19),
            "selector_wall_time_s_median": selector_medians.get(str(schema_19)),
            "runs": [r for r in all_runs if r["schema_version"] == schema_19]
        },
        target_key: {
            "parse_wall_time_s_median": statistics.median(r["parse_wall_time_s"] for r in all_runs if r["schema_version"] == target_schema),
            "export_wall_time_s_median": statistics.median(r["export_wall_time_s"] for r in all_runs if r["schema_version"] == target_schema),
            "total_wall_time_s_median": statistics.median(r["total_wall_time_s"] for r in all_runs if r["schema_version"] == target_schema),
            "peak_ram_mb_median": statistics.median(r["peak_ram_mb"] for r in all_runs if r["schema_version"] == target_schema),
            "avg_ram_mb_median": statistics.median(r["avg_ram_mb"] for r in all_runs if r["schema_version"] == target_schema),
            "selector_wall_time_s_median": selector_medians.get(str(target_schema)),
            "runs": [r for r in all_runs if r["schema_version"] == target_schema]
        }
    }

    comp_file = benchmark_output_dir / "benchmark_comparison.json"
    comp_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nSaved benchmark comparison to:", comp_file)

    # Copy the latest target schema receipt to benchmark_receipt.json
    latest_target_receipt = benchmark_output_dir / f"receipt_pair_{len(orders)}_schema{target_schema}.json"
    if latest_target_receipt.is_file():
        (benchmark_output_dir / "benchmark_receipt.json").write_text(latest_target_receipt.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"Updated benchmark_receipt.json from latest Schema {target_schema} run.")

    print("\n================ BENCHMARK MEDIANS SUMMARY ================")
    for k in [key_18, key_19, target_key]:
        d = summary[k]
        print(f"{k.upper()}:")
        print(f"  Parse Wall Time Median:  {_fmt_metric(d.get('parse_wall_time_s_median'), '.3f', 's')}")
        print(f"  Export Wall Time Median: {_fmt_metric(d.get('export_wall_time_s_median'), '.3f', 's')}")
        print(f"  Total Wall Time Median:  {_fmt_metric(d.get('total_wall_time_s_median'), '.3f', 's')}")
        print(f"  Peak RAM Median:         {_fmt_metric(d.get('peak_ram_mb_median'), '.1f', ' MB')}")
        print(f"  Selector Wall Time:      {_fmt_metric(d.get('selector_wall_time_s_median'), '.4f', 's')}")

if __name__ == "__main__":
    main()
