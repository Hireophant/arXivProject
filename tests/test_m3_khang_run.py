"""Regression checks for the validation boundary and Khang's model handoff."""
import gzip
import hashlib
import json
from unittest.mock import patch

import numpy as np
import pyarrow.parquet as pq
import pytest
from sklearn.linear_model import LogisticRegression

from scripts import run_m3_khang as run
from scripts.m3_model_inputs import read_inputs, read_json, write_json
from src.matching.contracts import FEATURE_COLUMNS_V2


def make_case(tmp_path, ncols=7):
    cache = tmp_path / 'cache'
    out = tmp_path / 'out'
    cache.mkdir()
    out.mkdir()
    ref_a, ref_b = '2101.00001', '2101.00002'
    registry, labels = {}, []
    for i, partition in enumerate(run.PARTS, 1):
        pid = f'2601.0000{i}'
        registry[pid] = dict(partition=partition, keys=['k'], candidates=[ref_a, ref_b])
        truth = ref_b if partition == 'test' else ref_a
        labels.append(dict(arxiv_id=pid, citation_key='k', groundtruth_arxiv_id=truth,
                           label_source='manual', status='MATCH', annotator='a', reviewer='b',
                           evidence='test', rule_version=None))
        matrix = np.zeros((2, ncols), dtype='float32')
        matrix[0, 0] = 1
        np.save(cache / (partition + '.npy'), matrix)
    registry['2601.00004'] = dict(partition='test', keys=['empty'], candidates=[])
    write_json(cache / 'registry.json', registry)
    raw = b''.join((json.dumps(row) + '\n').encode() for row in labels)
    (out / 'labels.jsonl.gz').write_bytes(gzip.compress(raw))
    inputs = dict(input_snapshot_id='a'*64, selection_hash='b'*64,
                  labels_hash=hashlib.sha256(raw).hexdigest())
    return cache, out, inputs


def test_selection_freeze_and_label_independent_final(tmp_path):
    cache, out, inputs = make_case(tmp_path)
    with patch.object(run, 'candidates', return_value=[('baseline', None), ('lr', LogisticRegression())]), \
            patch.object(run, 'predict', wraps=run.predict) as predict:
        run.select(cache, out, inputs)
        assert {call.args[3] for call in predict.call_args_list} == {'valid'}
    assert not (out / 'run_manifest.json').exists()
    assert read_json(out / 'frozen.json')['winner']['name'] == 'lr'
    with patch.object(LogisticRegression, 'fit', side_effect=AssertionError('final must load, never fit')):
        run.final(cache, out, inputs)
    rows = pq.read_table(out / 'predictions/predictions.parquet').to_pylist()
    test, empty = rows[-2:]
    assert test['groundtruth_arxiv_id'] == test['cand_2'] != test['cand_1']
    assert all(empty[f'cand_{i}'] is None for i in range(1, 6))
    scores = read_json(out / 'run_manifest.json')['test']['model']
    assert scores['mrr_at_5'] == .5 and scores['labeled_entries'] == 1
    assert scores['automatic']['mrr_at_5'] is None
    (out / 'models/lr.joblib').write_bytes(b'changed')
    with pytest.raises(ValueError, match='model checksum'):
        run.final(cache, out, inputs)


def test_missing_real_corpus_and_missing_freeze(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_inputs(tmp_path / 'missing')
    cache, out, inputs = make_case(tmp_path)
    with pytest.raises(FileNotFoundError, match='frozen.json'):
        run.final(cache, out, inputs)


def test_select_and_final_without_xgboost_and_with_v2_features(tmp_path):
    cache, out, inputs = make_case(tmp_path, ncols=len(FEATURE_COLUMNS_V2))
    with patch.object(run, 'xgb', None):
        assert run.versions()['xgboost'] == 'not_installed'
        names = [name for name, _ in run.candidates()]
        assert 'baseline' in names and 'lr-1-plain' in names and 'categorical-nb' in names
        assert not any(n.startswith(('xgb-', 'lambdamart-')) for n in names)
        run.select(cache, out, inputs, feature_version='v2')
        frozen = read_json(out / 'frozen.json')
        assert frozen['feature_version'] == 'v2'
        assert frozen['features'] == list(FEATURE_COLUMNS_V2)
        run.final(cache, out, inputs)
    assert (out / 'run_manifest.json').is_file()
