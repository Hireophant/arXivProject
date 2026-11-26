"""Regression tests for Milestone 3 Part 2 fixes:
1. Issue 1: No default forcing of PENDING to NO_MATCH on unobserved signals;
   no fabricated reviewers; genuine unobserved cases kept as PENDING with blockers.
2. Issue 2: Audit cross-referencing on ALL keys (Sou17 MATCH, astranavworld PENDING,
   comparison tables exported, seeded train sample audit).
3. Issue 3: Pool candidate error fix (candidate error does not become verified_empty_pool).
4. Issue 4: Honest freeze status (AWAITING_APPROVAL), strict cryptographic hash locking,
   held-out transparency.
"""
import hashlib
import json
import os
from pathlib import Path
from zipfile import ZipFile
import pytest

from src.matching.contracts import MatcherConfig
from src.matching.inputs import compute_content_sha256
from src.matching.labelling import label_publication_entries, suggest_label

HANDOFF = Path(os.environ.get('M3_TEST_HANDOFF', 'data-M3/handoff/khanh-20261121'))
REQUIRES_V21 = pytest.mark.skipif(
    not (HANDOFF / 'final-v2.1/automatic-v2.1-final.zip').is_file(),
    reason='Historical v2.1 handoff unavailable; set M3_TEST_HANDOFF to its local directory',
)


def test_issue3_pool_with_candidate_error_not_verified_empty():
    """Lỗi 3: Candidate có lỗi cleaner không được làm citation thành verified_empty_pool NO_MATCH."""
    config = MatcherConfig(
        rule_version='khanh-cascade-m3-v2',
        title_threshold=0.9,
        year_policy='ignore',
        no_match_policy='automatic',
    )
    entry = {
        'arxiv_id': '2601.00001',
        'citation_key': 'key1',
        'entry_type': 'article',
        'title': 'Quantum Computing Advances',
        'authors': ['Alice Smith', 'Bob Jones'],
        'year': 2024,
        'doi': None,
        'journal': None,
        'url': None,
    }
    # Candidate có invalid arxiv id làm cleaner raise ValueError
    bad_ref = {
        'arxiv_id': '2601.00001',
        'ref_arxiv_id': 'invalid_id_format!',
        'ref_title': 'Quantum Computing Advances',
        'ref_authors': ['Alice Smith', 'Bob Jones'],
        'ref_submission_date': '2024-01-01',
        'ref_s2_id': None,
    }
    diags = []
    labels, diags = label_publication_entries('2601.00001', [entry], [bad_ref], config, diagnostics=diags)
    assert len(labels) == 1
    lbl = labels[0]
    # Lỗi 3 cũ trả: NO_MATCH with rule: verified_empty_pool
    # Hành vi đúng: Không được coi là verified_empty_pool, phải ghi nhận candidate error và giữ PENDING
    assert lbl['status'] == 'PENDING'
    ev = json.loads(lbl['evidence'])
    assert 'candidate_cleaning_error' in ev.get('rule', '') or 'unreadable_candidates' in ev


@pytest.mark.parametrize('rival_title, expected', [
    ('Quantum Computing Advances', 'PENDING'),
    ('Maritime Trade Routes', 'MATCH'),
])
def test_match_checks_unreadable_rival(rival_title, expected):
    config = MatcherConfig('khanh-cascade-m3-v2', 0.9, 'ignore', 'automatic')
    entry = dict(arxiv_id='2601.00001', citation_key='key1', entry_type='article',
                 title='Quantum Computing Advances', authors=['Alice Smith'],
                 year=None, doi=None, journal=None, url=None)
    candidate = dict(arxiv_id=entry['arxiv_id'], ref_arxiv_id='2501.00001',
                     ref_title=entry['title'], ref_authors=entry['authors'],
                     ref_submission_date=None, ref_s2_id=None)
    rival = dict(candidate, ref_arxiv_id='2501.00002', ref_title=rival_title,
                 unexpected_field=True)
    labels, _ = label_publication_entries(entry['arxiv_id'], [entry], [candidate, rival], config)
    assert labels[0]['status'] == expected
    if expected == 'PENDING':
        assert json.loads(labels[0]['evidence'])['rule'] == 'candidate_cleaning_error'


@pytest.mark.parametrize('freeze', [
    {'status': 'AWAITING_APPROVAL'},
    {'status': 'FROZEN', 'approved_on': '2026-11-22'},
])
def test_release_rejects_unapproved_freeze_before_reading_heldout(tmp_path, freeze):
    from scripts.release_m3_frozen_labels import release

    (tmp_path / 'rule_freeze_v1.json').write_text(json.dumps(freeze), encoding='utf-8')
    output = tmp_path / 'output'
    with pytest.raises(ValueError, match='jointly approved freeze'):
        release(tmp_path, tmp_path / 'unused-selection', tmp_path / 'unused-source', output)
    assert not output.exists()


def test_prepare_freeze_does_not_invoke_heldout_release(tmp_path, monkeypatch):
    from scripts import adjudicate_and_freeze_v2 as adjudication
    from scripts import release_m3_frozen_labels as release

    locked, source, train, handoff = (tmp_path / name for name in ('locked', 'source', 'train', 'handoff'))
    for folder in (locked, source / 'corpus', train, handoff):
        folder.mkdir(parents=True, exist_ok=True)
    (locked / 'selection_manifest.json').write_text(
        json.dumps({'selection_hash': 'selection', 'metadata': {'snapshot_id': 'snapshot'}}),
        encoding='utf-8',
    )
    (source / 'corpus/manifest.json').write_text('{}', encoding='utf-8')
    for filename in ('train_suggestions.jsonl', 'pending_train.jsonl', 'cleaning_diagnostics.jsonl', 'rule_config.json'):
        (train / filename).write_text('', encoding='utf-8')
    monkeypatch.setattr(adjudication, 'load_selection', lambda _: ([], []))
    monkeypatch.setattr(release, 'release', lambda **_: pytest.fail('Held-out release called without approval'))

    adjudication.execute(locked, source, train, handoff, version_name='test')
    candidate = json.loads((handoff / 'rule_freeze_test.json').read_bytes())
    assert candidate['status'] == 'AWAITING_APPROVAL'
    assert not (handoff / 'frozen-test').exists()


@REQUIRES_V21
def test_issue2_audit_cross_reference_and_regressions():
    """Lỗi 2: Audit đối chiếu toàn bộ khóa đã review trên artifact phát hành.
    - 2602.02612 / Sou17: Audit MATCH -> 1610.06873 phải được áp dụng dù rule ra NO_MATCH.
    - 2606.18112 / astranavworld: Phải giữ PENDING (không ép MATCH).
    - Toàn bộ 104 khóa audit phải khớp với quyết định audit đã được chấp nhận.
    - Kiểm tra 2 file so sánh trước và sau review.
    """
    audit_file = HANDOFF / 'audit-104/reviews.jsonl'
    assert audit_file.exists()
    audit_reviews = {}
    for line in audit_file.read_text(encoding='utf-8').splitlines():
        if line.strip():
            r = json.loads(line)
            audit_reviews[(r['arxiv_id'], r['citation_key'])] = r
    assert len(audit_reviews) == 104

    # Đọc final labels v2.1
    final_zip = HANDOFF / 'final-v2.1/automatic-v2.1-final.zip'
    assert final_zip.exists()
    with ZipFile(final_zip) as z:
        final_labels = [
            json.loads(line) for line in z.read('automatic_labels.jsonl').decode('utf-8').splitlines() if line.strip()
        ]
    label_map = {(l['arxiv_id'], l['citation_key']): l for l in final_labels}

    # 1. Regression bắt buộc 1: 2602.02612 / Sou17
    assert ('2602.02612', 'Sou17') in label_map
    sou17 = label_map[('2602.02612', 'Sou17')]
    assert sou17['status'] == 'MATCH'
    assert sou17['groundtruth_arxiv_id'] == '1610.06873'
    assert sou17['reviewer'] == 'OpenAI Codex (AI)'
    sou17_ev = json.loads(sou17['evidence'])
    assert sou17_ev['original_rule_status'] == 'NO_MATCH'

    # 2. Regression bắt buộc 2: 2606.18112 / astranavworld
    assert ('2606.18112', 'astranavworld') in label_map
    astra = label_map[('2606.18112', 'astranavworld')]
    assert astra['status'] == 'PENDING'
    assert astra['groundtruth_arxiv_id'] is None
    assert astra['reviewer'] == 'OpenAI Codex (AI)'

    # 3. Toàn bộ 104 audit keys đều phải khớp
    for k, ar in audit_reviews.items():
        assert k in label_map, f"Missing audit key {k} in final labels"
        fl = label_map[k]
        assert fl['status'] == ar['status'], f"Mismatch status on {k}: {fl['status']} vs {ar['status']}"
        assert fl['groundtruth_arxiv_id'] == ar['groundtruth_arxiv_id'], f"Mismatch groundtruth on {k}"

    # 4. Kiểm tra hai file so sánh trước và sau review
    before_file = HANDOFF / 'adjudication_rule_before_review.jsonl'
    after_file = HANDOFF / 'adjudication_final_after_review.jsonl'
    assert before_file.exists()
    assert after_file.exists()
    before_rows = [json.loads(l) for l in before_file.read_text('utf-8').splitlines() if l.strip()]
    after_rows = [json.loads(l) for l in after_file.read_text('utf-8').splitlines() if l.strip()]
    assert len(before_rows) == len(after_rows)
    assert len(before_rows) >= 104

    # 5. Kiểm tra file mẫu audit độc lập có seed
    sample_file = HANDOFF / 'seeded_train_sample_audit.json'
    assert sample_file.exists()
    sample_data = json.loads(sample_file.read_bytes())
    assert len(sample_data) > 0


@REQUIRES_V21
def test_issue1_no_default_nomatch_for_unobserved_signals():
    """Lỗi 1: Không ép PENDING thành NO_MATCH trên unobserved signal;
    không bịa tên reviewer; giữ PENDING cho các ca thiếu metadata hoặc xung đột.
    """
    final_zip = HANDOFF / 'final-v2.1/automatic-v2.1-final.zip'
    with ZipFile(final_zip) as z:
        final_labels = [
            json.loads(line) for line in z.read('automatic_labels.jsonl').decode('utf-8').splitlines() if line.strip()
        ]
    label_map = {(l['arxiv_id'], l['citation_key']): l for l in final_labels}

    # Kiểm tra ca thiếu hoàn toàn metadata (như 2606.16108 SM)
    assert ('2606.16108', 'SM') in label_map
    sm = label_map[('2606.16108', 'SM')]
    assert sm['status'] == 'PENDING'
    assert sm['reviewer'] is None  # Không được bịa reviewer!

    # Kiểm tra không có reviewer giả 'adjudication-rule-v2'
    faked_reviewers = [l for l in final_labels if l.get('reviewer') == 'adjudication-rule-v2']
    assert len(faked_reviewers) == 0, f"Found {len(faked_reviewers)} faked reviewers!"

    # Kiểm tra danh sách blockers
    blockers_file = HANDOFF / 'final-v2.1/blockers.json'
    assert blockers_file.exists()
    blockers_data = json.loads(blockers_file.read_bytes())
    assert blockers_data['total_pending_citations'] == 1198
    assert blockers_data['publications_with_pending'] == 278


@REQUIRES_V21
def test_issue4_freeze_status_not_faked_and_hashes_locked():
    """Lỗi 4: File freeze không được gán giả 'FROZEN' hay duyệt giả khi chưa ký;
    khóa đầy đủ SHA-256 mã nguồn, cấu hình, runner và audit reviews.
    Runner release phải từ chối ngay khi hash bị sai lệch.
    """
    # Use the latest active freeze file (v2.2 if present, otherwise v2.1)
    freeze_path = HANDOFF / 'rule_freeze_v2.2.json'
    if not freeze_path.exists():
        freeze_path = HANDOFF / 'rule_freeze_v2.1.json'
    assert freeze_path.exists()
    freeze = json.loads(freeze_path.read_bytes())

    # Trạng thái trung thực, không hardcode "FROZEN"
    assert freeze['status'] == 'AWAITING_APPROVAL'
    assert freeze['approved_on'] is None
    assert freeze['khang_approval_source'] is None
    assert freeze['khanh_approval_commit'] is None

    # Historical hashes describe the source revision that created this artifact.
    assert set(freeze['code_sha256']) == {'cleaning.py', 'contracts.py', 'labelling.py', 'pipeline.py'}
    for digest in (*freeze['code_sha256'].values(), freeze['train_runner_sha256'], freeze['config_sha256']):
        assert len(bytes.fromhex(digest)) == 32
    audit_file = HANDOFF / 'audit-104/reviews.jsonl'
    assert compute_content_sha256(audit_file) == freeze['audit_reviews_sha256']


def test_release_source_hash_rejects_tampering(tmp_path):
    from scripts.release_m3_frozen_labels import verify_source

    source = tmp_path / 'source.py'
    approved = b"print('approved')\n"
    digest = hashlib.sha256(approved).hexdigest()
    source.write_bytes(approved)
    verify_source(source, digest)
    source.write_bytes(b"print('tampered')\n")
    with pytest.raises(ValueError, match="Frozen source mismatch"):
        verify_source(source, digest)


def test_v3_prepare_freeze_and_release_rejects_unapproved_and_tampered(tmp_path, monkeypatch):
    from scripts import release_m3_frozen_labels as release_mod

    pkg = tmp_path / 'pkg'
    (pkg / 'review_inputs').mkdir(parents=True)
    (pkg / 'automatic_labels.jsonl').write_text('{"arxiv_id": "2601.00001"}\n', encoding='utf-8')
    (pkg / 'combined_labels.jsonl').write_text('{"arxiv_id": "2601.00001"}\n', encoding='utf-8')
    (pkg / 'review_inputs' / 'historical_reviews.jsonl').write_text('', encoding='utf-8')
    (pkg / 'staging_manifest.json').write_text(json.dumps({
        'status': 'AWAITING_APPROVAL',
        'final_arbitration_policy': {'enabled': True},
        'heldout_protocol': {'strict_blind': True},
    }), encoding='utf-8')

    monkeypatch.setattr(release_mod, 'freeze_preflight', lambda p: {
        'status': 'AWAITING_APPROVAL',
        'selection_hash': 'sel-hash',
        'source_snapshot': 'snap-id',
        'labels_sha256': compute_content_sha256(pkg / 'automatic_labels.jsonl'),
        'blockers': {},
    })

    freeze_out = tmp_path / 'rule_freeze_v3.json'
    release_mod.prepare_v3_freeze(pkg, freeze_out)
    freeze_data = json.loads(freeze_out.read_bytes())
    assert freeze_data['status'] == 'AWAITING_APPROVAL'
    assert freeze_data['approved_on'] is None
    assert freeze_data['khang_approval_source'] is None
    assert freeze_data['khanh_approval_commit'] is None
    assert set(freeze_data['code_sha256']) == set(release_mod.V3_CORE_FILES)
    assert set(freeze_data['v3_scripts_sha256']) == set(release_mod.V3_SCRIPT_FILES)

    out_dir = tmp_path / 'frozen-v3'
    with pytest.raises(ValueError, match='jointly approved freeze'):
        release_mod.release_v3(pkg, freeze_out, out_dir)
    assert not out_dir.exists()

    # Stamp approval fields, then tamper one source hash
    freeze_data.update({
        'status': 'FROZEN',
        'approved_on': '2026-11-25',
        'khang_approval_source': 'test-approval',
        'khanh_approval_commit': 'deadbeef',
    })
    freeze_data['v3_scripts_sha256']['adjudicate_v3.py'] = '0' * 64
    freeze_out.write_text(json.dumps(freeze_data), encoding='utf-8')
    with pytest.raises(ValueError, match='Frozen source mismatch'):
        release_mod.release_v3(pkg, freeze_out, out_dir)
    assert not out_dir.exists()
