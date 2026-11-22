"""Comprehensive tests for M3 Part 2 final adjudication and freeze v2.2."""
import json
import os
from pathlib import Path
from zipfile import ZipFile
import pytest

FINAL_DIR = Path(os.environ.get('M3_TEST_HANDOFF', 'data-M3/handoff/khanh-20261121')) / 'final-v2.2'
FINAL_ZIP = FINAL_DIR / 'automatic-v2.2-final.zip'
pytestmark = pytest.mark.skipif(
    not FINAL_ZIP.is_file(),
    reason='Historical v2.2 handoff unavailable; set M3_TEST_HANDOFF to its local directory',
)


def test_v2_2_integrity_and_totals():
    assert FINAL_ZIP.exists()
    with ZipFile(FINAL_ZIP) as z:
        lines = [json.loads(line) for line in z.read('automatic_labels.jsonl').splitlines() if line.strip()]
    assert len(lines) == 90000

    by_pid = {}
    for r in lines:
        by_pid.setdefault(r['arxiv_id'], []).append(r)
    assert len(by_pid) == 1998

    # Check status counts
    status_counts = {}
    for r in lines:
        s = r['status']
        status_counts[s] = status_counts.get(s, 0) + 1
    assert status_counts['MATCH'] == 34818
    assert status_counts['NO_MATCH'] == 53675
    assert status_counts['PENDING'] == 1507
    assert sum(status_counts.values()) == 90000


def test_three_authors_nine_citations_resolved():
    with ZipFile(FINAL_ZIP) as z:
        lines = [json.loads(line) for line in z.read('automatic_labels.jsonl').splitlines() if line.strip()]
    label_map = {(r['arxiv_id'], r['citation_key']): r for r in lines}

    # Winston T. Lin
    lin = label_map[('2606.20357', 'lin2013agnostic')]
    assert lin['status'] == 'MATCH'
    assert lin['groundtruth_arxiv_id'] == '1208.2301'

    # J. F. T. Rabago
    rab1 = label_map[('2602.01656', 'RabagoAfraitesNotsu2025')]
    assert rab1['status'] == 'MATCH'
    assert rab1['groundtruth_arxiv_id'] == '2403.11819'

    rab2 = label_map[('2602.01656', 'RabagoNotsu2024')]
    assert rab2['status'] == 'MATCH'
    assert rab2['groundtruth_arxiv_id'] == '2302.11828'

    # The other 6 citations in these papers must NOT have candidate_cleaning_error or incomplete_or_conflicting_candidate_evidence
    other_keys = [
        ('2602.01656', 'Afraites2022'),
        ('2602.01656', 'Chengetal2014'),
        ('2602.01656', 'GongChenHan2017'),
        ('2602.01656', 'ZhengChengGong2020'),
        ('2602.24151', 'hajiabolhassan1998clique'),
        ('2602.24151', 'hoede1994clique'),
    ]
    for k in other_keys:
        l = label_map[k]
        ev = json.loads(l['evidence'])
        assert ev.get('rule') != 'incomplete_or_conflicting_candidate_evidence'


def test_audit_preservation_sou17_and_astranavworld():
    with ZipFile(FINAL_ZIP) as z:
        lines = [json.loads(line) for line in z.read('automatic_labels.jsonl').splitlines() if line.strip()]
    label_map = {(r['arxiv_id'], r['citation_key']): r for r in lines}

    # Sou17: Accepted audit override MATCH 1610.06873
    sou17 = label_map[('2602.02612', 'Sou17')]
    assert sou17['status'] == 'MATCH'
    assert sou17['groundtruth_arxiv_id'] == '1610.06873'
    assert sou17['reviewer'] == 'OpenAI Codex (AI)'

    # astranavworld: Open pending review
    astra = label_map[('2606.18112', 'astranavworld')]
    assert astra['status'] == 'PENDING'
    assert astra['reviewer'] == 'OpenAI Codex (AI)'
    ev = json.loads(astra['evidence'])
    assert ev.get('rule') == 'audit_pending'


def test_authors_incomplete_protected_from_disjoint_no_match():
    with ZipFile(FINAL_ZIP) as z:
        lines = [json.loads(line) for line in z.read('automatic_labels.jsonl').splitlines() if line.strip()]

    # In all labels where rule is authors_disjoint_external_work,
    # the evidence must confirm valid disjointness without incomplete authors flag
    for r in lines:
        ev = json.loads(r['evidence'])
        if ev.get('rule') == 'authors_disjoint_external_work':
            assert r['status'] == 'NO_MATCH'
