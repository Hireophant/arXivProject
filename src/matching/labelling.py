"""Khánh's label validator and experimental ID -> exact -> fuzzy cascade.

Policy confirmed by Khánh on 2026-11-15. Suggestions are automatic labels, not
verified manual ground truth; caller must provide a complete, M1-ready pool.
"""
from __future__ import annotations

from collections.abc import Sequence
from collections import Counter
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import random
import re
import tempfile

from .cleaning import (
    _author_fallback_tokens,
    _compact_from_folded,
    _first_author_surname,
    _first_author_surname_folded,
    _fold_text,
    _parse_ref_year_int,
    _parse_year_int,
    _text,
)
from .contracts import (
    CleanEntry, CleanReference, EntryRow, LabelRow, MatcherConfig,
    ReferenceRow, validate_records,
)
from .features import normalized_levenshtein


def _validate_table(table: str, rows: Sequence[dict], key_columns: tuple[str, ...]) -> None:
    seen = set()
    for row in rows:
        key = tuple(row.get(column) for column in key_columns) if isinstance(row, dict) else None
        try:
            validate_records(table, [row])
        except (TypeError, ValueError) as exc:
            raise ValueError(f'{table} key={key!r}: {exc}') from exc
        if key in seen:
            raise ValueError(f'{table} key={key!r}: duplicate key')
        seen.add(key)


def validate_labels(
    labels: Sequence[LabelRow],
    entries: Sequence[EntryRow],
    references: Sequence[ReferenceRow],
) -> None:
    """Validate schema, provenance and membership without changing any labels.

    Caller must check M1 readiness first. Empty candidates here cannot distinguish
    verified-empty from a missing fetch. Partial/manual selections are allowed;
    selection coverage and train/metric joins belong to the lead, not this API.
    """
    _validate_table('bibtex', entries, ('arxiv_id', 'citation_key'))
    _validate_table('references', references, ('arxiv_id', 'ref_arxiv_id'))
    _validate_table('labels', labels, ('arxiv_id', 'citation_key'))
    entry_keys = {(row['arxiv_id'], row['citation_key']) for row in entries}
    candidate_keys = {(row['arxiv_id'], row['ref_arxiv_id']) for row in references}
    for row in labels:
        key = row['arxiv_id'], row['citation_key']
        where = f'labels key={key!r}'
        if key not in entry_keys:
            raise ValueError(f'{where}: entry is outside registry')
        if row['status'] == 'MATCH' and (row['arxiv_id'], row['groundtruth_arxiv_id']) not in candidate_keys:
            raise ValueError(f'{where}: MATCH groundtruth is outside publication candidate pool')
        for field in ('annotator', 'evidence'):
            if not row[field].strip():
                raise ValueError(f'{where}: {field} must not be blank')
        for field in ('reviewer', 'rule_version'):
            if row[field] is not None and not row[field].strip():
                raise ValueError(f'{where}: {field} must be null or nonblank')
        if row['label_source'] == 'automatic' and row['rule_version'] is None:
            raise ValueError(f'{where}: automatic labels require rule_version')


def _tokens(title: str) -> set[str]:
    return set(re.findall(r'[^\W_]+', title.lower(), flags=re.UNICODE))


def _title_jaccard(left: str, right: str) -> float:
    a, b = _tokens(left), _tokens(right)
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _parts(title: str) -> set[str]:
    # Keep explicit part designators distinct, even in long near-identical titles.
    return set(re.findall(r'\bpart\s+([ivxlcdm]+|\d+)\b', title.lower()))


def _compatible_titles_v3(left: str, right: str) -> bool:
    for pat in (
        r'\bpart\s+([ivxlcdm]+|\d+)\b',
        r'\bvol(?:ume)?\.?\s*(\d+|[ivxlcdm]+)\b',
        r'\bd\s*=\s*(\d+)\b',
    ):
        lp, rp = set(re.findall(pat, left)), set(re.findall(pat, right))
        if lp and rp and lp != rp:
            return False
    for marker in (
        'reply to', 'comment on', 'erratum', 'corrigendum',
        'addendum', 'supplemental material', 'supplementary',
    ):
        if (marker in left) != (marker in right):
            return False
    return True


def _validate_clean(table: str, rows: Sequence[dict]) -> None:
    columns = ('arxiv_id', 'citation_key' if table == 'clean_entries' else 'ref_arxiv_id')
    _validate_table(table, rows, columns)
    for row in rows:
        key = tuple(row[c] for c in columns)
        if (row['author_keys'] != sorted(set(row['author_keys']))
                or row['title_missing'] != (not row['title_clean'].strip())
                or row['authors_missing'] != (not row['author_keys'])):
            raise ValueError(f'{table} key={key!r}: inconsistent clean fields or unsorted author_keys')


def suggest_label(
    entry: CleanEntry,
    candidates: Sequence[CleanReference],
    config: MatcherConfig,
) -> LabelRow:
    """Suggest one label using the confirmed experimental policy.

    Supported policies: year_policy='ignore', no_match_policy='automatic'. The
    caller supplies title_threshold explicitly (Khánh selected 0.90 for trials).
    Missing evidence, conflicting IDs/parts, or multiple plausible candidates
    remain PENDING. No numeric ambiguity margin is invented: any second candidate
    meeting exact or fuzzy conditions causes review, regardless of input order.
    """
    if not isinstance(config, MatcherConfig):
        raise ValueError('matcher config must be MatcherConfig')
    if (not isinstance(config.rule_version, str) or not config.rule_version.strip()
            or type(config.title_threshold) not in (int, float)
            or not math.isfinite(config.title_threshold) or not 0 < config.title_threshold <= 1
            or config.year_policy != 'ignore' or config.no_match_policy != 'automatic'):
        raise ValueError('matcher config: require rule_version, 0 < title_threshold <= 1, '
                         "year_policy='ignore', no_match_policy='automatic'")
    _validate_clean('clean_entries', [entry])
    _validate_clean('clean_references', candidates)
    publication, citation = entry['arxiv_id'], entry['citation_key']
    for candidate in candidates:
        if candidate['arxiv_id'] != publication:
            raise ValueError(f'candidates key={(publication, citation)!r}: cross-publication candidate')
    candidates = sorted(candidates, key=lambda row: row['ref_arxiv_id'])

    def label(status: str, rule: str, target: str | None = None, **details) -> LabelRow:
        evidence = dict(rule=rule, rule_version=config.rule_version,
                        title_metric='token_jaccard', title_threshold=config.title_threshold,
                        year_policy=config.year_policy, no_match_policy=config.no_match_policy,
                        candidate_count=len(candidates), audit_required=True, **details)
        result = dict(arxiv_id=publication, citation_key=citation, status=status,
                      groundtruth_arxiv_id=target, label_source='automatic',
                      annotator=config.rule_version, reviewer=None,
                      evidence=json.dumps(evidence, ensure_ascii=False, sort_keys=True, allow_nan=False),
                      rule_version=config.rule_version)
        validate_records('labels', [result])
        return result

    # v1 legacy branch for exact reproducibility
    if config.rule_version == 'khanh-cascade-m3-v1':
        cited = entry['cited_arxiv_ids']
        if len(cited) > 1:
            return label('PENDING', 'conflicting_cited_ids', cited_arxiv_ids=cited)
        if cited and any(row['ref_arxiv_id'] == cited[0] for row in candidates):
            return label('MATCH', 'arxiv_id', cited[0])
        if not candidates:
            return label('NO_MATCH', 'verified_empty_pool')
        if entry['title_missing'] or entry['authors_missing']:
            return label('PENDING', 'entry_missing_metadata')

        first_surname = _first_author_surname(entry['authors'], version='v1')
        plausible, unresolved = [], []
        for candidate in candidates:
            identifier = candidate['ref_arxiv_id']
            if candidate['title_missing'] or candidate['authors_missing']:
                unresolved.append(dict(ref_arxiv_id=identifier, reason='candidate_missing_metadata'))
                continue
            score = _title_jaccard(entry['title_clean'], candidate['title_clean'])
            exact = (entry['title_clean'] == candidate['title_clean']
                     and first_surname is not None
                     and first_surname == _first_author_surname(candidate['ref_authors'], version='v1'))
            common_authors = sorted(set(entry['author_keys']) & set(candidate['author_keys']))
            fuzzy = score >= config.title_threshold and bool(common_authors)
            if not (exact or fuzzy):
                continue
            entry_parts, candidate_parts = _parts(entry['title_clean']), _parts(candidate['title_clean'])
            if entry_parts and candidate_parts and entry_parts != candidate_parts:
                unresolved.append(dict(ref_arxiv_id=identifier, reason='conflicting_parts', title_jaccard=score))
                continue
            plausible.append(dict(ref_arxiv_id=identifier, rule='exact' if exact else 'fuzzy',
                                  title_jaccard=score, common_author_keys=common_authors))

        if cited and plausible:
            return label('PENDING', 'cited_id_disagrees_with_text', cited_arxiv_ids=cited, plausible=plausible)
        if len(plausible) > 1:
            return label('PENDING', 'ambiguous_candidates', plausible=plausible, unresolved=unresolved)
        if unresolved:
            return label('PENDING', 'incomplete_or_conflicting_candidate_evidence',
                         plausible=plausible, unresolved=unresolved)
        if plausible:
            match = plausible[0]
            return label('MATCH', match['rule'], match['ref_arxiv_id'], match_evidence=match)
        return label('NO_MATCH', 'no_candidate_passed', cited_arxiv_ids=cited)

    # v3 policy: NFKD folding + compact Levenshtein + author fallback + soft year + margin
    if config.rule_version in ('khanh-cascade-m3-v3', 'khanh-cascade-v3'):
        cited = entry['cited_arxiv_ids']
        if len(cited) > 1:
            return label('PENDING', 'conflicting_cited_ids', cited_arxiv_ids=cited)

        e_fold = entry['title_folded'] if 'title_folded' in entry else _fold_text(entry['title_clean'])
        e_comp = _compact_from_folded(e_fold)
        e_fb = set(
            entry['author_fallback_tokens']
            if 'author_fallback_tokens' in entry
            else _author_fallback_tokens(entry.get('authors'), entry['author_keys'])[1]
        )
        e_year = entry['year_int'] if 'year_int' in entry else _parse_year_int(entry.get('year'))
        e_first_sur = _first_author_surname_folded(entry.get('authors'), version='v2')

        def _cand_fold(row: CleanReference) -> str:
            return row['title_folded'] if 'title_folded' in row else _fold_text(row['title_clean'])

        def _cand_fb(row: CleanReference) -> set[str]:
            if 'author_fallback_tokens' in row:
                return set(row['author_fallback_tokens'])
            return set(_author_fallback_tokens(row.get('ref_authors'), row['author_keys'])[1])

        def _has_author_overlap(cand: CleanReference, r_fb: set[str]) -> tuple[list[str], list[str], bool]:
            common_keys = sorted(set(entry['author_keys']) & set(cand['author_keys']))
            common_fb = sorted(e_fb & r_fb)
            if common_keys or common_fb:
                return common_keys, common_fb, True
            if e_fb and r_fb and len(e_fb) <= 25 and len(r_fb) <= 25:
                for a in e_fb:
                    if len(a) < 5:
                        continue
                    for b in r_fb:
                        if len(b) >= 5 and normalized_levenshtein(a, b) >= 0.88:
                            return common_keys, common_fb, True
            return common_keys, common_fb, False

        if cited and len(cited) == 1:
            cited_id = cited[0]
            cited_cand = next((row for row in candidates if row['ref_arxiv_id'] == cited_id), None)
            if cited_cand is not None:
                disagrees = False
                if not entry['title_missing'] and not cited_cand['title_missing']:
                    r_fold = _cand_fold(cited_cand)
                    r_comp = _compact_from_folded(r_fold)
                    r_fb = _cand_fb(cited_cand)
                    id_jac = max(_title_jaccard(e_fold, r_fold), _title_jaccard(e_comp, r_comp))
                    id_lev = max(normalized_levenshtein(e_fold, r_fold), normalized_levenshtein(e_comp, r_comp))
                    _, _, id_has_auth = _has_author_overlap(cited_cand, r_fb)
                    if max(id_jac, id_lev) < 0.25 and not id_has_auth:
                        for c in candidates:
                            if c['ref_arxiv_id'] != cited_id and not c['title_missing']:
                                cf = _cand_fold(c)
                                cc = _compact_from_folded(cf)
                                c_jac = max(_title_jaccard(e_fold, cf), _title_jaccard(e_comp, cc))
                                c_lev = max(normalized_levenshtein(e_fold, cf), normalized_levenshtein(e_comp, cc))
                                if 0.5 * c_jac + 0.5 * c_lev >= config.title_threshold:
                                    disagrees = True
                                    break
                if disagrees:
                    return label('PENDING', 'cited_id_disagrees_with_text', cited_arxiv_ids=cited)
                return label('MATCH', 'arxiv_id', cited_id)

        if not candidates:
            return label('NO_MATCH', 'verified_empty_pool')
        if entry['title_missing'] or (entry['authors_missing'] and not e_fb):
            return label('PENDING', 'entry_missing_metadata')

        plausible, unresolved, ranked_scores = [], [], []
        for candidate in candidates:
            identifier = candidate['ref_arxiv_id']
            r_fold = _cand_fold(candidate)
            r_comp = _compact_from_folded(r_fold)
            r_fb = _cand_fb(candidate)
            if candidate['title_missing'] or (candidate['authors_missing'] and not r_fb):
                if not candidate['title_missing'] and e_fold:
                    jac = max(_title_jaccard(e_fold, r_fold), _title_jaccard(e_comp, r_comp))
                    lev = max(normalized_levenshtein(e_fold, r_fold), normalized_levenshtein(e_comp, r_comp))
                    if jac < 0.2 and lev < 0.35 and (not cited or cited[0] != identifier):
                        continue
                    if 0.5 * jac + 0.5 * lev >= config.title_threshold:
                        unresolved.append(dict(ref_arxiv_id=identifier, reason='candidate_missing_metadata', title_jaccard=jac))
                        continue
                unresolved.append(dict(ref_arxiv_id=identifier, reason='candidate_missing_metadata'))
                continue

            jac = max(_title_jaccard(e_fold, r_fold), _title_jaccard(e_comp, r_comp))
            lev = max(normalized_levenshtein(e_fold, r_fold), normalized_levenshtein(e_comp, r_comp))
            title_sim = 0.5 * jac + 0.5 * lev
            min_words = min(len(e_fold.split()), len(r_fold.split()))

            common_keys, common_fb, has_author = _has_author_overlap(candidate, r_fb)
            disjoint_author = bool((entry['author_keys'] or e_fb) and (candidate['author_keys'] or r_fb) and not has_author)

            r_year = (
                candidate['ref_year_int']
                if 'ref_year_int' in candidate
                else _parse_ref_year_int(candidate.get('ref_submission_date'))
            )
            year_adj = (0.01 if abs(e_year - r_year) <= 1 else -0.025) if (e_year is not None and r_year is not None) else 0.0
            author_adj = -0.09 if disjoint_author else 0.0
            combined_score = title_sim + year_adj + author_adj
            ranked_scores.append((combined_score, title_sim, identifier))

            if min_words < 3 and not has_author:
                continue

            r_first_sur = _first_author_surname_folded(candidate.get('ref_authors'), version='v2')
            exact_title = (e_fold == r_fold or (bool(e_comp) and e_comp == r_comp))
            exact = exact_title and (
                (e_first_sur is not None and e_first_sur == r_first_sur)
                or (has_author and not (e_first_sur and r_first_sur and e_first_sur != r_first_sur))
            )
            fuzzy = (
                title_sim >= config.title_threshold
                and combined_score >= (config.title_threshold - 0.03)
                and has_author
            )
            if not (exact or fuzzy):
                continue
            if not _compatible_titles_v3(e_fold, r_fold):
                unresolved.append(dict(ref_arxiv_id=identifier, reason='conflicting_parts', title_jaccard=jac, title_sim=title_sim))
                continue
            plausible.append(dict(
                ref_arxiv_id=identifier,
                rule='exact' if exact else 'fuzzy',
                title_jaccard=jac,
                title_levenshtein=lev,
                title_sim=title_sim,
                combined_score=combined_score,
                common_author_keys=common_keys,
                common_author_fallback=common_fb,
            ))

        if cited and plausible:
            return label('PENDING', 'cited_id_disagrees_with_text', cited_arxiv_ids=cited, plausible=plausible)
        if len(plausible) > 1:
            return label('PENDING', 'ambiguous_candidates', plausible=plausible, unresolved=unresolved)
        if len(plausible) == 1 and len(ranked_scores) >= 2:
            ranked_scores.sort(key=lambda item: (-item[0], -item[1], item[2]))
            best_id = plausible[0]['ref_arxiv_id']
            best_score = plausible[0]['combined_score']
            second_score = next((s for s, _, cid in ranked_scores if cid != best_id), None)
            if second_score is not None and (best_score - second_score) < 0.035:
                return label(
                    'PENDING',
                    'ambiguous_margin',
                    margin=round(best_score - second_score, 6),
                    plausible=plausible,
                    unresolved=unresolved,
                )
        if unresolved:
            return label('PENDING', 'incomplete_or_conflicting_candidate_evidence',
                         plausible=plausible, unresolved=unresolved)
        if plausible:
            match = plausible[0]
            return label('MATCH', match['rule'], match['ref_arxiv_id'], match_evidence=match)
        return label('NO_MATCH', 'no_candidate_passed', cited_arxiv_ids=cited)

    # v2 enhanced policy
    cited = entry['cited_arxiv_ids']
    if len(cited) > 1:
        return label('PENDING', 'conflicting_cited_ids', cited_arxiv_ids=cited)

    # Check direct cited ID match in pool
    if cited and len(cited) == 1:
        cited_id = cited[0]
        cited_cand = next((row for row in candidates if row['ref_arxiv_id'] == cited_id), None)
        if cited_cand is not None:
            disagrees = False
            if not entry['title_missing'] and not cited_cand['title_missing']:
                id_jaccard = _title_jaccard(entry['title_clean'], cited_cand['title_clean'])
                id_common_authors = set(entry['author_keys']) & set(cited_cand['author_keys'])
                if id_jaccard < 0.2 and not id_common_authors:
                    for c in candidates:
                        if c['ref_arxiv_id'] != cited_id and not c['title_missing']:
                            if _title_jaccard(entry['title_clean'], c['title_clean']) >= config.title_threshold:
                                disagrees = True
                                break
            if disagrees:
                return label('PENDING', 'cited_id_disagrees_with_text', cited_arxiv_ids=cited)
            return label('MATCH', 'arxiv_id', cited_id)

    if not candidates:
        return label('NO_MATCH', 'verified_empty_pool')
    if entry['title_missing'] or entry['authors_missing']:
        return label('PENDING', 'entry_missing_metadata')

    first_surname = _first_author_surname(entry['authors'], version='v2')
    plausible, unresolved = [], []
    for candidate in candidates:
        identifier = candidate['ref_arxiv_id']
        if candidate['title_missing'] or candidate['authors_missing']:
            if not candidate['title_missing'] and entry['title_clean']:
                score = _title_jaccard(entry['title_clean'], candidate['title_clean'])
                if score < 0.2 and (not cited or cited[0] != identifier):
                    # Audited policy: Candidate conclusively eliminated by title mismatch
                    continue
                if score >= config.title_threshold:
                    unresolved.append(dict(ref_arxiv_id=identifier, reason='candidate_missing_metadata', title_jaccard=score))
                    continue
            unresolved.append(dict(ref_arxiv_id=identifier, reason='candidate_missing_metadata'))
            continue

        score = _title_jaccard(entry['title_clean'], candidate['title_clean'])
        exact = (entry['title_clean'] == candidate['title_clean']
                 and first_surname is not None
                 and first_surname == _first_author_surname(candidate['ref_authors'], version='v2'))
        common_authors = sorted(set(entry['author_keys']) & set(candidate['author_keys']))
        fuzzy = score >= config.title_threshold and bool(common_authors)
        if not (exact or fuzzy):
            continue
        entry_parts, candidate_parts = _parts(entry['title_clean']), _parts(candidate['title_clean'])
        if entry_parts and candidate_parts and entry_parts != candidate_parts:
            unresolved.append(dict(ref_arxiv_id=identifier, reason='conflicting_parts', title_jaccard=score))
            continue
        plausible.append(dict(ref_arxiv_id=identifier, rule='exact' if exact else 'fuzzy',
                              title_jaccard=score, common_author_keys=common_authors))

    if cited and plausible:
        return label('PENDING', 'cited_id_disagrees_with_text', cited_arxiv_ids=cited, plausible=plausible)
    if len(plausible) > 1:
        return label('PENDING', 'ambiguous_candidates', plausible=plausible, unresolved=unresolved)
    if unresolved:
        return label('PENDING', 'incomplete_or_conflicting_candidate_evidence',
                     plausible=plausible, unresolved=unresolved)
    if plausible:
        match = plausible[0]
        return label('MATCH', match['rule'], match['ref_arxiv_id'], match_evidence=match)
    return label('NO_MATCH', 'no_candidate_passed', cited_arxiv_ids=cited)


_AWAITING_REVIEW = 'PENDING: awaiting independent human audit'


def label_publication_entries(
    pid: str,
    entries: Sequence[EntryRow],
    references: Sequence[ReferenceRow],
    config: MatcherConfig,
    diagnostics: list[dict] | None = None,
) -> tuple[list[LabelRow], list[dict]]:
    """Shared labeling implementation between train runner and release runner.

    Caches clean candidates and entries per publication; deterministic and order-invariant.
    """
    from .cleaning import clean_entry, clean_reference

    if diagnostics is None:
        diagnostics = []

    is_v1 = (config.rule_version == 'khanh-cascade-m3-v1')
    version_flag = 'v1' if is_v1 else 'v2'

    clean_candidates: list[CleanReference] = []
    unreadable: list[tuple[dict, str]] = []
    for ref in references:
        try:
            c_ref = clean_reference(ref, diagnostics=diagnostics, version=version_flag)
            clean_candidates.append(c_ref)
        except ValueError as exc:
            unreadable.append((ref, str(exc)))
            diagnostics.append(dict(rule='candidate_cleaning_error', reason=str(exc), raw_reference=ref))

    labels: list[LabelRow] = []
    for e in entries:
        detail = None
        cleaned_entry = None
        try:
            cleaned_entry = clean_entry(e, diagnostics=diagnostics, version=version_flag)
        except ValueError as exc:
            detail = dict(rule='entry_cleaning_error', reason=str(exc), raw_entry=e)
            diagnostics.append(detail)

        unreadable_ids = [r.get('ref_arxiv_id', 'unknown') for r, _ in unreadable]
        if is_v1 and detail is None and unreadable:
            detail = dict(rule='candidate_cleaning_error', unreadable_candidates=unreadable_ids)
        elif not is_v1 and detail is None and references and not clean_candidates:
            # Candidate pool was not empty, but all candidates failed cleaning:
            # Cannot verify as empty pool; must record error and remain PENDING.
            detail = dict(rule='candidate_cleaning_error',
                          reason='All candidate records failed cleaning; pool cannot be verified empty',
                          unreadable_candidates=unreadable_ids)

        if detail is not None or cleaned_entry is None:
            labels.append(dict(
                arxiv_id=pid,
                citation_key=e['citation_key'],
                status='PENDING',
                groundtruth_arxiv_id=None,
                label_source='automatic',
                reviewer=None,
                annotator=config.rule_version,
                rule_version=config.rule_version,
                evidence=json.dumps(detail or {'error': 'uncleanable_entry'}, ensure_ascii=False),
            ))
        else:
            sugg = suggest_label(cleaned_entry, clean_candidates, config)
            if not is_v1 and unreadable and sugg['status'] != 'PENDING':
                cannot_eliminate = False
                for unread_ref, _ in unreadable:
                    raw_title = unread_ref.get('ref_title')
                    if (unread_ref.get('ref_arxiv_id') in cleaned_entry['cited_arxiv_ids']
                            or not isinstance(raw_title, str) or not cleaned_entry['title_clean']):
                        cannot_eliminate = True
                        break
                    title = _text(raw_title, version='v2')
                    if not title or _title_jaccard(cleaned_entry['title_clean'], title) >= 0.2:
                        cannot_eliminate = True
                        break
                if cannot_eliminate:
                    sugg = dict(
                        arxiv_id=pid,
                        citation_key=e['citation_key'],
                        status='PENDING',
                        groundtruth_arxiv_id=None,
                        label_source='automatic',
                        reviewer=None,
                        annotator=config.rule_version,
                        rule_version=config.rule_version,
                        evidence=json.dumps(dict(
                            rule='candidate_cleaning_error',
                            reason='Candidate with schema or cleaning error cannot be conclusively eliminated',
                            unreadable_candidates=unreadable_ids,
                            clean_candidates_outcome=sugg['status'],
                            clean_candidates_target=sugg['groundtruth_arxiv_id'],
                        ), ensure_ascii=False),
                    )
            labels.append(sugg)

    return labels, diagnostics


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8')


def _jsonl_bytes(rows) -> bytes:
    return ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n'
                   for row in rows).encode('utf-8')


def _read_jsonl(path: Path) -> list[dict]:
    rows = []
    for number, line in enumerate(path.read_text('utf-8-sig').splitlines(), start=1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f'{path}:{number}: invalid JSON: {exc.msg}') from exc
    return rows


def _key(row: dict) -> tuple[str, str]:
    return row['arxiv_id'], row['citation_key']


def _write_bundle(output: Path, files: dict[str, bytes]) -> Path:
    """Publish a new owner artifact directory; never overwrite an existing run."""
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.khanh-audit-', dir=output.parent) as directory:
        staging = Path(directory) / 'run'
        staging.mkdir()
        hashes = {}
        for name, data in files.items():
            (staging / name).write_bytes(data)
            if (staging / name).read_bytes() != data:
                raise ValueError(f'artifact read-back mismatch: {name}')
            hashes[name] = hashlib.sha256(data).hexdigest()
        (staging / 'hashes.json').write_bytes(_json_bytes(hashes))
        staging.rename(output)
    return output


def _prepare_audit(pack: Path, output: Path, config: MatcherConfig, *, sample_size: int, seed: int) -> Path:
    """Prepare a train-only trial audit. This is not the lead's production pipeline."""
    from .cleaning import clean_entry, clean_reference
    from .inputs import iter_publications, load_input_manifest

    pack, output = Path(pack), Path(output)
    if output.resolve().is_relative_to(pack.resolve()):
        raise ValueError('audit output must be outside the immutable input pack')
    if type(sample_size) is not int or sample_size < 1 or type(seed) is not int:
        raise ValueError('audit requires a positive sample_size and integer seed')
    manifest = load_input_manifest(pack)
    partitions = manifest.get('metadata', {}).get('partition_by_id', {})
    if not manifest['synthetic'] and any(partitions.get(pid) != 'train' for pid in manifest['m1_readiness']):
        raise ValueError('trial audit requires explicit train partition for every real publication')
    entries, references, suggestions = [], [], []
    for publication in iter_publications(pack):
        clean_refs = [clean_reference(row) for row in publication['references']]
        for row in publication['entries']:
            suggestions.append(suggest_label(clean_entry(row), clean_refs, config))
        entries.extend(publication['entries'])
        references.extend(publication['references'])
    suggestions.sort(key=_key)
    validate_labels(suggestions, entries, references)
    sample = random.Random(seed).sample(suggestions, min(sample_size, len(suggestions)))
    sample_keys = {_key(row) for row in sample}
    pending_keys = {_key(row) for row in suggestions if row['status'] == 'PENDING'}
    required_keys = sample_keys | pending_keys
    templates, context = [], []
    raw_by_key = {_key(row): row for row in entries}
    references_by_publication = {}
    for row in references:
        references_by_publication.setdefault(row['arxiv_id'], []).append(row)
    for row in suggestions:
        if _key(row) not in required_keys:
            continue
        templates.append({**row, 'status': 'PENDING', 'groundtruth_arxiv_id': None,
                          'reviewer': None, 'evidence': _AWAITING_REVIEW})
        context.append(dict(entry=raw_by_key[_key(row)],
                            candidates=references_by_publication.get(row['arxiv_id'], [])))
    immutable = {'bibtex.jsonl': _jsonl_bytes(entries), 'references.jsonl': _jsonl_bytes(references),
                 'suggestions.jsonl': _jsonl_bytes(suggestions), 'audit-context.jsonl': _jsonl_bytes(context)}
    audit_manifest = dict(format='khanh-train-audit-1', contract_version=manifest['contract_version'],
                          source_snapshot=manifest['snapshot_id'], synthetic=manifest['synthetic'],
                          scope='TRAIN_TRIAL_ONLY', config=asdict(config), seed=seed,
                          requested_sample_size=sample_size, sample_keys=sorted(sample_keys),
                          pending_keys=sorted(pending_keys), review_keys=sorted(required_keys),
                          immutable_sha256={name: hashlib.sha256(data).hexdigest() for name, data in immutable.items()},
                          code_sha256={name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                                       for name in ('cleaning.py', 'labelling.py')})
    guide = (
        '# Independent audit\n\n'
        'Read audit-context.jsonl (raw entry and complete candidate pool) first. '
        'Fill reviews.jsonl without copying suggestions.jsonl. All review fields start PENDING.\n\n'
        'For a completed review, set status MATCH/NO_MATCH, groundtruth_arxiv_id '
        '(candidate ID for MATCH, null for NO_MATCH), reviewer (your name), and evidence '
        '(what you checked). Keep arxiv_id, citation_key, label_source, annotator and rule_version unchanged. '
        'Uncertain cases stay PENDING. Do not edit the immutable files or audit-manifest.json.\n\n'
        'These are automatic-pool audit records, not manual-quota labels. '
        'A completed audit sample does not prove 98% precision or release a production rule.\n'
    ).encode('utf-8')
    return _write_bundle(output, {**immutable, 'audit-manifest.json': _json_bytes(audit_manifest),
                                  'reviews.jsonl': _jsonl_bytes(templates), 'REVIEW.md': guide})


def _audit_metrics(suggestions: Sequence[LabelRow], reviews: Sequence[LabelRow]) -> dict:
    """Score only independently completed reviews; report exact numerators.

    Wrong-ID MATCH counts as both FP and FN. PENDING predictions are abstentions,
    not false negatives; all FN counts below are restricted to decided predictions.
    """
    by_key = {_key(row): row for row in suggestions}
    pairs = [(by_key[_key(row)], row) for row in reviews if row['status'] != 'PENDING']
    decided = [(p, r) for p, r in pairs if p['status'] != 'PENDING']
    predicted_matches = [(p, r) for p, r in decided if p['status'] == 'MATCH']
    true_positive = sum(r['status'] == 'MATCH' and p['groundtruth_arxiv_id'] == r['groundtruth_arxiv_id']
                        for p, r in predicted_matches)
    false_positive = len(predicted_matches) - true_positive
    false_negative = sum(r['status'] == 'MATCH' and
                         (p['status'] != 'MATCH' or p['groundtruth_arxiv_id'] != r['groundtruth_arxiv_id'])
                         for p, r in decided)
    correct = sum((p['status'], p['groundtruth_arxiv_id']) == (r['status'], r['groundtruth_arxiv_id'])
                  for p, r in decided)
    return dict(reviewed=len(pairs), reviewed_decided=len(decided),
                reviewed_abstentions=len(pairs) - len(decided),
                precision_numerator=true_positive, precision_denominator=len(predicted_matches),
                precision=true_positive / len(predicted_matches) if predicted_matches else None,
                false_positives=false_positive if decided else None,
                false_negatives_on_decided=false_negative if decided else None,
                correct_decisions=correct, decision_accuracy=correct / len(decided) if decided else None)


def _finish_audit(audit: Path, output: Path) -> Path:
    """Validate entered reviews, report original-rule quality, and merge a copy."""
    audit, output = Path(audit), Path(output)
    if output.resolve().is_relative_to(audit.resolve()):
        raise ValueError('reviewed output must be outside the original audit bundle')
    manifest = json.loads((audit / 'audit-manifest.json').read_text('utf-8'))
    if manifest.get('format') != 'khanh-train-audit-1' or manifest.get('scope') != 'TRAIN_TRIAL_ONLY':
        raise ValueError('unsupported audit format/scope')
    immutable_names = {'bibtex.jsonl', 'references.jsonl', 'suggestions.jsonl', 'audit-context.jsonl'}
    if set(manifest['immutable_sha256']) != immutable_names:
        raise ValueError('audit manifest has unexpected immutable files')
    for name, expected in manifest['immutable_sha256'].items():
        if hashlib.sha256((audit / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'audit immutable checksum mismatch: {name}')
    entries, references = _read_jsonl(audit / 'bibtex.jsonl'), _read_jsonl(audit / 'references.jsonl')
    suggestions, reviews = _read_jsonl(audit / 'suggestions.jsonl'), _read_jsonl(audit / 'reviews.jsonl')
    validate_labels(suggestions, entries, references)
    validate_labels(reviews, entries, references)
    original = {_key(row): row for row in suggestions}
    if set(original) != {_key(row) for row in entries}:
        raise ValueError('suggestion coverage differs from raw entry registry')
    sample_keys = {tuple(key) for key in manifest['sample_keys']}
    expected_keys = {tuple(key) for key in manifest['review_keys']}
    actual_pending = {_key(row) for row in suggestions if row['status'] == 'PENDING'}
    if (not sample_keys <= set(original) or {tuple(key) for key in manifest['pending_keys']} != actual_pending
            or expected_keys != sample_keys | actual_pending or {_key(row) for row in reviews} != expected_keys):
        raise ValueError('review coverage differs from audit sample and mandatory PENDING queue')
    merged = {key: dict(row) for key, row in original.items()}
    errors, remaining = [], []
    for review in reviews:
        key = _key(review)
        prediction = original[key]
        if any(review[field] != prediction[field] for field in ('label_source', 'annotator', 'rule_version')):
            raise ValueError(f'reviews key={key!r}: source/annotator/rule_version must stay unchanged')
        if review['status'] == 'PENDING':
            remaining.append(review)
            continue
        if review['reviewer'] is None or review['evidence'].strip() == _AWAITING_REVIEW:
            raise ValueError(f'reviews key={key!r}: completed review needs reviewer and independent evidence')
        if (review['status'], review['groundtruth_arxiv_id']) != (prediction['status'], prediction['groundtruth_arxiv_id']):
            errors.append(dict(arxiv_id=key[0], citation_key=key[1], original=prediction, reviewed=review))
        merged[key] = {**prediction, 'status': review['status'],
                       'groundtruth_arxiv_id': review['groundtruth_arxiv_id'], 'reviewer': review['reviewer'],
                       'evidence': json.dumps(dict(original_rule_evidence=prediction['evidence'],
                                                   independent_review_evidence=review['evidence']), ensure_ascii=False)}
    merged_rows = [merged[key] for key in sorted(merged)]
    validate_labels(merged_rows, entries, references)
    by_rule = {}
    for prediction in suggestions:
        rule = json.loads(prediction['evidence'])['rule']
        by_rule.setdefault(rule, []).append(prediction)
    rule_metrics = {}
    for rule, rows in sorted(by_rule.items()):
        keys = {_key(row) for row in rows}
        rule_metrics[rule] = _audit_metrics(rows, [r for r in reviews if _key(r) in keys])
    completed = [row for row in reviews if row['status'] != 'PENDING']
    report = dict(scope='TRAIN_TRIAL_ONLY', synthetic=manifest['synthetic'], source_snapshot=manifest['source_snapshot'],
                  config=manifest['config'], seed=manifest['seed'], total_entries=len(entries),
                  original_status_counts=dict(Counter(r['status'] for r in suggestions)),
                  after_review_status_counts=dict(Counter(r['status'] for r in merged_rows)),
                  automatic_decision_coverage=(len(entries) - len(actual_pending)) / len(entries) if entries else None,
                  required_reviews=len(expected_keys), completed_reviews=len(completed), remaining_reviews=len(remaining),
                  pending_labels_after_review=sum(r['status'] == 'PENDING' for r in merged_rows),
                  reviewers=sorted({r['reviewer'] for r in completed}),
                  reviewed_subset=_audit_metrics(suggestions, reviews),
                  random_sample=_audit_metrics(suggestions, [r for r in reviews if _key(r) in sample_keys]),
                  by_rule=rule_metrics, production_ready=False, acceptance='NOT_ASSESSED',
                  limitation='Metrics describe completed reviews only; incomplete or pilot audit cannot establish corpus precision.',
                  provenance=dict(manifest_sha256=hashlib.sha256((audit / 'audit-manifest.json').read_bytes()).hexdigest(),
                                  reviews_sha256=hashlib.sha256((audit / 'reviews.jsonl').read_bytes()).hexdigest()))
    return _write_bundle(output, {'audit-report.json': _json_bytes(report),
                                  'labels-after-review.jsonl': _jsonl_bytes(merged_rows),
                                  'remaining-review.jsonl': _jsonl_bytes(remaining),
                                  'disagreements.jsonl': _jsonl_bytes(errors),
                                  'reviews-used.jsonl': _jsonl_bytes(reviews)})


def _main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description='Khánh: train-only cascade/audit tools; no production release.')
    commands = parser.add_subparsers(dest='command', required=True)
    prepare = commands.add_parser('prepare-audit', help='Create a blind review template from a ready train pack')
    prepare.add_argument('--pack', type=Path, required=True)
    prepare.add_argument('--output', type=Path, required=True)
    prepare.add_argument('--sample-size', type=int, default=30)
    prepare.add_argument('--seed', type=int, default=42)
    prepare.add_argument('--title-threshold', type=float, default=0.90)
    prepare.add_argument('--rule-version', default='khanh-cascade-trial-v1')
    finish = commands.add_parser('finish-audit', help='Validate human reviews and report quality on reviewed entries')
    finish.add_argument('--audit', type=Path, required=True)
    finish.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.command == 'prepare-audit':
        config = MatcherConfig(args.rule_version, args.title_threshold, 'ignore', 'automatic')
        result = _prepare_audit(args.pack, args.output, config, sample_size=args.sample_size, seed=args.seed)
    else:
        result = _finish_audit(args.audit, args.output)
    print(result.resolve())


if __name__ == '__main__':
    _main()
