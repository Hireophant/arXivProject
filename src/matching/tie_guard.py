"""Narrow tie-breaking guards and M2 field-repair helpers for M3 evaluation.

These helpers are intentionally opt-in and separate from the frozen M3
pipeline (`src/matching/features.py`, `src/matching/modeling.py`) so they can
be tested and benchmarked without changing default production behavior.
"""
from __future__ import annotations

from copy import deepcopy
from difflib import SequenceMatcher
import re
import unicodedata
from typing import Sequence

from .contracts import (
    CleanEntry,
    CleanReference,
    EntryRow,
    FEATURE_COLUMNS,
    FeatureRow,
    normalize_arxiv_id,
)

_EXPLICIT_AUTHOR_ARXIV_RE = re.compile(
    r"(?i)(?:https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/"
    r"|(?<![A-Za-z0-9./])arXiv\s*[:.]?\s*)"
    r"(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?)"
)
_STOPWORDS = frozenset({
    "a", "an", "and", "at", "by", "for", "from", "in", "into", "is",
    "of", "on", "or", "preprint", "arxiv", "the", "to", "via", "with",
})
_PAGE_RANGE_RE = re.compile(r"^(?:\d+\s*[-–—]+\s*\d+|no|pp?\.?\s*\d+.*)$", re.IGNORECASE)
_M2_LEAK_JOURNAL_RE = re.compile(
    r"^(?P<title>.+?)\.\s+(?P<journal>(?:Preprint(?:\.\s*Arxiv)?|Discrete\s+[^.]+|SIAM\s+[^.]+|Util\.\s*Math\.|Pacific\s+J\.\s*Math\.)[^.]*?)(?:\.\s*(?P<tail>.*))?$",
    re.IGNORECASE,
)


def _content_tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    norm = unicodedata.normalize("NFKC", text).lower()
    return {
        tok for tok in re.findall(r"[^\W_]+", norm)
        if len(tok) >= 3 and tok not in _STOPWORDS
    }


def _norm_ascii(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    stripped = re.sub(r"\\[a-zA-Z]+", " ", stripped)
    stripped = re.sub(r"[{}$\\^_~]", " ", stripped)
    stripped = re.sub(r"[^a-z0-9]+", " ", stripped.lower())
    return " ".join(stripped.split())


def compute_blob_partial(entry: EntryRow, reference: CleanReference | dict) -> float:
    """Compute partial substring similarity (0..100) between entry blob and reference title."""
    ref_title = _norm_ascii(reference.get("ref_title") or reference.get("title_clean"))
    if not ref_title:
        return 0.0
    authors_txt = _norm_ascii(" ".join(str(a) for a in (entry.get("authors") or [])))
    blob = " ".join(
        part for part in (
            _norm_ascii(entry.get("title")),
            _norm_ascii(entry.get("journal")),
            authors_txt,
        )
        if part
    )
    if not blob:
        return 0.0
    short, long_ = (ref_title, blob) if len(ref_title) <= len(blob) else (blob, ref_title)
    if short in long_:
        return 100.0
    m = len(short)
    best = 0.0
    matcher = SequenceMatcher(None, autojunk=False)
    matcher.set_seq1(short)
    step = max(1, m // 12)
    starts = list(range(0, len(long_) - m + 1, step))
    if (len(long_) - m) not in starts:
        starts.append(len(long_) - m)
    for start in starts:
        matcher.set_seq2(long_[start : start + m])
        ratio = matcher.ratio() * 100.0
        if ratio > best:
            best = ratio
    return best


def is_all_feature_tie(feature_rows: Sequence[FeatureRow]) -> bool:
    """Return True when an entry has >= 2 candidates and all share identical 7-feature vectors."""
    if len(feature_rows) < 2:
        return False
    first = tuple(feature_rows[0][col] for col in FEATURE_COLUMNS)
    return all(tuple(row[col] for col in FEATURE_COLUMNS) == first for row in feature_rows[1:])


def extract_single_author_arxiv_id(raw_authors: Sequence[str] | None) -> tuple[str | None, str | None]:
    """Return (normalized_arxiv_id, raw_author_element) iff exactly one author element has one arXiv-prefixed ID."""
    if not raw_authors:
        return None, None
    matched_elements: list[tuple[str, list[str]]] = []
    for author in raw_authors:
        if not isinstance(author, str):
            continue
        hits = [m.group(1) for m in _EXPLICIT_AUTHOR_ARXIV_RE.finditer(author)]
        if hits:
            matched_elements.append((author, hits))
    if len(matched_elements) != 1:
        return None, None
    author_text, hits = matched_elements[0]
    if len(hits) != 1:
        return None, None
    try:
        return normalize_arxiv_id(hits[0]), author_text
    except ValueError:
        return None, None


def has_evidence_conflict(
    entry: CleanEntry | EntryRow,
    candidate: CleanReference | dict,
    *,
    raw_author_element: str | None = None,
    candidate_id: str | None = None,
) -> bool:
    """Detect whether title, author, or explicit ID evidence contradicts the target candidate."""
    cited_ids = list(entry.get("cited_arxiv_ids") or [])
    target_id = candidate_id or candidate.get("ref_arxiv_id")
    if cited_ids and target_id and any(cid != target_id for cid in cited_ids):
        return True

    cand_title_tokens = _content_tokens(candidate.get("title_clean") or candidate.get("ref_title"))
    entry_title_tokens = _content_tokens(entry.get("title_clean") or entry.get("title"))
    if len(entry_title_tokens) >= 2 and len(cand_title_tokens) >= 2:
        if not (entry_title_tokens & cand_title_tokens):
            return True

    if raw_author_element:
        prose = _EXPLICIT_AUTHOR_ARXIV_RE.sub(" ", raw_author_element)
        prose_tokens = _content_tokens(prose)
        if len(prose_tokens) >= 3 and len(cand_title_tokens) >= 2:
            if not (prose_tokens & cand_title_tokens):
                entry_authors = set(entry.get("author_keys") or [])
                cand_authors = set(candidate.get("author_keys") or [])
                if not (entry_authors & cand_authors):
                    return True

    return False


def apply_narrow_id_tie_guard(
    entry: CleanEntry,
    feature_rows: Sequence[FeatureRow],
    pool_by_id: dict[str, CleanReference],
    ranked_ids: Sequence[str],
) -> tuple[list[str], str | None]:
    """Promote one arXiv-prefixed ID from raw authors only on all-feature ties without evidence conflicts."""
    if not is_all_feature_tie(feature_rows):
        return list(ranked_ids), None
    extracted_id, raw_elem = extract_single_author_arxiv_id(entry.get("authors"))
    if not extracted_id or extracted_id not in pool_by_id:
        return list(ranked_ids), None
    candidate = pool_by_id[extracted_id]
    if has_evidence_conflict(
        entry, candidate, raw_author_element=raw_elem, candidate_id=extracted_id
    ):
        return list(ranked_ids), None
    reordered = [extracted_id, *[rid for rid in ranked_ids if rid != extracted_id]]
    return reordered[:5], extracted_id


def apply_guarded_blob_partial_tie(
    entry: CleanEntry,
    feature_rows: Sequence[FeatureRow],
    pool_by_id: dict[str, CleanReference],
    ranked_ids: Sequence[str],
) -> tuple[list[str], bool]:
    """Break all-feature ties using blob_partial only when blob_partial separates candidates cleanly."""
    if not is_all_feature_tie(feature_rows):
        return list(ranked_ids), False
    cand_ids = [row["ref_arxiv_id"] for row in feature_rows]
    scored = {cid: compute_blob_partial(entry, pool_by_id[cid]) for cid in cand_ids}
    if len(set(scored.values())) <= 1:
        return list(ranked_ids), False
    ordered = sorted(cand_ids, key=lambda cid: (-scored[cid], cid))
    # Reject promoting a top candidate if its title/ID evidence conflicts directly with entry.
    top_id = ordered[0]
    if has_evidence_conflict(entry, pool_by_id[top_id], candidate_id=top_id):
        return list(ranked_ids), False
    return ordered[:5], ordered[:5] != list(ranked_ids)[:5]


def repair_m2_leaked_fields(entry: EntryRow) -> EntryRow:
    """Repair entries where an earlier M2 parse placed the title/journal/arXiv ID inside raw authors."""
    repaired = deepcopy(entry)
    authors = list(repaired.get("authors") or [])
    raw_title = (repaired.get("title") or "").strip()
    if not authors or (raw_title and not _PAGE_RANGE_RE.match(raw_title)):
        return repaired
    last = authors[-1] if isinstance(authors[-1], str) else ""
    if not last:
        return repaired

    extracted_id, _ = extract_single_author_arxiv_id([last])
    if extracted_id and len(authors) >= 2:
        cleaned_last = _EXPLICIT_AUTHOR_ARXIV_RE.sub("", last).strip(" .")
        match = _M2_LEAK_JOURNAL_RE.match(cleaned_last)
        if match:
            repaired["title"] = match.group("title").strip(" .")
            repaired["journal"] = match.group("journal").strip(" .")
        else:
            title_part = re.sub(r"\.\s*Preprint.*$", "", cleaned_last, flags=re.IGNORECASE).strip(" .")
            if len(title_part.split()) >= 2:
                repaired["title"] = title_part
        if not repaired.get("url"):
            repaired["url"] = f"https://arxiv.org/abs/{extracted_id}"
        repaired["authors"] = authors[:-1]
        return repaired

    match = _M2_LEAK_JOURNAL_RE.match(last)
    if match and len(authors) >= 2 and len(match.group("title").split()) >= 2:
        repaired["title"] = match.group("title").strip(" .")
        repaired["journal"] = match.group("journal").strip(" .")
        repaired["authors"] = authors[:-1]
    return repaired
