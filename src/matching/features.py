"""Pairwise features from Khánh's clean records; no labels or model decisions."""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence

from .contracts import CleanEntry, CleanReference, FeatureRow, validate_records


def _title_parts(title: str) -> tuple[set[str], set[str]]:
    lowered = title.lower()
    words = set(re.findall(r'[^\W_]+', lowered))
    compact = ''.join(character for character in lowered if character.isalnum())
    grams = {compact[index:index + 3] for index in range(len(compact) - 2)}
    return words, grams


def _jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def build_features(
    entries: Sequence[CleanEntry], references: Sequence[CleanReference]
) -> list[FeatureRow]:
    """Return all entry–candidate pairs within each publication, sorted by key."""
    validate_records('clean_entries', list(entries))
    validate_records('clean_references', list(references))

    pools = defaultdict(list)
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
