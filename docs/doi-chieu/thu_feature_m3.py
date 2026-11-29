"""Retrain two LR rankers on identical sampled pairs of the locked group split."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.stats import rankdata
from sklearn.linear_model import LogisticRegression

from scripts.run_m3_khang import cache_hashes, metric, predict, read_labels, train_sample
from src.matching.contracts import FEATURE_COLUMNS
from .cham_cung_test import REVISIONS, compare


def add_relative(matrix, registry, partition):
    """Append min-rank and gap from best within an entry's complete candidate pool."""
    columns = [FEATURE_COLUMNS.index(c) for c in ("title_jaccard", "title_char_3gram", "author_coverage")]
    result = np.empty((len(matrix), len(FEATURE_COLUMNS) + 2 * len(columns)), dtype=np.float32)
    result[:, :len(FEATURE_COLUMNS)] = matrix
    offset = 0
    for _, paper in sorted(registry.items()):
        if paper["partition"] != partition:
            continue
        m, n = len(paper["keys"]), len(paper["candidates"])
        if not m or not n:
            continue
        span = slice(offset, offset + m * n)
        for i, col in enumerate(columns):
            scores = matrix[span, col].reshape(m, n)
            out = len(FEATURE_COLUMNS) + 2 * i
            result[span, out] = rankdata(-scores, method="min", axis=1).ravel()
            result[span, out + 1] = (scores - scores.max(axis=1, keepdims=True)).ravel()
        offset += m * n
    assert offset == len(matrix)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--peer-cache", type=Path, help="Local pinned Hugging Face snapshots")
    args = parser.parse_args()
    handoff = Path("data-M3/handoff/khang-model")
    frozen = json.loads((handoff / "frozen.json").read_bytes())
    if cache_hashes(args.cache) != frozen["cache_sha256"]:
        raise ValueError("Feature cache does not match the frozen split")
    labels = {(r["arxiv_id"], r["citation_key"]): r for r in read_labels(handoff, frozen["inputs"])}
    registry = json.loads((args.cache / "registry.json").read_bytes())
    def features(part):
        return add_relative(np.load(args.cache / (part + ".npy")), registry, part)

    x, y, _ = train_sample(features("train"), registry, labels)
    print(f"Train: {len(x)} pairs, {int(y.sum())} positives")
    heldout = {part: features(part) for part in ("valid", "test")}
    for width in (len(FEATURE_COLUMNS), x.shape[1]):
        model = LogisticRegression(C=1, max_iter=500, random_state=42).fit(x[:, :width], y)
        for part, matrix in heldout.items():
            rows = predict(model, matrix[:, :width], registry, part)
            known = [r for r in labels.values() if registry[r["arxiv_id"]]["partition"] == part]
            print(width, part, json.dumps(metric(rows, known)))
        if args.peer_cache:
            print(f"Peer test, {width} features")
            with Path("repo-nhom-ban/src/tools/m3_selection/selection.csv").open(encoding="utf-8") as f:
                selected = {r["arxiv_id"]: r["kind"] for r in csv.DictReader(f) if r["partition"] == "test"}
            transform = None if width == len(FEATURE_COLUMNS) else add_relative
            for repo_id in REVISIONS:
                compare(args.peer_cache / repo_id.replace("/", "__"), model, selected, repo_id, transform)


if __name__ == "__main__":
    main()
