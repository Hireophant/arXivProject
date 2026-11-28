"""Select on validation, freeze, then evaluate and export with the frozen estimator."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import platform
from pathlib import Path

import joblib
import numpy as np
import pyarrow
import sklearn
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import CategoricalNB
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

try:
    import xgboost as xgb
except ImportError:
    xgb = None

from scripts.m3_model_inputs import (
    FEATURE_COLUMNS, FEATURE_COLUMNS_V2, LOCKED, MANUAL, RELEASE, ROOT, digest, prepare,
    read_inputs, read_json, require, write_json,
)
from scripts.stage_m3_submission import verify_prediction_handoff
from src.matching.evaluation import evaluate_mrr
from src.matching.export import export_predictions
from src.matching.modeling import _discretize_for_categorical_nb

SEED = 42
DEFAULT_OUTPUT = ROOT / 'data-M3/handoff/khang-model'
DEFAULT_CACHE = ROOT / 'data-M3/runs/khang-features'
TIE = ('Largest validation MRR@5. Prefer a fitted estimator on a tie with the baseline, '
       'then the first fitted configuration in the declared order (plain logistic C=1 first).')
PARTS = ('train', 'valid', 'test')


def versions():
    try:
        import rapidfuzz
        rf_version = getattr(rapidfuzz, '__version__', 'installed')
    except ImportError:
        rf_version = 'not_installed'
    return dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__,
                xgboost=(xgb.__version__ if xgb is not None else 'not_installed'),
                rapidfuzz=rf_version, joblib=joblib.__version__, pyarrow=pyarrow.__version__)


def source_hashes():
    sources = ['scripts/run_m3_khang.py', 'scripts/m3_model_inputs.py', 'scripts/m3_manual_packets.py',
               'src/matching/contracts.py', 'src/matching/inputs.py', 'src/matching/cleaning.py',
               'src/matching/features.py', 'src/matching/evaluation.py', 'src/matching/splitting.py',
               'src/matching/labelling.py', 'src/matching/export.py']
    return {p: hashlib.sha256((ROOT / p).read_bytes().replace(b'\r\n', b'\n')).hexdigest() for p in sources}


def cache_hashes(cache):
    names = ['registry.json', *(s + '.npy' for s in PARTS)]
    return {name: digest(cache / name) for name in names}


def candidates():
    # Order is fixed before validation. Baseline is eligible if it wins.
    yield 'baseline', None
    for c, weight in [(1., None), (1., 'balanced'), (10., None)]:
        yield f'lr-{c:g}-{weight or "plain"}', Pipeline([
            ('scaler', StandardScaler()),
            ('clf', LogisticRegression(C=c, class_weight=weight, max_iter=500, random_state=SEED)),
        ])
    if xgb is not None:
        for depth, trees in [(3, 100), (5, 160)]:
            common = dict(n_estimators=trees, max_depth=depth, learning_rate=0.08,
                          n_jobs=4, tree_method='hist', random_state=SEED)
            yield f'xgb-d{depth}', xgb.XGBClassifier(**common, objective='binary:logistic')
            yield f'lambdamart-d{depth}', xgb.XGBRanker(
                **common, objective='rank:ndcg', lambdarank_pair_method='topk',
                lambdarank_num_pair_per_sample=5)
    for leaf in [4, 16]:
        yield f'extra-trees-leaf{leaf}', ExtraTreesClassifier(
            n_estimators=72, max_depth=14, min_samples_leaf=leaf, max_features=1.0,
            n_jobs=4, random_state=SEED)
    yield 'hist-gradient', HistGradientBoostingClassifier(
        max_iter=140, learning_rate=0.08, max_leaf_nodes=15, early_stopping=False, random_state=SEED)
    yield 'categorical-nb', Pipeline([
        ('bin', FunctionTransformer(_discretize_for_categorical_nb, validate=False)),
        ('clf', CategoricalNB(min_categories=22, alpha=1.0)),
    ])


def baseline(matrix):
    return (2 * (matrix[:, 2] == 1) + 0.7 * matrix[:, 0].astype(float)
            + 0.3 * matrix[:, 1].astype(float))


def scores(estimator, matrix):
    if estimator is None:
        return baseline(matrix)
    if xgb is not None and isinstance(estimator, xgb.XGBRanker):
        return estimator.predict(matrix)
    return estimator.predict_proba(matrix)[:, list(estimator.classes_).index(1)]


def groups(registry, part):
    offset = 0
    for pid, paper in sorted(registry.items()):
        if paper['partition'] != part:
            continue
        refs = paper['candidates']
        for key in paper['keys']:
            yield pid, key, refs, slice(offset, offset + len(refs))
            offset += len(refs)


def train_sample(matrix, registry, labels):
    # Keep every positive plus four hard and up to four random other negatives per entry.
    rng = np.random.default_rng(SEED)
    indexes, outcomes, sizes = [], [], []
    for pid, key, refs, span in groups(registry, 'train'):
        label = labels.get((pid, key))
        if label is None or not refs:
            continue
        gt = label['groundtruth_arxiv_id']
        positives = [refs.index(gt)] if gt is not None else []
        ordered = np.argsort(-baseline(matrix[span]), kind='stable')
        negatives = ordered[~np.isin(ordered, positives)]
        rest = negatives[4:]
        random_neg = rng.choice(rest, min(4, len(rest)), replace=False)
        chosen = sorted([*positives, *negatives[:4], *random_neg])
        indexes.extend(span.start + index for index in chosen)
        outcomes.extend(int(refs[index] == gt) for index in chosen)
        sizes.append(len(chosen))
    return matrix[indexes], np.asarray(outcomes, dtype=np.uint8), sizes


def predict(estimator, matrix, registry, part):
    values = scores(estimator, matrix)
    require(np.isfinite(values).all(), 'Non-finite ranking score')
    rows = []
    seen = 0
    for pid, key, refs, span in groups(registry, part):
        # IDs in the registry are sorted; a stable sort breaks ties by normalized ID.
        ids = [refs[i] for i in np.argsort(-values[span], kind='stable')[:5]]
        ids.extend([None] * (5 - len(ids)))
        rows.append(dict(arxiv_id=pid, citation_key=key, partition=part, groundtruth_arxiv_id=None,
                         **{f'cand_{i}': rid for i, rid in enumerate(ids, 1)}))
        seen = span.stop
    require(seen == len(values), 'Feature rows differ from entry/candidate registry')
    return rows


def metric(predictions, labels):
    return evaluate_mrr(predictions, labels, {r['arxiv_id'] for r in predictions})


def _clean_json_value(value):
    if isinstance(value, float):
        if np.isnan(value):
            return 'NaN'
        if np.isinf(value):
            return str(value)
        return value
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_clean_json_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _clean_json_value(v) for k, v in value.items()}
    return getattr(value, '__name__', str(value))


def _serialize_estimator_params(estimator):
    if estimator is None:
        return {}
    if isinstance(estimator, Pipeline):
        return {
            f'{step_name}__{k}': _clean_json_value(v)
            for step_name, step in estimator.steps
            for k, v in step.get_params(deep=False).items()
        }
    return {k: _clean_json_value(v) for k, v in estimator.get_params(deep=False).items()}


def select(cache, dest, inputs, *, feature_version=None):
    registry = read_json(cache / 'registry.json')
    labels = read_labels(dest, inputs)
    by_key = {(r['arxiv_id'], r['citation_key']): r for r in labels
              if registry[r['arxiv_id']]['partition'] == 'train'}
    valid_labels = [r for r in labels if registry[r['arxiv_id']]['partition'] == 'valid']
    train_full = np.load(cache / 'train.npy', mmap_mode='r')
    valid = np.load(cache / 'valid.npy')
    if feature_version is None:
        ncols = train_full.shape[1] if train_full.size else valid.shape[1]
        feature_version = 'v2' if ncols == len(FEATURE_COLUMNS_V2) else 'v1'
    if feature_version not in ('v1', 'v2'):
        raise ValueError(f'Unsupported feature_version: {feature_version!r}')
    columns = FEATURE_COLUMNS_V2 if feature_version == 'v2' else FEATURE_COLUMNS
    require(train_full.shape[1] == len(columns) and valid.shape[1] == len(columns),
            f'Cached feature width mismatch for {feature_version}: expected {len(columns)}')
    train, y, sizes = train_sample(train_full, registry, by_key)
    results = []
    for name, estimator in candidates():
        if xgb is not None and isinstance(estimator, xgb.XGBRanker):
            estimator.fit(train, y, group=sizes)
        elif estimator is not None:
            estimator.fit(train, y)
        predictions = predict(estimator, valid, registry, 'valid')
        measured = metric(predictions, valid_labels)
        config = _serialize_estimator_params(estimator)
        path = dest / 'models' / (name + '.joblib')
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        joblib.dump(dict(estimator=estimator, name=name, columns=columns, config=config,
                         seed=SEED), tmp, compress=3)
        tmp.replace(path)
        results.append(dict(name=name, config=config, validation=measured,
                            artifact=path.relative_to(dest).as_posix(), sha256=digest(path)))
        print(name, measured['mrr_at_5'], flush=True)
    winner = max(results, key=lambda r: (r['validation']['mrr_at_5'], r['name'] != 'baseline'))
    summary = dict(candidates=results, tie_break=TIE, selected=winner['name'],
                   feature_version=feature_version, features=list(columns),
                   train_pairs=len(y), train_positives=int(y.sum()), train_queries=len(sizes),
                   sampling='All positives; top four baseline negatives and up to four random remaining negatives per labeled train entry.',
                   validation_match_ceiling=sum(r['status'] == 'MATCH' for r in valid_labels)/len(valid_labels))
    write_json(dest / 'validation.json', summary)
    frozen = dict(inputs=inputs, seed=SEED, feature_version=feature_version, features=list(columns),
                  dependencies=versions(), source_sha256=source_hashes(), cache_sha256=cache_hashes(cache),
                  selection_sha256=digest(dest / 'validation.json'), winner=winner,
                  frozen_at=datetime.now(timezone.utc).isoformat(), tie_break=TIE)
    write_json(dest / 'frozen.json', frozen)
    print('Frozen:', winner['name'], flush=True)


def read_labels(dest, inputs):
    raw = gzip.decompress((dest / 'labels.jsonl.gz').read_bytes())
    require(hashlib.sha256(raw).hexdigest() == inputs['labels_hash'], 'Combined labels checksum mismatch')
    return [json.loads(line) for line in raw.splitlines()]


def load_frozen(dest, cache, inputs):
    frozen = read_json(dest / 'frozen.json')
    require(frozen['inputs'] == inputs, 'Frozen input hashes differ')
    require(frozen['dependencies'] == versions() and frozen['source_sha256'] == source_hashes(),
            'Frozen code or dependencies differ')
    require(frozen['cache_sha256'] == cache_hashes(cache), 'Frozen feature cache differs')
    require(digest(dest / 'validation.json') == frozen['selection_sha256'], 'Changed validation report')
    winner = frozen['winner']
    path = dest / winner['artifact']
    require(digest(path) == winner['sha256'], 'Frozen model checksum mismatch')
    bundle = joblib.load(path)
    require(bundle['name'] == winner['name'] and list(bundle['columns']) == frozen['features'],
            'Frozen model metadata differs')
    return frozen, bundle['estimator']


def final(cache, dest, inputs):
    frozen, estimator = load_frozen(dest, cache, inputs)
    labels = read_labels(dest, inputs)
    registry = read_json(cache / 'registry.json')
    rows = []
    for part in PARTS:
        matrix = np.load(cache / (part + '.npy'), mmap_mode='r')
        ranked = predict(estimator, matrix, registry, part)
        rows.extend(ranked)
        if part == 'test':
            test_labels = [r for r in labels if registry[r['arxiv_id']]['partition'] == 'test']
            test = dict(model=metric(ranked, test_labels),
                        baseline=metric(predict(None, matrix, registry, part), test_labels))
    # Attach reference answers only after all candidate lists have been scored and ordered.
    groundtruth = {(r['arxiv_id'], r['citation_key']): r['groundtruth_arxiv_id'] for r in labels}
    expected = {(pid, key, p['partition']) for pid, p in registry.items() for key in p['keys']}
    actual = {(r['arxiv_id'], r['citation_key'], r['partition']) for r in rows}
    require(len(rows) == len(expected) and actual == expected, 'Prediction coverage mismatch')
    for r in rows:
        r['groundtruth_arxiv_id'] = groundtruth.get((r['arxiv_id'], r['citation_key']))
    pool = {(pid, rid) for pid, p in registry.items() for rid in p['candidates']}
    relpath = 'predictions/predictions.parquet'
    path = dest / relpath
    export_predictions(rows, path, candidate_pool=pool)
    counts = dict(Counter(r['partition'] for r in rows))
    run = dict(inputs=inputs, winner=frozen['winner']['name'], model_sha256=frozen['winner']['sha256'],
               frozen_sha256=digest(dest / 'frozen.json'), validation_sha256=frozen['selection_sha256'],
               test=test, scope=('Historical real-corpus replay' if inputs.get('historical_replay')
                                 else 'Provisional real-corpus evaluation; held-out evaluated after model freeze.'),
               completed_at=datetime.now(timezone.utc).isoformat(), predictions_by_split=counts,
               files=[dict(path=relpath, table='predictions', rows=len(rows), sha256=digest(path))])
    manifest = dest / 'run_manifest.json'
    write_json(manifest, run)
    verify_prediction_handoff(path, manifest, snapshot_id=inputs['input_snapshot_id'],
                              selection_hash=inputs['selection_hash'], labels_sha256=inputs['labels_hash'])
    print('Final:', run['winner'], test, counts, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['prepare', 'select', 'final'])
    parser.add_argument('--corpus', required=True, type=Path)
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--locked', type=Path, default=LOCKED)
    parser.add_argument('--release', type=Path, default=RELEASE)
    parser.add_argument('--manual', type=Path, default=MANUAL)
    parser.add_argument('--feature-version', choices=['v1', 'v2'], default=None,
                        help='Feature set version (default v1 for prepare; inferred from cache for select/final)')
    parser.add_argument('--replay-historical', action='store_true',
                        help='Use only the exact inputs hashed in the historical model handoff')
    args = parser.parse_args()
    if args.output is None:
        args.output = ROOT / 'data-M3/runs/khang-replay' if args.replay_historical else DEFAULT_OUTPUT
    if args.replay_historical:
        require(not args.output.resolve().is_relative_to(DEFAULT_OUTPUT.resolve()),
                'Use a separate output directory for the historical replay')
    paths = dict(locked=args.locked, release=args.release, manual=args.manual,
                 replay=args.replay_historical)
    receipt = args.cache / 'prepared.json'
    if args.stage == 'prepare':
        fv = args.feature_version or 'v1'
        cols = FEATURE_COLUMNS_V2 if fv == 'v2' else FEATURE_COLUMNS
        receipt.unlink(missing_ok=True)
        inputs = prepare(args.corpus, args.output, args.cache, feature_version=fv, **paths)
        write_json(receipt, dict(inputs=inputs, feature_version=fv, features=list(cols),
                                 source_sha256=source_hashes(), cache_sha256=cache_hashes(args.cache)))
        return
    if args.stage == 'final' and not (args.output / 'frozen.json').is_file():
        raise ValueError('Missing frozen.json: select on validation first')
    inputs = read_inputs(args.corpus, **paths)[4]
    prepared = read_json(receipt)
    prepared_fv = prepared.get('feature_version', 'v1')
    if args.feature_version is not None:
        require(args.feature_version == prepared_fv,
                f'Prepared cache uses {prepared_fv}, not {args.feature_version}: run prepare again')
    require(prepared['inputs'] == inputs and prepared.get('source_sha256') == source_hashes()
            and prepared['cache_sha256'] == cache_hashes(args.cache),
            'Prepared features differ from inputs: run prepare again')
    if args.stage == 'select':
        select(args.cache, args.output, inputs, feature_version=prepared_fv)
    else:
        final(args.cache, args.output, inputs)


if __name__ == '__main__':
    main()
