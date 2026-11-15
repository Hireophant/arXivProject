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
_PARTICLES = {'van', 'von', 'de', 'del', 'der', 'den', 'da', 'di', 'du', 'la', 'le'}
_SUFFIXES = {'jr', 'sr', 'ii', 'iii', 'iv'}
# Confirmed by Khánh on 2026-11-15; unknown difficult names still require review.
_ORGANIZATIONS = {'openai', 'anthropic'}
_COMPOUND_SURNAMES = {"d'avila garcez", 'van hee', 'de silva'}
_NAME_PARTS = {'le yu': ('yu', 'le')}
_INCOMPLETE = re.compile(r'(?i)(?<!\w)(?:et\s+al\.?|others)(?!\w)')
_CITED = re.compile(
    r'(?:https?://(?:www\.|export\.)?arxiv\.org/(?:abs|pdf)/'
    r'|(?<![\w./])arxiv:\s*|(?<![\w/])10\.48550/arxiv\.)'
    r'([^\s{}<>\[\]()";,]+)', re.IGNORECASE,
)


def _latex_text(value: str) -> str:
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
        raise ValueError('unbalanced LaTeX group; review raw text')

    out, index = [], 0
    while index < len(value):
        char = value[index]
        if char == '{':
            inner, index = group(index)
            out.append(_latex_text(inner))
        elif char == '}':
            raise ValueError('unbalanced LaTeX group; review raw text')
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
                    base = _latex_text(inner)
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


def _text(value: str | None) -> str:
    return ' '.join(unicodedata.normalize('NFC', _latex_text(value or '')).lower().split())


def _author_key(raw: str) -> str:
    # _authors has already decoded LaTeX; do not reinterpret escaped literals.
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


def _authors(authors: list[str] | None) -> tuple[list[str], bool]:
    keys, incomplete = set(), False
    for raw in authors or []:
        name = _text(raw)
        incomplete |= bool(_INCOMPLETE.search(name))
        name = _INCOMPLETE.sub('', name).strip(' ,;')
        if name:
            keys.add(_author_key(name))
    return sorted(keys), incomplete


def _first_author_surname(authors: list[str] | None) -> str | None:
    """Reuse the cleaner's name policy while preserving the raw author order.

    Clean author_keys are sorted sets, so their first item is not the first author.
    This helper is for Khánh's exact-match gate; consumers need not parse names.
    """
    for raw in authors or []:
        keys, _ = _authors([raw])
        if keys:
            key = keys[0]
            return key if key in _ORGANIZATIONS else key.rsplit(' ', 1)[0]
    return None


def _cited_ids(row: EntryRow) -> list[str]:
    identifiers = set()
    for field in ('url', 'journal', 'doi'):
        for match in _CITED.finditer(row[field] or ''):
            value = match.group(1).rstrip('.:')
            value = re.split(r'[?#]', value, maxsplit=1)[0]
            if value.endswith('.pdf'):
                value = value[:-4]
            try:
                identifiers.add(normalize_arxiv_id(value))
            except ValueError as exc:
                raise ValueError(f'{field}: invalid cited arXiv ID {value!r}') from exc
    return sorted(identifiers)


def _clean(row: dict, *, reference: bool) -> dict:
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
        result['title_clean'] = _text(result['ref_title' if reference else 'title'])
        keys, incomplete = _authors(result['ref_authors' if reference else 'authors'])
        result.update(author_keys=keys, authors_incomplete=incomplete,
                      title_missing=not result['title_clean'], authors_missing=not keys)
        if not reference:
            result['cited_arxiv_ids'] = _cited_ids(result)
        validate_records('clean_references' if reference else 'clean_entries', [result])
        return result
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f'{table} key={key!r}: {exc}') from exc


def clean_entry(row: EntryRow) -> CleanEntry:
    """Return a new clean entry; retain raw metadata, including missing/suspect year."""
    return _clean(row, reference=False)


def clean_reference(row: ReferenceRow) -> CleanReference:
    """Return a new clean candidate without inventing year or DOI fields."""
    return _clean(row, reference=True)
