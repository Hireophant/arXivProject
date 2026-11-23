"""Validate separate annotation files and materialize an immutable combined input."""
import hashlib
import json
from pathlib import Path
import tempfile

from .inputs import compute_content_sha256
from .labelling import validate_labels
from .splitting import compose_labels, load_label_file, load_selection


def import_annotation_files(selection_dir, snapshot_id, annotation_manifest, manual_files,
                            automatic_file, entries, references, output_dir):
    selection, manual_entries = load_selection(selection_dir)
    manifest = json.loads((selection_dir / "selection_manifest.json").read_text("utf-8"))
    received = json.loads(Path(annotation_manifest).read_text("utf-8"))
    if (not snapshot_id or manifest["metadata"].get("snapshot_id") != snapshot_id
            or received["metadata"].get("snapshot_id") != snapshot_id
            or received["selection_hash"] != manifest["selection_hash"]):
        raise ValueError("Annotation snapshot or selection mismatch")
    permitted = {(r["arxiv_id"], r["citation_key"]) for r in manual_entries}
    manual = []
    sources = []
    for path in manual_files:
        rows = load_label_file(path)
        for row in rows:
            if (row["arxiv_id"], row["citation_key"]) not in permitted:
                raise ValueError("Manual entry outside annotation selection")
            if row["status"] != "PENDING" and (row["annotator"] == "PENDING_HUMAN_REVIEWER"
                    or row["evidence"].startswith("PENDING: awaiting")):
                raise ValueError("Finalized annotation requires its annotator and evidence")
        manual.extend(rows)
        sources.append(dict(file=Path(path).name, sha256=compute_content_sha256(path), count=len(rows)))
    auto = load_label_file(automatic_file)
    selected = {p["arxiv_id"] for p in selection}
    if any(r["arxiv_id"] not in selected for r in auto):
        raise ValueError("Automatic publication outside selection")
    rows = compose_labels(selection, auto, manual)
    validate_labels(rows, entries, references)
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode()
    receipt = dict(snapshot_id=snapshot_id, selection_hash=manifest["selection_hash"], manual=sources,
                   automatic=dict(file=Path(automatic_file).name, sha256=compute_content_sha256(automatic_file), count=len(auto)),
                   combined_sha256=hashlib.sha256(data).hexdigest())
    lineage = json.dumps(receipt, ensure_ascii=False, indent=2).encode()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    dest = output_dir / hashlib.sha256(lineage).hexdigest()
    with tempfile.TemporaryDirectory(dir=output_dir) as tmp:
        staging = Path(tmp) / "combined"
        staging.mkdir()
        (staging / "labels.jsonl").write_bytes(data)
        (staging / "lineage.json").write_bytes(lineage)
        try:
            staging.rename(dest)
        except OSError:
            if not dest.is_dir() or (dest / "labels.jsonl").read_bytes() != data or (dest / "lineage.json").read_bytes() != lineage:
                raise
    return dest / "labels.jsonl"
