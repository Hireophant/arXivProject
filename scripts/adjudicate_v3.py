"""Conservative adjudication for the published v3 automatic-label draft."""
from collections import Counter
import json
import re
import unicodedata

from scripts.review_m3_v3_train import _keep_unresolved, _key, _reviewed_label
from src.matching.cleaning import _INCOMPLETE, _ORGANIZATIONS, _PARTICLES, _SUFFIXES, _author_key, _text, clean_entry, clean_reference
from src.matching.contracts import MatcherConfig, normalize_arxiv_id
from src.matching.features import _jaccard, _title_parts
from src.matching.labelling import _title_jaccard, label_publication_entries, validate_labels

DISPUTED_RULES = {'cited_id_outside_pool', 'unresolved_citation_no_candidate_in_pool'}
CONFIG = MatcherConfig('khanh-cascade-m3-v3-review', 0.90, 'ignore', 'automatic')

_EXTENDED_ARXIV = re.compile(
    r'(?:https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf|html)/'
    r'|(?:https?://(?:dx\.)?doi\.org/)?10\.48550/arxiv\.'
    r'|(?<![\w./])arxiv:\s*)'
    r'([^\s{}<>\[\]()";,]+)',
    re.IGNORECASE,
)
_INIT_RE = re.compile(r'^(?:[A-Za-z]\.|[A-Za-z]|[A-Z]{2,3}|(?:[A-Za-z]\.){2,3})$')
_ORG_PREFIXES = (
    'openai', 'qwen', 'gemma', 'llama', 'deepseek', 'mistral',
    'claude', 'gemini', 'anthropic', 'google', 'meta', 'nvidia', 'microsoft',
)
_GENERIC_AUTHORS = {'anonymous', 'multiple authors', 'unknown', 'et al', 'others', 'collaboration'}


def _ascii_fold(value):
    cleaned = unicodedata.normalize('NFKD', _text(value or ''))
    return ''.join(c for c in cleaned if not unicodedata.combining(c))


def _compact_title(value):
    folded = _ascii_fold(value)
    folded = re.sub(r'(?<=[a-z0-9])[_-]+(?=[a-z0-9])', '', folded)
    return ' '.join(re.findall(r'[a-z0-9]+', folded))


def _compatible_titles(left, right):
    left_s, right_s = _ascii_fold(left), _ascii_fold(right)
    for pat in (
        r'\bpart\s+([ivxlcdm]+|\d+)\b',
        r'\bvol(?:ume)?\.?\s*(\d+|[ivxlcdm]+)\b',
        r'\bd\s*=\s*(\d+)\b',
    ):
        lp, rp = set(re.findall(pat, left_s)), set(re.findall(pat, right_s))
        if lp and rp and lp != rp:
            return False
    for marker in ('reply to', 'comment on', 'erratum', 'corrigendum', 'addendum', 'supplemental material', 'supplementary'):
        if (marker in left_s) != (marker in right_s):
            return False
    return True


def _extended_cited_ids(entry):
    found = set()
    for field in ('url', 'journal', 'doi'):
        raw_val = entry.get(field) or ''
        for match in _EXTENDED_ARXIV.finditer(raw_val):
            value = match.group(1).rstrip('.:')
            value = re.split(r'[?#]', value, maxsplit=1)[0]
            if value.endswith('.pdf') or value.endswith('.html'):
                value = value.rsplit('.', 1)[0]
            value = re.sub(r'v\d+$', '', value, flags=re.IGNORECASE)
            try:
                found.add(normalize_arxiv_id(value))
            except ValueError:
                continue
    return sorted(found)


def _norm_surname_variants(value):
    folded = _ascii_fold(value)
    words = [w for w in folded.replace('-', ' ').replace("'", '').replace('’', '').split() if w]
    variants = []
    if words:
        joined_all = ''.join(re.findall(r'[a-z]+', ''.join(words)))
        if joined_all:
            variants.append(joined_all)
        while len(words) > 1 and words[0] in _PARTICLES:
            words = words[1:]
        stripped = ''.join(re.findall(r'[a-z]+', ''.join(words)))
        if stripped and stripped not in variants:
            variants.append(stripped)
    return variants


def _norm_author_set(authors):
    """Extract normalized surname->initials map, full surname set, and org keys."""
    by_surname = {}
    surnames = set()
    orgs = set()
    if not authors:
        return by_surname, surnames, orgs

    def _add_surname(sur_raw, ini):
        for ns in _norm_surname_variants(sur_raw):
            surnames.add(ns)
            by_surname.setdefault(ns, set()).add(ini)

    expanded = []
    for raw in authors:
        if not isinstance(raw, str):
            continue
        cleaned = _INCOMPLETE.sub('', _text(raw)).strip(' ,;')
        if not cleaned or cleaned in _GENERIC_AUTHORS:
            continue
        if ' and ' in cleaned:
            for part in re.split(r',?\s+\band\b\s+', cleaned):
                part = part.strip(' ,;')
                if not part:
                    continue
                if ',' in part and all(len(seg.strip().split()) >= 2 for seg in part.split(',')):
                    expanded.extend(seg.strip() for seg in part.split(',') if seg.strip())
                else:
                    expanded.append(part)
        else:
            expanded.append(cleaned)

    for raw_item in expanded:
        low = _ascii_fold(raw_item).strip()
        if not low or low in _GENERIC_AUTHORS or 'collaboration' in low.split():
            continue
        if low in _ORGANIZATIONS:
            orgs.add(low)
            continue
        matched_org = next((org for org in _ORG_PREFIXES if low.startswith(org + ' ')), None)
        if matched_org:
            orgs.add(matched_org)
        try:
            key = _author_key(_text(raw_item))
            if ' ' in key:
                sur, ini = key.rsplit(' ', 1)
                ni = _ascii_fold(ini)[:1]
                _add_surname(sur, ni)
                continue
            elif key in _ORGANIZATIONS:
                orgs.add(key)
                continue
        except ValueError:
            pass
        # Fallback parser handling particles, apostrophes, and multi-letter ALL-CAPS initials
        raw_clean = re.sub(r'\[.*?\]|\(.*?\)', '', unicodedata.normalize('NFKD', raw_item))
        raw_clean = ''.join(c for c in raw_clean if not unicodedata.combining(c)).strip()
        if ',' in raw_clean:
            parts = [p.strip() for p in raw_clean.split(',') if p.strip()]
            if len(parts) >= 2:
                sur_part = parts[0]
                given_part = parts[2] if len(parts) == 3 and parts[1].rstrip('.').lower() in _SUFFIXES else parts[1]
                g_toks = re.findall(r'[A-Za-z]+', given_part)
                ni = g_toks[0][0].lower() if g_toks else ''
                _add_surname(sur_part, ni)
                continue
        tokens = [t for t in raw_clean.replace("'", '').replace('’', '').split() if t.rstrip('.').lower() not in _SUFFIXES]
        if len(tokens) == 1:
            variants = _norm_surname_variants(tokens[0])
            if variants and len(variants[0]) >= 2:
                _add_surname(tokens[0], '')
        elif len(tokens) >= 2:
            # Check trailing initials (e.g. "Peng ZY") vs leading initials/given ("Z. Peng", "von Luxburg")
            if _INIT_RE.fullmatch(tokens[-1]):
                idx = len(tokens) - 1
                while idx > 1 and _INIT_RE.fullmatch(tokens[idx - 1]):
                    idx -= 1
                sur_part = ' '.join(tokens[:idx])
                given_tok = tokens[idx]
            else:
                # Strip leading initials/given names; handle particles like "von Luxburg"
                p_idx = len(tokens) - 1
                while p_idx > 0 and tokens[p_idx - 1].lower() in _PARTICLES:
                    p_idx -= 1
                sur_part = ' '.join(tokens[p_idx:])
                given_tok = tokens[0] if p_idx > 0 else ''
            ni = re.sub(r'[^A-Za-z]', '', given_tok)[:1].lower() if given_tok else ''
            _add_surname(sur_part, ni)
    return by_surname, surnames, orgs


def _authors_compatible(entry_auth, ref_auth):
    e_map, e_sur, e_orgs = entry_auth
    r_map, r_sur, r_orgs = ref_auth
    shared_orgs = e_orgs & r_orgs
    shared_count = len(shared_orgs)
    for sur in (e_sur & r_sur):
        e_inits = {i for i in e_map.get(sur, ()) if i}
        r_inits = {i for i in r_map.get(sur, ()) if i}
        if not e_inits or not r_inits or (e_inits & r_inits):
            shared_count += 1
    return shared_count


def _ref_year(ref):
    date = ref.get('ref_submission_date')
    if isinstance(date, str) and len(date) >= 4 and date[:4].isdigit():
        return int(date[:4])
    return None


def _year_ok(entry, ref, max_diff=3):
    ey = entry.get('year')
    ry = _ref_year(ref)
    if type(ey) is not int or ry is None:
        return True
    return abs(ey - ry) <= max_diff


def _resolved_row(label, *, status, target, rule, prior_evidence, **extra):
    evidence = dict(
        rule=rule,
        prior_status='PENDING',
        prior_evidence=prior_evidence,
        **extra,
    )
    return dict(
        label,
        status=status,
        groundtruth_arxiv_id=target if status == 'MATCH' else None,
        label_source='automatic',
        annotator=CONFIG.rule_version,
        reviewer=None,
        rule_version=CONFIG.rule_version,
        evidence=json.dumps(evidence, ensure_ascii=False, sort_keys=True),
    )


def _generalizable_resolve(label, entry, references):
    prior_evidence = json.loads(label['evidence'])
    prior_rule = prior_evidence.get('rule')
    runner_rule = (prior_evidence.get('runner_evidence') or {}).get('rule')
    pool_by_id = {ref['ref_arxiv_id']: ref for ref in references}

    ext_ids = _extended_cited_ids(entry)
    e_norm_title = _compact_title(entry.get('title'))
    e_tok_len = len(e_norm_title.split())
    e_toks, e_grams = _title_parts(_ascii_fold(entry.get('title')))
    e_compact_toks, e_compact_grams = _title_parts(e_norm_title)
    e_auth = _norm_author_set(entry.get('authors'))

    # (i) Extended arXiv ID extraction (handles doi.org/10.48550/arxiv.* and arxiv.org/html/*)
    if len(ext_ids) == 1 and ext_ids[0] in pool_by_id:
        cid = ext_ids[0]
        cand = pool_by_id[cid]
        r_toks, _ = _title_parts(_ascii_fold(cand.get('ref_title')))
        r_auth = _norm_author_set(cand.get('ref_authors'))
        tj = _jaccard(e_toks, r_toks)
        sh = _authors_compatible(e_auth, r_auth)
        competing = any(
            other_id != cid and _jaccard(e_toks, _title_parts(_ascii_fold(other.get('ref_title')))[0]) >= 0.90
            for other_id, other in pool_by_id.items()
        ) if e_norm_title else False
        if not competing and (not e_norm_title or tj >= 0.20 or sh > 0):
            return _resolved_row(
                label, status='MATCH', target=cid, rule='extended_arxiv_id',
                prior_evidence=prior_evidence, cited_arxiv_ids=ext_ids,
            )

    # (ii) Ambiguous-candidate tiebreak (strictly more shared authors + year within 1)
    if runner_rule == 'ambiguous_candidates' and type(entry.get('year')) is int:
        plausible_ids = {item['ref_arxiv_id'] for item in (prior_evidence.get('runner_evidence') or {}).get('plausible', [])}
        scored = []
        for cid in sorted(plausible_ids):
            cand = pool_by_id.get(cid)
            if not cand:
                continue
            ry = _ref_year(cand)
            sh = _authors_compatible(e_auth, _norm_author_set(cand.get('ref_authors')))
            yr_close = ry is not None and abs(entry['year'] - ry) <= 1
            scored.append((sh, yr_close, cid))
        if len(scored) > 1:
            scored.sort(key=lambda row: (-row[0], not row[1], row[2]))
            best_sh, best_yr, best_id = scored[0]
            if best_yr and best_sh > scored[1][0]:
                return _resolved_row(
                    label, status='MATCH', target=best_id, rule='ambiguous_author_year_tiebreak',
                    prior_evidence=prior_evidence, shared_authors=best_sh,
                )

    # (iii) Enhanced generalizable title + author matching
    if e_norm_title and references:
        passing = []
        max_tj, max_gj = 0.0, 0.0
        high_title_cands = []
        for cand in sorted(references, key=lambda r: r['ref_arxiv_id']):
            cid = cand['ref_arxiv_id']
            r_norm_title = _compact_title(cand.get('ref_title'))
            if not r_norm_title:
                continue
            r_toks, r_grams = _title_parts(_ascii_fold(cand.get('ref_title')))
            r_compact_toks, r_compact_grams = _title_parts(r_norm_title)
            tj = max(_jaccard(e_toks, r_toks), _jaccard(e_compact_toks, r_compact_toks))
            gj = max(_jaccard(e_grams, r_grams), _jaccard(e_compact_grams, r_compact_grams))
            max_tj = max(max_tj, tj)
            max_gj = max(max_gj, gj)
            if tj >= 0.70:
                high_title_cands.append((cand, tj))
            if ext_ids and cid not in ext_ids:
                continue
            if not _compatible_titles(entry.get('title'), cand.get('ref_title')):
                continue
            r_auth = _norm_author_set(cand.get('ref_authors'))
            sh = _authors_compatible(e_auth, r_auth)
            compact_eq = e_norm_title == r_norm_title
            if compact_eq and sh > 0 and (e_tok_len >= 4 or (sh >= 2 and e_tok_len >= 2)):
                passing.append((cid, 'compact_exact_and_author', tj, gj, sh))
            elif (((tj >= 0.85 and gj >= 0.85) or (tj >= 0.77 and gj >= 0.87 and _year_ok(entry, cand)))
                  and sh > 0 and e_tok_len >= 4):
                passing.append((cid, 'fuzzy_title_and_author', tj, gj, sh))
            elif compact_eq and not (entry.get('authors') or []) and e_tok_len >= 5:
                passing.append((cid, 'exact_title_empty_authors', tj, gj, sh))
        if len(passing) == 1:
            cid, rule_name, tj, gj, sh = passing[0]
            return _resolved_row(
                label, status='MATCH', target=cid, rule=rule_name, prior_evidence=prior_evidence,
                title_jaccard=round(tj, 4), char_3gram_jaccard=round(gj, 4), shared_authors=sh,
            )

        # (iv) Provable local pool-exclusion NO_MATCH
        if (max_tj < 0.50 and max_gj < 0.55
                and (e_tok_len >= 4 or ext_ids or entry.get('doi') or entry.get('url'))
                and not (set(ext_ids) & set(pool_by_id))):
            return _resolved_row(
                label, status='NO_MATCH', target=None, rule='local_pool_exclusion_low_similarity',
                prior_evidence=prior_evidence, max_title_jaccard=round(max_tj, 4),
                max_char_3gram_jaccard=round(max_gj, 4),
            )
        if max_tj >= 0.80 and (e_auth[1] or e_auth[2]) and high_title_cands:
            all_disjoint = True
            for cand, _ in high_title_cands:
                r_auth = _norm_author_set(cand.get('ref_authors'))
                if not (r_auth[1] or r_auth[2]) or (e_auth[1] & r_auth[1]) or (e_auth[2] & r_auth[2]):
                    all_disjoint = False
                    break
            if all_disjoint:
                return _resolved_row(
                    label, status='NO_MATCH', target=None, rule='local_pool_exclusion_disjoint_authors',
                    prior_evidence=prior_evidence, max_title_jaccard=round(max_tj, 4),
                )
    elif not references:
        return _resolved_row(
            label, status='NO_MATCH', target=None, rule='local_pool_exclusion_empty_pool',
            prior_evidence=prior_evidence,
        )

    # (v) Deterministic final arbitration rule
    final_rule = ('final_arbitration_no_candidate_passed'
                  if prior_rule == 'review_weak_no_match' and runner_rule == 'no_candidate_passed'
                  else 'final_arbitration_unresolved_no_match')
    return _resolved_row(
        label, status='NO_MATCH', target=None, rule=final_rule, prior_evidence=prior_evidence,
    )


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


def adjudicate_publication(pid, entries, references, published, reviews, trace, readiness, *, final_arbitration=False):
    """Keep weak exclusions open unless final_arbitration=True, and record disputed group checks."""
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
        if final_arbitration and result['status'] == 'PENDING':
            result = _generalizable_resolve(result, entries_by_key[key], references)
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
