"""Publication-local bibliography identity, field union and citation key mapping."""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import fields
from functools import lru_cache
from itertools import combinations

from .contracts import BibliographyExtraction, BibEntry, BibOccurrence, Diagnostic, FieldConflict, IdentityDecision, UnifiedBibliography


def _hash(value: object) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def _plain(value: str | None) -> str:
    accents={"'":"\u0301",'`':'\u0300','^':'\u0302','"':'\u0308','~':'\u0303',
             '=':'\u0304','.':'\u0307','u':'\u0306','v':'\u030c','H':'\u030b',
             'r':'\u030a','c':'\u0327','k':'\u0328'}
    value=re.sub(r"\\(['`^\"~=.uvHrck])\s*(?:\{([A-Za-z])\}|([A-Za-z]))",
        lambda m:unicodedata.normalize('NFC',(m[2] or m[3])+accents[m[1]]),value or '')
    value = re.sub(r"\\(?:textbf|textit|emph|mathrm|mbox)\s*{", "{", value or "")
    value = value.replace("{", "").replace("}", "").replace("~", " ").replace("\\ ", " ")
    value=value.replace(r'\&','&').replace(r'\_','_').replace(r'\%','%')
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


@lru_cache(maxsize=8192)
def _title_identity(value: str | None) -> str:
    """Normalize typography in prose while preserving math/literal meaning."""
    if not value:return ''
    from .normalize import _clean,_protected_end,_math_end,_BEGIN,_END,_MATH_ENVS,_environment_end,_COMMAND
    try:
        text=_clean(value);parts=[];prose=[];i=0
        def flush():
            if prose:
                normalized=_plain(''.join(prose))
                if normalized:parts.append(('prose',normalized))
                prose.clear()
        while i<len(text):
            end=_protected_end(text,i)
            if end is not None:
                flush();parts.append(('literal',text[i:end]));i=end;continue
            if text[i]=='$':
                end=_math_end(text,i+1,'$')+1
                flush();parts.append(('math',text[i:end]));i=end;continue
            begin=_BEGIN.match(text,i)
            if begin and begin[1] in _MATH_ENVS:
                end=_END.match(text,_environment_end(text,begin.end(),begin[1])).end()
                flush();parts.append(('math',text[i:end]));i=end;continue
            control=_COMMAND.match(text,i)
            if control and control[1].isalpha() and control[1] not in ('v','u','H','c','r','k'):
                # Unknown command names and their argument grouping are not
                # ordinary title prose; preserve all original syntax/case.
                return 'opaque:'+unicodedata.normalize('NFC',value)
            if control:
                prose.append(control[0]);i=control.end();continue
            prose.append(text[i]);i+=1
        flush()
        return json.dumps(parts,ensure_ascii=False,separators=(',',':')) if parts else ''
    except ValueError:
        # A malformed source title is never repaired by deleting math syntax.
        return 'raw:'+unicodedata.normalize('NFC',value)


def _doi(value: str | None) -> str:
    return re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", (value or "").strip(), flags=re.I).casefold()


def _author_compatible(a1: str, a2: str) -> bool:
    if a1 == a2:
        return True
    p1 = [re.sub(r'[^\w\.-]', '', p).rstrip('.') for p in a1.split() if re.sub(r'[^\w\.-]', '', p).rstrip('.')]
    p2 = [re.sub(r'[^\w\.-]', '', p).rstrip('.') for p in a2.split() if re.sub(r'[^\w\.-]', '', p).rstrip('.')]
    if not p1 or not p2:
        return False
    if p1[-1] != p2[-1]:
        return False
    f1, f2 = p1[0], p2[0]
    if f1 != f2:
        if len(f1) > 1 and len(f2) > 1:
            return False
        if f1[0] != f2[0]:
            return False
    m1 = p1[1:-1]
    m2 = p2[1:-1]
    if not m1 or not m2:
        return True
    if len(m1) == len(m2):
        for x, y in zip(m1, m2):
            if x == y:
                continue
            if len(x) > 1 and len(y) > 1:
                return False
            if x[0] != y[0]:
                return False
        return True
    return False


def _authors_compatible(la: tuple[str, ...], ra: tuple[str, ...]) -> bool:
    if not la or not ra or len(la) != len(ra):
        return False
    return all(_author_compatible(x, y) for x, y in zip(la, ra))

@lru_cache(maxsize=16384)
def _plain_author(a: str | None) -> str:
    a = re.sub(r"\b([A-Za-z])\.(?=[A-Za-z]\.)",r"\1. ",a or "")
    a = _plain(a)
    if ',' in a:
        parts = [p.strip() for p in a.split(',') if p.strip()]
        if len(parts) == 2:
            a = f'{parts[1]} {parts[0]}'
    return a


def _identity(occ: BibOccurrence) -> tuple[str, tuple[str, tuple[str, ...], int | None]]:
    entry = occ.entry
    assert entry is not None
    return _doi(entry.doi), (_title_identity(entry.title), tuple(_plain_author(a) for a in entry.authors), entry.year)


def _decision(arxiv_id: str, pair: list[BibOccurrence], outcome: str, rule: str, evidence: str,
              review: IdentityDecision | None = None) -> IdentityDecision:
    ids = sorted(o.occurrence_id for o in pair)
    return IdentityDecision(decision_id=_hash([arxiv_id, ids, outcome, rule]), arxiv_id=arxiv_id,
                            occurrence_ids=ids, source_fingerprints={o.occurrence_id: o.source_fingerprint for o in pair},
                            outcome=outcome, rule=rule, evidence=evidence,
                            reviewer=review.reviewer if review else None,
                            input_snapshot_id=review.input_snapshot_id if review else None,
                            code_revision=review.code_revision if review else "identity_v2")


def unify_entries(arxiv_id: str, extractions: list[BibliographyExtraction], *,
                  review_decisions: list[IdentityDecision] | None = None) -> UnifiedBibliography:
    """Unify one publication's entries and return version-specific citation key mappings."""
    if any(e.arxiv_id != arxiv_id for e in extractions):
        raise ValueError("Extraction publication mismatch")
    occurrences = sorted((o for e in extractions for o in e.occurrences), key=lambda o: o.occurrence_id)
    if any(o.arxiv_id != arxiv_id for o in occurrences):
        raise ValueError("Occurrence publication mismatch")
    if len({o.occurrence_id for o in occurrences}) != len(occurrences):
        raise ValueError("Duplicate occurrence IDs")
    diagnostics = [d for e in extractions for d in e.diagnostics]
    good = [o for o in occurrences if o.entry is not None]
    by_id = {o.occurrence_id: o for o in good}
    identities={o.occurrence_id:_identity(o) for o in good}
    def identity(occ):return identities[occ.occurrence_id]
    reviews: dict[frozenset[str], IdentityDecision] = {}
    for review in review_decisions or []:
        key = frozenset(review.occurrence_ids)
        if review.arxiv_id != arxiv_id or len(key) < 2 or any(i not in by_id for i in key):
            continue
        if not review.reviewer or not review.evidence or not review.input_snapshot_id:
            continue
        if any(review.source_fingerprints.get(i) != by_id[i].source_fingerprint for i in key):
            continue
        if review.outcome in {"merge", "keep_separate"}:
            for pair in combinations(sorted(key), 2):
                reviews[frozenset(pair)] = review
    parent = {o.occurrence_id: o.occurrence_id for o in good}
    members = {o.occurrence_id: {o.occurrence_id} for o in good}
    cluster_dois: dict[str, set[str]] = {}
    for o in good:
        d = identity(o)[0]
        cluster_dois[o.occurrence_id] = {d} if d else set()
    keep_pairs = {pair for pair, review in reviews.items() if review.outcome == "keep_separate"}

    def root(identifier: str) -> str:
        while parent[identifier] != identifier:
            parent[identifier] = parent[parent[identifier]]
            identifier = parent[identifier]
        return identifier

    def join(a: str, b: str, *, force: bool = False) -> bool:
        ra, rb = root(a), root(b)
        if ra == rb: return True
        if keep_pairs and any(frozenset((left, right)) in keep_pairs for left in members[ra] for right in members[rb]):
            return False
        combined_dois = cluster_dois[ra] | cluster_dois[rb]
        if not force and len(combined_dois) > 1:
            return False
        if rb < ra: ra, rb = rb, ra
        parent[rb] = ra
        members[ra] |= members.pop(rb)
        cluster_dois[ra] = combined_dois
        cluster_dois.pop(rb, None)
        return True

    # DOI groups are authoritative. A DOI-less entry may join only one DOI cluster.
    doi_groups: dict[str, list[BibOccurrence]] = defaultdict(list)
    for occ in good:
        doi = identity(occ)[0]
        if doi: doi_groups[doi].append(occ)
    decisions: list[IdentityDecision] = []
    for group in doi_groups.values():
        for occ in group[1:]:
            pair = [group[0], occ]
            if join(group[0].occurrence_id, occ.occurrence_id):
                decisions.append(_decision(arxiv_id, pair, "merge", "identity_v1.doi", "Same normalized DOI"))
            else:
                review = reviews.get(frozenset(o.occurrence_id for o in pair))
                if review:
                    decisions.append(_decision(arxiv_id, pair, "keep_separate", "review", review.evidence, review))

    # Identical complete source entries are direct evidence even when the
    # extractor cannot recover authors. A bare key or truncated list is not.
    raw_groups: dict[tuple[str, str], list[BibOccurrence]] = defaultdict(list)
    for occ in good:
        if not occ.original_key or not occ.entry.title:
            continue
        ordinary = (occ.entry.year is not None and
                    re.match(r'\s*(?:\\bibitem(?:\[[^\]]*\])?\{[^}]+\}|@\w+\s*\{[^,]+,)\s*\S', occ.raw))
        # In Harvmac references, an explicit institutional report number can
        # identify an unchanged entry even if no publication year is stated.
        plain_report = (occ.entry.authors and re.match(r'\s*\\lref\s*\\[A-Za-z@]+\s*\{', occ.raw)
                        and re.search(r'(?m)^[ \t]*[A-Z][A-Z0-9-]+-\d{2,4}/\d{1,5}\.?[ \t]*\r?$', occ.raw))
        if (ordinary or plain_report) and not re.search(r'\b(?:et\s+al\.?|others)\b', occ.raw, re.I):
            raw_groups[(occ.original_key, occ.raw)].append(occ)
    for group in raw_groups.values():
        anchor = group[0]
        for occ in group[1:]:
            if occ.entry != anchor.entry or root(anchor.occurrence_id) == root(occ.occurrence_id):
                continue
            pair = [anchor, occ]
            if join(anchor.occurrence_id, occ.occurrence_id):
                decisions.append(_decision(arxiv_id, pair, "merge", "identity_v1.exact_raw_and_key",
                                           "Byte-identical reference entry, key and parsed fields"))

    # An explicit arXiv identifier is publication identity evidence, unlike a
    # citation key or abbreviated author. Keep title/year/DOI bridge guards.
    arxiv_groups: dict[str,list[BibOccurrence]] = defaultdict(list)
    for occ in good:
        entry=occ.entry;identifiers=set()
        for value in (entry.url or '',entry.doi or '',entry.journal or ''):
            for match in re.finditer(r'(?<![\w.-])(?:arxiv\.org/(?:abs|pdf)/|arxiv[:/](?:\s*)|10\.48550/arxiv\.)'
                r'((?:[a-z-]+(?:\.[a-z-]+)?/)?(?:\d{4}\.\d{4,5}|\d{7}))(?:v\d+)?',value,re.I):
                identifiers.add(match[1].lower())
        if len(identifiers)==1:arxiv_groups[next(iter(identifiers))].append(occ)
    for group in arxiv_groups.values():
        if len({identity(o)[0] for o in group if identity(o)[0]})>1:continue
        anchor=group[0]
        for occ in group[1:]:
            if root(anchor.occurrence_id)==root(occ.occurrence_id):continue
            _,(at,_,ay)=identity(anchor);_,(bt,_,by)=identity(occ)
            if (at and bt and at!=bt) or (ay is not None and by is not None and ay!=by):continue
            if join(anchor.occurrence_id,occ.occurrence_id):
                decisions.append(_decision(arxiv_id,[anchor,occ],'merge','identity_v2.arxiv',
                    'Same explicit arXiv identifier with no title/year/DOI conflict'))

    signatures: dict[tuple[str, tuple[str, ...], int], list[BibOccurrence]] = defaultdict(list)
    for occ in good:
        _, (title, authors, year) = identity(occ)
        # Identical abbreviated names are evidence; a truncated author list is not.
        if title and authors and year is not None and (
            occ.authors_complete or (
                any(re.search(r"(?:^|\s)[a-z]\.(?=\s|$)", name) for name in authors)
                and not any(re.search(r"\b(?:et\s+al\.?|others)\b", name, re.I) for name in authors)
            )
        ):
            if not any(re.search(r"\b(?:et\s+al\.?|others)\b", name, re.I) for name in authors):
                signatures[(title, authors, year)].append(occ)
    pending_pairs: set[tuple[str, str]] = set()
    for group in signatures.values():
        dois = {identity(o)[0] for o in group if identity(o)[0]}
        if len(dois) > 1:
            for occ in group:
                if not identity(occ)[0]:
                    for other in group:
                        if identity(other)[0]:
                            pending_pairs.add(tuple(sorted((occ.occurrence_id, other.occurrence_id))))
            continue
        anchor = group[0]
        for occ in group[1:]:
            pair = [anchor, occ]
            review = reviews.get(frozenset(o.occurrence_id for o in pair))
            if review and review.outcome == "keep_separate":
                decisions.append(_decision(arxiv_id, pair, "keep_separate", "review", review.evidence, review))
                continue
            if join(anchor.occurrence_id, occ.occurrence_id):
                decisions.append(_decision(arxiv_id, pair, "merge", "identity_v1.exact_authors_title_year",
                                           "Same normalized title, identical ordered authors and year"))

    reviewed_dois: dict[str, set[str]] = defaultdict(set)
    for pair, review in reviews.items():
        if review.outcome != "merge" or len(review.occurrence_ids) != 2:
            continue
        for identifier in pair:
            if not identity(by_id[identifier])[0]:
                reviewed_dois[identifier].update(identity(by_id[other])[0] for other in pair - {identifier}
                                                 if identity(by_id[other])[0])
    contradictory_reviews = {identifier for identifier, dois in reviewed_dois.items() if len(dois) > 1}
    for pair, review in sorted(reviews.items(), key=lambda item: sorted(item[0])):
        left, right = (by_id[i] for i in sorted(pair))
        if review.outcome == "keep_separate":
            decisions.append(_decision(arxiv_id, [left, right], review.outcome, "review", review.evidence, review))
            continue
        if pair & contradictory_reviews:
            pending_pairs.add(tuple(sorted(pair)))
            continue
        combined = members[root(left.occurrence_id)] | members[root(right.occurrence_id)]
        dois = {identity(by_id[i])[0] for i in combined if identity(by_id[i])[0]}
        if len(dois) > 1 and not combined.issubset(set(review.occurrence_ids)):
            pending_pairs.add(tuple(sorted(pair)))
            continue
        if join(left.occurrence_id, right.occurrence_id, force=True):
            decisions.append(_decision(arxiv_id, [left, right], review.outcome, "review", review.evidence, review))

    # Missing year or incomplete authors can be reviewed, but never merged by key alone.
    title_groups: dict[str, list[BibOccurrence]] = defaultdict(list)
    for occ in good:
        title = identity(occ)[1][0]
        if title: title_groups[title].append(occ)
    for group in title_groups.values():
        for index, left in enumerate(group):
            for right in group[index + 1:]:
                if root(left.occurrence_id) == root(right.occurrence_id): continue
                ld, (lt, la, ly) = identity(left)
                rd, (rt, ra, ry) = identity(right)
                if ld and rd and ld != rd: continue
                if la and ra and la != ra and left.authors_complete and right.authors_complete: continue
                if ly is not None and ry is not None and ly != ry: continue
                if (la and ra and la == ra) or not left.authors_complete or not right.authors_complete or not la or not ra:
                    pending_pairs.add(tuple(sorted((left.occurrence_id, right.occurrence_id))))

    for ids in sorted(pending_pairs):
        left, right = (by_id[i] for i in ids)
        if root(ids[0]) == root(ids[1]): continue
        review = reviews.get(frozenset(ids))
        if review:
            if review.outcome == "keep_separate":
                continue
        decisions.append(_decision(arxiv_id, [left, right], "pending", "identity_v1.ambiguous",
                                   "Same title with incomplete identity evidence or DOI bridge"))
        diagnostics.append(Diagnostic(code="REFERENCE_IDENTITY_REVIEW", severity="error",
                                      message=f"Review identity: {ids[0]} / {ids[1]}", arxiv_id=arxiv_id,
                                      affected_versions=sorted({left.version, right.version})))

    clusters: dict[str, list[BibOccurrence]] = defaultdict(list)
    for occ in good: clusters[root(occ.occurrence_id)].append(occ)
    entries: list[BibEntry] = []
    conflicts: list[FieldConflict] = []
    canonical: dict[str, str] = {}
    used: set[str] = set()
    for cluster in sorted(clusters.values(), key=lambda c: min(o.occurrence_id for o in c)):
        cluster.sort(key=lambda o: o.occurrence_id)
        key = min(o.original_key or o.entry.citation_key for o in cluster)
        if key in used:
            key += "__" + _hash([arxiv_id, sorted(o.occurrence_id for o in cluster)])
        used.add(key)
        for occ in cluster: canonical[occ.occurrence_id] = key
        selected = {}
        for field in fields(BibEntry):
            name = field.name
            if name in {"arxiv_id", "citation_key"}: continue
            candidates = [(getattr(o.entry, name), o) for o in cluster if getattr(o.entry, name)]
            if not candidates:
                selected[name] = [] if name == "authors" else None
                continue
            candidates.sort(key=lambda item: (-sum(bool(getattr(item[1].entry, f.name)) for f in fields(BibEntry)),
                                              item[1].version, item[1].occurrence_id))
            selected[name] = candidates[0][0]
            values = {json.dumps(v, ensure_ascii=False) for v, _ in candidates}
            if len(values) > 1:
                conflicts.append(FieldConflict(arxiv_id=arxiv_id, occurrence_ids=[o.occurrence_id for o in cluster],
                                               field_name=name, values=sorted(values),
                                               selected_value=json.dumps(selected[name], ensure_ascii=False),
                                               resolution="Most populated source, earliest version, occurrence ID"))
        entries.append(BibEntry(arxiv_id=arxiv_id, citation_key=key, **selected))
    key_targets: dict[tuple[int, str], set[str]] = defaultdict(set)
    lower_targets: dict[tuple[int, str], set[str]] = defaultdict(set)
    for occ in good:
        if occ.original_key:
            key_targets[(occ.version, occ.original_key)].add(canonical[occ.occurrence_id])
            lower_targets[(occ.version, occ.original_key.casefold())].add(canonical[occ.occurrence_id])
    key_map = {}
    for pair, targets in sorted(key_targets.items()):
        if len(targets) == 1:
            key_map[pair] = next(iter(targets))
        else:
            diagnostics.append(Diagnostic(code="KEY_CONFLICT", severity="error", message=f"Ambiguous citation key {pair[1]}",
                                          arxiv_id=arxiv_id, version=pair[0], affected_versions=[pair[0]]))
    for pair, targets in sorted(lower_targets.items()):
        if pair not in key_map and len(targets) == 1:
            key_map[pair] = next(iter(targets))
    decisions = list({decision.decision_id: decision for decision in decisions}.values())
    return UnifiedBibliography(arxiv_id=arxiv_id, entries=sorted(entries, key=lambda e: e.citation_key),
                               key_map=key_map, occurrences=occurrences, conflicts=conflicts,
                               identity_decisions=decisions, diagnostics=diagnostics)
