"""Command-line runner for Milestone 3 Automatic Pilot.

Executes end-to-end M3 reference matching on real or staged data in auto-pilot mode.
Does not require manual labels (manual count=0, MRR=null).
Produces verified predictions.parquet, metrics.json, and staged 6-table dataset.

Usage:
    python scripts/run_m3_pilot.py [options]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Ensure repository root is on sys.path
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pyarrow.parquet as pq

from src.matching.annotation_import import import_annotation_files
from src.matching.contracts import (
    FEATURE_COLUMNS,
    FEATURE_COLUMNS_V2,
    MatcherConfig,
    ModelConfig,
    RunConfig,
)
from src.matching.export import stage_submission_dataset
from src.matching.inputs import iter_publications, load_input_manifest, read_pack_table
from src.matching.labelling import suggest_label
from src.matching.pipeline import _clean_entry_robust, _clean_reference_robust, run_matching
from src.matching.splitting import (
    compose_labels,
    create_manual_annotation_template,
    create_selection,
    load_label_file,
    load_selection,
    save_selection,
    validate_selection,
)


def run_pilot(
    input_pack: Path,
    output_root: Path,
    selection_dir: Path | None = None,
    labels_path: Path | None = None,
    staging_dir: Path | None = None,
    *,
    allow_pilot: bool = True,
    pilot_auto_only: bool = True,
    model_kind: str = "logistic_regression",
    feature_version: str = "v2",
    use_pack_labels: bool | None = None,
    rule_version: str = "khanh-cascade-m3-v3",
    title_threshold: float = 0.90,
    random_state: int = 42,
    reset_selection: bool = False,
    reset_labels: bool = False,
    force_recompute: bool = False,
    manual_files: tuple[Path, ...] = (),
    automatic_file: Path | None = None,
    annotation_manifest: Path | None = None,
) -> dict:
    input_pack = Path(input_pack).resolve()
    output_root = Path(output_root).resolve()
    workspace_dir = output_root.parent / "workspace" if selection_dir is None else selection_dir.parent
    workspace_dir.mkdir(parents=True, exist_ok=True)

    selection_dir = (workspace_dir / "selection") if selection_dir is None else Path(selection_dir).resolve()
    labels_path = (workspace_dir / "labels.jsonl") if labels_path is None else Path(labels_path).resolve()
    staging_dir = (output_root.parent / "staging_hf") if staging_dir is None else Path(staging_dir).resolve()

    print("=" * 70)
    print("ARXIV MILESTONE 3 — REFERENCE MATCHING PIPELINE EXECUTION")
    print("=" * 70)
    print(f"Input Pack:     {input_pack}")
    print(f"Output Root:    {output_root}")
    print(f"Selection Dir:  {selection_dir}")
    print(f"Labels Path:    {labels_path}")
    print(f"Staging Dir:    {staging_dir}")
    print(f"Model Kind:     {model_kind}")
    print(f"Mode:           {'PILOT (Auto-only: ' + str(pilot_auto_only) + ')' if allow_pilot else 'PRODUCTION'}")
    print("-" * 70)

    # 1. Verify Input Pack Manifest
    manifest = load_input_manifest(input_pack)
    pub_count = manifest.get("publication_count", len(manifest.get("m1_readiness", {})))
    print(f"Loaded input pack manifest: {pub_count} publications (synthetic={manifest.get('synthetic', False)})")

    importing = bool(manual_files or automatic_file or annotation_manifest)
    if importing:
        if not (manual_files and automatic_file and annotation_manifest):
            raise ValueError("Supply --manual-file, --automatic-file and --annotation-manifest together")
        if reset_selection or reset_labels or not (selection_dir / "publications.csv").is_file():
            raise ValueError("Import requires the existing selection used to create the templates")

    # 2. Selection: Load existing if present, else create
    if selection_dir.is_dir() and (selection_dir / "publications.csv").is_file() and not reset_selection:
        print(f"Loading existing selection from {selection_dir}...")
        selection_rows, _ = load_selection(selection_dir)
    else:
        readiness = manifest.get("m1_readiness", {})
        ready_pubs = sorted(pid for pid, status in readiness.items() if status == "READY")
        ready_empty_pubs = sorted(pid for pid, status in readiness.items() if status == "READY_EMPTY")
        pub_ids = ready_pubs + ready_empty_pubs
        if allow_pilot and pilot_auto_only:
            manual_pubs = []
            auto_pubs = pub_ids
            partitions = {}
            for idx, pid in enumerate(auto_pubs):
                partitions[pid] = "valid" if idx % 3 == 1 else "test" if idx % 3 == 2 else "train"
        else:
            manual_pubs = pub_ids[:max(1, len(pub_ids) // 3)]
            auto_pubs = pub_ids[len(manual_pubs):]
            partitions = {}
            for idx, pid in enumerate(manual_pubs):
                partitions[pid] = "valid" if idx < 4 else "test" if idx < 8 else "train"
            for idx, pid in enumerate(auto_pubs):
                partitions[pid] = "valid" if idx < 4 else "test" if idx < 8 else "train"

        selection_rows = create_selection(manual_pubs, auto_pubs, partitions, status="locked")
        save_selection(selection_dir, selection_rows)
        print(f"Created new selection: {len(selection_rows)} publications ({len(manual_pubs)} manual, {len(auto_pubs)} auto)")

    # Gather entries for template / validation
    all_entries = []
    all_references = []
    selected_ids = {r["arxiv_id"] for r in selection_rows}
    for pub in iter_publications(input_pack, publication_ids=selected_ids):
        if importing:
            all_references.extend(pub["references"])
        all_entries.extend(pub["entries"])

    # 3. Create manual template if manual publications exist
    manual_template = workspace_dir / "manual_annotation_template.csv"
    if not importing and any(p.get("pool") == "manual" for p in selection_rows):
        create_manual_annotation_template(selection_rows, all_entries, manual_template, overwrite=False)
        print(f"Manual annotation template prepared: {manual_template}")

    # 4. Labels: Load existing if present, else compute automatic cascade
    if importing:
        labels_path = import_annotation_files(selection_dir, manifest["snapshot_id"], annotation_manifest,
                                              manual_files, automatic_file, all_entries, all_references,
                                              workspace_dir / "combined_labels")
        labels = load_label_file(labels_path)
    elif labels_path.is_file() and not reset_labels:
        print(f"Loading existing labels from {labels_path}...")
        labels = load_label_file(labels_path)
    elif (
        (use_pack_labels is True or (use_pack_labels is None and manifest.get("synthetic")))
        and (input_pack / "tables" / "labels.jsonl").is_file()
    ):
        print(f"Using pack labels from {input_pack / 'tables' / 'labels.jsonl'}...")
        pack_labels = read_pack_table(input_pack, "labels")
        auto_pub_ids = {p["arxiv_id"] for p in selection_rows if p.get("pool") == "automatic"}
        man_pub_ids = {p["arxiv_id"] for p in selection_rows if p.get("pool") == "manual"}
        auto_labels = [
            {
                **l,
                "label_source": "automatic",
                "annotator": "synthetic-pack",
                "reviewer": None,
                "rule_version": "synthetic-pack",
            }
            for l in pack_labels
            if l["arxiv_id"] in auto_pub_ids
        ]
        manual_labels = [dict(l) for l in pack_labels if l["arxiv_id"] in man_pub_ids]
        labels = compose_labels(selection_rows, auto_labels, manual_labels=manual_labels or None, entries=all_entries)
        labels_path.parent.mkdir(parents=True, exist_ok=True)
        labels_path.write_text("\n".join(json.dumps(l, ensure_ascii=False) for l in labels) + "\n", encoding="utf-8")
        print(f"Saved {len(labels)} composed pack label rows -> {labels_path}")
    else:
        print("Computing automatic labels via rule-based cascade (suggest_label)...")
        matcher_cfg = MatcherConfig(rule_version, title_threshold, "ignore", "automatic")
        auto_labels = []
        auto_pub_ids = {p["arxiv_id"] for p in selection_rows if p.get("pool") == "automatic"}
        diag = []

        for pub in iter_publications(input_pack, allow_missing_m1=True):
            if pub["arxiv_id"] not in auto_pub_ids:
                continue
            clean_r = [_clean_reference_robust(r, diag) for r in pub["references"]]
            for e in pub["entries"]:
                clean_e = _clean_entry_robust(e, diag)
                lbl = suggest_label(clean_e, clean_r, matcher_cfg)
                auto_labels.append(lbl)

        labels = compose_labels(selection_rows, auto_labels, manual_labels=None, entries=all_entries)
        labels_path.parent.mkdir(parents=True, exist_ok=True)
        labels_path.write_text("\n".join(json.dumps(l, ensure_ascii=False) for l in labels) + "\n", encoding="utf-8")
        print(f"Saved {len(labels)} composed label rows -> {labels_path}")

    # 5. Validate Selection & Quotas
    corpus_scope = 20000 if not allow_pilot else len(selection_rows)
    validate_selection(
        selection_rows,
        labels,
        corpus_count=corpus_scope,
        allow_pilot=allow_pilot,
        entries=all_entries,
        registry=manifest.get("m1_readiness"),
    )
    print("Selection and labels validated against anti-leakage contracts.")

    # Preflight check on train class balance before run_matching
    train_pids = {r["arxiv_id"] for r in selection_rows if r["partition"] == "train"}
    labels_by_entry = {(l["arxiv_id"], l["citation_key"]): l for l in labels}
    preflight_pos, preflight_neg = 0, 0
    for pub in iter_publications(input_pack, publication_ids=train_pids, allow_missing_m1=True):
        cands = pub["references"]
        if not cands:
            continue
        for e in pub["entries"]:
            lbl = labels_by_entry.get((pub["arxiv_id"], e["citation_key"]))
            if lbl is None or lbl["status"] == "PENDING":
                continue
            if lbl["status"] == "MATCH":
                preflight_pos += sum(1 for r in cands if r["ref_arxiv_id"] == lbl["groundtruth_arxiv_id"])
                preflight_neg += sum(1 for r in cands if r["ref_arxiv_id"] != lbl["groundtruth_arxiv_id"])
            elif lbl["status"] == "NO_MATCH":
                preflight_neg += len(cands)
    if preflight_pos == 0 or preflight_neg == 0:
        raise ValueError(
            f"Train partition lacks both classes before training (positives={preflight_pos}, negatives={preflight_neg}). "
            "Ensure at least two READY publications are in train or supply finalized labels with both MATCH and NO_MATCH pairs."
        )

    if feature_version not in ("v1", "v2"):
        raise ValueError(f"Unsupported feature_version: {feature_version!r}")
    feature_columns = FEATURE_COLUMNS_V2 if feature_version == "v2" else FEATURE_COLUMNS

    # 6. Execute End-to-End Pipeline
    pipeline_cfg = RunConfig(
        matcher=MatcherConfig(rule_version, title_threshold, "ignore", "automatic"),
        model=ModelConfig(
            kind=model_kind,
            feature_columns=feature_columns,
            class_weight=None if model_kind == "lambdamart" else "balanced",
            random_state=random_state,
        ),
        random_state=random_state,
        allow_pilot=allow_pilot,
        feature_version=feature_version,
    )
    print(f"\nExecuting pipeline ({model_kind})...")
    out_dir = run_matching(
        input_root=input_pack,
        selection_root=selection_dir,
        labels_path=labels_path,
        output_root=output_root,
        config=pipeline_cfg,
    )
    print(f"Pipeline finished! Artifacts saved to {out_dir}")

    # 7. Verify Predictions & Stage Dataset
    pred_path = output_root / "predictions" / "predictions.parquet"
    if not pred_path.is_file():
        raise FileNotFoundError(f"Missing predictions parquet: {pred_path}")
    tbl_preds = pq.read_table(pred_path)
    print(f"\nPredictions table: {tbl_preds.num_rows} rows, {tbl_preds.num_columns} columns")
    print(f"Columns: {tbl_preds.column_names}")

    print(f"\nStaging 6 tables into {staging_dir}...")
    stage_submission_dataset(
        staging_dir=staging_dir,
        source_snapshot_dir=input_pack,
        predictions_path=pred_path,
        selection_dir=selection_dir,
        allow_pilot=allow_pilot,
        metadata={
            "title": "arXiv Milestone 3 Pilot Reference Matching Dataset",
            "description": "Milestone 3 pilot 6-table streaming dataset.",
            "dataset_mode": "pilot" if allow_pilot else "production",
            "license": "cc-by-4.0",
        },
        allow_missing_source_tables=allow_pilot,
    )

    metrics_file = output_root / "metrics.json"
    metrics = json.loads(metrics_file.read_text("utf-8")) if metrics_file.is_file() else {}
    staging_manifest_file = staging_dir / "staging_manifest.json"
    staging_manifest = json.loads(staging_manifest_file.read_text("utf-8")) if staging_manifest_file.is_file() else {}
    acceptance = staging_manifest.get("acceptance", {})

    print("\n" + "=" * 70)
    print("PIPELINE EXECUTION SUMMARY")
    print("=" * 70)
    print(f"Mode:               {'PILOT' if allow_pilot else 'PRODUCTION'}")
    print(f"Acceptance Status:  {acceptance.get('status', 'UNKNOWN')}")
    print(f"Final Acceptance:   {acceptance.get('final_acceptance', False)}")
    print(f"Predictions Rows:   {tbl_preds.num_rows}")
    print(f"Validation MRR@5:   {metrics.get('validation', {}).get('mrr_at_5')}")
    print(f"Test MRR@5:         {metrics.get('test', {}).get('mrr_at_5')} ({'Pilot Development' if allow_pilot else 'Official Held-out'})")
    print(f"Manual Count:       {metrics.get('test', {}).get('manual', {}).get('labeled_entries', 0)}")
    print(f"Automatic Count:    {metrics.get('test', {}).get('automatic', {}).get('labeled_entries', 0)}")
    if acceptance.get("blockers"):
        print("Blockers/Pending:")
        for b in acceptance["blockers"][:5]:
            print(f"  - {b}")
    print(f"Staged Dataset:     {staging_dir / 'README.md'}")
    print("=" * 70)

    return {
        "status": acceptance.get("status", "COMPLETED"),
        "final_acceptance": acceptance.get("final_acceptance", False),
        "output_root": str(output_root),
        "predictions_rows": tbl_preds.num_rows,
        "metrics": metrics,
        "staging_dir": str(staging_dir),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Milestone 3 reference matching pipeline.")
    parser.add_argument("--input-pack", type=Path, default=REPO_ROOT / "data-M3" / "workspace" / "staged_m1_m2_pack",
                        help="Path to staged M1-M2 exchange pack directory.")
    parser.add_argument("--output-root", type=Path, default=REPO_ROOT / "data-M3" / "runs" / "pilot_auto_run",
                        help="Path to output directory for pipeline run artifacts.")
    parser.add_argument("--selection-dir", type=Path, default=None,
                        help="Path to selection directory. Default: <workspace>/selection.")
    parser.add_argument("--labels-path", type=Path, default=None,
                        help="Path to labels file (.jsonl or .csv). Default: <workspace>/labels.jsonl.")
    parser.add_argument("--staging-dir", type=Path, default=None,
                        help="Path to staging HF dataset directory. Default: <output-root>/../staging_hf.")
    parser.add_argument("--production", action="store_true",
                        help="Run in production mode (allow_pilot=False). Enforces production quota.")
    parser.add_argument("--reset-selection", action="store_true",
                        help="Force recreating selection.csv.")
    parser.add_argument("--reset-labels", action="store_true",
                        help="Force regenerating automatic labels.")
    parser.add_argument("--force-recompute", action="store_true",
                        help="Force recomputing model and predictions without cache.")
    parser.add_argument("--model-kind", choices=["logistic_regression", "extra_trees", "hist_gradient", "categorical_nb", "xgboost_classifier", "lambdamart"],
                        default="logistic_regression", help="Model family to train and evaluate.")
    parser.add_argument("--feature-version", choices=["v1", "v2"], default="v2",
                        help="Feature schema version to compute and train on (default: v2).")
    parser.add_argument("--use-pack-labels", action="store_true", default=None,
                        help="Reuse pack's tables/labels.jsonl instead of auto-labelling.")

    parser.add_argument("--manual-file", type=Path, action="append", default=[], help="Filled manual CSV/JSONL; repeat for each annotator.")
    parser.add_argument("--automatic-file", type=Path, help="Automatic pool labels for this selection.")
    parser.add_argument("--annotation-manifest", type=Path, help="Selection manifest supplied with the annotation template.")
    args = parser.parse_args()
    run_pilot(
        input_pack=args.input_pack,
        output_root=args.output_root,
        selection_dir=args.selection_dir,
        labels_path=args.labels_path,
        staging_dir=args.staging_dir,
        allow_pilot=not args.production,
        model_kind=args.model_kind,
        feature_version=args.feature_version,
        use_pack_labels=args.use_pack_labels,
        manual_files=args.manual_file, automatic_file=args.automatic_file, annotation_manifest=args.annotation_manifest,
        reset_selection=args.reset_selection,
        reset_labels=args.reset_labels,
        force_recompute=args.force_recompute,
    )
