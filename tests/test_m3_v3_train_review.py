import json

import pytest

from scripts.review_m3_v3_train import _keep_unresolved, _reviewed_label


@pytest.mark.parametrize('published_status, published_rule, runner_status, trace_reason, expected', [
    ('NO_MATCH', 'unresolved_citation_no_candidate_in_pool', 'NO_MATCH', None, 'review_weak_no_match'),
    ('NO_MATCH', 'non_arxiv_reference', 'MATCH', None, 'arxiv_id'),
    ('MATCH', 'arxiv_id', 'NO_MATCH', None, 'review_removed_match'),
    ('MATCH', 'arxiv_id', 'MATCH', 'cited_id_disagrees_with_text', 'review_citation_conflict'),
])
def test_unresolved_train_cases(published_status, published_rule, runner_status, trace_reason, expected):
    published = {'status': published_status, 'rule_version': 'khanh-cascade-m3-v3'}
    target = '2507.22494' if runner_status == 'MATCH' else None
    label = {'status': runner_status, 'groundtruth_arxiv_id': target, 'evidence': '{"rule":"arxiv_id"}'}

    result = _keep_unresolved(label, published, published_rule, {'reason': trace_reason})

    assert json.loads(result['evidence'])['rule'] == expected
    assert result['status'] == ('PENDING' if expected.startswith('review_') else runner_status)
    assert result['groundtruth_arxiv_id'] == (target if result['status'] == 'MATCH' else None)


def test_legacy_no_candidate_reason_is_not_the_v3_weak_branch():
    label = {'status': 'NO_MATCH', 'groundtruth_arxiv_id': None, 'evidence': '{"rule":"no_candidate_passed"}'}
    published = {'status': 'NO_MATCH', 'rule_version': 'khanh-cascade-m3-v1'}

    assert _keep_unresolved(label, published, 'no_candidate_passed', {}) == label


def test_review_carries_source_evidence_and_runner_reason():
    label = {'arxiv_id': '2606.18112', 'citation_key': 'astranavworld', 'status': 'PENDING',
             'groundtruth_arxiv_id': None, 'evidence': '{"rule":"cited_id_disagrees_with_text"}'}
    decision = {'status': 'MATCH', 'groundtruth_arxiv_id': '2512.21714',
                'reviewer': 'Source reviewer', 'evidence': 'Matching benchmark table row.'}

    result = _reviewed_label(label, decision)

    assert result['status'] == 'MATCH'
    assert result['groundtruth_arxiv_id'] == '2512.21714'
    assert json.loads(result['evidence']) == {
        'rule': 'citation_review', 'finding': decision['evidence'],
        'runner_evidence': {'rule': 'cited_id_disagrees_with_text'},
    }
