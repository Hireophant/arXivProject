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
    pkg = Path(path)
    manifest = verify_package(pkg)
    pending_count = manifest['automatic_status'].get('PENDING', 0)
    expected_status = 'REVIEW_REQUIRED' if pending_count else 'AWAITING_APPROVAL'
    assert manifest['status'] == expected_status
    assert not manifest['final_acceptance']
    assert manifest['label_rows'] == manifest['tables']['predictions']['rows'] == 90400
    assert sum(manifest['disputed_groups']['cited_id_outside_pool'].values()) == 2984
    assert sum(manifest['disputed_groups']['unresolved_citation_no_candidate_in_pool'].values()) == 4204
    if pending_count == 0:
        preflight = run_m3_export_v3.freeze_preflight(pkg)
        assert preflight['status'] == 'AWAITING_APPROVAL'
        assert preflight['blockers'] == {}
        assert 'final_arbitration_policy' in manifest
        assert 'heldout_protocol' in manifest
        pending_lines = [line for line in (pkg / 'pending_reviews.jsonl').read_text('utf-8').splitlines() if line.strip()]
        assert pending_lines == []


def test_final_arbitration_compact_formula_and_extended_arxiv_id():
    row_formula = entry(
        key='fu2009',
        title='Hexagonal warping effects in surface states of the topological insulator Bi_2Te_3',
        authors=['Liang Fu'],
    )
    ref_formula = reference(
        '0908.1418',
        'Hexagonal warping effects in surface states of the topological insulator Bi2Te3',
        'L. Fu',
    )
    row_doi = entry(
        key='rehan2025',
        title=None,
        authors=[],
        journal='Preprint https://doi.org/10.48550/arXiv.2501.10575',
    )
    ref_doi = reference('2501.10575', 'Second-order optimization in transformers', 'A. Rehan')
    published = {
        (PID, 'fu2009'): old_label('no_candidate_passed', key='fu2009'),
        (PID, 'rehan2025'): old_label('no_candidate_passed', key='rehan2025'),
    }
    labels, _ = adjudicate_publication(
        PID, [row_formula, row_doi], [ref_formula, ref_doi], published, {}, {}, 'READY',
        final_arbitration=True,
    )
    by_key = {row['citation_key']: row for row in labels}
    assert by_key['fu2009']['status'] == 'MATCH'
    assert by_key['fu2009']['groundtruth_arxiv_id'] == '0908.1418'
    assert json.loads(by_key['fu2009']['evidence'])['rule'] == 'compact_exact_and_author'
    assert by_key['rehan2025']['status'] == 'MATCH'
    assert by_key['rehan2025']['groundtruth_arxiv_id'] == '2501.10575'
    assert json.loads(by_key['rehan2025']['evidence'])['rule'] in ('arxiv_id', 'extended_arxiv_id')


def test_final_arbitration_guards_reject_comment_vol_year_and_homonyms():
    row_reply = entry(key='reply', title='Reply to comment on spin transport in graphene', authors=['D. Xiao'])
    ref_main = reference('0501.00001', 'Spin transport in graphene', 'D. Xiao')
    ref_main['ref_submission_date'] = '2005-01-01'

    row_vol = entry(key='vol', title='Quantum field theory foundations Vol. 1', authors=['A. Author'])
    ref_vol = reference('0501.00002', 'Quantum field theory foundations Vol. 4', 'A. Author')

    row_year = entry(key='yr', title='Genasis mathematics library for astrophysics', authors=['C. Cardall'], year=2023)
    ref_year = dict(
        reference('1701.00001', 'Genasis mathematics framework for computational astrophysics', 'C. Cardall'),
        ref_submission_date='2017-01-01',
    )

    row_homonym = entry(key='hom', title='Quantum phase transitions in lattice systems', authors=['S. Sachdev'])
    ref_homonym = reference('1501.00001', 'Quantum phase transitions in lattice systems', 'G. Hopper')

    rows = [row_reply, row_vol, row_year, row_homonym]
    refs = [ref_main, ref_vol, ref_year, ref_homonym]
    published = {(PID, r['citation_key']): old_label('no_candidate_passed', key=r['citation_key']) for r in rows}
    labels, _ = adjudicate_publication(PID, rows, refs, published, {}, {}, 'READY', final_arbitration=True)
    for row in labels:
        assert row['status'] == 'NO_MATCH'
        assert row['groundtruth_arxiv_id'] is None
        assert row['reviewer'] is None
    by_key = {row['citation_key']: row for row in labels}
    assert json.loads(by_key['hom']['evidence'])['rule'] == 'local_pool_exclusion_disjoint_authors'


def test_final_arbitration_resolves_missing_metadata_with_provenance():
    row = entry(key='cite', title=None, authors=[])
    refs = [reference('2502.00001', 'Quantum optical methods', 'Grace Hopper')]
    published = {(PID, 'cite'): old_label('unresolved_citation_no_candidate_in_pool', key='cite')}
    labels, checks = adjudicate_publication(PID, [row], refs, published, {}, {}, 'READY', final_arbitration=True)
    assert labels[0]['status'] == checks[0]['status'] == 'NO_MATCH'
    assert labels[0]['groundtruth_arxiv_id'] is None
    assert labels[0]['reviewer'] is None
    assert labels[0]['label_source'] == 'automatic'
    ev = json.loads(labels[0]['evidence'])
    assert ev['rule'] == 'final_arbitration_unresolved_no_match'
    assert ev['prior_status'] == 'PENDING'
    assert ev['prior_evidence']['rule'] == 'entry_missing_metadata'


def test_build_m2_bibtex_accepts_flat_and_nested_filenames(tmp_path, monkeypatch):
    locked = tmp_path / 'locked'
    locked.mkdir()
    for name in run_m3_export_v3.SELECTION_FILES:
        (locked / name).touch()
    published = tmp_path / 'published.zip'
    published.touch()
    (tmp_path / 'published-manifest.json').touch()
    empty = tmp_path / 'empty.jsonl'
    empty.touch()
    flat1 = tmp_path / '2602.00001.jsonl'
    flat2 = tmp_path / '2602.00002.jsonl'
    nested_dir = tmp_path / '2602.00003'
    nested_dir.mkdir()
    nested = nested_dir / 'bibtex.jsonl'
    for p in (flat1, flat2, nested):
        p.write_text('{}\n', encoding='utf-8')
    out = tmp_path / 'out'
    args = SimpleNamespace(
        locked=locked, source=tmp_path, published=published, source_reviews=empty,
        historical_reviews=empty, trace=empty, reference_corrections=None,
        archive_reviews=None, review_queue=None, source_evidence=[],
        m2_bibtex=[flat1, flat2, nested], manual_labels=[], output=out,
    )
    monkeypatch.setattr(run_m3_export_v3, '_build_staged_package', lambda *a, **kw: None)
    monkeypatch.setattr(run_m3_export_v3, 'verify_package', lambda root: None)
    run_m3_export_v3.build_package(args)
    assert (out / 'm2_overlays' / '2602.00001.jsonl').is_file()
    assert (out / 'm2_overlays' / '2602.00002.jsonl').is_file()
    assert (out / 'm2_overlays' / '2602.00003.jsonl').is_file()


def test_verify_package_status_contract_rejects_inconsistent_status(tmp_path):
    staging = tmp_path / 'staging_manifest.json'
    staging.write_text(json.dumps({
        'status': 'AWAITING_APPROVAL',
        'final_acceptance': False,
        'prediction_scope': 'combined_label_keys',
        'automatic_status': {'MATCH': 1, 'NO_MATCH': 0, 'PENDING': 1},
    }), encoding='utf-8')
    with pytest.raises(ValueError, match='outside the v3 review protocol'):
        verify_package(tmp_path)
