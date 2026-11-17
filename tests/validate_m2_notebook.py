"""Smoke test the official M2 notebook on a local prepared snapshot.

Run from the repository root with ``--raw <prepared-root> --output <new-output>``.
The validator runs the real parser and five-table export without Drive or network salvage.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def execute(raw: Path, output: Path) -> dict:
    repo = Path(__file__).resolve().parents[1]
    raw, output = raw.resolve(), output.resolve()
    if output.exists():
        raise ValueError("Notebook smoke requires a new output directory")
    notebook = json.loads((repo / "src/notebooks/milestone2.ipynb").read_text(encoding="utf-8"))
    cells = ["".join(cell["source"]) for cell in notebook["cells"] if cell["cell_type"] == "code"]
    namespace = {"display": lambda _: None}
    old_path = sys.path[:]
    try:
        exec(compile(cells[0], "<milestone2-config>", "exec"), namespace)
        namespace.update(PROJECT_DIR=repo, RAW_CORPUS_ROOT=raw, OUTPUT_ROOT=output,
                         STAGE_INPUT=False, BACKUP_ENABLED=False, ENABLE_BBL_SALVAGE=False,
                         WORKERS=1, PAPERS_THIS_RUN=None)
        for index, cell in enumerate(cells[1:], 1):
            exec(compile(cell, f"<milestone2-cell-{index}>", "exec"), namespace)
    finally:
        sys.path[:] = old_path
    if namespace.get("exit_code") != 0:
        raise AssertionError("Notebook parser did not finish successfully")
    manifest = json.loads((output / "tables/manifest.json").read_text(encoding="utf-8"))
    if manifest.get("kind") != "m2-handoff-tables-1.0":
        raise AssertionError("Notebook did not produce the M3 handoff")
    if set(manifest["rows"]) != {"papers", "references", "elements", "hierarchy", "bibtex"}:
        raise AssertionError("Notebook did not produce all five tables")
    run_manifest = output / manifest["run_manifest_path"]
    if hashlib.sha256(run_manifest.read_bytes()).hexdigest() != manifest["run_manifest_sha256"]:
        raise AssertionError("Run manifest checksum mismatch")
    for item in manifest["files"]:
        part = output / "tables" / item["path"]
        if hashlib.sha256(part.read_bytes()).hexdigest() != item["sha256"]:
            raise AssertionError(f"Parquet checksum mismatch: {part}")
    print(json.dumps({"scope": "local official notebook integration", "manifest": str(output / "tables/manifest.json"),
                      "papers": manifest["rows"]["papers"]}, ensure_ascii=False))
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    execute(arguments.raw, arguments.output)
