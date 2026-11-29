"""Re-fit the two M3 pipelines on the same corpus. Run as a module from the repo root."""
import argparse
from collections import Counter
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

from scripts.run_m3_khang import cache_hashes, candidates, groups, read_labels, train_sample
from src.matching.contracts import FEATURE_COLUMNS


PEER = "f77610208aa7d90bf6ddf20fa2364615b17a683a"
HANDOFF = Path("data-M3/handoff/khang-model")
SEED = 42
PARTS = ("train", "valid", "test")


def peer_modules(out):
    path = out / "peer-src"
    path.mkdir(exist_ok=True)
    for mod in ("features", "text_clean", "pairs", "train", "evaluate"):
        payload = subprocess.check_output(["git", "-C", "repo-nhom-ban", "show", f"{PEER}:src/{mod}.py"])
        (path / f"{mod}.py").write_bytes(payload)
    sys.path.insert(0, str(path.resolve()))
    return [importlib.import_module(name) for name in ("pairs", "features", "train")]


def peer_features(args, registry, pairs, features):
    corpus = args.corpus
    manifest = json.loads((corpus / "manifest.json").read_bytes())
    tables = []
    for name in ("bibtex", "references"):
        files = []
        for shard in manifest["files"]:
            if shard["table"] == name:
                path = corpus / shard["path"]
                with path.open("rb") as handle:
                    assert hashlib.file_digest(handle, "sha256").hexdigest() == shard["sha256"]
                files.append(str(path))
        data = ds.dataset(files, format="parquet").to_table(filter=ds.field("arxiv_id").isin(sorted(registry)))
        tables.append(pd.DataFrame(data.to_pylist()))
    columns = features.feature_columns()
    offsets = {}
    count = 0
    for pid, paper in sorted(registry.items()):
        size = len(paper["keys"]) * len(paper["candidates"])
        offsets[pid] = slice(count, count + size)
        count += size
    tmp = args.out / "peer31.tmp.npy"
    mat = np.lib.format.open_memmap(tmp, mode="w+", dtype="float32", shape=(count, len(columns)))
    seen = set()
    for i, frame in enumerate(pairs.iter_pairs(*tables)):
        pid = frame.arxiv_id.iat[0]
        paper = registry[pid]
        keys, refs = paper["keys"], paper["candidates"]
        assert np.array_equal(frame.citation_key, np.repeat(keys, len(refs))), pid
        assert np.array_equal(frame.ref_arxiv_id, np.tile(refs, len(keys))), pid
        mat[offsets[pid]] = features.build_features(frame)[columns].fillna(0).to_numpy()
        seen.add(pid)
        if i % 300 == 0:
            print("Peer features, papers processed:", i + 1, flush=True)
    assert seen == {pid for pid, span in offsets.items() if span.start < span.stop}
    del mat
    tmp.replace(args.out / "peer31.npy")
    return offsets


def expanded_split(registry, labels):
    partition = {pid: paper["partition"] for pid, paper in registry.items()}
    positives = Counter(pid for (pid, key), r in labels.items() if r["status"] == "MATCH")
    manual = {pid for (pid, key), r in labels.items() if r["label_source"] == "manual"}
    rng = np.random.default_rng(SEED)
    for pool in (manual, set(registry) - manual):
        order = iter(rng.permutation(sorted(p for p in pool if partition[p] == "train")))
        if pool == manual:
            for side in ("valid", "test") * 2:
                partition[next(order)] = side
            continue
        counts = {s: sum(positives[p] for p in registry if partition[p] == s) for s in ("valid", "test")}
        for pid in order:
            side = min(counts, key=counts.get)
            if min(counts.values()) >= 1000:
                break
            partition[pid] = side
            counts[side] += positives[pid]
    return partition


def offsets_by_paper(registry, use_partitions):
    offsets, cursor = {}, Counter()
    for pid, paper in sorted(registry.items()):
        part = paper["partition"] if use_partitions else "all"
        start = cursor[part]
        cursor[part] += len(paper["keys"]) * len(paper["candidates"])
        offsets[pid] = slice(start, cursor[part])
    return offsets


def rank_frame(matrix, columns, y, group_ids):
    frame = pd.DataFrame(matrix, columns=columns, copy=False)
    # Peer trainer uses these two columns only to calculate contiguous group sizes.
    frame["arxiv_id"] = np.int8(0)
    frame["citation_key"] = group_ids
    frame["label"] = y
    return frame


def labelled_frame(matrix, columns, registry, labels, part):
    outcomes = np.full(len(matrix), -1, dtype=np.int8)
    query = np.empty(len(matrix), dtype=np.int32)
    for i, (pid, key, refs, span) in enumerate(groups(registry, part)):
        row = labels.get((pid, key))
        if row is None:
            continue
        outcomes[span] = 0
        gt = row["groundtruth_arxiv_id"]
        if gt is not None:
            outcomes[span.start + refs.index(gt)] = 1
        query[span] = i
    keep = outcomes >= 0
    return rank_frame(matrix[keep], columns, outcomes[keep], query[keep])


def run_split(name, partition, registry, labels, own_blocks, peer_blocks, peer_cols, trainer, out):
    reg = {pid: dict(paper, partition=partition[pid]) for pid, paper in registry.items()}
    def stack(blocks, part):
        return np.concatenate([blocks[pid] for pid in sorted(reg) if partition[pid] == part])
    own_cols = list(FEATURE_COLUMNS)
    sample, y, sizes = train_sample(stack(own_blocks, "train"), reg, labels)
    lr = dict(candidates())["lr-1-plain"].fit(sample, y)
    train = rank_frame(sample, own_cols, y, np.repeat(np.arange(len(sizes), dtype=np.int32), sizes))
    def valid(blocks, cols):
        return labelled_frame(stack(blocks, "valid"), cols, reg, labels, "valid")
    control = trainer.train_lgbm_ranker(train, valid(own_blocks, own_cols), own_cols)
    del train, sample
    print(name, "fitting native 31-feature ranker", flush=True)
    train = labelled_frame(stack(peer_blocks, "train"), peer_cols, reg, labels, "train")
    peer = trainer.train_lgbm_ranker(train, valid(peer_blocks, peer_cols), peer_cols)
    info = dict(lr_sample_pairs=len(y), peer_train_pairs=len(train), lr_train_matches=int(y.sum()),
                peer_train_matches=int(train.label.sum()), control_trees=control.best_iteration_,
                peer_trees=peer.best_iteration_, papers=dict(Counter(partition.values())))
    del train
    rows = []
    for part in ("valid", "test"):
        own = stack(own_blocks, part)
        rival = pd.DataFrame(stack(peer_blocks, part), columns=peer_cols)
        scores = {"lr7": lr.predict_proba(own)[:, 1],
                  "lgb7": control.predict(pd.DataFrame(own, columns=own_cols)),
                  "lgb31": peer.predict(rival)}
        assert all(np.isfinite(v).all() for v in scores.values())
        for pid, key, refs, span in groups(reg, part):
            truth = labels.get((pid, key))
            if not truth or truth["status"] != "MATCH":
                continue
            gt = refs.index(truth["groundtruth_arxiv_id"])
            ranks = {model: int(np.flatnonzero(np.argsort(-v[span], kind="stable") == gt)[0]) + 1
                     for model, v in scores.items()}
            rows.append(dict(split=name, part=part, arxiv_id=pid, citation_key=key, source=truth["label_source"],
                             groundtruth_arxiv_id=refs[gt], candidates=len(refs), **ranks))
    details = pd.DataFrame(rows)
    details.to_csv(out / f"ranks-{name}.csv", index=False)
    info["metrics"] = {}
    for part, frame in details.groupby("part"):
        for source, subset in [("all", frame), *frame.groupby("source")]:
            rr = pd.DataFrame({model: (1 / subset[model]).where(subset[model] <= 5, 0)
                               for model in ("lr7", "lgb7", "lgb31")})
            delta = rr.lgb31 - rr.lr7
            clusters = delta.groupby(subset.arxiv_id).agg(["sum", "count"]).to_numpy()
            rng = np.random.default_rng(SEED)
            totals = clusters[rng.integers(len(clusters), size=(10000, len(clusters)))].sum(axis=1)
            info["metrics"][f"{part}/{source}"] = dict(
                n=len(rr), papers=len(clusters), mrr=rr.mean().to_dict(),
                hits1=(subset[rr.columns] == 1).sum().to_dict(),
                hits5=(subset[rr.columns] <= 5).sum().to_dict(),
                peer_wins=int((delta > 0).sum()), lr_wins=int((delta < 0).sum()),
                delta=float(delta.mean()), ci=np.quantile(totals[:, 0] / totals[:, 1], [.025, .975]).tolist())
    print(name, json.dumps(info), flush=True)
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("data-M3/runs/thu-nhom-ban-20261129-200038/cache"))
    parser.add_argument("--corpus", type=Path, default=Path("data-M3/workspace/khanh-20261119/corpus"))
    parser.add_argument("--out", type=Path, default=Path("data-M3/runs/doi-dau-lambdarank"))
    parser.add_argument("--reuse-peer-cache", action="store_true", help="Verify and reuse the published feature cache")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    frozen = json.loads((HANDOFF / "frozen.json").read_bytes())
    assert cache_hashes(args.cache) == frozen["cache_sha256"]
    manifest = json.loads((args.corpus / "manifest.json").read_bytes())
    assert manifest["snapshot_id"] == frozen["inputs"]["input_snapshot_id"]
    labels = {(r["arxiv_id"], r["citation_key"]): r for r in read_labels(HANDOFF, frozen["inputs"])}
    registry = json.loads((args.cache / "registry.json").read_bytes())
    parts = {"original": {p: v["partition"] for p, v in registry.items()}, "expanded": expanded_split(registry, labels)}
    pd.DataFrame(parts).rename_axis("arxiv_id").sort_index().to_csv(args.out / "split.csv")
    pair_code, feature_code, trainer = peer_modules(args.out)
    if args.reuse_peer_cache:
        with (args.out / "peer31.npy").open("rb") as handle:
            assert hashlib.file_digest(handle, "sha256").hexdigest() == (
                "52681602f19b36c0e3c80ffe50a154a1d70ab3b0724a10a63b9130807a9fee9c")
    else:
        peer_features(args, registry, pair_code, feature_code)
    fit_both(args, parts, labels, registry, feature_code, trainer)


def fit_both(args, parts, labels, registry, feature_code, trainer):
    own = {p: np.load(args.cache / f"{p}.npy", mmap_mode="r") for p in PARTS}
    peer = np.load(args.out / "peer31.npy", mmap_mode="r")
    own_blocks = {pid: own[registry[pid]["partition"]][span]
                  for pid, span in offsets_by_paper(registry, True).items()}
    peer_blocks = {pid: peer[span] for pid, span in offsets_by_paper(registry, False).items()}
    assert all(len(own_blocks[p]) == len(peer_blocks[p]) for p in registry)
    report = dict(peer_revision=PEER, seed=SEED, lightgbm=trainer.lgb.__version__, splits={})
    for name, partition in parts.items():
        report["splits"][name] = run_split(name, partition, registry, labels, own_blocks, peer_blocks,
                                            feature_code.feature_columns(), trainer, args.out)
        (args.out / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
