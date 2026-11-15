"""Run Khang's manual handoff demo from the root of the repo."""
from collections import Counter
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter
import hashlib
import json
import platform
import warnings

from src.matching.contracts import FEATURE_COLUMNS, ModelConfig
from src.matching.evaluation import evaluate_mrr, rank_candidates
from src.matching.inputs import load_input_manifest, read_pack_table
from src.matching.modeling import baseline_scores, fit_model, load_model_bundle, save_model_bundle, score_pairs

PACK = Path('data-M3/khang/F2_model')
OUTPUT = Path('data-M3/runs/khang')
DEMO_FINAL = 'lr-unweighted'


def _experiments():
    yield DEMO_FINAL, ModelConfig()
    yield 'lr-balanced', ModelConfig(class_weight='balanced')
    # F2 only has six train pairs. Allow tree splits on that tiny sample.
    yield 'xgboost', ModelConfig(kind='xgboost_classifier', parameters={'min_child_weight': 0.0})
    yield 'lambdamart', ModelConfig(kind='lambdamart', parameters={'min_child_weight': 0.0})
    for count in (1, 2, 5, 6):
        yield f'lr-ablation-{count}', ModelConfig(feature_columns=FEATURE_COLUMNS[:count])


def _write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n',
                    encoding='utf-8', newline='\n')


def _rank_and_measure(scores, entries, partitions, labels):
    predictions = rank_candidates(scores, entries, partitions)
    return {'scores': scores, 'predictions': predictions,
            'metrics': evaluate_mrr(predictions, labels, set(partitions))}


def _dependency_versions():
    versions = {'python': platform.python_version()}
    for name in ('scikit-learn', 'joblib', 'numpy', 'xgboost-cpu', 'xgboost'):
        try:
            versions[name] = version(name)
        except PackageNotFoundError:
            continue
    return versions


def main():
    manifest = load_input_manifest(PACK)
    if manifest['synthetic'] is not True:
        raise ValueError('This demo expects Khang’s synthetic F2 pack')
    partitions = manifest['metadata']['partition_by_id']
    train = read_pack_table(PACK, 'training')
    for row in train:
        if partitions[row['arxiv_id']] != 'train':
            raise ValueError(f'Training pair outside train: {row["arxiv_id"]}')

    features = read_pack_table(PACK, 'features')
    entries = read_pack_table(PACK, 'bibtex')
    output_rows = [row for row in entries if row['arxiv_id'] in partitions]
    fixture_predictions = rank_candidates(read_pack_table(PACK, 'scores'), output_rows, partitions)
    rank_two = next(row for row in fixture_predictions
                    if (row['arxiv_id'], row['citation_key']) == ('2606.10001', 'shared'))
    empty = next(row for row in fixture_predictions if row['arxiv_id'] == '2606.10002')

    labels = read_pack_table(PACK, 'labels')
    valid = {key: part for key, part in partitions.items() if part == 'valid'}
    valid_rows = [row for row in features if row['arxiv_id'] in valid]
    valid_entries = [row for row in entries if row['arxiv_id'] in valid]
    valid_labels = [row for row in labels if row['arxiv_id'] in valid]
    valid_baseline = _rank_and_measure(baseline_scores(valid_rows), valid_entries, valid, valid_labels)
    results = {'baseline': valid_baseline}
    frozen_model = None
    for name, config in _experiments():
        started = perf_counter()
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter('always')
            model = fit_model(train, config)
        fit_seconds = perf_counter() - started
        started = perf_counter()
        scores = score_pairs(model, valid_rows)
        score_seconds = perf_counter() - started
        results[name] = {'config': asdict(model.config), 'fit_seconds': fit_seconds,
                         'score_seconds': score_seconds,
                         'fit_warnings': [str(item.message) for item in captured],
                         **_rank_and_measure(scores, valid_entries, valid, valid_labels)}
        if name == DEMO_FINAL:
            frozen_model = model

    OUTPUT.mkdir(parents=True, exist_ok=True)
    run = Path(mkdtemp(prefix='demo-', dir=OUTPUT))
    _write(run / 'validation.json', results)
    _write(run / 'fixture_ranking.json', fixture_predictions)
    model_path = save_model_bundle(frozen_model, run / 'model.joblib')
    counts = Counter(row['label'] for row in train)
    frozen = {'synthetic': True, 'demo_model': DEMO_FINAL, 'versions': _dependency_versions(),
              'contract_version': manifest['contract_version'], 'snapshot_id': manifest['snapshot_id'],
              'pack_format': manifest['pack_format'], 'partitions': partitions,
              'input_sha256': {item['table']: item['sha256'] for item in manifest['files']},
              'training_pairs': {'positive': counts[1], 'negative': counts[0]},
              'baseline': {'id_bonus': 2, 'title_weight': 0.7, 'author_weight': 0.3},
              'model_config': asdict(frozen_model.config),
              'model_sha256': hashlib.sha256(model_path.read_bytes()).hexdigest()}
    _write(run / 'frozen_demo.json', frozen)

    test = {key: part for key, part in partitions.items() if part == 'test'}
    test_rows = [row for row in features if row['arxiv_id'] in test]
    test_entries = [row for row in entries if row['arxiv_id'] in test]
    test_labels = [row for row in labels if row['arxiv_id'] in test]
    original_scores = score_pairs(frozen_model, test_rows)
    restored_scores = score_pairs(load_model_bundle(model_path), test_rows)
    if original_scores != restored_scores:
        raise RuntimeError('Model scores changed after save/load')
    test_results = {
        'baseline': _rank_and_measure(baseline_scores(test_rows), test_entries, test, test_labels),
        DEMO_FINAL: _rank_and_measure(restored_scores, test_entries, test, test_labels),
        'scores_unchanged_after_reload': True,
    }
    _write(run / 'test_demo.json', test_results)

    print(f'Synthetic F2 only | train pairs: {counts[1]} positive, {counts[0]} negative')
    print(f'Fixture ranking: {len(fixture_predictions)} entries, shared ref at rank 2: {rank_two["cand_2"]}')
    print('Empty pool:', [empty[f'cand_{n}'] for n in range(1, 6)])
    for name, result in results.items():
        metric = result['metrics']
        print(f'Valid {name}: MRR@5={metric["mrr_at_5"]}, entries={metric["labeled_entries"]}')
    metric = test_results[DEMO_FINAL]['metrics']
    print(f'Frozen test demo: MRR@5={metric["mrr_at_5"]}, entries={metric["labeled_entries"]}, '
          'scores unchanged after reload')
    print(f'Artifacts: {run}')


if __name__ == '__main__':
    main()
