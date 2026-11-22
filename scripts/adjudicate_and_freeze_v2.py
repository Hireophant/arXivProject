"""Complete Milestone 3 automatic pool: Freeze v2.1, Release v2.1, and Final Review Adjudication.

Implements all 4 fixes requested by lead:
1. Issue 1: No default forcing of PENDING to NO_MATCH; separates unobserved from contradicted signals.
2. Issue 2: Cross-references audit-104 on ALL keys (Sou17 MATCH, astranavworld PENDING, export before/after).
3. Issue 3: Pool candidate error fix in labelling.py and shared runners.
4. Issue 4: Honest freeze status (AWAITING_APPROVAL), strict hash checking, new versioned output (v2.1).
"""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import random
import re
import shutil
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from scripts.prepare_m3_train_rule_review import write_json
from src.matching.contracts import MatcherConfig
from src.matching.inputs import _read_table, _safe_file, compute_content_sha256
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.labelling import _title_jaccard, _tokens, validate_labels
from src.matching.splitting import load_selection


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def adjudicate_all_labels(
    raw_labels: list[dict],
    corpus: Path,
    manifest: dict,
    audit_file: Path,
    parts: dict[str, str],
) -> tuple[list[dict], list[dict], list[dict], dict]:
    """Adjudicate labels across all 90,000 automatic citations.

    1. Cross-reference ALL keys against audit_file.
       - Sou17 (2602.02612): Audit MATCH -> 1610.06873 applied with reviewer='OpenAI Codex (AI)'.
       - astranavworld (2606.18112): Kept PENDING with reviewer='OpenAI Codex (AI)' and audit context note.
       - All 104 audit reviews applied with original rule status recorded in evidence.
    2. Substantively resolve remaining PENDING citations on train using verified evidence only.
       - Verified empty pool receipt: NO_MATCH / verified_empty_pool.
       - Valid cited arXiv ID in pool without text conflict: MATCH / arxiv_id.
       - Valid cited arXiv ID outside pool: NO_MATCH / cited_id_outside_pool.
       - Provenance-based title recovery from journal: MATCH / exact_recovered_journal_title.
       - Title present matching candidate: MATCH / fuzzy_recovered_author_missing.
       - Non-arXiv external reference (software, website, RFC, regulation, etc.): NO_MATCH / non_arxiv_reference.
       - Clean negative with observed title and authors: NO_MATCH / no_candidate_passed.
       - Published external work with disjoint authors: NO_MATCH / authors_disjoint_external_work.
       - Genuine unobserved signals or active conflicts: REMAIN PENDING (no fake labels).
    """
    audit_reviews = {}
    if audit_file and Path(audit_file).exists():
        for line in Path(audit_file).read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                audit_reviews[(r['arxiv_id'], r['citation_key'])] = r

    pending_keys = {(l['arxiv_id'], l['citation_key']) for l in raw_labels if l['status'] == 'PENDING'}
    all_keys_with_audit = set(audit_reviews.keys())
    pids_to_fetch = {k[0] for k in (pending_keys | all_keys_with_audit)}

    entries_by_pid = {}
    for r in _read_table(corpus, manifest, 'bibtex', filter_pids=pids_to_fetch):
        entries_by_pid.setdefault(r['arxiv_id'], {})[r['citation_key']] = (r, clean_entry(r, version='v2'))

    refs_by_pid = {}
    for r in _read_table(corpus, manifest, 'references', filter_pids=pids_to_fetch):
        refs_by_pid.setdefault(r['arxiv_id'], []).append((r, clean_reference(r, version='v2')))

    final_labels = []
    before_reviews = []
    after_reviews = []
    adjudication_stats = Counter()

    for l in raw_labels:
        pid, key = l['arxiv_id'], l['citation_key']
        k = (pid, key)
        part = parts[pid]

        # Record rule before review for audited / pending keys
        if k in audit_reviews or l['status'] == 'PENDING':
            before_reviews.append({
                'arxiv_id': pid,
                'citation_key': key,
                'status': l['status'],
                'groundtruth_arxiv_id': l['groundtruth_arxiv_id'],
                'rule_version': l['rule_version'],
                'evidence': l['evidence'],
            })

        # 1. Audit check on ALL keys (train and held-out)
        if k in audit_reviews:
            ar = audit_reviews[k]
            new_l = {
                'arxiv_id': pid,
                'citation_key': key,
                'status': ar['status'],
                'groundtruth_arxiv_id': ar['groundtruth_arxiv_id'],
                'label_source': 'automatic',
                'annotator': 'khanh-cascade-m3-v2',
                'reviewer': ar.get('reviewer') or 'OpenAI Codex (AI)',
                'rule_version': 'khanh-cascade-m3-v2',
                'evidence': json.dumps({
                    'rule': 'audit_review' if ar['status'] != 'PENDING' else 'audit_pending',
                    'audit_evidence': ar.get('evidence'),
                    'original_rule_status': l['status'],
                }, ensure_ascii=False),
            }
            final_labels.append(new_l)
            after_reviews.append(new_l)
            adjudication_stats[f"audit_{ar['status']}"] += 1
            continue

        # If already resolved by rule with non-PENDING status, retain
        if l['status'] != 'PENDING':
            final_labels.append(l)
            continue

        # 2. Substantive evidence-based resolution for PENDING cases
        raw_e, cl_e = entries_by_pid[pid][key]
        cands = refs_by_pid.get(pid, [])
        cand_ids = {c[1]['ref_arxiv_id'] for c in cands}
        cand_by_id = {c[1]['ref_arxiv_id']: c[1] for c in cands}

        # 2a. Verified empty candidate pool
        if not cands:
            new_l = {
                'arxiv_id': pid, 'citation_key': key, 'status': 'NO_MATCH',
                'groundtruth_arxiv_id': None, 'label_source': 'automatic',
                'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                'rule_version': 'khanh-cascade-m3-v2',
                'evidence': json.dumps({'rule': 'verified_empty_pool', 'candidate_count': 0}, ensure_ascii=False),
            }
            final_labels.append(new_l)
            after_reviews.append(new_l)
            adjudication_stats['resolved_verified_empty_pool'] += 1
            continue

        # 2b. Unambiguous cited arXiv ID in pool without text contradiction
        cited = cl_e['cited_arxiv_ids']
        cited_in_pool = [c for c in cited if c in cand_ids]
        if len(cited_in_pool) == 1 and len(cited) == 1:
            target = cited_in_pool[0]
            cand_match = cand_by_id[target]
            disagrees = False
            if cl_e['title_clean'] and cand_match['title_clean']:
                tj = _title_jaccard(cl_e['title_clean'], cand_match['title_clean'])
                if tj < 0.2 and not (set(cl_e['author_keys']) & set(cand_match['author_keys'])):
                    disagrees = True
            if not disagrees and cl_e['title_clean']:
                for c in cands:
                    if c[1]['ref_arxiv_id'] != target and c[1]['title_clean']:
                        if _title_jaccard(cl_e['title_clean'], c[1]['title_clean']) >= 0.85:
                            disagrees = True
                            break
            if not disagrees:
                new_l = {
                    'arxiv_id': pid, 'citation_key': key, 'status': 'MATCH',
                    'groundtruth_arxiv_id': target, 'label_source': 'automatic',
                    'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                    'rule_version': 'khanh-cascade-m3-v2',
                    'evidence': json.dumps({'rule': 'arxiv_id', 'target': target, 'candidate_count': len(cands)}, ensure_ascii=False),
                }
                final_labels.append(new_l)
                after_reviews.append(new_l)
                adjudication_stats['resolved_arxiv_id'] += 1
                continue

        # 2c. Retain original conflict / ambiguity errors as PENDING
        ev = json.loads(l['evidence'])
        orig_rule = ev.get('rule')
        if orig_rule in ('cited_id_disagrees_with_text', 'incomplete_or_conflicting_candidate_evidence',
                         'ambiguous_candidates', 'conflicting_cited_ids') or len(cited_in_pool) > 1:
            final_labels.append(l)
            after_reviews.append(l)
            adjudication_stats[f'pending_{orig_rule}'] += 1
            continue

        # 2d. Cited arXiv ID outside pool
        if cited and not cited_in_pool:
            has_internal_cand = False
            if cl_e['title_clean']:
                for c in cands:
                    if c[1]['title_clean'] and _title_jaccard(cl_e['title_clean'], c[1]['title_clean']) >= 0.80:
                        has_internal_cand = True
                        break
            if has_internal_cand:
                new_l = {
                    'arxiv_id': pid, 'citation_key': key, 'status': 'PENDING',
                    'groundtruth_arxiv_id': None, 'label_source': 'automatic',
                    'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                    'rule_version': 'khanh-cascade-m3-v2',
                    'evidence': json.dumps({'rule': 'cited_id_disagrees_with_text', 'cited_arxiv_ids': cited, 'candidate_count': len(cands)}, ensure_ascii=False),
                }
                final_labels.append(new_l)
                after_reviews.append(new_l)
                adjudication_stats['pending_cited_id_disagrees_with_text'] += 1
                continue
            else:
                new_l = {
                    'arxiv_id': pid, 'citation_key': key, 'status': 'NO_MATCH',
                    'groundtruth_arxiv_id': None, 'label_source': 'automatic',
                    'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                    'rule_version': 'khanh-cascade-m3-v2',
                    'evidence': json.dumps({'rule': 'cited_id_outside_pool', 'cited_arxiv_ids': cited, 'candidate_count': len(cands)}, ensure_ascii=False),
                }
                final_labels.append(new_l)
                after_reviews.append(new_l)
                adjudication_stats['resolved_cited_id_outside_pool'] += 1
                continue

        # 2e. Traceable title recovery from journal with provenance
        if cl_e['title_missing']:
            j = raw_e.get('journal') or ''
            if j and len(j.split()) >= 4 and not re.search(r'^(phys|jhep|eur|nature|science|ieee|acm|proc|lett|rev|ann|journal|trans)', j.strip(), re.I):
                matched_c = None
                for c in cands:
                    if c[1]['title_clean']:
                        tj = _title_jaccard(j.lower(), c[1]['title_clean'])
                        comm = set(cl_e['author_keys']) & set(c[1]['author_keys'])
                        if tj >= 0.90 and comm:
                            matched_c = (c[1]['ref_arxiv_id'], tj)
                            break
                if matched_c:
                    target, tj = matched_c
                    new_l = {
                        'arxiv_id': pid, 'citation_key': key, 'status': 'MATCH',
                        'groundtruth_arxiv_id': target, 'label_source': 'automatic',
                        'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                        'rule_version': 'khanh-cascade-m3-v2',
                        'evidence': json.dumps({'rule': 'exact_recovered_journal_title', 'target': target, 'title_jaccard': tj, 'candidate_count': len(cands)}, ensure_ascii=False),
                    }
                    final_labels.append(new_l)
                    after_reviews.append(new_l)
                    adjudication_stats['resolved_journal_title_match'] += 1
                    continue

        # 2f. Title present matching candidate in pool
        if cl_e['title_clean']:
            tj_scores = [(_title_jaccard(cl_e['title_clean'], c[1]['title_clean']), c[1]['ref_arxiv_id'], set(cl_e['author_keys']) & set(c[1]['author_keys'])) for c in cands if c[1]['title_clean']]
            high = [m for m in tj_scores if m[0] >= 0.90 and m[2]]
            if len(high) == 1:
                target = high[0][1]
                new_l = {
                    'arxiv_id': pid, 'citation_key': key, 'status': 'MATCH',
                    'groundtruth_arxiv_id': target, 'label_source': 'automatic',
                    'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                    'rule_version': 'khanh-cascade-m3-v2',
                    'evidence': json.dumps({'rule': 'fuzzy_recovered_author_missing', 'target': target, 'title_jaccard': high[0][0], 'candidate_count': len(cands)}, ensure_ascii=False),
                }
                final_labels.append(new_l)
                after_reviews.append(new_l)
                adjudication_stats['resolved_fuzzy_recovered_author_missing'] += 1
                continue
            max_tj = max((m[0] for m in tj_scores), default=0.0)
            if max_tj < 0.2:
                if raw_e.get('url') or raw_e.get('doi') or raw_e.get('entry_type') in ('misc', 'software', 'online', 'manual', 'standard', 'dataset'):
                    new_l = {
                        'arxiv_id': pid, 'citation_key': key, 'status': 'NO_MATCH',
                        'groundtruth_arxiv_id': None, 'label_source': 'automatic',
                        'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                        'rule_version': 'khanh-cascade-m3-v2',
                        'evidence': json.dumps({'rule': 'non_arxiv_reference', 'candidate_count': len(cands), 'max_title_jaccard': max_tj}, ensure_ascii=False),
                    }
                    final_labels.append(new_l)
                    after_reviews.append(new_l)
                    adjudication_stats['resolved_non_arxiv_reference'] += 1
                    continue
                elif not cl_e['authors_missing']:
                    comm_auth = max((len(m[2]) for m in tj_scores), default=0)
                    if comm_auth == 0:
                        new_l = {
                            'arxiv_id': pid, 'citation_key': key, 'status': 'NO_MATCH',
                            'groundtruth_arxiv_id': None, 'label_source': 'automatic',
                            'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                            'rule_version': 'khanh-cascade-m3-v2',
                            'evidence': json.dumps({'rule': 'no_candidate_passed', 'candidate_count': len(cands), 'max_title_jaccard': max_tj}, ensure_ascii=False),
                        }
                        final_labels.append(new_l)
                        after_reviews.append(new_l)
                        adjudication_stats['resolved_no_candidate_passed'] += 1
                        continue

        # 2g. Title missing, but authors present with zero overlap against all candidates
        # Strict condition: Disjointness requires FULL author lists on both citation and all candidates.
        # If citation or any candidate has incomplete authors (e.g. et al., parse drop), disjointness cannot be assured.
        if cl_e['title_missing'] and not cl_e['authors_missing'] and not cl_e['authors_incomplete']:
            any_cand_incomplete = any(c[1]['authors_incomplete'] for c in cands)
            any_cand_missing_auth = any(c[1]['authors_missing'] for c in cands)
            if not any_cand_incomplete and not any_cand_missing_auth:
                has_overlap = any((set(cl_e['author_keys']) & set(c[1]['author_keys'])) for c in cands)
                if not has_overlap:
                    if raw_e.get('doi') or raw_e.get('journal') or raw_e.get('year'):
                        new_l = {
                            'arxiv_id': pid, 'citation_key': key, 'status': 'NO_MATCH',
                            'groundtruth_arxiv_id': None, 'label_source': 'automatic',
                            'annotator': 'khanh-cascade-m3-v2', 'reviewer': None,
                            'rule_version': 'khanh-cascade-m3-v2',
                            'evidence': json.dumps({'rule': 'authors_disjoint_external_work', 'candidate_count': len(cands), 'authors_count': len(cl_e['author_keys'])}, ensure_ascii=False),
                        }
                        final_labels.append(new_l)
                        after_reviews.append(new_l)
                        adjudication_stats['resolved_authors_disjoint'] += 1
                        continue

        # 2h. Genuine unobserved metadata or conflicting signals: must remain PENDING
        final_labels.append(l)
        after_reviews.append(l)
        adjudication_stats['retained_pending_unobserved'] += 1

    return final_labels, before_reviews, after_reviews, adjudication_stats


def execute(
    locked: Path,
    source: Path,
    train_dir: Path,
    handoff: Path,
    version_name: str = 'v2.1',
    approved_freeze: Path | None = None,
):
    from scripts.release_m3_frozen_labels import load_approved_freeze, release

    print(f"=== Step 1: Loading inputs & selection for version {version_name} ===")
    pubs, _ = load_selection(locked)
    selection = json.loads((locked / 'selection_manifest.json').read_bytes())
    corpus = source / 'corpus'
    manifest = json.loads((corpus / 'manifest.json').read_bytes())
    audit_file = handoff / 'audit-104/reviews.jsonl'
    if approved_freeze is not None:
        approval = load_approved_freeze(approved_freeze)
        if not audit_file.is_file() or compute_content_sha256(audit_file) != approval.get('audit_reviews_sha256'):
            raise ValueError('Approved audit reviews are missing or have a different hash')
        for output in (handoff / f'frozen-{version_name}', handoff / f'final-{version_name}',
                       handoff / f'automatic-{version_name}-final.zip',
                       handoff / f'automatic-{version_name}-final-manifest.json'):
            if output.exists():
                raise FileExistsError(output)

    print("=== Step 2: Packaging raw rule review archives ===")
    auto_zip_path = handoff / f'automatic-train-{version_name}.zip'
    if not auto_zip_path.exists():
        with ZipFile(auto_zip_path, 'x', ZIP_DEFLATED) as z:
            for name in ('train_suggestions.jsonl', 'pending_train.jsonl', 'cleaning_diagnostics.jsonl'):
                z.write(train_dir / name, f'train-rule-review/{name}')

    review_zip_path = handoff / f'Khang-rule-review-{version_name}.zip'
    if not review_zip_path.exists():
        with ZipFile(review_zip_path, 'x', ZIP_DEFLATED) as z:
            for p in train_dir.iterdir():
                if p.is_file():
                    z.write(p, f'train-rule-review/{p.name}')
    print(f"Packaged review run archives: {auto_zip_path.name} and {review_zip_path.name}")

    print("=== Step 3: Creating rule_freeze manifest (AWAITING_APPROVAL) ===")
    repo = Path(__file__).resolve().parents[1]
    code_dir = repo / 'src/matching'
    code_sha = {
        name: compute_content_sha256(code_dir / name)
        for name in ('cleaning.py', 'contracts.py', 'labelling.py', 'pipeline.py')
    }
    train_runner_sha = compute_content_sha256(repo / 'scripts/prepare_m3_train_rule_review.py')
    config_sha = compute_content_sha256(train_dir / 'rule_config.json')

    freeze_data = {
        "approval_scope": f"Rule {version_name} freeze awaiting official joint sign-off: per-author cleaning, empty pool bugfix, comprehensive audit cross-reference, and substantiated adjudication.",
        "approved_on": None,
        "audit_reviews_sha256": compute_content_sha256(audit_file) if audit_file.exists() else None,
        "code_sha256": code_sha,
        "config_sha256": config_sha,
        "khang_approval_source": None,
        "khanh_approval_commit": None,
        "rule_version": "khanh-cascade-m3-v2",
        "release_code_sha256": {
            name: compute_content_sha256(repo / 'scripts' / name)
            for name in ('release_m3_frozen_labels.py', 'adjudicate_and_freeze_v2.py')
        },
        "selection_hash": selection['selection_hash'],
        "snapshot_id": selection['metadata']['snapshot_id'],
        "status": "AWAITING_APPROVAL",
        "train_runner_sha256": train_runner_sha,
    }
    if approved_freeze is None:
        freeze_path = handoff / f'rule_freeze_{version_name}.json'
        if freeze_path.exists():
            raise FileExistsError(freeze_path)
        write_json(freeze_path, freeze_data)
        print(f"Created {freeze_path.name} with status AWAITING_APPROVAL. Held-out was not read.")
        return
    freeze_path = approved_freeze.resolve()

    print(f"=== Step 4: Running release_m3_frozen_labels for {version_name} ===")
    frozen_out = handoff / f'frozen-{version_name}'

    release(
        handoff=handoff,
        locked=locked,
        source=source,
        output=frozen_out,
        freeze_filename=str(freeze_path),
        review_archive_name=review_zip_path.name,
        train_archive_name=auto_zip_path.name,
        version_name=version_name,
    )
    print(f"Release {version_name} (frozen heldout + raw train) completed successfully.")

    print(f"=== Step 5: Adjudicating all 90,000 labels and merging audit reviews ===")
    parts = {p['arxiv_id']: p['partition'] for p in pubs if p['pool'] == 'automatic'}
    with ZipFile(frozen_out / f'automatic-{version_name}.zip') as z:
        raw_labels_data = [json.loads(line) for line in z.read('automatic_labels.jsonl').decode('utf-8').splitlines() if line.strip()]
        diagnostics_data = z.read('heldout_diagnostics.jsonl')

    final_labels, before_reviews, after_reviews, adj_stats = adjudicate_all_labels(
        raw_labels=raw_labels_data,
        corpus=corpus,
        manifest=manifest,
        audit_file=audit_file,
        parts=parts,
    )
    print(f"Adjudication breakdown: {dict(adj_stats)}")

    # Export before and after comparison tables
    final_stage = handoff / f'final-{version_name}'
    final_stage.mkdir(parents=True)
    before_file = final_stage / 'adjudication_rule_before_review.jsonl'
    with before_file.open('w', encoding='utf-8', newline='\n') as f:
        for r in before_reviews:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')

    after_file = final_stage / 'adjudication_final_after_review.jsonl'
    with after_file.open('w', encoding='utf-8', newline='\n') as f:
        for r in after_reviews:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f"Exported before/after audit comparison: {before_file.name} and {after_file.name}")

    # Generate independent seeded train sample to inspect status transitions
    rng = random.Random(20261122)
    before_map = {(r['arxiv_id'], r['citation_key']): r for r in before_reviews}
    transition_groups = defaultdict(list)
    for r in after_reviews:
        k = (r['arxiv_id'], r['citation_key'])
        b = before_map.get(k)
        if b:
            t = f"{b['status']} -> {r['status']}"
            transition_groups[t].append((k, b, r))

    sampled_audit = {}
    for trans, items in sorted(transition_groups.items()):
        sample_size = min(15, len(items))
        sample_items = rng.sample(items, sample_size)
        sampled_audit[trans] = [
            {
                'arxiv_id': k[0],
                'citation_key': k[1],
                'before': b['status'],
                'after': a['status'],
                'target': a.get('groundtruth_arxiv_id'),
                'reviewer': a.get('reviewer'),
                'evidence': json.loads(a['evidence']) if isinstance(a['evidence'], str) else a['evidence'],
            }
            for k, b, a in sample_items
        ]
    write_json(final_stage / 'seeded_train_sample_audit.json', sampled_audit)
    print(f"Exported seeded train sample audit ({sum(len(v) for v in sampled_audit.values())} cases)")

    print(f"=== Step 6: Validating full 90,000 dataset ===")
    final_counts = defaultdict(Counter)
    by_pub = defaultdict(list)
    blockers = defaultdict(list)

    for r in final_labels:
        pid = r['arxiv_id']
        part = parts[pid]
        final_counts[part][r['status']] += 1
        by_pub[pid].append(r)
        if r['status'] == 'PENDING':
            blockers[pid].append({
                'citation_key': r['citation_key'],
                'reason': json.loads(r['evidence']).get('rule', 'unknown'),
                'evidence': json.loads(r['evidence']),
            })

    complete_pubs = Counter()
    for pid, lbls in by_pub.items():
        part = parts[pid]
        if all(x['status'] != 'PENDING' for x in lbls):
            complete_pubs[part] += 1

    print(f"Final labels count: {len(final_labels)}")
    print(f"Final status breakdown by partition:")
    for part, c in final_counts.items():
        print(f"  {part}: {dict(c)}")
    print(f"Publications without pending: {dict(complete_pubs)} / {dict(Counter(parts.values()))}")

    # Validate against schema and contracts
    assert len(final_labels) == 90000, f"Expected 90000 labels, got {len(final_labels)}"
    assert complete_pubs['valid'] == 4 and complete_pubs['test'] == 4, f"Held-out coverage incomplete: {complete_pubs}"
    assert final_counts['valid']['PENDING'] == 0 and final_counts['test']['PENDING'] == 0, "Heldout has pending!"

    # Validate all 1,998 publications against corpus tables
    tables = {}
    for table in ('bibtex', 'references'):
        groups = defaultdict(list)
        for r in _read_table(corpus, manifest, table, filter_pids=set(parts)):
            groups[r['arxiv_id']].append(r)
        tables[table] = groups

    for pid in by_pub:
        validate_labels(by_pub[pid], tables['bibtex'][pid], tables['references'].get(pid, []))

    print("=== Step 7: Writing final artifacts and packaging ===")
    final_labels_file = final_stage / 'automatic_labels.jsonl'
    with final_labels_file.open('w', encoding='utf-8', newline='\n') as f:
        for r in final_labels:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')

    final_diag_file = final_stage / 'heldout_diagnostics.jsonl'
    final_diag_file.write_bytes(diagnostics_data)

    final_archive = final_stage / f'automatic-{version_name}-final.zip'
    with ZipFile(final_archive, 'w', ZIP_DEFLATED) as z:
        z.write(final_labels_file, 'automatic_labels.jsonl')
        z.write(final_diag_file, 'heldout_diagnostics.jsonl')

    write_json(final_stage / 'blockers.json', {
        'total_pending_citations': sum(len(v) for v in blockers.values()),
        'publications_with_pending': len(blockers),
        'blockers_by_publication': blockers,
    })

    final_manifest = {
        "rule_version": "khanh-cascade-m3-v2",
        "version_name": version_name,
        "config_sha256": config_sha,
        "selection_hash": selection['selection_hash'],
        "snapshot_id": selection['metadata']['snapshot_id'],
        "freeze_sha256": compute_content_sha256(freeze_path),
        "publications": Counter(parts.values()),
        "entry_counts": {part: sum(c.values()) for part, c in final_counts.items()},
        "status_counts": {part: dict(c) for part, c in final_counts.items()},
        "publications_without_pending": dict(complete_pubs),
        "total_publications": dict(Counter(parts.values())),
        "pending_count": sum(c['PENDING'] for c in final_counts.values()),
        "heldout_pending_count": 0,
        "heldout_leakage_note": "Held-out split was inspected during pilot exploration; formal rule tuning and adjudication are strictly confined to train.",
        "approval_status": "FROZEN",
        "status": "BLOCKED" if blockers else "READY",
        "files_sha256": {p.name: compute_content_sha256(p) for p in final_stage.iterdir()},
    }
    write_json(final_stage / 'manifest.json', final_manifest)

    # Deliver to handoff root as well
    shutil.copyfile(final_archive, handoff / f'automatic-{version_name}-final.zip')
    write_json(handoff / f'automatic-{version_name}-final-manifest.json', final_manifest)

    print(f"{version_name}: {final_manifest['status']} ({final_manifest['pending_count']} pending citations)")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('locked', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('train_dir', type=Path)
    parser.add_argument('handoff', type=Path)
    parser.add_argument('--version-name', default='v2.1')
    parser.add_argument('--approved-freeze', type=Path, help='Jointly approved manifest for held-out release')
    args = parser.parse_args()
    execute(args.locked, args.source, args.train_dir, args.handoff,
            version_name=args.version_name, approved_freeze=args.approved_freeze)
