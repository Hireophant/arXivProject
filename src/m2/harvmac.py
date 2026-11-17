"""Harvmac adapter for Plain TeX publications."""

from __future__ import annotations

import re
from typing import Any
from .bib import Entry, _parse_bibitem_body


def is_harvmac_source(text: str) -> bool:
    """Identify if source uses Plain TeX Harvmac macros based on source provenance."""
    return bool(
        re.search(r"\\(?:input\s+harvmac|newsec\b|lref\s*\\|eqn\s*\\)", text)
    )


def extract_harvmac_bib(text: str, arxiv_id: str | None = None) -> list[Entry]:
    """Extract \\lref definitions as bibliographic entries."""
    lref_pattern = re.compile(r"\\lref\s*\\(?P<key>[A-Za-z0-9_]+)\s*\{")
    entries: list[Entry] = []
    for m in lref_pattern.finditer(text):
        key = m.group("key")
        start = m.end() - 1
        depth = 0
        end = start
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        body = text[start + 1 : end - 1].strip()
        entry = _parse_bibitem_body(key, "", body, arxiv_id, "lref")
        entries.append(entry)
    return entries


def adapt_harvmac_text(text: str) -> str:
    """Adapt Harvmac markup to standard LaTeX headings, equations, and citations."""
    ref_entries = extract_harvmac_bib(text)
    ref_keys = {e.citation_key for e in ref_entries if e.citation_key}

    # 1. Transform \\newsec
    def _replace_newsec(t: str) -> str:
        pieces: list[str] = []
        pos = 0
        while pos < len(t):
            m = re.search(r"\\newsec\b", t[pos:])
            if not m:
                pieces.append(t[pos:])
                break
            idx = pos + m.start()
            pieces.append(t[pos:idx])
            cursor = idx + len(m.group(0))
            while cursor < len(t) and t[cursor].isspace():
                cursor += 1
            if cursor < len(t) and t[cursor] == "{":
                depth = 0
                end = cursor
                for i in range(cursor, len(t)):
                    if t[i] == "{":
                        depth += 1
                    elif t[i] == "}":
                        depth -= 1
                        if depth == 0:
                            end = i + 1
                            break
                title = t[cursor + 1 : end - 1].strip()
                pieces.append(f"\n\\section{{{title}}}\n")
                pos = end
            else:
                nl = t.find("\n", cursor)
                end = len(t) if nl < 0 else nl
                title = t[cursor:end].strip()
                pieces.append(f"\n\\section{{{title}}}\n")
                pos = end
        return "".join(pieces)

    t = _replace_newsec(text)

    # 2. Transform \\eqn\\label{content} into \\begin{equation}\\label{label} content \\end{equation}
    eqn_pat = re.compile(r"\\eqn\s*\\(?P<label>[A-Za-z0-9_]+)\s*\{")
    pieces: list[str] = []
    pos = 0
    while pos < len(t):
        m = eqn_pat.search(t, pos)
        if not m:
            pieces.append(t[pos:])
            break
        pieces.append(t[pos : m.start()])
        lbl = m.group("label")
        start = m.end() - 1
        depth = 0
        end = start
        for i in range(start, len(t)):
            if t[i] == "{":
                depth += 1
            elif t[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        content = t[start + 1 : end - 1].strip()
        pieces.append(f"\n\\begin{{equation}}\\label{{{lbl}}}\n{content}\n\\end{{equation}}\n")
        pos = end
    t = "".join(pieces)

    # 3. Transform reference macro calls (\\KeyName where KeyName in ref_keys) into \\cite{KeyName}
    if ref_keys:
        for k in sorted(ref_keys, key=len, reverse=True):
            pat = re.compile(r"(?<!\\lref\s)(?<!\\lref)\\(?:" + re.escape(k) + r")\b")
            t = pat.sub(lambda m, key=k: f"\\cite{{{key}}}", t)

    # 4. Remove \\lref definitions from body using balanced token parsing
    lref_pat = re.compile(r"\\lref\s*\\(?P<key>[A-Za-z0-9_]+)\s*\{")
    pieces = []
    pos = 0
    while pos < len(t):
        m = lref_pat.search(t, pos)
        if not m:
            pieces.append(t[pos:])
            break
        line_start = t.rfind("\n", 0, m.start()) + 1
        if t[line_start:m.start()].lstrip().startswith("%"):
            pieces.append(t[pos:m.end()])
            pos = m.end()
            continue
        pieces.append(t[pos : m.start()])
        start = m.end() - 1
        depth = 0
        end = start
        for i in range(start, len(t)):
            if t[i] == "{":
                depth += 1
            elif t[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        pieces.append("\n")
        pos = end
    t = "".join(pieces)

    # 5. Transform \\listrefs into \\printbibliography marker
    t = re.sub(r"\\listrefs\b", "\n\\\\printbibliography\n", t)

    return t
