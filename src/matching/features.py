"""Pairwise features from Khánh's clean records; no labels or model decisions."""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from functools import lru_cache

from .cleaning import (
    _author_fallback_tokens,
    _compact_from_folded,
    _first_author_surname_folded,
    _fold_text,
    _parse_ref_year_int,
    _parse_year_int,
)
from .contracts import (
    CleanEntry,
    CleanReference,
    FeatureRow,
    FeatureRowV2,
    validate_records,
)

try:
    from rapidfuzz.distance import Levenshtein as _RAPIDFUZZ_LEV
except ImportError:  # pragma: no cover - covered via fallback unit tests
    _RAPIDFUZZ_LEV = None


def _pure_python_normalized_levenshtein(left: str, right: str) -> float:
    """Bit-parallel Myers normalized Levenshtein similarity in [0.0, 1.0]."""
    if left == right:
        return 1.0
    n, m = len(left), len(right)
    if n == 0 or m == 0:
        return 0.0
    start = 0
    limit = min(n, m)
    while start < limit and left[start] == right[start]:
        start += 1
    end_l, end_r = n, m
    while end_l > start and end_r > start and left[end_l - 1] == right[end_r - 1]:
        end_l -= 1
        end_r -= 1
    a = left[start:end_l]
    b = right[start:end_r]
    if not a or not b:
        return 1.0 - max(len(a), len(b)) / max(n, m)
    if len(a) < len(b):
        a, b = b, a
    la = len(a)
    peq: dict[str, int] = {}
    peq_get = peq.get
    for i, ch in enumerate(a):
        peq[ch] = peq_get(ch, 0) | (1 << i)
    mask = (1 << la) - 1
    vp = mask
    vn = 0
    score = la
    high_bit = 1 << (la - 1)
    for ch in b:
        eq = peq_get(ch, 0)
        xv = eq | vn
        xh = (((eq & vp) + vp) ^ vp) | eq
        ph = vn | (~(xh | vp) & mask)
        mh = vp & xh
        if ph & high_bit:
            score += 1
        elif mh & high_bit:
            score -= 1
        ph = ((ph << 1) | 1) & mask
        mh = (mh << 1) & mask
        vp = mh | (~(xv | ph) & mask)
        vn = ph & xv
    return 1.0 - score / max(n, m)


def normalized_levenshtein(left: str, right: str) -> float:
    """Normalized Levenshtein similarity in [0.0, 1.0] using rapidfuzz if installed."""
    if _RAPIDFUZZ_LEV is not None:
        return float(_RAPIDFUZZ_LEV.normalized_similarity(left, right))
    return _pure_python_normalized_levenshtein(left, right)


@lru_cache(maxsize=65536)
def _cached_surname_levenshtein(left: str, right: str) -> float:
    return normalized_levenshtein(left, right)


def _title_parts(title: str) -> tuple[set[str], set[str]]:
    lowered = title.lower()
    words = set(re.findall(r'[^\W_]+', lowered))
    compact = ''.join(character for character in lowered if character.isalnum())
    grams = {compact[index:index + 3] for index in range(len(compact) - 2)}
    return words, grams


def _jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def _author_surname_levenshtein(
    entry_fb: set[str],
    ref_fb: set[str],
    entry_first: str | None,
    ref_first: str | None,
) -> float:
    if not entry_fb or not ref_fb:
        return 0.0
    if entry_fb & ref_fb:
        return 1.0
    best = 0.0
    if len(entry_fb) <= 4 and len(ref_fb) <= 4:
        pairs = ((a, b) for a in entry_fb for b in ref_fb)
    else:
        e_head = sorted(entry_fb)[:3]
        r_head = sorted(ref_fb)[:3]
        pair_set: list[tuple[str, str]] = []
        if entry_first:
            for b in ref_fb:
                pair_set.append((entry_first, b))
        if ref_first:
            for a in entry_fb:
                pair_set.append((a, ref_first))
        for a in e_head:
            for b in r_head:
                pair_set.append((a, b))
        pairs = pair_set
    for a, b in pairs:
        la, lb = len(a), len(b)
        if min(la, lb) / max(la, lb) <= best:
            continue
        sim = _cached_surname_levenshtein(a, b) if a <= b else _cached_surname_levenshtein(b, a)
        if sim > best:
            best = sim
    return best


def build_features(
    entries: Sequence[CleanEntry],
    references: Sequence[CleanReference],
    *,
    feature_version: str = 'v1',
) -> list[FeatureRow] | list[FeatureRowV2]:
    """Return all entry-candidate pairs within each publication, sorted by key."""
    if feature_version not in ('v1', 'v2'):
        raise ValueError(f'Unsupported feature_version: {feature_version!r}')
    validate_records('clean_entries', list(entries))
    validate_records('clean_references', list(references))

    pools = defaultdict(list)
    if feature_version == 'v1':
        for reference in references:
            words, grams = _title_parts(reference['title_clean'])
            pools[reference['arxiv_id']].append(
                (reference, words, grams, set(reference['author_keys']))
            )
        for pool in pools.values():
            pool.sort(key=lambda prepared: prepared[0]['ref_arxiv_id'])

        rows: list[FeatureRow] = []
        for entry in sorted(entries, key=lambda row: (row['arxiv_id'], row['citation_key'])):
            title_words, title_grams = _title_parts(entry['title_clean'])
            authors = set(entry['author_keys'])
            cited_ids = entry['cited_arxiv_ids']
            for reference, ref_words, ref_grams, ref_authors in pools[entry['arxiv_id']]:
                title_missing = int(entry['title_missing'] or reference['title_missing'])
                authors_missing = int(entry['authors_missing'] or reference['authors_missing'])
                shared_authors = len(authors & ref_authors)
                rows.append(dict(
                    arxiv_id=entry['arxiv_id'], citation_key=entry['citation_key'],
                    ref_arxiv_id=reference['ref_arxiv_id'],
                    title_jaccard=0.0 if title_missing else _jaccard(title_words, ref_words),
                    author_jaccard=0.0 if authors_missing else _jaccard(authors, ref_authors),
                    arxiv_id_signal=(0.0 if len(cited_ids) != 1 else
                                     1.0 if cited_ids[0] == reference['ref_arxiv_id'] else -1.0),
                    title_missing=title_missing, authors_missing=authors_missing,
                    title_char_3gram=0.0 if title_missing else _jaccard(title_grams, ref_grams),
                    author_coverage=(0.0 if authors_missing or not min(len(authors), len(ref_authors))
                                     else shared_authors / min(len(authors), len(ref_authors))),
                ))
        validate_records('features', rows)
        return rows

    for reference in references:
        words, grams = _title_parts(reference['title_clean'])
        ref_folded = (
            reference['title_folded']
            if 'title_folded' in reference
            else _fold_text(reference['title_clean'])
        )
        ref_compact = _compact_from_folded(ref_folded)
        ref_words_folded, _ = _title_parts(ref_folded)
        if 'author_fallback_tokens' in reference:
            ref_fb = set(reference['author_fallback_tokens'])
        else:
            _, fb = _author_fallback_tokens(reference.get('ref_authors'), reference['author_keys'])
            ref_fb = set(fb)
        ref_year = (
            reference['ref_year_int']
            if 'ref_year_int' in reference
            else _parse_ref_year_int(reference.get('ref_submission_date'))
        )
        ref_first_sur = _first_author_surname_folded(reference.get('ref_authors'))
        pools[reference['arxiv_id']].append((
            reference,
            words,
            grams,
            set(reference['author_keys']),
            ref_folded,
            ref_compact,
            ref_words_folded,
            ref_fb,
            ref_year,
            ref_first_sur,
        ))
    for pool in pools.values():
        pool.sort(key=lambda prepared: prepared[0]['ref_arxiv_id'])

    rows_v2: list[FeatureRowV2] = []
    for entry in sorted(entries, key=lambda row: (row['arxiv_id'], row['citation_key'])):
        title_words, title_grams = _title_parts(entry['title_clean'])
        authors = set(entry['author_keys'])
        cited_ids = entry['cited_arxiv_ids']
        entry_folded = (
            entry['title_folded']
            if 'title_folded' in entry
            else _fold_text(entry['title_clean'])
        )
        entry_compact = _compact_from_folded(entry_folded)
        entry_words_folded, _ = _title_parts(entry_folded)
        if 'author_fallback_tokens' in entry:
            entry_fb = set(entry['author_fallback_tokens'])
        else:
            _, fb = _author_fallback_tokens(entry.get('authors'), entry['author_keys'])
            entry_fb = set(fb)
        entry_year = (
            entry['year_int']
            if 'year_int' in entry
            else _parse_year_int(entry.get('year'))
        )
        entry_first_sur = _first_author_surname_folded(entry.get('authors'))

        entry_rows: list[FeatureRowV2] = []
        for (
            reference,
            ref_words,
            ref_grams,
            ref_authors,
            ref_folded,
            ref_compact,
            ref_words_folded,
            ref_fb,
            ref_year,
            ref_first_sur,
        ) in pools[entry['arxiv_id']]:
            title_missing = int(entry['title_missing'] or reference['title_missing'])
            authors_missing = int(entry['authors_missing'] or reference['authors_missing'])
            shared_authors = len(authors & ref_authors)

            title_jaccard = 0.0 if title_missing else _jaccard(title_words, ref_words)
            author_jaccard = 0.0 if authors_missing else _jaccard(authors, ref_authors)
            arxiv_id_signal = (
                0.0 if len(cited_ids) != 1 else
                1.0 if cited_ids[0] == reference['ref_arxiv_id'] else -1.0
            )
            title_char_3gram = 0.0 if title_missing else _jaccard(title_grams, ref_grams)
            author_coverage = (
                0.0 if authors_missing or not min(len(authors), len(ref_authors))
                else shared_authors / min(len(authors), len(ref_authors))
            )

            title_lev = 0.0 if title_missing else normalized_levenshtein(entry_folded, ref_folded)
            if title_missing:
                title_compact_lev = 0.0
            elif entry_compact == entry_folded and ref_compact == ref_folded:
                title_compact_lev = title_lev
            else:
                title_compact_lev = normalized_levenshtein(entry_compact, ref_compact)
            shared_folded_words = len(entry_words_folded & ref_words_folded)
            title_entry_cov = (
                0.0 if title_missing or not entry_words_folded
                else shared_folded_words / len(entry_words_folded)
            )
            title_ref_cov = (
                0.0 if title_missing or not ref_words_folded
                else shared_folded_words / len(ref_words_folded)
            )

            has_fb_both = bool(entry_fb and ref_fb)
            author_fb_jaccard = _jaccard(entry_fb, ref_fb) if has_fb_both else 0.0
            author_fb_cov = (
                len(entry_fb & ref_fb) / min(len(entry_fb), len(ref_fb))
                if has_fb_both else 0.0
            )
            author_sur_lev = _author_surname_levenshtein(
                entry_fb, ref_fb, entry_first_sur, ref_first_sur
            )
            first_sur_match = int(bool(
                entry_first_sur and ref_first_sur and entry_first_sur == ref_first_sur
            ))
            any_shared_author = bool((authors & ref_authors) or (entry_fb & ref_fb))
            author_disjoint = int(bool(
                (authors or entry_fb) and (ref_authors or ref_fb) and not any_shared_author
            ))
            title_short_no_author = int(bool(
                (not title_missing)
                and min(len(entry_words_folded), len(ref_words_folded)) < 3
                and not any_shared_author
            ))

            year_miss = int(entry_year is None or ref_year is None)
            year_abs = -1.0 if year_miss else float(abs(entry_year - ref_year))
            year_close = int(not year_miss and abs(entry_year - ref_year) <= 1)

            title_author_prod = max(title_jaccard, title_lev) * max(author_jaccard, author_fb_jaccard)

            entry_rows.append(dict(
                arxiv_id=entry['arxiv_id'],
                citation_key=entry['citation_key'],
                ref_arxiv_id=reference['ref_arxiv_id'],
                title_jaccard=title_jaccard,
                author_jaccard=author_jaccard,
                arxiv_id_signal=arxiv_id_signal,
                title_missing=title_missing,
                authors_missing=authors_missing,
                title_char_3gram=title_char_3gram,
                author_coverage=author_coverage,
                title_levenshtein=title_lev,
                title_compact_levenshtein=title_compact_lev,
                title_entry_coverage=title_entry_cov,
                title_ref_coverage=title_ref_cov,
                title_short_no_author_flag=title_short_no_author,
                year_abs_diff=year_abs,
                year_close_flag=year_close,
                year_missing=year_miss,
                author_fallback_jaccard=author_fb_jaccard,
                author_fallback_coverage=author_fb_cov,
                author_surname_levenshtein=author_sur_lev,
                first_author_surname_match=first_sur_match,
                author_disjoint_flag=author_disjoint,
                title_sim_vs_pool_max=0.0,
                author_sim_vs_pool_max=0.0,
                title_author_product=title_author_prod,
            ))

        if entry_rows:
            pool_max_title = max(r['title_levenshtein'] for r in entry_rows)
            pool_max_author = max(r['author_fallback_jaccard'] for r in entry_rows)
            for r in entry_rows:
                r['title_sim_vs_pool_max'] = max(0.0, pool_max_title - r['title_levenshtein'])
                r['author_sim_vs_pool_max'] = max(0.0, pool_max_author - r['author_fallback_jaccard'])
            rows_v2.extend(entry_rows)

    validate_records('features_v2', rows_v2)
    return rows_v2
