"""Regression cases for v3 adjudication and prediction provenance."""
import json
from pathlib import Path
import os
from types import SimpleNamespace

import pytest

from scripts import run_m3_export_v3
from scripts.adjudicate_v3 import adjudicate_publication
from scripts.run_m3_export_v3 import build_review_predictions, validate_prediction_coverage, verify_package


PID = '2606.10001'


def entry(key='cite', **changes):
    return dict(arxiv_id=PID, citation_key=key, entry_type='article', title='Matching with independent features',
                authors=['Ada Lovelace'], year=2026, doi=None, journal=None, url=None) | changes


def reference(identifier, title, author):
    return dict(arxiv_id=PID, ref_arxiv_id=identifier, ref_title=title, ref_authors=[author],
                ref_submission_date='2025-02-12', ref_s2_id=None)


def old_label(rule, key='cite'):
    return dict(arxiv_id=PID, citation_key=key, status='NO_MATCH', groundtruth_arxiv_id=None,
                label_source='automatic', annotator='historical-v3', reviewer=None,
                rule_version='khanh-cascade-m3-v3', evidence=json.dumps({'rule': rule}))


def adjudicate(row, refs, rule, reviews=None, readiness='READY'):
    return adjudicate_publication(PID, [row], refs, {(PID, 'cite'): old_label(rule)}, reviews or {}, {}, readiness)


def test_outside_id_does_not_exclude_plausible_in_pool_candidate():
    row = entry(url='https://arxiv.org/abs/2502.00999', doi='10.1000/example')
    candidate = reference('2502.00001', row['title'], row['authors'][0])
    labels, checks = adjudicate(row, [candidate], 'cited_id_outside_pool')

    assert labels[0]['status'] == 'PENDING'
    assert labels[0]['groundtruth_arxiv_id'] is None
    assert checks[0]['doi'] == row['doi']
    assert checks[0]['cited_arxiv_ids'] == ['2502.00999']
    assert checks[0]['top_candidates'][0]['ref_arxiv_id'] == '2502.00001'
    assert checks[0]['top_candidates'][0]['title_jaccard'] == 1.0
    assert checks[0]['top_candidates'][0]['shared_author_keys']


@pytest.mark.parametrize('metadata_missing', [True, False])
def test_fallback_stays_pending_even_if_no_candidate_passes_rule(metadata_missing):
    row = entry(title=None, authors=[]) if metadata_missing else entry()
    refs = [reference('2502.00001', 'Quantum optical methods', 'Grace Hopper')]
    labels, checks = adjudicate(row, refs, 'unresolved_citation_no_candidate_in_pool')
    assert labels[0]['status'] == checks[0]['status'] == 'PENDING'
    assert checks[0]['candidate_count'] == 1


def test_disputed_label_can_use_explicit_in_pool_review_evidence():
    row = entry(url='https://arxiv.org/abs/2502.00999')
    refs = [reference('2502.00001', row['title'], row['authors'][0])]
    reviews = {(PID, 'cite'): dict(status='MATCH', groundtruth_arxiv_id='2502.00001',
                                    evidence='Citation context and publisher DOI confirm the candidate.', reviewer='Reviewer')}
    labels, checks = adjudicate(row, refs, 'cited_id_outside_pool', reviews)
    assert labels[0]['groundtruth_arxiv_id'] == checks[0]['groundtruth_arxiv_id'] == '2502.00001'
    assert labels[0]['reviewer'] == 'Reviewer'


def test_unverified_pool_cannot_be_used_for_review():
    with pytest.raises(ValueError, match='Unverified candidate pool'):
        adjudicate(entry(), [], 'unresolved_citation_no_candidate_in_pool', readiness='MISSING_M1')


def test_predictions_only_cover_labels_and_truth_cannot_change_ranking():
    row = entry()
    refs = [reference('2502.00001', row['title'], row['authors'][0]),
            reference('2502.00002', 'Quantum optical methods', 'Grace Hopper')]
    labels = [dict(old_label('audit'), status='MATCH', groundtruth_arxiv_id='2502.00002')]
    partitions = {PID: 'train'}
    entries = [row, entry('unlabeled')]
    predictions = build_review_predictions(entries, refs, labels, partitions)

    assert len(predictions) == 1 and predictions[0]['citation_key'] == 'cite'
    assert predictions[0]['cand_1'] == '2502.00001'
    assert predictions[0]['groundtruth_arxiv_id'] == '2502.00002'
    changed = [dict(labels[0], groundtruth_arxiv_id='2502.00001')]
    assert build_review_predictions(entries, refs, changed, partitions) == [
        dict(predictions[0], groundtruth_arxiv_id='2502.00001')
    ]


@pytest.mark.parametrize('mode, counts', [('extra', '0 missing; 1 without labels'), ('replace', '1 missing; 1 without labels')])
def test_coverage_rejects_unlabeled_predictions_even_at_equal_row_count(mode, counts):
    labels = [old_label('audit')]
    prediction = dict(arxiv_id=PID, citation_key='cite', partition='train', groundtruth_arxiv_id=None)
    extra = dict(prediction, citation_key='unlabeled')
    rows = [prediction, extra] if mode == 'extra' else [extra]
    with pytest.raises(ValueError, match=counts):
        validate_prediction_coverage(rows, labels, {PID: 'train'})


def test_build_uses_staged_review_ledger_when_original_changes(tmp_path, monkeypatch):
    locked = tmp_path / 'locked'
    locked.mkdir()
    for name in run_m3_export_v3.SELECTION_FILES:
        (locked / name).touch()
    published = tmp_path / 'published.zip'
    published.touch()
    (tmp_path / 'published-manifest.json').touch()
    reviews = tmp_path / 'reviews.jsonl'
    corrections = tmp_path / 'corrections.jsonl'
    for path in (reviews, corrections):
        path.write_text('original\n', encoding='utf-8')
    empty = tmp_path / 'empty.jsonl'
    empty.touch()
    out = tmp_path / 'out'
    args = SimpleNamespace(locked=locked, source=tmp_path, published=published, source_reviews=reviews,
                           historical_reviews=empty, trace=empty, reference_corrections=corrections,
                           archive_reviews=None, review_queue=None, source_evidence=[], m2_bibtex=[],
                           manual_labels=[], output=out)

    def build(source, root, archive_name, manual_labels, queue):
        for path in (reviews, corrections):
            path.write_text('changed\n', encoding='utf-8')
        for name in ('source_reviews.jsonl', 'reference_corrections.jsonl'):
            assert (root / 'review_inputs' / name).read_text(encoding='utf-8') == 'original\n'

    def verify(root):
        assert (root / 'review_inputs' / 'reference_corrections.jsonl').read_text(encoding='utf-8') == 'original\n'

    monkeypatch.setattr(run_m3_export_v3, '_build_staged_package', build)
    monkeypatch.setattr(run_m3_export_v3, 'verify_package', verify)
    run_m3_export_v3.build_package(args)
    assert (out / 'review_inputs' / 'source_reviews.jsonl').read_text(encoding='utf-8') == 'original\n'


def test_coverage_rejects_duplicate_prediction_or_label_keys():
    row_a = {'arxiv_id': '2601.00001', 'citation_key': 'k1', 'partition': 'train', 'groundtruth_arxiv_id': None}
    row_b = {'arxiv_id': '2601.00001', 'citation_key': 'k2', 'partition': 'train', 'groundtruth_arxiv_id': None}
    partitions = {'2601.00001': 'train'}
    with pytest.raises(ValueError, match='Duplicate citation key'):
        validate_prediction_coverage([row_a, dict(row_a)], [row_a, row_b], partitions)
    with pytest.raises(ValueError, match='Duplicate citation key'):
        validate_prediction_coverage([row_a, row_b], [row_a, dict(row_a)], partitions)


def test_pending_reviews_fallback_evidence_for_train_removed_match_and_heldout_null():
    row = entry('removed')
    entries = {(PID, 'removed'): row, (PID, 'queued'): entry('queued'), ('2606.10002', 'val_cite'): entry('val_cite', arxiv_id='2606.10002')}
    partitions = {PID: 'train', '2606.10002': 'valid'}
    queue = {(PID, 'queued'): {'reason': 'source_identity_missing'}}
    removed_label = dict(
        arxiv_id=PID, citation_key='removed', status='PENDING', groundtruth_arxiv_id=None,
        evidence=json.dumps({'rule': 'review_removed_match', 'published_rule': 'exact_title_and_author',
                             'runner_evidence': {'rule': 'no_match'}}),
    )
    queued_label = dict(arxiv_id=PID, citation_key='queued', status='PENDING', groundtruth_arxiv_id=None,
                        evidence=json.dumps({'rule': 'review_weak_no_match'}))
    valid_label = dict(arxiv_id='2606.10002', citation_key='val_cite', status='PENDING', groundtruth_arxiv_id=None,
                       evidence=json.dumps({'rule': 'review_weak_no_match'}))

    fallback = run_m3_export_v3._pending_evidence(removed_label, entries, partitions, queue)
    assert fallback['reason'] == 'review_removed_match'
    assert fallback['published_rule'] == 'exact_title_and_author'
    assert fallback['title'] == row['title']
    assert fallback['authors'] == row['authors']
    assert fallback['candidate_evidence']['rule'] == 'review_removed_match'
    assert run_m3_export_v3._pending_evidence(queued_label, entries, partitions, queue) == queue[(PID, 'queued')]
    assert run_m3_export_v3._pending_evidence(valid_label, entries, partitions, queue) is None
    assert run_m3_export_v3._pending_evidence(removed_label, entries, partitions, {}) is None


def test_real_package_when_supplied():
    path = os.environ.get('M3_V3_REVIEW_PACKAGE')
    if not path:
        pytest.skip('Set M3_V3_REVIEW_PACKAGE to the built review package')
    manifest = verify_package(Path(path))
    assert manifest['status'] == 'REVIEW_REQUIRED'
    assert not manifest['final_acceptance']
    assert manifest['label_rows'] == manifest['tables']['predictions']['rows'] == 90400
    assert sum(manifest['disputed_groups']['cited_id_outside_pool'].values()) == 2984
    assert sum(manifest['disputed_groups']['unresolved_citation_no_candidate_in_pool'].values()) == 4204
