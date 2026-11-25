"""Conservative adjudication for the published v3 automatic-label draft."""
from collections import Counter
import json

from scripts.review_m3_v3_train import _keep_unresolved, _key, _reviewed_label
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import MatcherConfig
from src.matching.labelling import _title_jaccard, label_publication_entries, validate_labels

DISPUTED_RULES = {'cited_id_outside_pool', 'unresolved_citation_no_candidate_in_pool'}
CONFIG = MatcherConfig('khanh-cascade-m3-v3-review', 0.90, 'ignore', 'automatic')


def _audit_evidence(entry, candidates, rule):
    cleaned = clean_entry(entry)
    authors = set(cleaned['author_keys'])
    top = []
    for raw, candidate in candidates:
        top.append(dict(
            ref_arxiv_id=raw['ref_arxiv_id'], title=raw['ref_title'], authors=raw['ref_authors'],
            title_jaccard=_title_jaccard(cleaned['title_clean'], candidate['title_clean']),
            shared_author_keys=sorted(authors.intersection(candidate['author_keys'])),
        ))
    top.sort(key=lambda row: (-row['title_jaccard'], -len(row['shared_author_keys']), row['ref_arxiv_id']))
    return dict(published_rule=rule, title=entry['title'], authors=entry['authors'], doi=entry['doi'],
                cited_arxiv_ids=cleaned['cited_arxiv_ids'], candidate_count=len(top), top_candidates=top[:5])


def adjudicate_publication(pid, entries, references, published, reviews, trace, readiness):
    """Keep weak exclusions open and record evidence for both disputed v3 groups."""
    if readiness not in {'READY', 'READY_EMPTY'} or bool(references) != (readiness == 'READY'):
        raise ValueError(f'Unverified candidate pool for {pid}')
    computed, _ = label_publication_entries(pid, entries, references, CONFIG)
    entries_by_key = {_key(entry): entry for entry in entries}
    labels = []
    checks = []
    clean_pool = None
    for label in computed:
        key = _key(label)
        old = published[key]
        old_rule = json.loads(old['evidence']).get('rule')
        weak = old['status'] == 'NO_MATCH' and old['rule_version'] == 'khanh-cascade-m3-v3'
        disputed = weak and old_rule in DISPUTED_RULES
        review = reviews.get(key)
        result = (_reviewed_label(label, review) if review
                  else _keep_unresolved(label, old, old_rule, trace.get(key, {})))
        if disputed:
            if clean_pool is None:
                clean_pool = [(ref, clean_reference(ref)) for ref in references]
            evidence = _audit_evidence(entries_by_key[key], clean_pool, old_rule)
            checks.append(dict(arxiv_id=pid, citation_key=key[1], status=result['status'],
                               groundtruth_arxiv_id=result['groundtruth_arxiv_id'],
                               m1_readiness=readiness, **evidence))
        labels.append(result)
    validate_labels(labels, entries, references)
    return labels, checks


def summarize_disputed(rows):
    groups = {rule: Counter() for rule in sorted(DISPUTED_RULES)}
    for row in rows:
        groups[row['published_rule']][row['status']] += 1
    return groups
