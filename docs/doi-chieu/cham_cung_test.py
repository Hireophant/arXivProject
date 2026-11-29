"""Compare published predictions and the frozen group model on the same peer test entries."""
import argparse
import csv
import hashlib
from pathlib import Path

import joblib
import numpy as np
import pyarrow.dataset as ds

from scripts.run_m3_khang import predict
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import FEATURE_COLUMNS
from src.matching.features import build_features


REVISIONS = {
    "Denver1106/2606.00734-2606.05733": "02aeb662b2563d30eb213a09c337a3c66f2ba73e",
    "billie1710/ArXiv-LaTeX-Corpus-HCMUS": "9e239a0790e0d1cb7b46196d1ba1780713a3a227",
    "gemus/24127465": "b746cd4ec2c03ff48753ee59085b486fbf4c8d74",
    "taotruong17/ArXiv-LaTeX-Corpus-HCMUS": "bfe047b1e68e765134fd96c9cdea2d7474d1a8f2",
    "taotruong17/hcmus-introds-arxiv-24127534": "a8926502848fc5ce61f1a3abd5c99aa1c04d95e0",
}
MODEL_HASHES = {
    "2856257d312be32f43bc4f23d353e3796b70dd76d39c7a099293c4fefabe7c02",  # 26/11 replay
    "5d791476f6f56996c6e2f9e9a8a127839efe136295ff4f25b8f823704b1c98f5",  # repository handoff
}


def read_table(root, table, condition):
    return ds.dataset(root / "data" / table, format="parquet").to_table(filter=condition).to_pylist()


def reciprocal_rank(row, target):
    for rank in range(1, 6):
        if row[f"cand_{rank}"] == target:
            return 1 / rank
    return 0.0


def compare(root, estimator, selected, repo_id, transform=None):
    test = read_table(root, "predictions", ds.field("partition") == "test")
    test_ids = {row["arxiv_id"] for row in test}
    assert len(test_ids) == 2 and test_ids <= selected.keys()
    for paper in sorted(test_ids):
        rows = [r for r in test if r["arxiv_id"] == paper]
        bib = read_table(root, "bibtex", ds.field("arxiv_id") == paper)
        refs = read_table(root, "references", ds.field("arxiv_id") == paper)
        entries = []
        rejected = []
        for r in bib:
            try:
                entries.append(clean_entry(r, version="v2"))
            except ValueError as exc:
                rejected.append((r["citation_key"], str(exc)))
        candidates = [clean_reference(r, version="v2") for r in refs]
        keys = sorted(r["citation_key"] for r in entries)
        ids = sorted(r["ref_arxiv_id"] for r in candidates)
        assert sorted(keys + [key for key, _ in rejected]) == sorted(r["citation_key"] for r in rows)
        assert len({r["citation_key"] for r in rows}) == len(rows)
        assert len(ids) == len(set(ids))
        registry = {paper: dict(partition="test", keys=keys, candidates=ids)}
        features = build_features(entries, candidates)
        matrix = np.asarray([[r[c] for c in FEATURE_COLUMNS] for r in features], dtype=np.float32)
        model_input = matrix if transform is None else transform(matrix, registry, "test")
        ours = {r["citation_key"]: r for r in predict(estimator, model_input, registry, "test")}
        baseline = {r["citation_key"]: r for r in predict(None, matrix, registry, "test")}
        known = [r for r in rows if r["groundtruth_arxiv_id"]]
        peer_sum = own_sum = baseline_sum = 0.0
        for r in known:
            key, target = r["citation_key"], r["groundtruth_arxiv_id"]
            assert target in ids
            assert all(r[f"cand_{i}"] in [None, *ids] for i in range(1, 6))
            peer_sum += reciprocal_rank(r, target)
            if key in ours:
                own_sum += reciprocal_rank(ours[key], target)
                baseline_sum += reciprocal_rank(baseline[key], target)
        print(repo_id, paper, selected[paper], len(rows), len(known),
              round(peer_sum, 6), round(own_sum, 6), round(baseline_sum, 6),
              len(rejected), sum(r["citation_key"] not in ours for r in known), sep="\t")
        for key, reason in rejected:
            print(f"# rejected {paper} {key}: {reason}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--model", type=Path,
                        default=Path("data-M3/handoff/khang-model/models/lr-1-plain.joblib"))
    parser.add_argument("--download", action="store_true", help="Fetch pinned public shards to the cache")
    args = parser.parse_args()
    if hashlib.sha256(args.model.read_bytes()).hexdigest() not in MODEL_HASHES:
        raise ValueError("Model hash differs from the verified replay and handoff")
    bundle = joblib.load(args.model)
    assert tuple(bundle["columns"]) == tuple(FEATURE_COLUMNS)
    with Path("repo-nhom-ban/src/tools/m3_selection/selection.csv").open(encoding="utf-8") as handle:
        selection = {r["arxiv_id"]: r["kind"] for r in csv.DictReader(handle) if r["partition"] == "test"}
    print("dataset\tpaper\tpool\tentries\tQ\tsum_RR_peer\tsum_RR_own\tsum_RR_own_baseline"
          "\trejected_entries\trejected_with_target")
    for repo_id, revision in REVISIONS.items():
        root = args.cache / repo_id.replace("/", "__")
        if args.download:
            from huggingface_hub import snapshot_download
            snapshot_download(repo_id, repo_type="dataset", revision=revision, local_dir=root,
                              allow_patterns=[f"data/{t}/*.parquet" for t in ("bibtex", "references", "predictions")])
        compare(root, bundle["estimator"], selection, repo_id)


if __name__ == "__main__":
    main()
