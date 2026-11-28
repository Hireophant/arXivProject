"""Khánh's light, non-mutating cleaning for m3-contract-1.0.

Names requiring an unconfirmed interpretation raise ValueError with the record
key. Callers should record the diagnostic and ask the owner, not invent a key.
"""
from __future__ import annotations

from copy import deepcopy
import re
import unicodedata

from .contracts import (
    CleanEntry, CleanReference, EntryRow, ReferenceRow,
    normalize_arxiv_id, validate_records,
)

_WRAPPERS = {
    'textbf', 'textit', 'textnormal', 'textrm', 'textsf', 'texttt', 'textsc',
    'emph', 'mbox', 'text', 'mathrm', 'mathbf', 'mathit', 'mathsf', 'mathtt',
    'ensuremath', 'underline',
}
_SYMBOLS = {
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'epsilon': 'ε',
    'theta': 'θ', 'lambda': 'λ', 'mu': 'μ', 'pi': 'π', 'sigma': 'σ',
    'phi': 'φ', 'omega': 'ω', 'Delta': 'Δ', 'Sigma': 'Σ', 'Omega': 'Ω',
    'times': '×', 'cdot': '·', 'pm': '±', 'leq': '≤', 'geq': '≥',
    'neq': '≠', 'infty': '∞', 'rightarrow': '→', 'ell': 'ℓ',
    'ae': 'æ', 'AE': 'Æ', 'oe': 'œ', 'OE': 'Œ', 'ss': 'ß', 'o': 'ø',
    'O': 'Ø', 'l': 'ł', 'L': 'Ł',
}
_ACCENTS = {"'": '\u0301', '`': '\u0300', '"': '\u0308', '^': '\u0302',
            '~': '\u0303', '=': '\u0304', '.': '\u0307', 'u': '\u0306',
            'v': '\u030c', 'H': '\u030b', 'c': '\u0327', 'r': '\u030a'}
_PARTICLES = {'van', 'von', 'de', 'del', 'der', 'den', 'da', 'di', 'du', 'la', 'le', "'t", '’t'}
_SUFFIXES = {'jr', 'sr', 'ii', 'iii', 'iv'}
# Confirmed by Khánh on 2026-11-15; unknown difficult names still require review.
_ORGANIZATIONS = {
    'openai', 'anthropic', 'google', 'nvidia', 'deepseek-ai', 'deepseek',
    'microsoft', 'xai', 'meta', 'ai@meta', 'minimax', 'github', 'gsma', 'nasa', '3gpp',
    'maa', 'cern', 'apple', 'amazon', 'ibm', 'intel',
    'openrouter', 'cohere', 'qwen', 'qwenteam', 'mistral', 'stability',
    'eleutherai', 'allenai', 'deepmind', 'alibaba', 'tencent', 'bytedance',
    'baidu', 'samsung', 'huawei', 'wikipedia', 'wikimedia', 'apache',
    'mozilla', 'ieee', 'acm', 'who', 'unesco', 'anonymous', 'cloudflare',
    'flyeco', 'kimi', 'langchain', 'redhatai', 'rakvi', 'unicef',
}
_COMPOUND_SURNAMES = {"d'avila garcez", 'van hee', 'de silva'}
_NAME_PARTS = {'le yu': ('yu', 'le')}
_INCOMPLETE = re.compile(r'(?i)(?<!\w)(?:et\s+al\.?|others)(?!\w)')
_UNICODE_DASHES = re.compile(r'[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]')
_CITED = re.compile(
    r'(?:https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/'
    r'|(?<![\w./])arxiv:\s*|(?<![\w/])10\.48550/arxiv\.)'
    r'([^\s{}<>\[\]()";,]+)', re.IGNORECASE,
)
_CITED_V2 = re.compile(
    r'(?:https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf|html)/'
    r'|(?:https?://(?:dx\.)?doi\.org/)?10\.48550/arxiv\.'
    r'|(?<![\w./])arxiv:\s*'
    r'|(?<![\w./])arxiv\.\s*(?=\d{4}[.-]\d{4,5}|[a-z][a-z0-9.-]*/\d{7}))'
    r'([^\s{}<>\[\]()";,]+)', re.IGNORECASE,
)
_CITED_IN_AUTHORS = re.compile(
    r'(?:(?<![\w./])arxiv:\s*|(?<![\w./])arxiv\.\s*(?=\d{4}[.-]\d{4,5}|[a-z][a-z0-9.-]*/\d{7}))'
    r'([^\s{}<>\[\]()";,]+)', re.IGNORECASE,
)
_ASCII_REPLACEMENTS = str.maketrans({
    'ø': 'o', 'ł': 'l', 'ß': 'ss', 'æ': 'ae', 'œ': 'oe', 'đ': 'd',
})
_INIT_TOKEN_RE = re.compile(r'^(?:[A-Za-z]\.|[A-Za-z]|[A-Z]{2,3}|(?:[A-Za-z]\.){2,3})$')
_ORG_PREFIXES = (
    'openai', 'qwen', 'gemma', 'llama', 'deepseek', 'mistral',
    'claude', 'gemini', 'anthropic', 'google', 'meta', 'nvidia', 'microsoft',
)
_GENERIC_AUTHORS = {'anonymous', 'multiple authors', 'unknown', 'et al', 'others', 'collaboration'}


def _latex_text(value: str, version: str = 'v2') -> str:
    """Unwrap presentation commands; retain unknown macros and their arguments."""
    def group(start: int) -> tuple[str, int]:
        depth, end = 1, start + 1
        while end < len(value):
            if value[end] == '\\':
                end += 2
                continue
            if value[end] == '{':
                depth += 1
            elif value[end] == '}':
                depth -= 1
                if depth == 0:
                    return value[start + 1:end], end + 1
            end += 1
        if version == 'v1':
            raise ValueError('unbalanced LaTeX group; review raw text')
        return value[start + 1:], len(value)

    out, index = [], 0
    while index < len(value):
        char = value[index]
        if char == '{':
            inner, index = group(index)
            out.append(_latex_text(inner, version=version))
        elif char == '}':
            if version == 'v1':
                raise ValueError('unbalanced LaTeX group; review raw text')
            index += 1
        elif char == '$':
            index += 1
        elif char == '~':
            out.append(' ')
            index += 1
        elif char != '\\' or index + 1 == len(value):
            out.append(char)
            index += 1
        else:
            index += 1
            match = re.match(r'[A-Za-z]+', value[index:])
            command = match.group() if match else value[index]
            index += len(command)
            if command in _ACCENTS:
                while index < len(value) and value[index].isspace():
                    index += 1
                if index < len(value) and value[index] == '{':
                    inner, index = group(index)
                    base = _latex_text(inner, version=version)
                else:
                    base = value[index:index + 1]
                    index += bool(base)
                if len(base) != 1:
                    raise ValueError('unsupported LaTeX accent; review raw text')
                out.append(unicodedata.normalize('NFC', base + _ACCENTS[command]))
            elif command in _WRAPPERS:
                while index < len(value) and value[index].isspace():
                    index += 1
                if index >= len(value) or value[index] != '{':
                    out.append('\\' + command)
                # The next iteration processes the nested group, without wrapper.
            elif command in _SYMBOLS:
                out.append(_SYMBOLS[command])
            elif command in ('(', ')', '[', ']'):
                pass
            elif command in (',', ';', ':', '!', ' ', '\\'):
                out.append(' ')
            elif command in ('&', '%', '_', '#', '$', '{', '}'):
                out.append(command)
            else:
                out.append('\\' + command)
                # Preserve semantics of unknown macros, e.g. \frac{a}{b}.
                while index < len(value) and value[index] == '{':
                    inner, index = group(index)
                    out.append('{' + inner + '}')
    return ''.join(out)


def _text(value: str | None, version: str = 'v2') -> str:
    raw_unwrapped = _latex_text(value or '', version=version)
    if version != 'v1':
        raw_unwrapped = _UNICODE_DASHES.sub('-', raw_unwrapped)
    return ' '.join(unicodedata.normalize('NFC', raw_unwrapped).lower().split())


def _author_key_v1(raw: str) -> str:
    name = raw
    if '\\' in name or '\ufffd' in name or re.search(r'\band\b', name):
        raise ValueError(f'author needs review (unsupported encoding/list): {raw!r}')
    if name in _ORGANIZATIONS:
        return name
    parts = name.split(',')
    if len(parts) == 2:
        surname, given = (p.strip() for p in parts)
    elif name in _NAME_PARTS:
        surname, given = _NAME_PARTS[name]
    elif any(name.endswith(' ' + surname) for surname in _COMPOUND_SURNAMES):
        surname = next(s for s in sorted(_COMPOUND_SURNAMES) if name.endswith(' ' + s))
        given = name[:-len(surname)].strip()
    elif len(parts) == 1:
        words = name.split()
        if len(words) < 2:
            raise ValueError(f'author needs owner policy (single name/organization): {raw!r}')
        surname, given = words[-1], ' '.join(words[:-1])
        if any(w.strip('.') in _PARTICLES or w.startswith(("d'", "d’")) for w in words[:-1]):
            raise ValueError(f'author needs owner policy (compound surname): {raw!r}')
    else:
        raise ValueError(f'author needs owner policy (suffix/name order): {raw!r}')
    if (not surname or not given or surname.rstrip('.') in _SUFFIXES
            or any(word.rstrip('.') in _SUFFIXES for word in given.split())
            or (len(surname.split()) != 1 and surname not in _COMPOUND_SURNAMES)):
        raise ValueError(f'author needs owner policy (surname/suffix): {raw!r}')
    if not all(c.isalpha() or c in " -'’" for c in surname) or not any(c.isalpha() for c in surname):
        raise ValueError(f'author needs review (surname): {raw!r}')
    tokens = re.findall(r'[^\W\d_]+', given, flags=re.UNICODE)
    if not tokens:
        raise ValueError(f'author needs review (initials): {raw!r}')
    return f"{surname} {''.join(token[0] for token in tokens)}"


def _author_key_v2(raw: str) -> str:
    name = raw
    if '\\' in name or '\ufffd' in name or re.search(r'\band\b', name):
        raise ValueError(f'author needs review (unsupported encoding/list): {raw!r}')
    name = re.sub(r'\[.*?\]|\(.*?\)', '', name).strip()
    name = _UNICODE_DASHES.sub('-', name).strip()
    if name.lower() in _ORGANIZATIONS:
        return name.lower()
    compact_match = re.match(r'^((?:[a-zA-Z]\.)+)([a-zA-Z\u00c0-\u024f\u0300-\u036f]+)$', name)
    if compact_match:
        given = compact_match.group(1)
        surname = compact_match.group(2)
        parts = []
    else:
        parts = [p.strip() for p in name.split(',') if p.strip()]
    if parts and len(parts) == 3 and (parts[1].rstrip('.').lower() in _SUFFIXES or parts[2].rstrip('.').lower() in _SUFFIXES):
        if parts[1].rstrip('.').lower() in _SUFFIXES:
            surname, given = parts[0], parts[2]
        else:
            surname, given = parts[0], parts[1]
    elif len(parts) == 2:
        surname, given = parts[0], parts[1]
        g_words = given.split()
        if g_words and g_words[-1].rstrip('.').lower() in _SUFFIXES:
            given = ' '.join(g_words[:-1])
    elif name in _NAME_PARTS:
        surname, given = _NAME_PARTS[name]
    elif any(name.endswith(' ' + s) for s in _COMPOUND_SURNAMES):
        surname = next(s for s in sorted(_COMPOUND_SURNAMES) if name.endswith(' ' + s))
        given = name[:-len(surname)].strip()
    elif len(parts) == 1:
        words = name.split()
        if len(words) < 2:
            raise ValueError(f'author needs owner policy (single name/organization): {raw!r}')
        if words[-1].rstrip('.').lower() in _SUFFIXES:
            words = words[:-1]
        if len(words) < 2:
            raise ValueError(f'author needs owner policy (single name/organization): {raw!r}')

        # Format: Surname Initials without comma (e.g. "Lin Z.", "Bao J.", "Xie H. S.", "'t Hooft G.", "van der Linde J.")
        split_idx = len(words) - 1
        while split_idx > 0 and re.fullmatch(r'[a-zA-Z]\.?', words[split_idx]):
            split_idx -= 1
        split_idx += 1  # First initial index

        if split_idx < len(words) and split_idx > 0:
            surname_candidate = ' '.join(words[:split_idx])
            sc_words = surname_candidate.split()
            if len(sc_words) == 1 or surname_candidate.lower() in _COMPOUND_SURNAMES or all(
                w.strip('.').lower() in _PARTICLES or w.lower().startswith(("d'", "d’"))
                for w in sc_words[:-1]
            ):
                surname = surname_candidate
                given = ' '.join(words[split_idx:])
            else:
                surname = None
        else:
            surname = None

        if surname is None:
            # Check compound surname with particles (e.g. "J. van der Linde", "P. del Moral")
            p_idx = len(words) - 1
            while p_idx > 1 and not re.fullmatch(r'[a-zA-Z]\.?', words[p_idx - 1]) and (
                words[p_idx - 1].lower() in _PARTICLES or words[p_idx - 1].lower().startswith(("d'", "d’"))
            ):
                p_idx -= 1

            if p_idx < len(words) - 1 and p_idx > 0:
                surname = ' '.join(words[p_idx:])
                given = ' '.join(words[:p_idx])
            elif any(name.endswith(' ' + s) for s in _COMPOUND_SURNAMES):
                surname = next(s for s in sorted(_COMPOUND_SURNAMES) if name.endswith(' ' + s))
                given = name[:-len(surname)].strip()
            else:
                surname = words[-1]
                given = ' '.join(words[:-1])
    elif not compact_match:
        raise ValueError(f'author needs owner policy (suffix/name order): {raw!r}')

    surname = surname.strip().rstrip('.')
    given = given.strip()
    if not surname or not given or surname.rstrip('.').lower() in _SUFFIXES:
        raise ValueError(f'author needs owner policy (surname/suffix): {raw!r}')

    s_words = surname.split()
    if len(s_words) > 1:
        is_compound = surname.lower() in _COMPOUND_SURNAMES or all(
            w.strip('.').lower() in _PARTICLES or w.lower().startswith(("d'", "d’"))
            for w in s_words[:-1]
        )
        if not is_compound:
            raise ValueError(f'author needs owner policy (compound surname): {raw!r}')

    if not all(c.isalpha() or unicodedata.category(c) in ('Mn', 'Mc') or c in " -'’" for c in surname) or not any(c.isalpha() for c in surname):
        raise ValueError(f'author needs review (surname): {raw!r}')

    tokens = re.findall(r'[^\W\d_]+', given, flags=re.UNICODE)
    if not tokens:
        raise ValueError(f'author needs review (initials): {raw!r}')
    return f"{surname} {''.join(token[0] for token in tokens)}"


def _author_key(raw: str, version: str = 'v2') -> str:
    if version == 'v1':
        return _author_key_v1(raw)
    return _author_key_v2(raw)


def _authors(
    authors: list[str] | None,
    diagnostics: list[dict] | None = None,
    record_info: dict | None = None,
    version: str = 'v2',
) -> tuple[list[str], bool]:
    keys, incomplete = set(), False
    if not authors:
        return [], False
    for idx, raw in enumerate(authors):
        name = _text(raw, version=version)
        inc = bool(_INCOMPLETE.search(name))
        incomplete |= inc
        name = _INCOMPLETE.sub('', name).strip(' ,;')
        if not name:
            continue
        try:
            keys.add(_author_key(name, version=version))
        except ValueError as exc:
            if version == 'v1':
                raise
            incomplete = True
            if diagnostics is not None:
                info = record_info or {}
                diagnostics.append({
                    'arxiv_id': info.get('arxiv_id'),
                    'key_or_ref': info.get('key_or_ref'),
                    'record_type': info.get('table', 'unknown'),
                    'author_index': idx,
                    'raw_author': raw,
                    'error_reason': str(exc),
                    'policy_version': 'khanh-author-per-name-v2',
                    'review_status': 'PENDING_REVIEW',
                })
    return sorted(keys), incomplete


def _fold_text(text: str) -> str:
    normalized = unicodedata.normalize('NFKD', text.lower().translate(_ASCII_REPLACEMENTS))
    stripped = ''.join(ch for ch in normalized if not unicodedata.combining(ch))
    return ' '.join(stripped.split())


def ascii_fold(value: str | None, version: str = 'v2') -> str:
    """Fold Unicode accents/special Latin characters to ASCII on normalized text."""
    if not value:
        return ''
    return _fold_text(_text(value, version=version))


def compact_title(value: str | None, version: str = 'v2') -> str:
    """Fold title and join internal formula separators like Bi_2Te_3 -> bi2te3."""
    folded = ascii_fold(value, version=version)
    folded = re.sub(r'(?<=[a-z0-9])[_-]+(?=[a-z0-9])', '', folded)
    return ' '.join(re.findall(r'[a-z0-9]+', folded))


def _compact_from_folded(folded: str) -> str:
    joined = re.sub(r'(?<=[a-z0-9])[_-]+(?=[a-z0-9])', '', folded)
    return ' '.join(re.findall(r'[a-z0-9]+', joined))


def _parse_year_int(value: object) -> int | None:
    if type(value) is int and 1900 <= value <= 2100:
        return value
    return None


def _parse_ref_year_int(ref_submission_date: str | None) -> int | None:
    if isinstance(ref_submission_date, str) and len(ref_submission_date) >= 4 and ref_submission_date[:4].isdigit():
        year = int(ref_submission_date[:4])
        if 1900 <= year <= 2100:
            return year
    return None


def _norm_surname_variants(value: str) -> list[str]:
    folded = _fold_text(value)
    words = [w for w in folded.replace('-', ' ').replace("'", '').replace('’', '').split() if w]
    variants: list[str] = []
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


def _author_fallback_tokens(
    authors: list[str] | None,
    author_keys: list[str] | None = None,
    version: str = 'v2',
) -> tuple[list[str], list[str]]:
    """Return (authors_folded, author_fallback_tokens) deterministically without modifying author_keys."""
    authors_folded = sorted({_fold_text(k) for k in (author_keys or ()) if _fold_text(k)})
    fallback: set[str] = set()
    for key in author_keys or ():
        folded_key = _fold_text(key)
        if not folded_key:
            continue
        if folded_key in _ORGANIZATIONS:
            fallback.add(folded_key)
        elif ' ' in folded_key:
            sur = folded_key.rsplit(' ', 1)[0]
            fallback.update(_norm_surname_variants(sur))
    if not authors:
        return authors_folded, sorted(fallback)

    expanded: list[str] = []
    for raw in authors:
        if not isinstance(raw, str) or '\ufffd' in raw:
            continue
        if _CITED_IN_AUTHORS.search(raw):
            continue
        cleaned = _INCOMPLETE.sub('', _text(raw, version=version)).strip(' ,;')
        if not cleaned or _fold_text(cleaned) in _GENERIC_AUTHORS:
            continue
        if re.search(r'\band\b', cleaned):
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

    for item in expanded:
        if '\ufffd' in item:
            continue
        low = _fold_text(item)
        if not low or low in _GENERIC_AUTHORS or 'collaboration' in low.split():
            continue
        if low in _ORGANIZATIONS:
            fallback.add(low)
            continue
        matched_org = next((org for org in _ORG_PREFIXES if low.startswith(org + ' ')), None)
        if matched_org:
            fallback.add(matched_org)
        try:
            key = _author_key(item, version=version)
            folded_key = _fold_text(key)
            if folded_key in _ORGANIZATIONS:
                fallback.add(folded_key)
            elif ' ' in folded_key:
                fallback.update(_norm_surname_variants(folded_key.rsplit(' ', 1)[0]))
            continue
        except ValueError:
            pass

        raw_clean = re.sub(r'\[.*?\]|\(.*?\)', '', unicodedata.normalize('NFKD', item.translate(_ASCII_REPLACEMENTS)))
        raw_clean = ''.join(c for c in raw_clean if not unicodedata.combining(c)).strip()
        if ',' in raw_clean:
            parts = [p.strip() for p in raw_clean.split(',') if p.strip()]
            if len(parts) >= 2:
                fallback.update(_norm_surname_variants(parts[0]))
                continue
        tokens = [
            t for t in raw_clean.replace("'", '').replace('’', '').split()
            if t.rstrip('.').lower() not in _SUFFIXES
        ]
        if len(tokens) == 1:
            if re.fullmatch(r'[A-Za-z-]+', tokens[0]):
                for variant in _norm_surname_variants(tokens[0]):
                    if len(variant) >= 2:
                        fallback.add(variant)
        elif 2 <= len(tokens) <= 6:
            if _INIT_TOKEN_RE.fullmatch(tokens[-1]):
                idx = len(tokens) - 1
                while idx > 1 and _INIT_TOKEN_RE.fullmatch(tokens[idx - 1]):
                    idx -= 1
                sur_part = ' '.join(tokens[:idx])
            else:
                p_idx = len(tokens) - 1
                while p_idx > 0 and tokens[p_idx - 1].lower() in _PARTICLES:
                    p_idx -= 1
                sur_part = ' '.join(tokens[p_idx:])
            fallback.update(_norm_surname_variants(sur_part))

    return authors_folded, sorted(t for t in fallback if t.strip())


def _first_author_surname(authors: list[str] | None, version: str = 'v2') -> str | None:
    """Reuse the cleaner's name policy while preserving the raw author order.

    In v2: If the first author is unparseable or unrecognized, returns None.
    Does NOT fall back to second author or sorted keys.
    """
    if not authors:
        return None
    if version == 'v1':
        for raw in authors:
            keys, _ = _authors([raw], version='v1')
            if keys:
                key = keys[0]
                return key if key in _ORGANIZATIONS else key.rsplit(' ', 1)[0]
        return None

    raw = authors[0]
    name = _text(raw, version=version)
    name = _INCOMPLETE.sub('', name).strip(' ,;')
    if not name:
        return None
    try:
        key = _author_key(name, version=version)
        return key if key in _ORGANIZATIONS else key.rsplit(' ', 1)[0]
    except ValueError:
        return None


def _first_author_surname_folded(authors: list[str] | None, version: str = 'v2') -> str | None:
    sur = _first_author_surname(authors, version=version)
    return _fold_text(sur) if sur else None


def _cited_ids(row: EntryRow, diagnostics: list[dict] | None = None, version: str = 'v2') -> list[str]:
    identifiers = set()
    if version == 'v1':
        for field in ('url', 'journal', 'doi'):
            for match in _CITED.finditer(row.get(field) or ''):
                value = match.group(1).rstrip('.:')
                value = re.split(r'[?#]', value, maxsplit=1)[0]
                if value.endswith('.pdf'):
                    value = value[:-4]
                try:
                    identifiers.add(normalize_arxiv_id(value))
                except ValueError as exc:
                    raise ValueError(f'{field}: invalid cited arXiv ID {value!r}') from exc
        return sorted(identifiers)

    def _record_or_add(field: str, raw_val: str) -> None:
        value = raw_val.rstrip('.:')
        value = re.split(r'[?#]', value, maxsplit=1)[0]
        if value.lower().endswith(('.pdf', '.html')):
            value = value.rsplit('.', 1)[0]
        try:
            identifiers.add(normalize_arxiv_id(value))
        except ValueError:
            if diagnostics is not None:
                diagnostics.append({
                    'arxiv_id': row.get('arxiv_id'),
                    'key_or_ref': row.get('citation_key'),
                    'record_type': 'bibtex',
                    'field': field,
                    'raw_value': value,
                    'error_reason': f'{field}: invalid cited arXiv ID {value!r}',
                    'policy_version': 'khanh-author-per-name-v2',
                    'review_status': 'RECORDED_DIAGNOSTIC',
                })

    for field in ('url', 'journal', 'doi', 'title'):
        for match in _CITED_V2.finditer(row.get(field) or ''):
            _record_or_add(field, match.group(1))

    if row.get('eprint'):
        prefix = row.get('archiveprefix')
        if prefix is None or (isinstance(prefix, str) and prefix.strip().lower() in ('', 'arxiv')):
            _record_or_add('eprint', str(row['eprint']).strip())

    for author in row.get('authors') or ():
        if isinstance(author, str):
            for match in _CITED_IN_AUTHORS.finditer(author):
                _record_or_add('authors', match.group(1))

    return sorted(identifiers)


def _clean(
    row: dict,
    *,
    reference: bool,
    diagnostics: list[dict] | None = None,
    version: str = 'v2',
) -> dict:
    table = 'references' if reference else 'bibtex'
    if not isinstance(row, dict):
        raise ValueError(f'{table}: expected a record dict')
    key = (row.get('arxiv_id'), row.get('ref_arxiv_id' if reference else 'citation_key'))
    try:
        result = deepcopy(row)
        result['arxiv_id'] = normalize_arxiv_id(result['arxiv_id'])
        if reference:
            result['ref_arxiv_id'] = normalize_arxiv_id(result['ref_arxiv_id'])
        validate_records(table, [result])
        result['title_clean'] = _text(result['ref_title' if reference else 'title'], version=version)
        record_info = {
            'table': table,
            'arxiv_id': result['arxiv_id'],
            'key_or_ref': result['ref_arxiv_id' if reference else 'citation_key'],
        }
        raw_authors = result['ref_authors' if reference else 'authors']
        keys, incomplete = _authors(
            raw_authors,
            diagnostics=diagnostics,
            record_info=record_info,
            version=version,
        )
        result.update(
            author_keys=keys,
            authors_incomplete=incomplete,
            title_missing=not result['title_clean'],
            authors_missing=not keys,
        )
        if not reference:
            result['cited_arxiv_ids'] = _cited_ids(result, diagnostics=diagnostics, version=version)
        if version != 'v1':
            authors_folded, fallback_tokens = _author_fallback_tokens(raw_authors, keys, version=version)
            result['title_folded'] = _fold_text(result['title_clean'])
            result['authors_folded'] = authors_folded
            result['author_fallback_tokens'] = fallback_tokens
            if reference:
                result['ref_year_int'] = _parse_ref_year_int(result.get('ref_submission_date'))
            else:
                result['year_int'] = _parse_year_int(result.get('year'))
        validate_records('clean_references' if reference else 'clean_entries', [result])
        return result
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f'{table} key={key!r}: {exc}') from exc


def clean_entry(
    row: EntryRow,
    diagnostics: list[dict] | None = None,
    version: str = 'v2',
) -> CleanEntry:
    """Return a new clean entry; retain raw metadata, including missing/suspect year."""
    return _clean(row, reference=False, diagnostics=diagnostics, version=version)


def clean_reference(
    row: ReferenceRow,
    diagnostics: list[dict] | None = None,
    version: str = 'v2',
) -> CleanReference:
    """Return a new clean candidate without inventing year or DOI fields."""
    return _clean(row, reference=True, diagnostics=diagnostics, version=version)
