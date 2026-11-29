"""Extract bibliography entries per version and deduplicate them per publication.

``extract(version_dir, text)`` reads the ``.bib`` files the compiled document
uses (``\\bibliography``/``\\addbibresource``) and converts ``\\bibitem``
entries written in the TeX source (``thebibliography``) to the same structure.
``dedup(entries_by_version)`` merges entries that describe the same work inside
and across versions, unions their fields, and returns one rename map per
version for ``normalize.rename_cites``.

References used while writing this module:

* BibTeX format: O. Patashnik, *BibTeXing* (1988), https://ctan.org/pkg/bibtex
* bibtexparser 1.x documentation: https://bibtexparser.readthedocs.io/en/v1.4.4/
* natbib/revtex ``.bbl`` conventions (``\\newblock``, ``\\bibinfo``):
  https://ctan.org/pkg/natbib and https://ctan.org/pkg/revtex
* DOI syntax: https://www.doi.org/doi_handbook/2_Numbering.html
* arXiv identifier schemes: https://info.arxiv.org/help/arxiv_identifier.html
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from .gather import _comment_start, read_tex
from .normalize import cite_keys

LOGGER = logging.getLogger(__name__)

TABLE_COLUMNS = ("arxiv_id", "citation_key", "entry_type", "title", "authors", "year", "doi", "journal", "url")
MERGED_FIELDS = ("title", "year", "doi", "journal", "url", "eprint")


@dataclass(slots=True)
class Entry:
    """One bibliography entry of one version, already converted to plain text."""

    citation_key: str
    entry_type: str = "misc"
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    journal: str | None = None
    url: str | None = None
    eprint: str | None = None  # arXiv identifier of the cited work, if known
    source: str = "bib"  # "bib", "bibitem" or "bbl"
    arxiv_id: str | None = None  # citing publication, e.g. "2605-27338"

    def completeness(self) -> int:
        return sum(
            bool(value)
            for value in (self.title, self.authors, self.year, self.doi, self.journal, self.url, self.eprint)
        )


# ---------------------------------------------------------------------------
# LaTeX to plain text for bibliography fields
# ---------------------------------------------------------------------------

_ACCENTS = {
    "'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "=": "\u0304",
    ".": "\u0307", "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328",
    "r": "\u030a", "b": "\u0331", "d": "\u0323",
}
_SPECIAL_LETTERS = {
    "ss": "ß", "o": "ø", "O": "Ø", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ", "aa": "å",
    "AA": "Å", "l": "ł", "L": "Ł", "i": "ı", "j": "ȷ",
}
_SYMBOL_ACCENT_RE = re.compile(r"\\(['`^\"~=.])\s*(?:\{\s*\\?([A-Za-z])\s*\}|\\?([A-Za-z]))")
_LETTER_ACCENT_RE = re.compile(r"\\([uvHckrbd])(?:\s*\{\s*\\?([A-Za-z])\s*\}|\s+([A-Za-z]))")
_SPECIAL_LETTER_RE = re.compile(r"\\(ss|ae|AE|oe|OE|aa|AA|o|O|l|L|i|j)(?![A-Za-z])\s*(?:\{\})?")
_ESCAPED_RE = re.compile(r"\\([&%_#$])")
_DROPPED_COMMANDS_RE = re.compile(
    r"\\(?:newblock|relax|BibitemOpen|BibitemShut\s*\{[^{}]*\}|EndOfBibitem|natexlab\s*\{[^{}]*\}"
    r"|mcite[A-Za-z]*(?:\s*\{[^{}]*\})*|bibAnnoteFile\s*\{[^{}]*\}|bibAnnote\s*\{[^{}]*\}\s*\{[^{}]*\}"
    r"|selectlanguage\s*\{[^{}]*\}|penalty\s*-?\d+|bibitemStop|bibitemNoStop|Bibitem[A-Za-z]*"
    r"|providecommand)(?![A-Za-z])"
)
_COMMAND_RE = re.compile(r"\\[A-Za-z@]+\*?")
_HREF_URL_RE = re.compile(r"\\(href|url)(?![A-Za-z@])")
_WHITESPACE_RE = re.compile(r"\s+")


def _accent(match: re.Match[str]) -> str:
    letter = match.group(2) or match.group(3)
    return unicodedata.normalize("NFC", letter + _ACCENTS[match.group(1)])


def _read_escaped_group(text: str, pos: int, opener: str, closer: str) -> tuple[str, int] | None:
    """Read a balanced ``{...}`` or ``[...]`` group, respecting backslash escapes."""
    length = len(text)
    while pos < length and text[pos].isspace():
        pos += 1
    if pos >= length or text[pos] != opener:
        return None
    depth = 1
    index = pos + 1
    while index < length:
        ch = text[index]
        if ch == "\\" and index + 1 < length:
            index += 2
            continue
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return text[pos + 1 : index], index + 1
        index += 1
    return None


def _build_delimiter_map(text: str) -> dict[int, int]:
    """Map each balanced ``{`` or ``[`` offset in ``text`` to its matching closer offset."""
    brace_stack: list[int] = []
    bracket_stack: list[int] = []
    matches: dict[int, int] = {}
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if ch == "\\" and i + 1 < length:
            i += 2
            continue
        if ch == "{":
            brace_stack.append(i)
        elif ch == "}":
            if brace_stack:
                matches[brace_stack.pop()] = i
        elif ch == "[":
            bracket_stack.append(i)
        elif ch == "]":
            if bracket_stack:
                matches[bracket_stack.pop()] = i
        i += 1
    return matches


def _read_group_span(
    text: str, pos: int, end: int, opener: str, matches: dict[int, int]
) -> tuple[int, int, int] | None:
    """Return ``(inner_start, inner_end, after_close)`` for a balanced group within ``[pos, end)``."""
    while pos < end and text[pos].isspace():
        pos += 1
    if pos >= end or text[pos] != opener:
        return None
    close = matches.get(pos)
    if close is None or close >= end:
        return None
    return pos + 1, close, close + 1


def _has_non_whitespace(text: str, start: int, end: int) -> bool:
    for idx in range(start, end):
        if not text[idx].isspace():
            return True
    return False


def _replace_href_and_url(text: str) -> str:
    """Replace ``\\href{url}{title}`` with ``title`` (or ``url``) and ``\\url{url}`` with ``url``."""
    if "\\href" not in text and "\\url" not in text:
        return text
    matches = _build_delimiter_map(text)
    output: list[str] = []
    stack: list[tuple[int, int]] = [(0, len(text))]
    while stack:
        pos, end = stack.pop()
        while pos < end:
            match = _HREF_URL_RE.search(text, pos, end)
            if match is None:
                output.append(text[pos:end])
                break
            output.append(text[pos : match.start()])
            cmd = match.group(1)
            cursor = match.end()
            if cmd == "href":
                opt = _read_group_span(text, cursor, end, "[", matches)
                if opt is not None:
                    cursor = opt[2]
                arg1 = _read_group_span(text, cursor, end, "{", matches)
                if arg1 is None:
                    pos = cursor
                    continue
                u_start, u_end, cursor = arg1
                arg2 = _read_group_span(text, cursor, end, "{", matches)
                if arg2 is not None:
                    t_start, t_end, cursor = arg2
                    if _has_non_whitespace(text, t_start, t_end):
                        c_start, c_end = t_start, t_end
                    else:
                        c_start, c_end = u_start, u_end
                else:
                    c_start, c_end = u_start, u_end
                if cursor < end:
                    stack.append((cursor, end))
                stack.append((c_start, c_end))
                break
            else:  # \url
                arg1 = _read_group_span(text, cursor, end, "{", matches)
                if arg1 is None:
                    pos = cursor
                    continue
                u_start, u_end, cursor = arg1
                output.append(text[u_start:u_end])
                pos = cursor
    return "".join(output)


def _find_unescaped_delim(text: str, needle: str, start: int) -> int:
    index = text.find(needle, start)
    while index >= 0:
        backslashes = 0
        cursor = index - 1
        while cursor >= 0 and text[cursor] == "\\":
            backslashes += 1
            cursor -= 1
        if backslashes % 2 == 0:
            return index
        index = text.find(needle, index + 1)
    return -1


def _protect_math_and_dollars(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Protect ``\\$`` and paired inline/paren math spans before command stripping."""
    sentinel = "\x00"
    while sentinel in text:
        sentinel += "\x01"
    saved: list[tuple[str, str]] = []
    dollar_token = f"{sentinel}D{sentinel}"
    output: list[str] = []
    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if ch == "\\" and i + 1 < length:
            nxt = text[i + 1]
            if nxt == "$":
                output.append(dollar_token)
                i += 2
                continue
            if nxt == "\\":
                output.append("\\\\")
                i += 2
                continue
            if nxt == "(":
                close = _find_unescaped_delim(text, "\\)", i + 2)
                if close >= 0:
                    body = text[i + 2 : close]
                    if body.strip():
                        tok = f"{sentinel}M{len(saved)}{sentinel}"
                        saved.append((tok, f"${body}$"))
                        output.append(tok)
                    i = close + 2
                    continue
            output.append(text[i : i + 2])
            i += 2
            continue
        if ch == "$":
            if i + 1 < length and text[i + 1] == "$":
                close = _find_unescaped_delim(text, "$$", i + 2)
                if close >= 0:
                    tok = f"{sentinel}M{len(saved)}{sentinel}"
                    saved.append((tok, text[i : close + 2]))
                    output.append(tok)
                    i = close + 2
                    continue
                output.append("$$")
                i += 2
                continue
            close = _find_unescaped_delim(text, "$", i + 1)
            if close >= 0:
                tok = f"{sentinel}M{len(saved)}{sentinel}"
                saved.append((tok, text[i : close + 1]))
                output.append(tok)
                i = close + 1
                continue
            output.append("$")
            i += 1
            continue
        output.append(ch)
        i += 1
    if any(dollar_token in chunk for chunk in output):
        saved.append((dollar_token, "$"))
    return "".join(output), saved


def latex_to_text(value: str | None) -> str:
    """Convert a BibTeX/LaTeX field value to plain Unicode text."""

    if not value:
        return ""
    text = _replace_href_and_url(value)
    saved: list[tuple[str, str]] = []
    if "$" in text or "\\(" in text:
        text, saved = _protect_math_and_dollars(text)
    if "\\" in text:
        text = _SYMBOL_ACCENT_RE.sub(_accent, text)
        text = _LETTER_ACCENT_RE.sub(_accent, text)
        text = _SPECIAL_LETTER_RE.sub(lambda match: _SPECIAL_LETTERS[match.group(1)], text)
        text = _ESCAPED_RE.sub(r"\1", text)
        text = re.sub(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}", r"\1/\2", text)
        text = _DROPPED_COMMANDS_RE.sub(" ", text)
        text = re.sub(r"\\[@/]", "", text)
        text = _COMMAND_RE.sub(" ", text)
        text = text.replace("\\\\", " ").replace("\\", "")
    text = text.replace("~", " ").replace("---", "—").replace("--", "–")
    text = text.replace("``", '"').replace("''", '"')
    text = text.replace("{", "").replace("}", "").replace("$", "")
    for tok, replacement in saved:
        text = text.replace(tok, replacement)
    text = unicodedata.normalize("NFC", text)
    return _WHITESPACE_RE.sub(" ", text).strip()


def _clean_field(value: str | None) -> str | None:
    text = latex_to_text(value).strip(" ,;:.")
    return text or None


# ---------------------------------------------------------------------------
# Identifiers
# ---------------------------------------------------------------------------

_DOI_RE = re.compile(r"10\.\d{4,9}/[^\s,;{}\\\"<>]+", re.IGNORECASE)
_ARXIV_NEW_RE = re.compile(
    r"(?:arxiv(?:\.org/(?:abs|pdf)/|\s*(?:preprint)?\s*(?:e-print)?\s*:?\s*(?:arxiv\s*:)?\s*)|abs/)"
    r"(\d{4}\.\d{4,5})(?:v\d+)?",
    re.IGNORECASE,
)
_ARXIV_OLD_RE = re.compile(r"arxiv(?:\.org/abs/|\s*:\s*)([a-z\-]+(?:\.[A-Z]{2})?/\d{7})", re.IGNORECASE)
_ARXIV_BARE_RE = re.compile(r"^(?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?$", re.IGNORECASE)
_URL_RE = re.compile(r"\\url\s*\{([^{}]+)\}|\\href\s*\{([^{}]+)\}|(https?://[^\s{}\\]+)")
_YEAR_RE = re.compile(r"(?<![\d./-])((?:19|20)\d{2})(?![\d/])")


def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    match = _DOI_RE.search(value.replace("\\_", "_"))
    if not match:
        return None
    doi = match.group(0).rstrip(".,;:")
    # A DOI may legitimately contain balanced brackets/parentheses.  Strip only
    # unmatched closing punctuation introduced by prose such as ``(doi:...).``.
    pairs = {")": "(", "]": "[", "}": "{"}
    while doi and doi[-1] in pairs and doi.count(doi[-1]) > doi.count(pairs[doi[-1]]):
        doi = doi[:-1].rstrip(".,;:")
    return doi.lower()


def normalize_arxiv(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if _ARXIV_BARE_RE.match(value):
        return re.sub(r"v\d+$", "", value).lower()
    match = _ARXIV_NEW_RE.search(value) or _ARXIV_OLD_RE.search(value)
    return match.group(1).lower() if match else None


def parse_year(value: Any) -> int | None:
    if value is None:
        return None
    match = _YEAR_RE.search(str(value))
    return int(match.group(1)) if match else None


def normalize_title(title: str | None) -> str:
    """Matching key for titles: case-, accent- and punctuation-insensitive."""

    if not title:
        return ""
    decomposed = unicodedata.normalize("NFKD", title.lower())
    letters = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(re.findall(r"[a-z0-9]+", letters))


# ---------------------------------------------------------------------------
# Authors
# ---------------------------------------------------------------------------


def _split_top_level(text: str, separator_re: re.Pattern[str]) -> list[str]:
    """Split on ``separator_re`` matches that are not inside braces."""

    parts: list[str] = []
    depth = 0
    start = 0
    position = 0
    while position < len(text):
        char = text[position]
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif depth == 0:
            match = separator_re.match(text, position)
            if match and match.end() > position:
                parts.append(text[start:position])
                start = position = match.end()
                continue
        position += 1
    parts.append(text[start:])
    return parts


_BIBTEX_AND_RE = re.compile(r"\s+and\s+", re.IGNORECASE)


def parse_bibtex_authors(value: str | None) -> list[str]:
    """Split a BibTeX ``author`` field into "Given Family" names."""

    if not value:
        return []
    names: list[str] = []
    for raw in _split_top_level(value, _BIBTEX_AND_RE):
        raw = raw.strip()
        if not raw or raw.lower() in {"others", "et al.", "et al"}:
            continue
        parts = [part.strip() for part in _split_top_level(raw, re.compile(r","))]
        if len(parts) == 2:
            raw = f"{parts[1]} {parts[0]}"
        elif len(parts) >= 3:  # "von Last, Jr, First"
            raw = f"{parts[2]} {parts[0]} {parts[1]}"
        name = latex_to_text(raw)
        if name:
            names.append(name)
    return names


def _unicode_category_ranges(categories: frozenset[str], limit: int = 0x10000) -> str:
    """Return a compact ``re`` character-class body for BMP characters in ``categories``."""
    ranges: list[tuple[int, int]] = []
    start: int | None = None
    prev = -1
    for cp in range(limit):
        if unicodedata.category(chr(cp)) in categories:
            if start is None:
                start = prev = cp
            elif cp == prev + 1:
                prev = cp
            else:
                ranges.append((start, prev))
                start = prev = cp
    if start is not None:
        ranges.append((start, prev))
    return "".join(chr(a) if a == b else f"{chr(a)}-{chr(b)}" for a, b in ranges)


_LU_CLASS = _unicode_category_ranges(frozenset({"Lu", "Lt"}))
_LL_CLASS = _unicode_category_ranges(frozenset({"Ll"}))
_MK_CLASS = _unicode_category_ranges(frozenset({"Mn", "Mc", "Me"}))
_UPPER_CH = rf"[{_LU_CLASS}][{_MK_CLASS}]*"
_LOWER_CH = rf"[{_LL_CLASS}][{_MK_CLASS}]*"
_LETTER_CH = rf"[{_LU_CLASS}{_LL_CLASS}][{_MK_CLASS}]*"


def _trailing_letter_count(text: str) -> int:
    """Count trailing Unicode base letters in ``text`` (skipping combining marks)."""
    count = 0
    for ch in reversed(text):
        if unicodedata.combining(ch):
            continue
        if ch.isalpha():
            count += 1
        else:
            break
    return count


# "I. J." or "IJ" -- not "Ho" in "W. W. Ho", which is a two-letter surname.
_INITIALS_RE = re.compile(rf"^(?:(?:{_UPPER_CH}(?:{_LOWER_CH})?\.[\s-]*)+|(?:{_UPPER_CH}){{1,3}})$")
_FREE_AND_RE = re.compile(r"\s*(?:,\s*and\s+|\band\s+|\s+&\s+|\\&\s*|;\s*)", re.IGNORECASE)


def parse_free_authors(text: str) -> list[str]:
    """Split a free-text author list from a ``\\bibitem``.

    Handles "A. B. Smith, C. Jones, and D. Lee", "Smith, A., Jones, B. and Lee, C."
    and "Smith, A.; Jones, B.".
    """

    text = latex_to_text(text)
    text = re.sub(r"\bet\s+al\.?", "", text)
    text = re.sub(r"\.(?:\s*\.)+", ".", text).strip(" ,;")
    if not text:
        return []
    chunks = [chunk.strip(" ,") for chunk in _FREE_AND_RE.split(text)]
    pieces: list[str] = []
    for chunk in chunks:
        pieces.extend(piece.strip() for piece in chunk.split(",") if piece.strip())
    names: list[str] = []
    index = 0
    while index < len(pieces):
        piece = pieces[index]
        following = pieces[index + 1] if index + 1 < len(pieces) else ""
        # "Surname, I. J." is written as two comma-separated pieces.
        if following and _INITIALS_RE.match(following) and not _INITIALS_RE.match(piece):
            names.append(f"{following.strip()} {piece}")
            index += 2
            continue
        names.append(piece)
        index += 1
    # Keep the period of a final initial ("A. D.") but not a sentence period.
    names = [
        name[:-1] if name.endswith(".") and _trailing_letter_count(name[:-1]) >= 2 else name
        for name in names
    ]
    # "K.Weierstrass" -> "K. Weierstrass" ("D.Z. Albert" is unchanged).
    names = [
        re.sub(rf"(?<![{_LU_CLASS}{_LL_CLASS}{_MK_CLASS}])({_UPPER_CH}\.)(?={_UPPER_CH}{_LOWER_CH})", r"\1 ", name)
        for name in names
    ]
    return [name for name in names if 1 < len(name) <= 80]


# ---------------------------------------------------------------------------
# .bib files
# ---------------------------------------------------------------------------

_BIBLIOGRAPHY_RE = re.compile(r"\\(?:bibliography|addbibresource|addglobalbib|nobibliography)\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}")
_NOCITE_ALL_RE = re.compile(r"\\nocite\s*\{\s*\*\s*\}")


_PARSER: Any = None


def _bibtexparser_loads(text: str) -> list[dict[str, str]]:
    """Parse with one reused bibtexparser instance per process.

    Building a ``BibTexParser`` compiles its pyparsing grammar, which costs more
    than parsing a typical paper's bibliography. The grammar only reads
    ``parser.bib_database`` when it runs, so a fresh database per call is enough.
    """

    global _PARSER
    from bibtexparser.bibdatabase import BibDatabase

    if _PARSER is None:
        from bibtexparser.bparser import BibTexParser

        # Files that redefine common @string macros (e.g. "cacm") make
        # bibtexparser log one warning per macro; they are harmless.
        logging.getLogger("bibtexparser").setLevel(logging.ERROR)
        _PARSER = BibTexParser(common_strings=True, ignore_nonstandard_types=False, interpolate_strings=True)
        _PARSER.expect_multiple_parse = True
    _PARSER.bib_database = BibDatabase()
    _PARSER.bib_database.load_common_strings()
    return _PARSER.parse(text).entries


_AT_RE = re.compile(
    r"@+[ \t\r\n]*(?:%[^\n]*\n[ \t\r\n]*)*([A-Za-z]+)[ \t\r\n]*(?:%[^\n]*\n[ \t\r\n]*)*([{(])"
)
_ANY_ENTRY_RE = re.compile(r"@+\s*([A-Za-z]+)\s*([{(])\s*([^,\s{}]*)")
_BRACE_RE = re.compile(r"[{}]")
_QUOTE_RE = re.compile(r'[{}"]')
_KEY_RE = re.compile(r"\s*([^,\s{}]*)\s*")
_LINE_COMMENT_RE = re.compile(r"%[^\n]*")
_FIELD_NAME_RE = re.compile(r"[\s,]*([^\s=,{}()\"#]+)\s*=\s*")
_BARE_VALUE_RE = re.compile(r"[^\s,#{}()\"]+")
_CONCAT_RE = re.compile(r"\s*#\s*")
_MONTH_MACROS = {
    "jan": "January", "feb": "February", "mar": "March", "apr": "April", "may": "May",
    "jun": "June", "jul": "July", "aug": "August", "sep": "September", "oct": "October",
    "nov": "November", "dec": "December",
}


class _BibSyntaxError(ValueError):
    pass


_COMMENT_BRACE_RE = re.compile(r"[{%}]")
_COMMENT_PAREN_RE = re.compile(r"[()%]")


def _scan_comment_end(text: str, cur: int, closer: str) -> int:
    length = len(text)
    depth = 1
    pos = cur
    if closer == "}":
        while pos < length:
            m = _COMMENT_BRACE_RE.search(text, pos)
            if not m:
                return length
            ch = m.group(0)
            idx = m.start()
            if ch == "%":
                nl = text.find("\n", idx + 1)
                pos = length if nl < 0 else nl + 1
            elif ch == "{":
                depth += 1
                pos = idx + 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return m.end()
                pos = idx + 1
    else:  # closer == ")"
        while pos < length:
            m = _COMMENT_PAREN_RE.search(text, pos)
            if not m:
                return length
            ch = m.group(0)
            idx = m.start()
            if ch == "%":
                nl = text.find("\n", idx + 1)
                pos = length if nl < 0 else nl + 1
            elif ch == "(":
                depth += 1
                pos = idx + 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return m.end()
                pos = idx + 1
    return length


def _skip_braced(text: str, start: int) -> int:
    """Return the index just after the ``}`` that closes the ``{`` at ``start``."""

    depth = 0
    for match in _BRACE_RE.finditer(text, start):
        depth += 1 if match.group(0) == "{" else -1
        if depth == 0:
            return match.end()
    raise _BibSyntaxError("unbalanced braces")


def _read_value(text: str, position: int, strings: dict[str, str]) -> tuple[str, int]:
    """Read ``{..}``, ``".."``, a number or a macro, joined with ``#``."""

    parts: list[str] = []
    while True:
        while position < len(text) and text[position].isspace():
            position += 1
        if position >= len(text):
            raise _BibSyntaxError("value expected")
        char = text[position]
        if char == "{":
            end = _skip_braced(text, position)
            parts.append(text[position + 1 : end - 1])
            position = end
        elif char == '"':
            depth = 0
            for match in _QUOTE_RE.finditer(text, position + 1):
                token = match.group(0)
                if token == "{":
                    depth += 1
                elif token == "}":
                    depth -= 1
                elif depth == 0:
                    parts.append(text[position + 1 : match.start()])
                    position = match.end()
                    break
            else:
                raise _BibSyntaxError("unterminated string")
        else:
            bare = _BARE_VALUE_RE.match(text, position)
            if bare is None:
                raise _BibSyntaxError("value expected")
            word = bare.group(0)
            parts.append(strings.get(word.lower(), word))
            position = bare.end()
        concat = _CONCAT_RE.match(text, position)
        if not concat or concat.end() == position:
            return "".join(parts), position
        position = concat.end()


def _parse_entry(
    text: str,
    at: re.Match[str],
    strings: dict[str, str],
    diagnostics: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, str] | None, int]:
    """Parse the entry starting at ``at``; return ``(record or None, end)``."""

    entry_type = at.group(1).lower()
    closer = "}" if at.group(2) == "{" else ")"
    position = at.end()
    if entry_type == "comment":
        return None, _scan_comment_end(text, at.end(), closer)
    if entry_type == "preamble":
        return None, _scan_entry_end(text, at.end(), closer)
    if entry_type == "string":
        name = _FIELD_NAME_RE.match(text, position)
        if name is None:
            raise _BibSyntaxError("bad @string")
        value, position = _read_value(text, name.end(), strings)
        strings[name.group(1).lower()] = value
        return None, text.find(closer, position) + 1 or len(text)
    key = _KEY_RE.match(text, position)
    entry_id = key.group(1)
    if entry_id.startswith("@"):
        raise _BibSyntaxError("nested header")
    entry = {"ENTRYTYPE": entry_type, "ID": entry_id}
    position = key.end()
    while True:
        while position < len(text) and (text[position].isspace() or text[position] in ",%"):
            if text[position] == "%":
                # Authors comment out fields with "%"; skip the line.
                position = _LINE_COMMENT_RE.match(text, position).end()
            else:
                position += 1
        if position >= len(text):
            raise _BibSyntaxError("unterminated entry")
        if text[position] == closer:
            return entry, position + 1
        field = _FIELD_NAME_RE.match(text, position)
        if field is None:
            raise _BibSyntaxError(f"bad field in {entry['ID']}")
        value, position = _read_value(text, field.end(), strings)
        field_name = field.group(1).lower()
        if field_name in entry:
            prev_value = entry[field_name]
            if prev_value != value:
                LOGGER.warning(
                    "duplicate_field_conflict in entry %r field %r: previous=%r chosen=%r",
                    entry["ID"],
                    field_name,
                    prev_value,
                    value,
                )
                if diagnostics is not None:
                    diagnostics.append({
                        "code": "duplicate_field_conflict",
                        "key": entry["ID"],
                        "field": field_name,
                        "previous": prev_value,
                        "chosen": value,
                    })
        entry[field_name] = value


_NEXT_ENTRY_RE = re.compile(r"\n[ \t]*@")


_ENTRY_HEAD_RE = re.compile(
    r"@+[ \t\r\n]*(?:%[^\n]*\n[ \t\r\n]*)*([A-Za-z]+)[ \t\r\n]*(?:%[^\n]*\n[ \t\r\n]*)*([{(])\s*([^,\s{}=]+)?"
)
_SCAN_RE_BRACE = re.compile(r"[{}\"%]")
_SCAN_RE_PAREN = re.compile(r"[{}()\"%]")
_QUOTE_SCAN_RE = re.compile(r"[\"{}]")
_BRACE_SCAN_RE = re.compile(r"[{}]")
_INHERIT_FIELD_RE = re.compile(r"\b(?:crossref|xdata)\s*=\s*(?:\{([^}]*)\}|\"([^\"]*)\"|([^\s,}]+))", re.IGNORECASE)


def _scan_entry_end(text: str, cur: int, closer: str) -> int:
    length = len(text)
    if closer == "}":
        depth = 1
        pos = cur
        while pos < length:
            m = _SCAN_RE_BRACE.search(text, pos)
            if not m:
                return length
            ch = m.group(0)
            idx = m.start()
            if ch == "%":
                nl = text.find("\n", idx + 1)
                pos = length if nl < 0 else nl + 1
            elif ch == '"':
                qdepth = 0
                q_end = -1
                for qm in _QUOTE_SCAN_RE.finditer(text, idx + 1):
                    qch = qm.group(0)
                    if qch == "{":
                        qdepth += 1
                    elif qch == "}":
                        if qdepth > 0:
                            qdepth -= 1
                    elif qch == '"':
                        if qdepth == 0:
                            q_end = qm.end()
                            break
                if q_end > 0:
                    pos = q_end
                else:
                    return length
            elif ch == "{":
                depth += 1
                pos = idx + 1
                for bm in _BRACE_SCAN_RE.finditer(text, pos):
                    bch = bm.group(0)
                    if bch == "{":
                        depth += 1
                    else:
                        depth -= 1
                        if depth == 1:
                            pos = bm.end()
                            break
                else:
                    return length
            elif ch == "}":
                return m.end()
    else:  # closer == ")"
        depth = 1
        pos = cur
        while pos < length:
            m = _SCAN_RE_PAREN.search(text, pos)
            if not m:
                return length
            ch = m.group(0)
            idx = m.start()
            if ch == "%":
                nl = text.find("\n", idx + 1)
                pos = length if nl < 0 else nl + 1
            elif ch == '"':
                qdepth = 0
                q_end = -1
                for qm in _QUOTE_SCAN_RE.finditer(text, idx + 1):
                    qch = qm.group(0)
                    if qch == "{":
                        qdepth += 1
                    elif qch == "}":
                        if qdepth > 0:
                            qdepth -= 1
                    elif qch == '"':
                        if qdepth == 0:
                            q_end = qm.end()
                            break
                if q_end > 0:
                    pos = q_end
                else:
                    return length
            elif ch == "{":
                b_depth = 1
                pos = idx + 1
                for bm in _BRACE_SCAN_RE.finditer(text, pos):
                    bch = bm.group(0)
                    if bch == "{":
                        b_depth += 1
                    else:
                        b_depth -= 1
                        if b_depth == 0:
                            pos = bm.end()
                            break
                else:
                    return length
            elif ch == "(":
                depth += 1
                pos = idx + 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return m.end()
                pos = idx + 1
            elif ch == "}":
                pos = idx + 1
    return length


def _iter_entry_spans(text: str) -> Iterator[tuple[str, str, int, int]]:
    """Yield top-level blocks without parsing their fields or copying their text.

    Selection and dependency lookup must use the same boundaries: an ``@`` in
    a braced/quoted field or a comment cannot introduce a bibliography entry.
    """

    pos = 0
    length = len(text)
    while pos < length:
        at = text.find("@", pos)
        if at < 0:
            return
        line_start = text.rfind("\n", pos, at) + 1
        if text[line_start:at].lstrip().startswith("%"):
            pos = at + 1
            continue
        match = _ENTRY_HEAD_RE.match(text, at)
        if match is None:
            pos = at + 1
            continue
        entry_type = match.group(1).lower()
        closer = "}" if match.group(2) == "{" else ")"
        if entry_type == "comment":
            # Comment bodies have no citation key or quoted field syntax.
            end = _scan_comment_end(text, match.end(2), closer)
            key = ""
        else:
            key = (match.group(3) or "").strip()
            if key.startswith("@"):
                # Preserve recovery from malformed @article{@article{ headers.
                pos = at + 1
                continue
            end = _scan_entry_end(text, match.end(), closer)
        yield entry_type, key, at, end
        pos = end


def _find_entry_in_text(text: str, key: str) -> str | None:
    # 1. Exact match first
    for entry_type, entry_key, start, end in _iter_entry_spans(text):
        if entry_type not in {"comment", "string", "preamble"} and entry_key == key:
            return text[start:end]

    # 2. Unique casefold match
    folded_key = key.casefold()
    matches = [
        (start, end)
        for entry_type, entry_key, start, end in _iter_entry_spans(text)
        if entry_type not in {"comment", "string", "preamble"} and entry_key.casefold() == folded_key
    ]
    if len(matches) == 1:
        s, e = matches[0]
        return text[s:e]
    return None


def select_entries(text: str, keys: set[str] | None) -> str:
    """Keep only ``@string``/``@preamble`` blocks, entries whose key is in ``keys``,
    and any parent entries referenced via ``crossref`` or ``xdata``.

    Top-level lexical state scanning: braces, comments and parentheses.
    An ``@`` inside a field value never starts an entry.
    Supports parentheses ``( )`` as delimiters with nested braces/parentheses,
    keys with parentheses, and recovers from malformed headers like ``@article{@article{``.
    ``keys=None`` keeps the whole file (``\\nocite{*}``).
    """

    if keys is None:
        return text

    target_keys = set(keys)
    kept_keys: set[str] = set()
    needed_parents: set[str] = set()
    kept: list[str] = []

    for etype, key, at, entry_end in _iter_entry_spans(text):
        if etype == "comment":
            continue

        if etype in {"string", "preamble"} or (key and (key in target_keys or key in needed_parents)):
            entry_text = text[at:entry_end]
            kept.append(entry_text)
            if key:
                kept_keys.add(key)
                if "crossref" in entry_text.lower() or "xdata" in entry_text.lower():
                    for g1, g2, g3 in _INHERIT_FIELD_RE.findall(entry_text):
                        val = g1 or g2 or g3
                        for pk in val.split(","):
                            pk = pk.strip()
                            if pk and pk not in kept_keys:
                                needed_parents.add(pk)

    missing_parents = needed_parents - kept_keys
    while missing_parents:
        pk = missing_parents.pop()
        ptext = _find_entry_in_text(text, pk)
        if not ptext:
            continue
        kept.append(ptext)
        kept_keys.add(pk)
        if "crossref" in ptext.lower() or "xdata" in ptext.lower():
            for g1, g2, g3 in _INHERIT_FIELD_RE.findall(ptext):
                val = g1 or g2 or g3
                for npk in val.split(","):
                    npk = npk.strip()
                    if npk and npk not in kept_keys:
                        missing_parents.add(npk)

    return "\n".join(kept)


_CROSSREF_INHERITED_FIELDS = frozenset({
    "year", "date", "month",
    "journal", "journaltitle", "booktitle", "shortjournal",
    "venue", "eventtitle", "eventdate",
    "publisher", "organization", "series", "volume", "number",
    "address", "location",
})


def resolve_bib_inheritance(records: list[dict[str, str]], is_bibtex: bool = True) -> list[dict[str, str]]:
    """Resolve field inheritance for crossref and xdata entries (BibTeX & BibLaTeX)."""
    by_id: dict[str, dict[str, str]] = {}
    by_id_lower: dict[str, list[dict[str, str]]] = defaultdict(list)
    for rec in records:
        kid = rec.get("ID", "").strip()
        if kid and kid not in by_id:
            by_id[kid] = rec
            by_id_lower[kid.casefold()].append(rec)

    resolved: dict[str, dict[str, str]] = {}

    def _resolve(key: str, stack: set[str]) -> dict[str, str]:
        if key in resolved:
            return resolved[key]
        if key not in by_id:
            if is_bibtex:
                candidates = by_id_lower.get(key.casefold(), [])
                if len(candidates) == 1:
                    cand_id = candidates[0].get("ID", "").strip()
                    if cand_id in resolved:
                        return resolved[cand_id]
                    rec = dict(candidates[0])
                    actual_key = cand_id
                else:
                    return {}
            else:
                return {}
        else:
            rec = dict(by_id[key])
            actual_key = key

        if actual_key in stack:
            return rec
        stack.add(actual_key)

        parents: list[tuple[str, str]] = []
        for k, v in rec.items():
            if k.lower() == "crossref":
                ck = v.strip()
                if ck:
                    if ck in by_id:
                        parents.append(("crossref", ck))
                    elif is_bibtex and len(by_id_lower.get(ck.casefold(), [])) == 1:
                        parents.append(("crossref", by_id_lower[ck.casefold()][0].get("ID", "").strip()))
        for k, v in rec.items():
            if k.lower() == "xdata":
                for xk in v.split(","):
                    xk = xk.strip()
                    if xk:
                        if xk in by_id:
                            parents.append(("xdata", xk))
                        elif is_bibtex and len(by_id_lower.get(xk.casefold(), [])) == 1:
                            parents.append(("xdata", by_id_lower[xk.casefold()][0].get("ID", "").strip()))

        explicit_fields = {k.lower() for k, val in rec.items() if val}
        inherited: dict[str, tuple[str, str]] = {}

        for kind, pk in parents:
            parent_resolved = _resolve(pk, stack)
            for fld, fval in parent_resolved.items():
                fl = fld.lower()
                if fl in {"id", "entrytype", "crossref", "xdata"}:
                    continue
                if kind == "crossref" and fl not in _CROSSREF_INHERITED_FIELDS:
                    continue
                if fl not in explicit_fields and fval:
                    inherited[fl] = (fld, fval)

        rec_lower = {k.lower(): k for k in rec}
        for fl, (fld, fval) in inherited.items():
            if fl not in rec_lower:
                rec[fld] = fval
                rec_lower[fl] = fld
            elif not rec[rec_lower[fl]]:
                rec[rec_lower[fl]] = fval

        stack.remove(actual_key)
        resolved[actual_key] = rec
        return rec

    for k in by_id:
        _resolve(k, set())

    return [resolved.get(r.get("ID", "").strip(), r) for r in records]


def fast_bib_parse(
    text: str,
    malformed: list[str] | None = None,
    diagnostics: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Parse BibTeX into bibtexparser-style dicts (``ID``, ``ENTRYTYPE``, fields).

    Supports ``@string`` macros (including the month abbreviations), ``#``
    concatenation, braced and quoted values with nested braces, and entries
    delimited by ``( )``. An ``@`` inside a field value never starts an entry,
    and an entry on a line starting with ``%`` is treated as commented out.
    A malformed entry is skipped up to the next line starting with ``@``; its
    text is appended to ``malformed`` when a list is given.
    """

    strings = dict(_MONTH_MACROS)
    entries: list[dict[str, str]] = []
    position = 0
    while True:
        at = _AT_RE.search(text, position)
        if at is None:
            return entries
        line_start = text.rfind("\n", 0, at.start()) + 1
        if text[line_start : at.start()].lstrip().startswith("%"):
            position = at.end()
            continue
        if "\n" in at.group(0):
            LOGGER.debug("multiline_entry_header at offset %d", at.start())
            if diagnostics is not None:
                diagnostics.append({"code": "multiline_entry_header", "offset": at.start()})
        try:
            record, position = _parse_entry(text, at, strings, diagnostics=diagnostics)
        except _BibSyntaxError as err:
            if str(err) == "nested header":
                position = at.end()
                continue
            following = _NEXT_ENTRY_RE.search(text, at.end())
            position = following.start() + 1 if following else len(text)
            chunk = text[at.start() : position]
            record = None
            for closer in ("\n}", "\n)"):
                try:
                    m_at = _AT_RE.search(chunk)
                    if m_at:
                        r, _ = _parse_entry(chunk.rstrip() + closer, m_at, strings, diagnostics=diagnostics)
                        if r is not None:
                            record = r
                            break
                except _BibSyntaxError:
                    pass
            if record is None and malformed is not None:
                malformed.append(chunk)
        if record is not None:
            entries.append(record)


def parse_bib_text(
    text: str,
    is_bibtex: bool = True,
    diagnostics: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    """Parse BibTeX with the fast parser; retry malformed entries with bibtexparser.

    bibtexparser 1.x (pyparsing) parses only ~40 KB/s, which dominated the M2
    running time (on 150 corpus files: 2125 s versus 6 s, identical records
    except duplicated keys, where the fast parser keeps the last occurrence).
    bibtexparser is still used for the few entries the fast parser rejects
    because it recovers some malformed input.
    """

    malformed: list[str] = []
    entries = fast_bib_parse(text, malformed, diagnostics=diagnostics)
    for chunk in malformed:
        try:
            entries.extend(_bibtexparser_loads(chunk))
        except Exception as error:  # bibtexparser raises several exception types
            LOGGER.debug("Skipping malformed BibTeX entry (%s): %.60s", error, chunk)
    return resolve_bib_inheritance(entries, is_bibtex=is_bibtex)


def _bib_record_to_entry(record: dict[str, str], arxiv_id: str | None) -> Entry:
    fields = {key.lower(): value for key, value in record.items()}
    eprint = None
    if fields.get("archiveprefix", "").lower() == "arxiv" or "eprint" in fields:
        eprint = normalize_arxiv(fields.get("eprint"))
    for candidate in ("arxivid", "arxiv", "journal", "url", "note", "howpublished", "volume"):
        if eprint:
            break
        eprint = normalize_arxiv(fields.get(candidate))
    url = fields.get("url") or None
    if not url:
        match = _URL_RE.search(fields.get("howpublished", "") + " " + fields.get("note", ""))
        if match:
            url = next(group for group in match.groups() if group)
    doi = normalize_doi(fields.get("doi")) or normalize_doi(url)
    journal = fields.get("journal") or fields.get("journaltitle") or fields.get("booktitle")
    return Entry(
        citation_key=record.get("ID", "").strip(),
        entry_type=(record.get("ENTRYTYPE") or "misc").lower(),
        title=_clean_field(fields.get("title")),
        authors=parse_bibtex_authors(fields.get("author") or fields.get("editor")),
        year=parse_year(fields.get("year") or fields.get("date")),
        doi=doi,
        journal=_clean_field(journal),
        url=url.strip() if url else None,
        eprint=eprint,
        source="bib",
        arxiv_id=arxiv_id,
    )


def _resolve_bib_files(version_dir: Path, text: str) -> list[Path]:
    all_bibs = sorted(path for path in version_dir.rglob("*") if path.suffix.lower() == ".bib" and path.is_file())
    sibling_bibs: list[Path] = []
    if not all_bibs and version_dir.parent.is_dir():
        sibling_bibs = sorted(path for path in version_dir.parent.rglob("*") if path.suffix.lower() == ".bib" and path.is_file())
    available_bibs = all_bibs or sibling_bibs
    if not available_bibs:
        return []
    named: list[str] = []
    for match in _BIBLIOGRAPHY_RE.finditer(text):
        named.extend(name.strip() for name in match.group(1).split(",") if name.strip())
    resolved: list[Path] = []
    for name in named:
        name = name if name.lower().endswith(".bib") else name + ".bib"
        candidate = version_dir / name
        if candidate.is_file():
            resolved.append(candidate)
            continue
        matches = [path for path in available_bibs if path.name.lower() == Path(name).name.lower()]
        resolved.extend(matches[:1])
    # The named file is missing (often only a .bbl was shipped): fall back to
    # every .bib present. Entries are still filtered to the cited keys.
    return list(dict.fromkeys(resolved)) or all_bibs or sibling_bibs


# ---------------------------------------------------------------------------
# \bibitem conversion
# ---------------------------------------------------------------------------

_BIBITEM_RE = re.compile(r"\\bibitem(?![A-Za-z@])\s*")
_THEBIBLIOGRAPHY_END_RE = re.compile(
    r"\\end\s*\{(?:thebibliography|references|cslreferences)\}|\\end\s*\{document\}",
    re.IGNORECASE,
)
_CODE_BLOCK_RE = re.compile(
    r"\\begin\s*\{(?P<env>verbatim\*?|highlighting\*?|shaded\*?|lstlisting\*?|minted\*?|code)\*?\}(?:\s*\[[^\]]*\])?.*?"
    r"\\end\s*\{(?P=env)\*?\}",
    re.IGNORECASE | re.DOTALL,
)
_BIBINFO_RE = re.compile(r"\\bibinfo\s*\{(\w+)\}\s*\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}")
_ITALIC_RE = re.compile(
    r"\\(?:emph|textit|textsl)\s*\{((?:[^{}]|\{[^{}]*\})*)\}|\{\\(?:em|it|sl)\s+((?:[^{}]|\{[^{}]*\})*)\}"
)
# ``\"o`` is an umlaut, not a quotation mark.
_QUOTED_TITLE_RE = re.compile(r"``(.+?)''|(?<!\\)\"(.+?)(?<!\\)\"|“(.+?)”", re.DOTALL)
_PAREN_YEAR_RE = re.compile(r"\(\s*((?:19|20)\d{2})[a-z]?\s*\)")
# "Phys. Rev. Lett. \textbf{106}": capitalized words, each ended by "." or a
# space. Requiring the separator keeps the split unique; the earlier form
# ``(?:[A-Z][A-Za-z]*\.?\s*)+`` backtracked exponentially on acronyms such as
# "GAFA" and hung the runner (paper 2606-00335).
_ABBREVIATED_VENUE_RE = re.compile(r"(?:[A-Z][A-Za-z]*(?:\.\s*|\s+))+(?:\\textbf|\d)")
_ACCESS_NOTE_RE = re.compile(r"\[?\s*(?:last\s+)?(?:accessed|visited|retrieved)\b[^\]\n]*\]?", re.IGNORECASE)
_PROCEEDINGS_RE = re.compile(r"^\s*in\b|proc\.|proceedings|conference|workshop|symposium|\bconf\.", re.IGNORECASE)
_BOOK_RE = re.compile(
    r"\bpress\b|publish|springer|wiley|elsevier|cambridge|oxford|\bhall\b|verlag|\bed\.|edition",
    re.IGNORECASE,
)
_THESIS_RE = re.compile(r"\bthesis\b|dissertation", re.IGNORECASE)
_REPORT_RE = re.compile(r"technical report|tech\. rep|\breport\b", re.IGNORECASE)


def _read_group(text: str, start: int, opener: str, closer: str) -> tuple[str, int] | None:
    if start >= len(text) or text[start] != opener:
        return None
    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return text[start + 1 : index], index + 1
    return None


def _find_macro_declaration_spans(text: str, code_spans: list[tuple[int, int]] | None = None) -> list[tuple[int, int]]:
    """Return [start, end) spans of macro declarations in TeX text.

    Handles \\newcommand, \\renewcommand, \\providecommand, \\DeclareRobustCommand,
    and \\def, taking into account optional arguments, comments (%...\\n),
    escaped braces (\\{, \\}), and nested balanced braces. Excludes matches
    located inside literal code/verbatim blocks.
    """
    if code_spans is None:
        code_spans = [(m.start(), m.end()) for m in _CODE_BLOCK_RE.finditer(text)]
    spans: list[tuple[int, int]] = []
    length = len(text)
    pattern = re.compile(
        r"\\(?P<cmd>newcommand|renewcommand|providecommand|DeclareRobustCommand|def)\b"
    )

    def _skip_ws_and_comments(idx: int) -> int:
        while idx < length:
            ch = text[idx]
            if ch.isspace():
                idx += 1
            elif ch == "%":
                bs = 0
                j = idx - 1
                while j >= 0 and text[j] == "\\":
                    bs += 1
                    j -= 1
                if bs % 2 == 0:
                    nl = text.find("\n", idx)
                    if nl == -1:
                        return length
                    idx = nl + 1
                else:
                    idx += 1
            else:
                break
        return idx

    def _read_balanced_braces(start_idx: int) -> int | None:
        if start_idx >= length or text[start_idx] != "{":
            return None
        depth = 0
        idx = start_idx
        while idx < length:
            ch = text[idx]
            if ch == "\\" and idx + 1 < length:
                idx += 2
                continue
            if ch == "%":
                nl = text.find("\n", idx)
                if nl == -1:
                    return length
                idx = nl + 1
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return idx + 1
            idx += 1
        return length if depth > 0 else None

    for m in pattern.finditer(text):
        start = m.start()
        if any(s <= start < e for s, e in code_spans):
            continue
        line_start = text.rfind("\n", 0, start)
        prefix = text[line_start + 1 : start] if line_start != -1 else text[:start]
        if _comment_start(prefix) != -1:
            continue

        cmd = m.group("cmd")
        idx = m.end()
        if idx < length and text[idx] == "*":
            idx += 1

        idx = _skip_ws_and_comments(idx)
        if idx >= length:
            continue

        if cmd == "def":
            if text[idx] == "\\":
                idx += 1
                while idx < length and (text[idx].isalpha() or text[idx] == "@"):
                    idx += 1
            else:
                idx += 1
            while idx < length:
                idx = _skip_ws_and_comments(idx)
                if idx >= length:
                    break
                if text[idx] == "{":
                    break
                idx += 1
            body_end = _read_balanced_braces(idx)
            if body_end:
                spans.append((start, body_end))
        else:
            if text[idx] == "{":
                name_end = _read_balanced_braces(idx)
                idx = name_end if name_end is not None else idx + 1
            elif text[idx] == "\\":
                idx += 1
                while idx < length and (text[idx].isalpha() or text[idx] == "@"):
                    idx += 1
            else:
                idx += 1

            while True:
                idx = _skip_ws_and_comments(idx)
                if idx < length and text[idx] == "[":
                    depth = 0
                    while idx < length:
                        if text[idx] == "{":
                            depth += 1
                        elif text[idx] == "}":
                            depth -= 1
                        elif text[idx] == "]" and depth == 0:
                            idx += 1
                            break
                        idx += 1
                else:
                    break

            idx = _skip_ws_and_comments(idx)
            body_end = _read_balanced_braces(idx)
            if body_end:
                spans.append((start, body_end))

    return spans


def iter_bibitems(text: str) -> list[tuple[str, str, str]]:
    """Return ``(key, label, body)`` for every ``\\bibitem`` in ``text``."""

    items: list[tuple[str, str, str]] = []
    code_spans = [(m.start(), m.end()) for m in _CODE_BLOCK_RE.finditer(text)]

    # Exclude macro declaration contexts (e.g. \newcommand{\mbibitem}[1]{\bibitem{#1}})
    decl_spans = _find_macro_declaration_spans(text, code_spans)

    # If thebibliography environments exist, only scan within them
    bib_env_matches = list(
        re.finditer(r"\\begin\s*\{(?:thebibliography|references|cslreferences)\}", text, re.IGNORECASE)
    )
    if bib_env_matches:
        allowed_spans: list[tuple[int, int]] = []
        for m_start in bib_env_matches:
            m_end = _THEBIBLIOGRAPHY_END_RE.search(text, m_start.end())
            end_pos = m_end.start() if m_end else len(text)
            allowed_spans.append((m_start.end(), end_pos))
        starts = [
            match for match in _BIBITEM_RE.finditer(text)
            if not any(s <= match.start() < e for s, e in code_spans)
            and not any(s <= match.start() < e for s, e in decl_spans)
            and any(s <= match.start() < e for s, e in allowed_spans)
        ]
    else:
        starts = [
            match for match in _BIBITEM_RE.finditer(text)
            if not any(s <= match.start() < e for s, e in code_spans)
            and not any(s <= match.start() < e for s, e in decl_spans)
        ]
    for index, match in enumerate(starts):
        position = match.end()
        label = ""
        optional = _read_group(text, position, "[", "]")
        if optional:
            label, position = optional
            while position < len(text) and text[position].isspace():
                position += 1
        key_group = _read_group(text, position, "{", "}")
        if key_group is None:
            continue
        key, position = key_group
        end = starts[index + 1].start() if index + 1 < len(starts) else len(text)
        stop = _THEBIBLIOGRAPHY_END_RE.search(text, position, end)
        body = text[position : stop.start() if stop else end]
        items.append((key.strip(), label, body))
    return items


def _venue_type(venue: str | None, body: str, eprint: str | None) -> str:
    venue = venue or ""
    if _THESIS_RE.search(body):
        return "phdthesis"
    if _PROCEEDINGS_RE.search(venue):
        return "inproceedings"
    if venue and not re.search(r"arxiv", venue, re.IGNORECASE):
        if _BOOK_RE.search(venue) and not re.search(r"\d+\s*\(\d+\)|vol\.|\\textbf", body):
            return "book"
        return "article"
    if _REPORT_RE.search(body):
        return "techreport"
    if _BOOK_RE.search(body) and not eprint:
        return "book"
    return "misc"


def _top_level_period_cut(text: str, start: int = 0) -> int:
    """Index of the first sentence-ending ``. `` at brace depth 0 (not an initial)."""

    depth = 0
    for index in range(start, len(text)):
        char = text[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif char in ".?!" and depth == 0 and (index + 1 == len(text) or text[index + 1].isspace()):
            if char == "." and _trailing_letter_count(text[start:index]) == 1:
                continue  # initial such as "A."
            return index
    return -1


_SURNAME_FIRST_INITS_RE = re.compile(
    rf"(?<![{_LU_CLASS}{_LL_CLASS}{_MK_CLASS}])"
    rf"{_UPPER_CH}(?:{_LOWER_CH})?\."
    rf"(?:\s*-?{_UPPER_CH}(?:{_LOWER_CH})?\.)*"
    rf"\s+(?=[{_LU_CLASS}0-9\\{{“\"`])"
)
_SURNAME_FIRST_NEXT_RE = re.compile(
    rf"(?:and\b|&|\\&|{_UPPER_CH}(?:{_LOWER_CH})?\.|"
    rf"{_UPPER_CH}[{_LU_CLASS}{_LL_CLASS}{_MK_CLASS}'\-]+,\s*{_UPPER_CH}(?:{_LOWER_CH})?\.)"
)


def _authors_end_surname_first(text: str) -> int:
    """For "Smith, A., Jones, B. Title ..." return the end of the author list."""

    for match in _SURNAME_FIRST_INITS_RE.finditer(text):
        rest = text[match.end() :]
        if _SURNAME_FIRST_NEXT_RE.match(rest):
            continue
        return match.end()
    return -1


# "D.Z. Albert", "P. J. S. G. Ferreira", "K.Weierstrass", "J. van der Berg",
# "E. Schr\"odinger": initials, then a capitalized (possibly accented) surname.
# Two-letter initials are limited to digraphs, so "Z. Li. Title" ends at "Li".
_INITIAL = rf"(?:Ch|Th|Sh|Zh|Kh|Ph|Gh|Ts|Yu|Ya|Ye|Yo|Ju|{_UPPER_CH})\."
_PARTICLE = r"(?:[Vv]an|[Vv]on|[Dd]er|[Dd]en|[Dd]e|[Dd]el|[Dd]ella|[Dd]a|[Dd]i|[Dd]u|[Ll]a|[Ll]e|dos|das|ter|zu)"
_SURNAME = (
    rf"(?:{_PARTICLE}\s+)*(?:[{_LU_CLASS}]|\\['`^\"~=.uvHckrbd]|\{{)[^\s,;:]*"
    rf"(?:\s+{_PARTICLE}\s+[{_LU_CLASS}][^\s,;:]*)*"  # "L. Beirão da Veiga"
)
_INITIALS_NAME_RE = re.compile(rf"(?:{_INITIAL}\s*-?\s*)+{_SURNAME}")
# "P Hästö" (initial without a period) is accepted only for a later name that
# is directly followed by a separator, so a title such as "A Survey of" is not.
_BARE_INITIAL_NAME_RE = re.compile(rf"{_UPPER_CH}\s+{_SURNAME}(?=\s*(?:,|;|&|\\&|\band\b))")
_NAME_SEPARATOR_RE = re.compile(r"\s*(?:,\s*and\s+|,\s*&\s*|\s+and\s+|\\&\s*|&\s*|[,;]\s*)")
_ET_AL_RE = re.compile(
    r"\s*,?\s*(?:\\(?:textit|emph)\s*\{\s*et\s+al\.?\s*\}|\{\\(?:em|it)\s+et\s+al\.?\s*\}|et\s+al\.?|and\s+others)"
)
_QUOTE_PAIRS = (("``", ("''", '"', "”")), ('"', ('"', "''")), ("“", ("”", '"', "''")))


def _spaced(text: str) -> str:
    """Same-length copy with LaTeX spacing (``~``, ``\\,``, ``\\ ``) as blanks."""

    # ``\~a`` is an accent, not a non-breaking space.
    return re.sub(r"(?<!\\)~", " ", text).replace("\\,", "  ").replace("\\ ", "  ")


def _name_end(match: re.Match[str]) -> int:
    """End of a name, without a sentence period ("M.P. Sundqvist. Title")."""

    matched = match.group(0)
    if matched.endswith("."):
        plain = latex_to_text(matched[:-1]) if ("\\" in matched or "{" in matched) else matched[:-1]
        lower_count = 0
        preceding_base: str | None = None
        for ch in reversed(plain):
            if unicodedata.combining(ch):
                continue
            if ch.islower():
                lower_count += 1
            else:
                preceding_base = ch
                break
        if lower_count >= 2 or (
            lower_count == 1 and preceding_base is not None and preceding_base.isupper()
        ):
            return match.end() - 1
    return match.end()


_LEAD_YEAR_RE = re.compile(r"[\s,.]*\(?((?:19|20)\d{2})[a-z]?\)?(?![\d/])")


def _initials_first_authors(body: str) -> tuple[int, int, int | None] | None:
    """Find the author block of "I. Surname, J. Other and K. Last, 1988, Title, ...".

    Returns ``(authors_end, title_start, year)``. ``None`` when ``body`` does
    not start with such a list or the list is not followed by a year, a comma
    or a formatted title, so the caller can fall back to other heuristics.
    """

    match = _INITIALS_NAME_RE.match(body, len(body) - len(body.lstrip()))
    if match is None:
        return None
    matched_text = match.group(0)
    plain_match = latex_to_text(matched_text) if ("\\" in matched_text or "{" in matched_text) else matched_text
    if not any(ch.islower() for ch in plain_match):
        return None
    end = _name_end(match)
    while True:
        separator = _NAME_SEPARATOR_RE.match(body, end)
        if separator is None:
            break
        name = _INITIALS_NAME_RE.match(body, separator.end()) or _BARE_INITIAL_NAME_RE.match(
            body, separator.end()
        )
        if name is None:
            break
        end = _name_end(name)
    et_al = _ET_AL_RE.match(body, end)
    if et_al:
        end = et_al.end()
    rest = end
    year = None
    lead_year = _LEAD_YEAR_RE.match(body, end)
    if lead_year:
        year = int(lead_year.group(1))
        rest = lead_year.end()
    after = body[rest:].lstrip(" \t\n,.:")
    if year is None and not body[end:].lstrip(" \t\n").startswith((",", ".", ":", "\\emph", "\\textit", "{")):
        return None
    return end, len(body) - len(after), year


def _title_venue_after_authors(rest: str) -> tuple[str | None, str | None]:
    """Split "Title, \\textit{Venue} 12, 34" (or an italic title) after the authors."""

    stripped = rest.lstrip()
    in_venue = re.match(r"[Ii]n:?\s+", stripped)
    if in_venue:
        # No title: "A. Hegyi, B. De Schutter, in: B.S. Kerner (Ed.), Book, ...".
        return None, (re.split(r",|\(", stripped[in_venue.end() :])[0].strip() or None)
    for opener, closers in _QUOTE_PAIRS:
        if stripped.startswith(opener):
            # ``Title,'' \textit{Venue} -- also the mixed ``Title," form.
            quoted = stripped[len(opener) :]
            close = min((index for index in map(quoted.find, closers) if index > 0), default=-1)
            if close > 0:
                after = quoted[close:].lstrip("'\"”").strip(" \t\n,.")
                italic = _ITALIC_RE.match(after)
                venue = (italic.group(1) or italic.group(2)) if italic else re.split(r"\\textbf|\{\\bf|\(|,|\d", after)[0]
                return quoted[:close].strip(" ,"), (venue.strip() or None)
            break
    italic = _ITALIC_RE.search(rest)
    if italic:
        before = rest[: italic.start()]
        before = re.sub(r"(?:,?\s*\b(?:19|20)\d{2}[a-z]?)?[\s,.;:]*(?:\b[Ii]n:?)?[\s,.;:]*$", "", before)
        before = before.strip(" \t\n,.;:")
        venue = italic.group(1) or italic.group(2)
        if len(latex_to_text(before).split()) >= 2:
            # "Direct construction of superoscillations, IEEE \textit{Trans. ...}"
            pieces = before.rsplit(",", 1)
            if len(pieces) == 2 and 0 < len(pieces[1].split()) <= 2 and not re.search(r"[a-z]{4}", pieces[1]):
                return pieces[0], f"{pieces[1].strip()} {venue}"
            return before, venue
        if re.match(r"\s*(?:\\textbf|\{\\bf|\d)", rest[italic.end() :]):
            # Physics style without a title: "\textit{Small} \textbf{15}, 1904396".
            return None, venue
        after = rest[italic.end() :].strip(" \t\n,.")
        return venue, (re.split(r"\\textbf|\{\\bf|\(|,|\d", after)[0].strip() or None)
    if _ABBREVIATED_VENUE_RE.match(rest):
        # Physics style without a title: "Phys. Rev. Lett. \textbf{106}, 1 (2011)".
        return None, re.split(r"\\textbf|\d", rest)[0]
    cuts =[cut for cut in (_top_level_period_cut(rest),) if cut > 0]
    marker = re.search(r",\s*(?:\[|[Ii]n:?\s)", rest)
    if marker:
        cuts.append(marker.start())
    # "Title, Phys. Rev. X \textbf{14}": the venue starts after a comma.
    for comma in re.finditer(r",\s*", rest):
        if _ABBREVIATED_VENUE_RE.match(rest, comma.end()):
            cuts.append(comma.start())
            break
    if not cuts:
        comma = rest.find(",")
        cuts.append(comma if comma > 0 else len(rest))
    cut = min(cuts)
    title, remainder = rest[:cut], rest[cut:]
    venue_match = re.search(r"\b[Ii]n:?\s+([^,(]+)", remainder)
    venue = venue_match.group(1) if venue_match else re.split(r"\\textbf|\{\\bf|\(|,|\d", remainder.lstrip(" ,.;"))[0]
    venue = venue.strip()
    return title or None, (venue if venue and not venue.startswith(("[", "http")) else None)


_VANCOUVER_RE = re.compile(
    rf"^\s*((?:{_UPPER_CH}[{_LU_CLASS}{_LL_CLASS}{_MK_CLASS}'\-]+\s+[{_LU_CLASS}]{{1,3}},\s*)+"
    rf"{_UPPER_CH}[{_LU_CLASS}{_LL_CLASS}{_MK_CLASS}'\-]+\s+[{_LU_CLASS}]{{1,3}})\.\s+({_UPPER_CH}.*)",
    re.DOTALL,
)
_SURNAME_FIRST_RE = re.compile(
    rf"\s*{_UPPER_CH}[^\s,.]+(?:\s{_UPPER_CH}[^\s,.]+)?,\s*{_UPPER_CH}(?:{_LOWER_CH})?\."
)
_COLON_MATCH_RE = re.compile(rf"^\s*([^:]{{3,300}}?):\s+({_UPPER_CH}.*)", re.DOTALL)
_COLON_SENTENCE_BREAK_RE = re.compile(rf"(?:{_LETTER_CH}){{3,}}\.\s+{_LETTER_CH}")
_COLON_BAD_AND_RE = re.compile(
    rf"\b(?:and|\\&|&)\s+{_UPPER_CH}[{_LU_CLASS}{_LL_CLASS}{_MK_CLASS}'\-]+(?:\s+{_UPPER_CH}\.?)?,\s*"
)
_COLON_END_AUTHOR_RE = re.compile(
    rf"(?:,\s*{_UPPER_CH}(?:{_LOWER_CH})?\.?|\b{_UPPER_CH}\.|"
    rf"\band\s+{_UPPER_CH}[{_LU_CLASS}{_LL_CLASS}{_MK_CLASS}'\-]+(?:\s+{_UPPER_CH}\.?)?)\s*$",
    re.IGNORECASE,
)


def _parse_plain_bibitem_fields(
    body: str,
    label_year: re.Match[str] | None,
    year: int | None,
) -> tuple[str, str | None, str | None, int | None]:
    authors_text = ""
    title: str | None = None
    venue: str | None = None
    quoted = _QUOTED_TITLE_RE.search(body)
    if quoted:
        authors_text = body[: quoted.start()]
        title = next(group for group in quoted.groups() if group)
        rest = body[quoted.end() :]
        italic = _ITALIC_RE.search(rest)
        if italic:
            venue = italic.group(1) or italic.group(2)
        else:
            # "Phys. Rev. D \textbf{34}, 470": the venue ends at the volume.
            venue = re.split(r"\\textbf|,|\s\d", rest.strip(" ,."))[0]
    else:
        paren = _PAREN_YEAR_RE.search(body)
        first_italic = _ITALIC_RE.search(body)
        first_bold = body.find("\\textbf")
        initials_first = _initials_first_authors(_spaced(body))
        rest_after_paren = body[paren.end() :].lstrip(" .,") if paren else ""
        before_paren = body[: paren.start()].strip() if paren else ""
        has_apa_separator = any(body[paren.end() :].lstrip().startswith(sep) for sep in (".", ":")) if paren else False
        has_title_preps = bool(re.search(r"\b(in|of|on|for|with|to|from|via|using|based|towards|through)\b", before_paren, re.I))
        is_apa = (
            paren is not None
            and paren.start() < 250
            and has_apa_separator
            and not has_title_preps
            and len(rest_after_paren.split()) >= 2
            and len(rest_after_paren) >= 10
            and not re.search(r"arxiv|doi|https?://|preprint", before_paren, re.I)
            and not (initials_first is not None and initials_first[1] < paren.start())
            and not rest_after_paren.lower().startswith("doi:")
            and (first_italic is None or paren.start() < first_italic.start())
            and (first_bold < 0 or paren.start() < first_bold)
        )
        if is_apa:
            # APA/author-year: "Authors (2020). Title. Venue, ..."
            authors_text = body[: paren.start()]
            if label_year is None:
                year = int(paren.group(1))
            rest = rest_after_paren
            italic = _ITALIC_RE.match(rest)
            if italic:
                title = italic.group(1) or italic.group(2)
                rest = rest[italic.end() :]
            else:
                cut = _top_level_period_cut(rest)
                title, rest = (rest[:cut], rest[cut + 1 :]) if cut > 0 else (rest, "")
            italic = _ITALIC_RE.search(rest)
            venue = (italic.group(1) or italic.group(2)) if italic else rest.strip(" ,.").split(",")[0]
        else:
            italic = _ITALIC_RE.search(body)
            vancouver_match = _VANCOUVER_RE.match(body)
            surname_first = _SURNAME_FIRST_RE.match(latex_to_text(body))
            spaced = _spaced(body)
            initials_first = None if surname_first else initials_first
            if vancouver_match:
                authors_text = vancouver_match.group(1)
                title, venue = _title_venue_after_authors(vancouver_match.group(2))
            elif initials_first is not None:
                end, title_start, lead_year = initials_first
                authors_text = body[:end]
                title, venue = _title_venue_after_authors(spaced[title_start:])
                if (lead_year is None and paren is not None and paren.start() >= title_start
                        and spaced[paren.end():].lstrip().startswith(",") and title
                        and title.rstrip().endswith(paren.group(0))):
                    title = title[: -len(paren.group(0))].rstrip()
                year = lead_year or year
            elif surname_first:
                colon_match = _COLON_MATCH_RE.match(body)
                colon_cand = colon_match.group(1).strip() if colon_match else ""
                is_colon_authors = (
                    colon_match is not None
                    and not re.search(r"arxiv|doi|https?://|\bvol\b|\bpp\b|\bissue\b|\bpage\b|\bnote\b|\bin\b", colon_cand, re.I)
                    and not _COLON_SENTENCE_BREAK_RE.search(colon_cand)
                    and not _COLON_BAD_AND_RE.search(colon_cand)
                    and bool(_COLON_END_AUTHOR_RE.search(colon_cand))
                    and bool(parse_free_authors(colon_cand))
                )
                if is_colon_authors and colon_match:
                    authors_text = colon_match.group(1)
                    title, venue = _title_venue_after_authors(colon_match.group(2))
                else:
                    end = _authors_end_surname_first(body)
                    authors_text = body[:end] if end > 0 else body.split(".")[0]
                    rest = body[end:] if end > 0 else ""
                    cut = _top_level_period_cut(rest)
                    if italic and (cut < 0 or italic.start() - end <= cut):
                        title = rest[: max(0, italic.start() - end)].strip(" ,.") or None
                    else:
                        title = rest[:cut] if cut > 0 else None
                    venue = (italic.group(1) or italic.group(2)) if italic else None
            else:
                # "I. Surname, J. Other, and K. Last, Title, Venue ..." (math
                # and physics styles). Physics often omits the title.
                and_match = None
                for and_match in re.finditer(r"\band\b|\\&", body[: italic.start() if italic else len(body)]):
                    pass
                search_from = and_match.end() if and_match else 0
                comma = re.search(r",", body[search_from:])
                end = search_from + comma.start() if comma else -1
                if italic and (end < 0 or italic.start() < end):
                    end = italic.start()
                period_split = False
                if end <= 0 and and_match is not None:
                    period_cut = _top_level_period_cut(body)
                    if period_cut > and_match.end() and body[period_cut + 1 :].strip():
                        end = period_cut
                        period_split = True
                authors_text = body[:end] if end > 0 else ""
                rest_start = (end + 1) if period_split else end
                rest = body[rest_start:].lstrip(" ,") if end > 0 else body
                if italic and italic.start() >= end:
                    before = body[rest_start : italic.start()].strip(" ,.")
                    if before and len(before.split()) >= 3:
                        title, venue = before, italic.group(1) or italic.group(2)
                    else:
                        title = italic.group(1) or italic.group(2)
                        after = body[italic.end() :].strip(" ,.")
                        venue = re.split(r"\\textbf|\(|,|\d", after)[0] or None
                elif _ABBREVIATED_VENUE_RE.match(rest):
                    venue = re.split(r"\\textbf|\d", rest)[0]
                else:
                    cut = _top_level_period_cut(rest)
                    title = rest[:cut] if cut > 0 else (rest.strip(" ,.") or None if period_split else None)
    return authors_text, title, venue, year


def _parse_bibitem_body(key: str, label: str, body: str, arxiv_id: str | None, source: str) -> Entry:
    body = _DROPPED_COMMANDS_RE.sub(lambda match: " " if "newblock" not in match.group(0) else match.group(0), body)
    body = body.strip()
    urls = [next(group for group in match.groups() if group) for match in _URL_RE.finditer(body)]
    doi = normalize_doi(body)
    eprint = normalize_arxiv(body)
    url = next((value for value in urls if "doi.org" not in value), None) or (urls[0] if urls else None)
    # Years inside identifiers (DOIs, arXiv IDs, URLs) or access notes are not
    # publication years.
    year_text = _URL_RE.sub(" ", _DOI_RE.sub(" ", body))
    year_text = _ACCESS_NOTE_RE.sub(" ", year_text)
    year_text = re.sub(r"\d{4}\.\d{4,5}", " ", year_text)
    label_year = _PAREN_YEAR_RE.search(label)
    years = _YEAR_RE.findall(year_text)
    year = int(label_year.group(1)) if label_year else (int(years[-1]) if years else None)

    authors_text = title = venue = None
    info = defaultdict(list)
    for match in re.finditer(r"\\bibinfo\s*\{(\w+)\}\s*\{", body):
        name = match.group(1).lower()
        val_start = match.end() - 1
        try:
            val_end = _skip_braced(body, val_start)
            info[name].append(body[val_start + 1 : val_end - 1])
        except _BibSyntaxError:
            pass
    if not info:
        for name, value in _BIBINFO_RE.findall(body):
            info[name.lower()].append(value)
    if info:
        authors = [latex_to_text(value).strip().rstrip(" ,.") for value in info.get("author", [])]
        title = info.get("title", [None])[0]
        venue = (info.get("journal") or info.get("booktitle") or [None])[0]
        year = parse_year((info.get("year") or [None])[0]) or year
        doi = normalize_doi((info.get("doi") or [None])[0]) or doi
        eprint = normalize_arxiv((info.get("eprint") or [None])[0]) or eprint
        return Entry(
            citation_key=key,
            entry_type=_venue_type(venue, body, eprint),
            title=_clean_field(title),
            authors=[name for name in authors if name],
            year=year,
            doi=doi,
            journal=_clean_field(venue),
            url=url,
            eprint=eprint,
            source=source,
            arxiv_id=arxiv_id,
        )

    if re.search(r"\\newblock(?![A-Za-z@])", body):
        raw_blocks = re.split(r"\\newblock(?![A-Za-z@])", body)
        leading_newblock = not raw_blocks[0].strip()
        blocks = [block.strip() for block in raw_blocks if block.strip()]
        if leading_newblock and len(blocks) == 1:
            authors_text, title, venue, year = _parse_plain_bibitem_fields(blocks[0], label_year, year)
        elif leading_newblock and len(blocks) == 2:
            authors_text, title, _, year = _parse_plain_bibitem_fields(blocks[0], label_year, year)
            if title is None:
                cut = _top_level_period_cut(blocks[0])
                if cut > 0 and blocks[0][cut + 1 :].strip():
                    authors_text = blocks[0][:cut]
                    title = blocks[0][cut + 1 :].strip()
                else:
                    title = blocks[0]
                    authors_text = ""
            venue_block = blocks[1]
            italic = _ITALIC_RE.search(venue_block)
            venue = (italic.group(1) or italic.group(2)) if italic else venue_block.split(",")[0]
        else:
            authors_text = _PAREN_YEAR_RE.sub("", blocks[0]) if blocks else ""
            title = blocks[1] if len(blocks) > 1 else None
            venue_block = blocks[2] if len(blocks) > 2 else None
            if venue_block:
                italic = _ITALIC_RE.search(venue_block)
                venue = (italic.group(1) or italic.group(2)) if italic else venue_block.split(",")[0]
    else:
        authors_text, title, venue, year = _parse_plain_bibitem_fields(body, label_year, year)

    venue_text = _clean_field(venue)
    entry_type = _venue_type(venue_text, body, eprint)
    if venue_text:
        venue_text = re.sub(r"^in:?\s+", "", venue_text, flags=re.IGNORECASE) or None
    return Entry(
        citation_key=key,
        entry_type=entry_type,
        title=_clean_field(title),
        authors=parse_free_authors(authors_text or ""),
        year=year,
        doi=doi,
        journal=venue_text,
        url=url,
        eprint=eprint,
        source=source,
        arxiv_id=arxiv_id,
    )


def parse_ams_bib(text: str, arxiv_id: str | None = None) -> list[Entry]:
    """Parse AMS-LaTeX / amsrefs bibliography entries (\\bib{key}{type}{...})."""
    entries: list[Entry] = []
    pattern = re.compile(r"\\bib\s*\{([^{}]+)\}\s*\{([^{}]+)\}\s*\{")
    for m in pattern.finditer(text):
        key = m.group(1).strip()
        entry_type = m.group(2).strip().lower()
        braced = _read_group(text, m.end() - 1, "{", "}")
        if not braced:
            continue
        body, _ = braced
        authors: list[str] = []
        fields: dict[str, str] = {}
        field_match_re = re.compile(r"([A-Za-z]+)\s*=\s*\{")
        f_pos = 0
        while f_pos < len(body):
            fm = field_match_re.search(body, f_pos)
            if not fm:
                break
            fname = fm.group(1).lower()
            val_res = _read_group(body, fm.end() - 1, "{", "}")
            if not val_res:
                f_pos = fm.end()
                continue
            val, f_pos = val_res
            val = val.strip()
            if fname in ("author", "editor"):
                authors.append(latex_to_text(val))
            elif fname not in fields:
                fields[fname] = val

        title = fields.get("title")
        venue = fields.get("journal") or fields.get("booktitle") or fields.get("conference")
        date_str = fields.get("date") or fields.get("year")
        year = None
        if date_str:
            ym = _YEAR_RE.search(date_str)
            if ym:
                year = int(ym.group(1))
        doi = normalize_doi(fields.get("doi") or body)
        eprint = normalize_arxiv(fields.get("eprint") or fields.get("arxiv") or body)
        url = fields.get("url") or (f"https://arxiv.org/abs/{eprint}" if eprint else None)

        entries.append(
            Entry(
                citation_key=key,
                entry_type=_venue_type(venue, body, eprint) if entry_type == "article" else entry_type,
                title=_clean_field(title),
                authors=[a for a in authors if a],
                year=year,
                doi=doi,
                journal=_clean_field(venue),
                url=url,
                eprint=eprint,
                source="bibitem",
                arxiv_id=arxiv_id,
            )
        )
    return entries


def _read_bbl_group(text: str, pos: int, opener: str = "{", end: int | None = None) -> tuple[str, int]:
    """Read a balanced ``{...}`` or ``[...]`` group from a ``.bbl`` file, skipping comments."""
    length = len(text) if end is None else min(end, len(text))
    while pos < length:
        ch = text[pos]
        if ch.isspace():
            pos += 1
        elif ch == "%":
            nl = text.find("\n", pos, length)
            pos = length if nl < 0 else nl + 1
        else:
            break
    if pos >= length or text[pos] != opener:
        raise ValueError(f"Expected {opener!r} at offset {pos}")
    closer = "}" if opener == "{" else "]"
    depth = 1
    index = pos + 1
    parts: list[str] = []
    chunk_start = index
    while index < length:
        ch = text[index]
        if ch == "\\" and index + 1 < length:
            index += 2
            continue
        if ch == "%":
            parts.append(text[chunk_start:index])
            nl = text.find("\n", index, length)
            index = length if nl < 0 else nl + 1
            chunk_start = index
            continue
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                parts.append(text[chunk_start:index])
                return "".join(parts), index + 1
        index += 1
    raise ValueError("Unclosed biblatex group")


_BIBLATEX_ENTRY_RE = re.compile(r"(?m)^[ \t]*\\entry\s*\{")
_BIBLATEX_FIELD_RE = re.compile(r"\\field\s*\{")
_BIBLATEX_NAME_RE = re.compile(r"\\name\s*\{")
_BIBLATEX_PERSON_PART_RE = re.compile(r"\b(family|given|prefix|suffix|literal)\s*=\s*\{")
_BIBLATEX_VERB_RE = re.compile(
    r"\\verb\s*\{(doi|url|eprint)\}[ \t]*\r*\n"
    r"((?:[ \t]*\\verb(?:[ \t]+[^\r\n]*)?\r*\n)+)"
    r"[ \t]*\\endverb"
)
_BIBLATEX_VERB_LINE_RE = re.compile(r"(?m)^[ \t]*\\verb(?:[ \t]+([^\r\n]*))?\r*$")
_BIBLATEX_SCALAR_FIELDS = frozenset({
    "title", "year", "date", "doi", "url", "eprint",
    "archiveprefix", "eprinttype", "booktitle", "journaltitle", "journal",
    "crossref", "xdata",
})


def _parse_biblatex_records(text: str) -> list[dict[str, str]]:
    """Parse BibLaTeX/Biber ``\\entry{key}{type}...\\endentry`` blocks into record dicts."""
    records: list[dict[str, str]] = []
    matches = list(_BIBLATEX_ENTRY_RE.finditer(text))
    for idx, match in enumerate(matches):
        limit = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        try:
            key, pos = _read_bbl_group(text, match.end() - 1, end=limit)
            kind, pos = _read_bbl_group(text, pos, end=limit)
        except ValueError as err:
            LOGGER.debug("Skipping malformed biblatex entry header at %d: %s", match.start(), err)
            continue
        end = text.find(r"\endentry", pos, limit)
        if end < 0:
            LOGGER.debug("Skipping unclosed biblatex entry %r at %d", key.strip(), match.start())
            continue
        body = text[pos:end]
        fields: dict[str, str] = {}
        for fm in _BIBLATEX_FIELD_RE.finditer(body):
            try:
                fname, fpos = _read_bbl_group(body, fm.end() - 1)
                fval, _ = _read_bbl_group(body, fpos)
            except ValueError:
                continue
            fname = fname.strip().lower()
            if fname in _BIBLATEX_SCALAR_FIELDS:
                mapped = "journal" if fname == "journaltitle" else ("archiveprefix" if fname == "eprinttype" else fname)
                fields.setdefault(mapped, fval.strip())

        for nm in _BIBLATEX_NAME_RE.finditer(body):
            try:
                role, npos = _read_bbl_group(body, nm.end() - 1)
                role = role.strip().lower()
                if role not in {"author", "editor"}:
                    continue
                _, npos = _read_bbl_group(body, npos)  # count
                _, npos = _read_bbl_group(body, npos)  # opts
                names_raw, _ = _read_bbl_group(body, npos)
            except ValueError:
                continue
            persons: list[str] = []
            ppos = 0
            nlen = len(names_raw)
            while ppos < nlen:
                while ppos < nlen and (names_raw[ppos].isspace() or names_raw[ppos] == ","):
                    ppos += 1
                if ppos >= nlen:
                    break
                if names_raw[ppos] != "{":
                    ppos += 1
                    continue
                try:
                    prec, ppos = _read_bbl_group(names_raw, ppos)
                except ValueError:
                    break
                parts: dict[str, str] = {}
                for pm in _BIBLATEX_PERSON_PART_RE.finditer(prec):
                    try:
                        pval, _ = _read_bbl_group(prec, pm.end() - 1)
                        parts[pm.group(1)] = pval.strip()
                    except ValueError:
                        continue
                if parts.get("literal"):
                    persons.append("{" + parts["literal"] + "}")
                elif parts.get("family"):
                    family = " ".join(parts[p] for p in ("prefix", "family") if parts.get(p))
                    name_parts = [family]
                    if parts.get("suffix"):
                        name_parts.append(parts["suffix"])
                    if parts.get("given"):
                        name_parts.append(parts["given"])
                    persons.append(", ".join(name_parts))
            if persons:
                fields.setdefault(role, " and ".join(persons))

        for vm in _BIBLATEX_VERB_RE.finditer(body):
            chunks = [chunk or "" for chunk in _BIBLATEX_VERB_LINE_RE.findall(vm.group(2))]
            fields[vm.group(1).lower()] = "".join(chunks).strip()

        key = key.strip()
        kind = kind.strip() or "misc"
        if key:
            records.append({"ID": key, "ENTRYTYPE": kind, **fields})
    return records


def _has_unbalanced_braces(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def _sanitize_bib_value(field_name: str, value: str) -> str:
    if not _has_unbalanced_braces(value):
        return value
    if field_name in {"url", "doi", "eprint"}:
        return value.replace("{", "%7B").replace("}", "%7D")
    out: list[str] = []
    open_indices: list[int] = []
    for ch in value:
        if ch == "{":
            open_indices.append(len(out))
            out.append(ch)
        elif ch == "}":
            if open_indices:
                open_indices.pop()
                out.append(ch)
        else:
            out.append(ch)
    for idx in open_indices:
        out[idx] = ""
    return "".join(out)


def _biblatex_entries(text: str) -> str:
    """Convert BibLaTeX/Biber ``\\entry{key}{type}...\\endentry`` blocks to BibTeX text."""
    records = _parse_biblatex_records(text)
    if not records:
        raise ValueError("No literal biblatex entries found")
    entries: list[str] = []
    for rec in records:
        key = rec["ID"]
        kind = rec["ENTRYTYPE"]
        field_lines = ",\n".join(
            f"  {n}={{{_sanitize_bib_value(n, v)}}}"
            for n, v in rec.items()
            if n not in {"ID", "ENTRYTYPE"}
        )
        entries.append(f"@{kind}{{{key},\n{field_lines}\n}}")
    return "\n".join(entries)


def _parse_bbl(text: str, arxiv_id: str | None = None, source: str = "bbl") -> list[Entry]:
    """Parse ``.bbl`` text supporting both classic ``\\bibitem``/``\\bib`` and BibLaTeX/Biber ``\\entry``."""
    if _BIBLATEX_ENTRY_RE.search(text):
        records = _parse_biblatex_records(text)
        if not records:
            return []
        records = resolve_bib_inheritance(records, is_bibtex=False)
        parsed: list[Entry] = []
        for rec in records:
            if not rec.get("ID", "").strip():
                continue
            if (rec.get("ENTRYTYPE") or "").strip().lower() == "xdata":
                continue
            entry = _bib_record_to_entry(rec, arxiv_id)
            entry.source = source
            parsed.append(entry)
        return parsed
    return parse_bibitems(text, arxiv_id, source)


def parse_bibitems(text: str, arxiv_id: str | None = None, source: str = "bibitem") -> list[Entry]:
    entries: list[Entry] = []
    for key, label, body in iter_bibitems(text):
        if not key:
            continue
        try:
            entries.append(_parse_bibitem_body(key, label, body, arxiv_id, source))
        except Exception as error:  # one malformed item must not drop the bibliography
            LOGGER.debug("Cannot parse bibitem %s: %s", key, error)
            entries.append(Entry(citation_key=key, source=source, arxiv_id=arxiv_id))
    ams_entries = parse_ams_bib(text, arxiv_id)
    seen_keys = {e.citation_key for e in entries}
    for e in ams_entries:
        if e.citation_key not in seen_keys:
            entries.append(e)
            seen_keys.add(e.citation_key)
    return entries


# ---------------------------------------------------------------------------
# Public extraction API
# ---------------------------------------------------------------------------


def _publication_id(version_dir: Path) -> str:
    parent = version_dir.parent
    if parent.name == "sources":
        parent = parent.parent
    return parent.name.strip().replace(".", "-")


def is_bibtex_compatible_backend(text: str) -> bool:
    """Check if the document backend supports case-insensitive BibTeX key matching."""
    code_spans = [(m.start(), m.end()) for m in _CODE_BLOCK_RE.finditer(text)]
    decl_spans = _find_macro_declaration_spans(text)
    inactive_spans = code_spans + decl_spans

    def _is_active(start: int, end: int) -> bool:
        line_start = text.rfind("\n", 0, start)
        prefix = text[line_start + 1 : start] if line_start != -1 else text[:start]
        if _comment_start(prefix) != -1:
            return False
        return not any(s <= start < e for s, e in inactive_spans)

    pkg_pattern = re.compile(
        r"\\(?:usepackage|RequirePackage)\s*(?:\[(?P<opts>[^\]]*)\])?\s*\{(?P<pkgs>[^{}]+)\}"
    )
    has_biblatex = False
    biblatex_opts = ""
    for m in pkg_pattern.finditer(text):
        if not _is_active(m.start(), m.end()):
            continue
        pkgs = [p.strip() for p in m.group("pkgs").split(",")]
        if "biblatex" in pkgs:
            has_biblatex = True
            if m.group("opts"):
                biblatex_opts += " " + m.group("opts")

    opt_pattern = re.compile(r"\\ExecuteBibliographyOptions\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}")
    for m in opt_pattern.finditer(text):
        if _is_active(m.start(), m.end()):
            biblatex_opts += " " + m.group(1)

    if has_biblatex:
        if re.search(r"\bbackend\s*=\s*bibtex8?\b", biblatex_opts, re.I):
            return True
        return False

    style_pattern = re.compile(r"\\(?:bibliographystyle|bibstyle)\s*\{[^{}]+\}")
    for m in style_pattern.finditer(text):
        if _is_active(m.start(), m.end()):
            return True

    doc_pattern = re.compile(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}")
    for m in doc_pattern.finditer(text):
        if _is_active(m.start(), m.end()):
            cls = m.group(1).strip()
            if cls in ("revtex4-2", "revtex4-1", "revtex4"):
                return True

    # Classic LaTeX may omit \bibliographystyle when its class supplies the
    # style. With no active biblatex package, \bibliography still invokes the
    # BibTeX path and permits a unique case-insensitive key match.
    for m in re.finditer(r"\\bibliography\s*\{[^{}]+\}", text):
        if _is_active(m.start(), m.end()):
            return True

    return False


def resolve_bibtex_case_aliases(raw_bib: str, cited_keys: set[str]) -> str:
    """Map case-mismatched citation keys to their unique case-insensitive targets in raw_bib.

    Preserves parent-child crossref/xdata relationships if a parent key is aliased.
    """
    if not cited_keys:
        return raw_bib

    spans = list(_iter_entry_spans(raw_bib))
    actual_entries = [
        (typ, key, a, b)
        for typ, key, a, b in spans
        if typ not in {"comment", "string", "preamble"} and key
    ]
    if not actual_entries:
        return raw_bib

    actual_key_set = {key for _, key, _, _ in actual_entries}
    exact_matches = cited_keys.intersection(actual_key_set)
    unmatched_cited = cited_keys - exact_matches
    unmatched_actual = actual_key_set - exact_matches

    wanted: dict[str, set[str]] = defaultdict(set)
    for k in unmatched_cited:
        wanted[k.casefold()].add(k)

    available: dict[str, set[str]] = defaultdict(set)
    for ak in unmatched_actual:
        available[ak.casefold()].add(ak)

    mapping: dict[str, str] = {}
    for cf, targets in wanted.items():
        candidates = available.get(cf, set())
        if len(targets) == 1 and len(candidates) == 1:
            target_key = next(iter(targets))
            actual_key = next(iter(candidates))
            if actual_key != target_key:
                mapping[actual_key] = target_key

    if not mapping:
        return raw_bib

    changes: list[tuple[int, int, str]] = []
    for typ, key, a, b in actual_entries:
        if key in mapping:
            m = _ENTRY_HEAD_RE.match(raw_bib, a)
            if m and m.group(3) == key:
                changes.append((m.start(3), m.end(3), mapping[key]))

    for a, b, val in reversed(changes):
        raw_bib = raw_bib[:a] + val + raw_bib[b:]

    for old_k, new_k in mapping.items():
        raw_bib = re.sub(
            rf"(?i)(\b(?:crossref|xdata)\s*=\s*[\"\{{])([^{{\}}\"]*?)(\b{re.escape(old_k)}\b)([^{{\}}\"]*?)([\"\}}])",
            lambda m: m.group(1) + m.group(2) + new_k + m.group(4) + m.group(5),
            raw_bib,
        )

    return raw_bib


def extract(
    version_dir: str | Path,
    text: str,
    extra_citation_keys: set[str] | None = None,
    recovery_bbls: list[tuple[str, str]] | None = None,
) -> list[Entry]:
    """Return the bibliography of one version.

    ``text`` is the flattened compilation text from ``gather.flatten``. Entries
    from ``.bib`` files are restricted to keys that the text cites (unless it
    uses ``\\nocite{*}``) because shared ``.bib`` files often contain hundreds
    of unrelated entries. ``extra_citation_keys`` is an explicit publication
    scope supplied by the caller for an exact key present in another version;
    it never enables fuzzy matching or whole-library fallback.
    """

    version_dir = Path(version_dir)
    arxiv_id = _publication_id(version_dir)
    entries = parse_bibitems(text, arxiv_id, "bibitem")
    seen = {entry.citation_key for entry in entries}

    from .harvmac import is_harvmac_source, extract_harvmac_bib
    if is_harvmac_source(text):
        for entry in extract_harvmac_bib(text, arxiv_id):
            if entry.citation_key not in seen:
                entries.append(entry)
                seen.add(entry.citation_key)

    if _BIBLIOGRAPHY_RE.search(text):
        cited = set(cite_keys(text))
        if extra_citation_keys:
            cited.update(extra_citation_keys)
        keep_all = bool(_NOCITE_ALL_RE.search(text))
        bib_files = _resolve_bib_files(version_dir, text)
        is_bibtex = is_bibtex_compatible_backend(text)

        raw_files: list[tuple[Path, str]] = []
        for path in bib_files:
            raw, _ = read_tex(path)
            raw_files.append((path, raw))

        target_to_aliases: dict[str, set[str]] = defaultdict(set)
        all_records: list[dict[str, str]] = []

        if not is_bibtex or not cited:
            # Fast path: Biber (exact-case only) or no citations.
            # Single pass selection over raw files without building whole-library casefold indexes.
            for path, raw in raw_files:
                selected_text = select_entries(raw, None if keep_all else cited)
                all_records.extend(parse_bib_text(selected_text, is_bibtex=is_bibtex))
        else:
            # BibTeX backend: first pass selects exact matches for cited keys
            found_exact: set[str] = set()
            for path, raw in raw_files:
                selected_text = select_entries(raw, None if keep_all else cited - found_exact)
                records = parse_bib_text(selected_text, is_bibtex=is_bibtex)
                all_records.extend(records)
                found_exact.update(r.get("ID", "").strip() for r in records if "ID" in r)

            unmatched_cited = cited - found_exact
            if unmatched_cited:
                wanted_cf: dict[str, set[str]] = defaultdict(set)
                for ck in unmatched_cited:
                    wanted_cf[ck.casefold()].add(ck)

                # Scan entry keys across files to find candidates matching wanted_cf
                entries_by_casefold: dict[str, set[str]] = defaultdict(set)
                for path, raw in raw_files:
                    for etype, key, a, b in _iter_entry_spans(raw):
                        if etype not in {"comment", "string", "preamble"} and key:
                            cf = key.casefold()
                            if cf in wanted_cf:
                                entries_by_casefold[cf].add(key)

                # Only alias when there is exactly 1 unmatched cited spelling AND exactly 1 candidate key in entire scope
                keys_to_fetch: set[str] = set()
                for cf, targets in wanted_cf.items():
                    candidates = entries_by_casefold.get(cf, set())
                    if len(targets) == 1 and len(candidates) == 1:
                        target_key = next(iter(candidates))
                        cited_spelling = next(iter(targets))
                        target_to_aliases[target_key].add(cited_spelling)
                        keys_to_fetch.add(target_key)

                if keys_to_fetch:
                    for path, raw in raw_files:
                        selected_text = select_entries(raw, keys_to_fetch)
                        all_records.extend(parse_bib_text(selected_text, is_bibtex=is_bibtex))

        if not keep_all and len(raw_files) > 1:
            known_ids = {r.get("ID", "").strip() for r in all_records if "ID" in r}
            needed_parents: set[str] = set()
            for r in all_records:
                for k, v in r.items():
                    if k.lower() in ("crossref", "xdata"):
                        for pk in v.split(","):
                            pk = pk.strip()
                            if pk and pk not in known_ids:
                                needed_parents.add(pk)
            while needed_parents:
                pk = needed_parents.pop()
                for _, raw in raw_files:
                    ptext = _find_entry_in_text(raw, pk)
                    if ptext:
                        parent_records = parse_bib_text(ptext, is_bibtex=is_bibtex)
                        for prec in parent_records:
                            pid = prec.get("ID", "").strip()
                            if pid and pid not in known_ids:
                                all_records.append(prec)
                                known_ids.add(pid)
                                for k, v in prec.items():
                                    if k.lower() in ("crossref", "xdata"):
                                        for gpk in v.split(","):
                                            gpk = gpk.strip()
                                            if gpk and gpk not in known_ids:
                                                needed_parents.add(gpk)

        all_records = resolve_bib_inheritance(all_records, is_bibtex=is_bibtex)
        for record in all_records:
            key = record.get("ID", "").strip()
            etype = (record.get("ENTRYTYPE") or "").lower()
            if not key or etype == "xdata":
                continue

            # Emit exact entry if cited directly or keep_all
            if key in cited or (keep_all and key not in target_to_aliases):
                if key not in seen:
                    entries.append(_bib_record_to_entry(record, arxiv_id))
                    seen.add(key)

            # Emit aliased entry for cited keys that map to this record
            if key in target_to_aliases:
                for cited_key in sorted(target_to_aliases[key]):
                    if cited_key not in seen:
                        aliased_record = dict(record)
                        aliased_record["ID"] = cited_key
                        entries.append(_bib_record_to_entry(aliased_record, arxiv_id))
                        seen.add(cited_key)
        if not bib_files:
            # Only reachable when a group keeps .bbl files (not the case for M1).
            for path in sorted(version_dir.rglob("*.bbl")):
                raw, _ = read_tex(path)
                for entry in _parse_bbl(raw, arxiv_id, "bbl"):
                    if entry.citation_key not in seen:
                        entries.append(entry)
                        seen.add(entry.citation_key)
            if recovery_bbls:
                for member_name, bbl_text in recovery_bbls:
                    for entry in _parse_bbl(bbl_text, arxiv_id, "bbl"):
                        if entry.citation_key not in seen:
                            entries.append(entry)
                            seen.add(entry.citation_key)
        elif recovery_bbls and (cited - seen):
            # If cited keys are missing from resolved .bib files, check recovery .bbl
            for member_name, bbl_text in recovery_bbls:
                for entry in _parse_bbl(bbl_text, arxiv_id, "bbl"):
                    if entry.citation_key in (cited - seen) and entry.citation_key not in seen:
                        entries.append(entry)
                        seen.add(entry.citation_key)
    elif not entries:
        # No explicit bibliography command, but .bbl may be shipped
        for path in sorted(version_dir.rglob("*.bbl")):
            raw, _ = read_tex(path)
            for entry in _parse_bbl(raw, arxiv_id, "bbl"):
                if entry.citation_key not in seen:
                    entries.append(entry)
                    seen.add(entry.citation_key)
        if recovery_bbls:
            for member_name, bbl_text in recovery_bbls:
                for entry in _parse_bbl(bbl_text, arxiv_id, "bbl"):
                    if entry.citation_key not in seen:
                        entries.append(entry)
                        seen.add(entry.citation_key)
    return entries


def source_counts(entries_by_version: dict[Any, list[Entry]]) -> dict[str, int]:
    """Count entries before deduplication by origin (``bib``/``bibitem``/``bbl``)."""

    counts: Counter[str] = Counter()
    for entries in entries_by_version.values():
        counts.update(entry.source for entry in entries)
    return dict(sorted(counts.items()))


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------


def _first_author_family(entry: Entry) -> str:
    if not entry.authors:
        return ""
    tokens = normalize_title(entry.authors[0]).split()
    return tokens[-1] if tokens else ""


def _token_similarity(left: str, right: str) -> float:
    a, b = set(left.split()), set(right.split())
    return len(a & b) / len(a | b) if a and b else 0.0


class _Groups:
    """Union-find over entries that refuses merges with conflicting identifiers."""

    def __init__(self, entries: list[Entry]) -> None:
        self.parent = list(range(len(entries)))
        self.dois = [{entry.doi} if entry.doi else set() for entry in entries]
        self.arxivs = [{entry.eprint} if entry.eprint else set() for entry in entries]
        self.years = [{entry.year} if entry.year else set() for entry in entries]
        self.authors = [{_first_author_family(entry)} - {""} for entry in entries]
        self.titles = [{normalize_title(entry.title)} - {""} for entry in entries]

    def find(self, index: int) -> int:
        while self.parent[index] != index:
            self.parent[index] = self.parent[self.parent[index]]
            index = self.parent[index]
        return index

    def conflict(self, left: int, right: int, strict_titles: bool) -> bool:
        if self.dois[left] and self.dois[right] and not self.dois[left] & self.dois[right]:
            return True
        if self.arxivs[left] and self.arxivs[right] and not self.arxivs[left] & self.arxivs[right]:
            return True
        if strict_titles:
            if self.years[left] and self.years[right] and min(
                abs(a - b) for a in self.years[left] for b in self.years[right]
            ) > 1:
                return True
            if self.authors[left] and self.authors[right] and not self.authors[left] & self.authors[right]:
                return True
        elif self.titles[left] and self.titles[right]:
            best = max(_token_similarity(a, b) for a in self.titles[left] for b in self.titles[right])
            if best < 0.5:
                return True
        return False

    def union(self, left: int, right: int, *, force: bool = False, strict_titles: bool = False) -> None:
        left, right = self.find(left), self.find(right)
        if left == right or (not force and self.conflict(left, right, strict_titles)):
            return
        self.parent[right] = left
        for attribute in (self.dois, self.arxivs, self.years, self.authors, self.titles):
            attribute[left] |= attribute[right]


def _merge_group(members: list[tuple[int, Entry]], key: str) -> dict[str, Any]:
    # Most recent version first; inside a version prefer .bib and fuller entries.
    ordered = [
        entry
        for _, entry in sorted(
            members, key=lambda item: (-item[0], item[1].source != "bib", -item[1].completeness())
        )
    ]
    merged: dict[str, Any] = {name: next((getattr(e, name) for e in ordered if getattr(e, name)), None) for name in MERGED_FIELDS}
    authors = next((entry.authors for entry in ordered if entry.authors), [])
    entry_type = next((entry.entry_type for entry in ordered if entry.entry_type != "misc"), "misc")
    url = merged["url"] or (f"https://arxiv.org/abs/{merged['eprint']}" if merged["eprint"] else None)
    return {
        "arxiv_id": ordered[0].arxiv_id,
        "citation_key": key,
        "entry_type": entry_type,
        "title": merged["title"],
        "authors": list(authors),
        "year": merged["year"],
        "doi": merged["doi"],
        "journal": merged["journal"],
        "url": url,
    }


def dedup(
    entries_by_version: dict[Any, list[Entry]], *, return_conflicts: bool = False
) -> tuple[list[dict[str, Any]], dict[int, dict[str, str]]] | tuple[
    list[dict[str, Any]], dict[int, dict[str, str]], list[dict[str, Any]]
]:
    """Merge duplicate references within and across versions.

    Two entries describe the same work when they share a DOI or an arXiv ID,
    when their normalized titles match (and neither year nor first author
    contradicts it), or when they use the same citation key in different
    versions without contradicting identifiers. The chosen key of a group is the
    one used by its most recent version, so ``vaswani2017`` (v1) and
    ``vit_transformer`` (v2, v3) become ``vit_transformer``. Fields are unioned,
    preferring values from more recent versions.

    Returns the unified rows (columns of the ``bibtex`` table) and
    ``{version: {old_key: chosen_key}}`` for every version. With
    ``return_conflicts=True``, also returns duplicate same-version keys that
    could not be safely unified; callers must gate these because a citation key
    cannot distinguish the two records.
    """

    flat: list[tuple[int, Entry]] = []
    for version, entries in entries_by_version.items():
        number = int(str(version).lower().removeprefix("v"))
        flat.extend((number, entry) for entry in entries if entry.citation_key)
    rename_maps: dict[int, dict[str, str]] = {
        int(str(version).lower().removeprefix("v")): {} for version in entries_by_version
    }
    if not flat:
        return ([], rename_maps, []) if return_conflicts else ([], rename_maps)

    groups = _Groups([entry for _, entry in flat])
    first_by_version_key: dict[tuple[int, str], int] = {}
    by_doi: dict[str, int] = {}
    by_arxiv: dict[str, int] = {}
    by_title: dict[str, list[int]] = defaultdict(list)
    by_key: dict[str, list[int]] = defaultdict(list)

    for index, (version, entry) in enumerate(flat):
        # 1. The same key is not proof that two entries are one reference.
        previous = first_by_version_key.setdefault((version, entry.citation_key), index)
        if previous != index:
            groups.union(previous, index, strict_titles=True)
    for index, (version, entry) in enumerate(flat):
        # 2. Persistent identifiers.
        if entry.doi:
            groups.union(by_doi.setdefault(entry.doi, index), index)
        if entry.eprint:
            groups.union(by_arxiv.setdefault(entry.eprint, index), index)
    for index, (version, entry) in enumerate(flat):
        # 3. Identical normalized titles (long enough to be distinctive).
        title = normalize_title(entry.title)
        if len(title) >= 12 and len(title.split()) >= 2:
            for other in by_title[title]:
                groups.union(other, index, strict_titles=True)
            by_title[title].append(index)
    for index, (version, entry) in enumerate(flat):
        # 4. A key kept across versions refers to the same work unless the
        #    identifiers or the titles disagree.
        for other in by_key[entry.citation_key]:
            if flat[other][0] != version:
                groups.union(other, index)
        by_key[entry.citation_key].append(index)

    members: dict[int, list[int]] = defaultdict(list)
    for index in range(len(flat)):
        members[groups.find(index)].append(index)

    # Choose keys: the most recent version's key, then the most frequent one.
    taken: set[str] = set()
    chosen: dict[int, str] = {}
    ordered_groups = sorted(
        members.items(), key=lambda item: (-max(flat[i][0] for i in item[1]), min(item[1]))
    )
    for root, indices in ordered_groups:
        latest = max(flat[i][0] for i in indices)
        frequency = Counter(flat[i][1].citation_key for i in indices)
        in_latest = {flat[i][1].citation_key for i in indices if flat[i][0] == latest}
        candidates = sorted(frequency, key=lambda key: (key not in in_latest, -frequency[key], key))
        key = next((candidate for candidate in candidates if candidate not in taken), None)
        if key is None:
            base, suffix = candidates[0], 2
            while f"{base}_{suffix}" in taken:
                suffix += 1
            key = f"{base}_{suffix}"
        taken.add(key)
        chosen[root] = key

    ambiguous_same_version_keys = {
        (version, entry.citation_key)
        for index, (version, entry) in enumerate(flat)
        if first_by_version_key[(version, entry.citation_key)] != index
        and groups.find(first_by_version_key[(version, entry.citation_key)]) != groups.find(index)
    }
    conflicts = [
        {"version": version, "citation_key": key, "reason": "same_version_key_conflict"}
        for version, key in sorted(ambiguous_same_version_keys)
    ]

    unified: list[dict[str, Any]] = []
    for root, indices in ordered_groups:
        key = chosen[root]
        for index in indices:
            version, entry = flat[index]
            if entry.citation_key != key and (version, entry.citation_key) not in ambiguous_same_version_keys:
                rename_maps.setdefault(version, {})[entry.citation_key] = key
        unified.append(_merge_group([flat[index] for index in indices], key))
    unified.sort(key=lambda row: row["citation_key"])
    return (unified, rename_maps, conflicts) if return_conflicts else (unified, rename_maps)
