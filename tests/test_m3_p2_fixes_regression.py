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
from pathlib import Path
from zipfile import ZipFile
import pytest

from src.matching.contracts import MatcherConfig
from src.matching.inputs import compute_content_sha256
from src.matching.labelling import label_publication_entries, suggest_label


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


def test_issue2_audit_cross_reference_and_regressions():
    """Lỗi 2: Audit đối chiếu toàn bộ khóa đã review trên artifact phát hành.
    - 2602.02612 / Sou17: Audit MATCH -> 1610.06873 phải được áp dụng dù rule ra NO_MATCH.
    - 2606.18112 / astranavworld: Phải giữ PENDING (không ép MATCH).
    - Toàn bộ 104 khóa audit phải khớp với quyết định audit đã được chấp nhận.
    - Kiểm tra 2 file so sánh trước và sau review.
    """
    audit_file = Path('data-M3/handoff/khanh-20261121/audit-104/reviews.jsonl')
    assert audit_file.exists()
    audit_reviews = {}
    for line in audit_file.read_text(encoding='utf-8').splitlines():
        if line.strip():
            r = json.loads(line)
            audit_reviews[(r['arxiv_id'], r['citation_key'])] = r
    assert len(audit_reviews) == 104

    # Đọc final labels v2.1
    final_zip = Path('data-M3/handoff/khanh-20261121/final-v2.1/automatic-v2.1-final.zip')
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
    before_file = Path('data-M3/handoff/khanh-20261121/adjudication_rule_before_review.jsonl')
    after_file = Path('data-M3/handoff/khanh-20261121/adjudication_final_after_review.jsonl')
    assert before_file.exists()
    assert after_file.exists()
    before_rows = [json.loads(l) for l in before_file.read_text('utf-8').splitlines() if l.strip()]
    after_rows = [json.loads(l) for l in after_file.read_text('utf-8').splitlines() if l.strip()]
    assert len(before_rows) == len(after_rows)
    assert len(before_rows) >= 104

    # 5. Kiểm tra file mẫu audit độc lập có seed
    sample_file = Path('data-M3/handoff/khanh-20261121/seeded_train_sample_audit.json')
    assert sample_file.exists()
    sample_data = json.loads(sample_file.read_bytes())
    assert len(sample_data) > 0


def test_issue1_no_default_nomatch_for_unobserved_signals():
    """Lỗi 1: Không ép PENDING thành NO_MATCH trên unobserved signal;
    không bịa tên reviewer; giữ PENDING cho các ca thiếu metadata hoặc xung đột.
    """
    final_zip = Path('data-M3/handoff/khanh-20261121/final-v2.1/automatic-v2.1-final.zip')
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
    blockers_file = Path('data-M3/handoff/khanh-20261121/final-v2.1/blockers.json')
    assert blockers_file.exists()
    blockers_data = json.loads(blockers_file.read_bytes())
    assert blockers_data['total_pending_citations'] == 1198
    assert blockers_data['publications_with_pending'] == 278


def test_issue4_freeze_status_not_faked_and_hashes_locked():
    """Lỗi 4: File freeze không được gán giả 'FROZEN' hay duyệt giả khi chưa ký;
    khóa đầy đủ SHA-256 mã nguồn, cấu hình, runner và audit reviews.
    Runner release phải từ chối ngay khi hash bị sai lệch.
    """
    # Use the latest active freeze file (v2.2 if present, otherwise v2.1)
    freeze_path = Path('data-M3/handoff/khanh-20261121/rule_freeze_v2.2.json')
    if not freeze_path.exists():
        freeze_path = Path('data-M3/handoff/khanh-20261121/rule_freeze_v2.1.json')
    assert freeze_path.exists()
    freeze = json.loads(freeze_path.read_bytes())

    # Trạng thái trung thực, không hardcode "FROZEN"
    assert freeze['status'] == 'AWAITING_APPROVAL'
    assert freeze['approved_on'] is None
    assert freeze['khang_approval_source'] is None
    assert freeze['khanh_approval_commit'] is None

    # Khóa SHA-256 mã nguồn
    repo = Path(__file__).resolve().parents[1]
    for name, digest in freeze['code_sha256'].items():
        p = repo / 'src/matching' / name
        assert p.exists()
        assert compute_content_sha256(p) == digest, f"Code hash mismatch for {name}"

    # Khóa runner và config
    assert compute_content_sha256(repo / 'scripts/prepare_m3_train_rule_review.py') == freeze['train_runner_sha256']
    audit_file = Path('data-M3/handoff/khanh-20261121/audit-104/reviews.jsonl')
    assert compute_content_sha256(audit_file) == freeze['audit_reviews_sha256']

    # Kiểm tra release runner từ chối khi hash bị sửa đổi
    from scripts.release_m3_frozen_labels import verify_source
    tampered_bytes = b"print('tampered code')\n"
    tampered_sha = hashlib.sha256(tampered_bytes).hexdigest()
    with pytest.raises(ValueError, match="Frozen source mismatch"):
        verify_source(repo / 'src/matching/cleaning.py', tampered_sha)
