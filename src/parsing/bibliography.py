"""Extract bibliography occurrences from declared files and bibitem blocks."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .recovery import RecoveryStore
from .contracts import BibliographyExtraction, BibEntry, BibOccurrence, Diagnostic, GatherResult, SourceSpan, VersionTree


def _group(text: str, start: int) -> tuple[str, int]:
    close = {"{": "}", "(": ")", "[": "]"}[text[start]]
    depth, braces, quoted = 1, 0, False
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == '"' and text[start] != "{":
            quoted = not quoted
        elif not quoted:
            if char == "{":
                braces += 1
                if text[start] == "{": depth += 1
            elif char == "}" and braces:
                braces -= 1
                if text[start] == "{": depth -= 1
            elif text[start] != "{" and braces == 0 and char == text[start]:
                depth += 1
            elif char == close and braces == 0:
                depth -= 1
            if depth == 0:
                return text[start + 1:index], index + 1
        index += 1
    raise ValueError("Unclosed group")


def _split(text: str) -> list[str]:
    result, start, depth, quoted = [], 0, 0, False
    for index, char in enumerate(text):
        if char == '"' and depth == 0 and (not index or text[index - 1] != "\\"):
            quoted = not quoted
        if not quoted:
            if char == "{": depth += 1
            if char == "}": depth -= 1
            if char == "," and depth == 0:
                result.append(text[start:index].strip())
                start = index + 1
    return result + [text[start:].strip()]


def _value(text: str, macros: dict[str, str]) -> str:
    parts, start, depth, quoted = [], 0, 0, False
    for index, char in enumerate(text):
        if char == '"' and depth == 0 and (not index or text[index - 1] != "\\"):
            quoted = not quoted
        elif not quoted:
            if char == "{": depth += 1
            elif char == "}": depth -= 1
            elif char == "#" and depth == 0:
                parts.append(text[start:index])
                start = index + 1
    parts.append(text[start:])
    values = []
    for part in parts:
        part = part.strip()
        if len(part) >= 2 and part[0] + part[-1] in ('{}', '""'):
            values.append(part[1:-1])
        else:
            values.append(macros.get(part.casefold(), part))
    return "".join(values).strip()


def _anonymous_key(raw: str) -> str:
    return '__m2_unkeyed_'+hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _field_comments(text: str) -> str:
    chars=list(text);depth=0;quoted=False;i=0
    while i<len(text):
        c=text[i]
        if c=='\\':i+=2;continue
        if c=='"' and depth==0:quoted=not quoted
        elif not quoted:
            if c=='{':depth+=1
            elif c=='}':depth-=1
            elif c=='%' and depth==0:
                end=text.find('\n',i)
                if end<0:end=len(text)
                chars[i:end]=' '*(end-i);i=end;continue
        i+=1
    return ''.join(chars)


def _tex_space(text,pos):
    while pos<len(text):
        if text[pos].isspace():pos+=1
        elif text[pos]=='%':
            end=text.find('\n',pos);pos=len(text) if end<0 else end+1
        else:break
    return pos


def _tex_group(text,pos):
    from .khang_lex import group_end
    if pos>=len(text) or text[pos] not in '{[':raise ValueError('Missing bibitem argument')
    end,valid=group_end(text,pos,text[pos],'}' if text[pos]=='{' else ']')
    if not valid:raise ValueError('Unclosed bibitem group')
    return text[pos+1:end-1],end


def _bib_fields(body):
    result={}
    for match in re.finditer(r'\\bibinfo\b',body):
        try:
            name,pos=_tex_group(body,_tex_space(body,match.end()))
            value,pos=_tex_group(body,_tex_space(body,pos))
            result.setdefault(name.strip(),[]).append(value.strip())
        except ValueError:continue
    return result


def _bib_plain(text):
    names=('bibfnamefont','bibnamefont','citenamefont','emph','textit','textbf')
    pattern=re.compile(r'\\(?:'+ '|'.join(names)+r')\b')
    parts=[];cursor=0
    for match in pattern.finditer(text):
        if match.start()<cursor:continue
        try:value,end=_tex_group(text,_tex_space(text,match.end()))
        except ValueError:continue
        parts.extend((text[cursor:match.start()],_bib_plain(value)));cursor=end
    parts.append(text[cursor:])
    value=' '.join(''.join(parts).split()).strip()
    while value.startswith('{'):
        try:inner,end=_tex_group(value,0)
        except ValueError:break
        if end!=len(value):break
        value=inner.strip()
    return value


def _authors(text: str) -> tuple[list[str], bool]:
    names, start, scanned, depth = [], 0, 0, 0
    for match in re.finditer(r"\s+and\s+", text, re.I):
        depth += text[scanned:match.start()].count("{") - text[scanned:match.start()].count("}")
        scanned = match.end()
        if depth == 0:
            names.append(text[start:match.start()].strip().strip("{}"))
            start = match.end()
    names.append(text[start:].strip().strip("{}"))
    names = [name for name in names if name]
    complete = bool(names) and all(not re.search(r"\b(?:et\s+al\.?|others)\b|(?:^|[\s~,])[A-Z]\.(?:[A-Z]\.)*(?:[\s~]|$)", n, re.I) for n in names)
    return names, complete


def _newblock_authors(text: str) -> tuple[list[str],bool]:
    """Plain/author-year bibliography lists, preserving surname-comma-initials."""
    text=text.strip()
    if not re.search(r'(?<!\w)[A-Z]\.$',text):text=text.rstrip('.')
    text=re.sub(r'\s*\(?\b(?:19|20)\d{2}\)?\.?\s*$', '',text).strip()
    if ';' in text:
        names=[re.sub(r'^and\s+','',p.strip()) for p in text.split(';') if p.strip()]
        return names,bool(names) and all(_authors(a)[1] for a in names)
    parts=_split(re.sub(r'\s+and\s+',', ',text))
    names=[];i=0
    while i<len(parts):
        part=parts[i].strip()
        if i+1<len(parts) and re.fullmatch(r'(?:[A-Z]\.\s*){1,4}',parts[i+1].strip().replace('~',' ')):
            names.append(part+', '+parts[i+1].strip());i+=2
        else:
            if part:names.append(part)
            i+=1
    return names,bool(names) and all(_authors(a)[1] for a in names)


def _bib_links(body: str) -> tuple[str|None,str|None]:
    """Balanced explicit DOI/URL arguments; punctuation cannot consume braces."""
    urls=[];dois=[]
    for match in re.finditer(r'\\(url|href|doi|doiurl)\b',body):
        try:value,_=_tex_group(body,_tex_space(body,match.end()))
        except ValueError:continue
        if match[1] in ('doi','doiurl'):
            value=re.sub(r'^https?://(?:dx\.)?doi\.org/','',value,flags=re.I)
            if re.fullmatch(r'10\.\d{4,9}/[^\s{}]+',value):dois.append(value)
        elif re.match(r'^https?://',value):urls.append(value)
    # Explicit raw links are also useful in author-year bibliography styles.
    for match in re.finditer(r'https?://[^\s{}<>]+',body):urls.append(match[0].rstrip('.,;'))
    for value in urls:
        match=re.match(r'^https?://(?:dx\.)?doi\.org/(10\.\d{4,9}/\S+)$',value,re.I)
        if match:dois.append(match[1])
    return (dois[0] if dois and len({d.casefold() for d in dois})==1 else None,
            next((u for u in urls if 'doi.org/' not in u),urls[0] if urls else None))


def _occ(arxiv_id: str, version: int, raw: str, key: str | None, entry: BibEntry | None,
         spans: list[SourceSpan], fingerprint: str, complete: bool, issues: list[Diagnostic]) -> BibOccurrence:
    payload = dict(arxiv_id=arxiv_id, version=version, source_fingerprint=fingerprint,
                   source_spans=[dict(path=s.path, start=s.start, end=s.end) for s in spans],
                   raw_sha256=hashlib.sha256(raw.encode()).hexdigest())
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    prefix = arxiv_id.replace(".", "-").replace("/", "-")
    return BibOccurrence(occurrence_id=f"{prefix}#bib-v{version}-{digest}",
                         arxiv_id=arxiv_id, version=version, raw=raw, original_key=key,
                         entry=entry, source_spans=spans, source_fingerprint=fingerprint,
                         authors_complete=complete, diagnostics=issues)


def _issue(arxiv_id: str, version: int, message: str, path: str | None = None, offset: int | None = None) -> Diagnostic:
    return Diagnostic(code="BIB_ENTRY_UNPARSED", severity="error", message=message, arxiv_id=arxiv_id,
                      version=version, path=path, offset=offset, affected_versions=[version])


def parse_bibtex(text: str, *, arxiv_id: str, version: int, path: str, source_fingerprint: str) -> BibliographyExtraction:
    """Parse declared BibTeX text while retaining raw occurrences and source offsets."""
    result = BibliographyExtraction(arxiv_id=arxiv_id, version=version, occurrences=[])
    macros: dict[str, str] = {}
    crossrefs: dict[str, str] = {}
    cursor = 0
    for match in re.finditer(r"@([A-Za-z]+)\s*[{(]", text):
        if match.start() < cursor: continue
        if text[text.rfind('\n',0,match.start())+1:match.start()].lstrip().startswith('%'):continue
        start, kind = match.start(), match.group(1).lower()
        try:
            opening=match.end()-1; recovered_prefix=False
            # A duplicated entry opener contains no fields or key to preserve.
            # Read the balanced inner entry, retaining the complete original raw
            # occurrence and offsets; do not guess missing braces/field values.
            duplicate=re.compile(r'\s*@'+re.escape(kind)+r'\s*([{(])',re.I).match(text,opening+1)
            if duplicate and kind not in ('comment','preamble','string'):
                inner_open=duplicate.end()-1
                body,cursor=_group(text,inner_open)
                if cursor<len(text) and text[cursor]==('}' if text[opening]=='{' else ')'):cursor+=1
                recovered_prefix=True
            else:
                body, cursor = _group(text, opening)
            raw = text[start:cursor]
            if kind in {"comment", "preamble"}: continue
            if kind == "string":
                name, value = body.split("=", 1)
                macros[name.strip().casefold()] = _value(value, macros)
                continue
            parts = _split(_field_comments(body))
            key = parts[0].strip()
            key=key or None
            fields = {}
            for part in parts[1:]:
                if not part: continue
                name, value = part.split("=", 1)
                fields[name.strip().casefold()] = _value(value, macros)
            if fields.get("crossref"):
                crossrefs[key] = fields["crossref"]
            authors, complete = _authors(fields.get("author", ""))
            year_text = fields.get("year", "")
            entry = BibEntry(arxiv_id=arxiv_id, citation_key=key or _anonymous_key(raw), entry_type=kind,
                             title=fields.get("title") or None, authors=authors,
                             year=int(year_text) if re.fullmatch(r"\d{4}", year_text) else None,
                             doi=fields.get("doi") or None, journal=fields.get("journal") or None,
                             url=fields.get("url") or None)
            issues = []
            if recovered_prefix:
                issues.append(Diagnostic(code='BIB_PREFIX_RECOVERED',severity='warning',
                    message='Recovered balanced entry after an exact duplicated type/opener; original raw retained',
                    arxiv_id=arxiv_id,version=version,path=path,offset=start))
            eprint=fields.get('eprint','').strip()
            if (not entry.url and fields.get('archiveprefix','').casefold()=='arxiv'
                    and re.fullmatch(r'(?:[a-z-]+(?:\.[a-z-]+)?/)?(?:\d{4}\.\d{4,5}|\d{7})(?:v\d+)?',eprint,re.I)):
                entry.url='https://arxiv.org/abs/'+eprint
                issues.append(Diagnostic(code='BIB_EXPLICIT_ARXIV',severity='warning',
                    message='Reference URL derived from explicit archivePrefix=arXiv and eprint fields',
                    arxiv_id=arxiv_id,version=version,path=path,offset=start))
            if entry.doi:
                explicit_doi,_=_bib_links(entry.doi)
                if explicit_doi:entry.doi=explicit_doi
            if key is None:
                issues.append(Diagnostic(code='BIB_KEY_GENERATED',severity='warning',
                    message='Anonymous source entry retained with deterministic generated key',
                    arxiv_id=arxiv_id,version=version,path=path,offset=start))
            result.diagnostics.extend(issues)
        except (ValueError, KeyError) as exc:
            cursor = text.find("@", match.end())
            if cursor < 0: cursor = len(text)
            raw, key, entry, complete = text[start:cursor], None, None, False
            issues = [_issue(arxiv_id, version, str(exc), path, start)]
            result.diagnostics.extend(issues)
        result.occurrences.append(_occ(arxiv_id, version, raw, key, entry,
                                       [SourceSpan(path=path, start=start, end=cursor)],
                                       source_fingerprint, complete, issues))
    by_key = {o.original_key: o for o in result.occurrences if o.original_key and o.entry}
    for child_key, parent_key in crossrefs.items():
        child, parent_occ = by_key.get(child_key), by_key.get(parent_key)
        if child and parent_occ and child.entry.year is None:
            child.entry.year = parent_occ.entry.year
    return result


def _bibitem_body(text: str) -> str:
    """Remove TeX comments from field extraction, keeping literal URL bytes."""
    from .normalize import _COMMAND, _protected_end
    parts = []
    cursor = index = 0
    while index < len(text):
        end = _protected_end(text, index)
        if end is not None:
            if text[index] == '%':
                parts.append(text[cursor:index])
                cursor = end
            index = end
            continue
        command = _COMMAND.match(text, index)
        index = command.end() if command else index + 1
    parts.append(text[cursor:])
    return ''.join(parts).strip()


_YEAR = re.compile(r'(?<![\w./-])(?:19|20)\d{2}(?![\w/-]|\.\d)')


def _ams_reference(fragment: str, arxiv_id: str) -> tuple[str, BibEntry, bool]:
    """Read AMSRefs' three arguments and repeated author fields."""
    key, cursor = _tex_group(fragment, _tex_space(fragment, len(r'\bib')))
    kind, cursor = _tex_group(fragment, _tex_space(fragment, cursor))
    body, _ = _tex_group(fragment, _tex_space(fragment, cursor))
    key, kind = key.strip(), kind.strip()
    if not key or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*', kind):
        raise ValueError('Invalid AMSRefs key or type')
    fields: dict[str, list[str]] = {}
    for assignment in _split(_bibitem_body(body)):
        if not assignment:
            continue
        name, separator, raw_value = assignment.partition('=')
        if not separator or not name.strip():
            raise ValueError('Invalid AMSRefs field')
        value, end = _tex_group(raw_value, _tex_space(raw_value, 0))
        if _tex_space(raw_value, end) != len(raw_value):
            raise ValueError('Unexpected content after AMSRefs field')
        fields.setdefault(name.strip().lower(), []).append(value.strip())

    def get(name: str) -> str | None:
        return next(iter(fields.get(name, ())), None)

    authors = [_bib_plain(name) for name in fields.get('author', [])]
    date = re.fullmatch(r'((?:19|20)\d{2})(?:-\d{2}(?:-\d{2})?)?', get('date') or get('year') or '')
    url = get('url')
    doi = get('doi') or _bib_links(url or '')[0]
    entry = BibEntry(arxiv_id=arxiv_id, citation_key=key, entry_type=kind, title=get('title'),
                     authors=authors, year=int(date[1]) if date else None, doi=doi,
                     journal=get('journal'), url=url)
    return key, entry, bool(authors) and all(_authors(name)[1] for name in authors)


def parse_bibitems(raw: str, *, arxiv_id: str, version: int, source_spans: list[SourceSpan],
                   source_fingerprint: str) -> BibliographyExtraction:
    """Extract citation items from one bibliography block without adding prose nodes."""
    result = BibliographyExtraction(arxiv_id=arxiv_id, version=version, occurrences=[])
    from .khang_lex import scan
    matches = []
    ams_depth = 0
    for token in scan(raw, arities={'bib':3}):
        if token.name=='biblist' and token.kind=='begin':ams_depth+=1
        if token.name=='biblist' and token.kind=='end':ams_depth=max(0,ams_depth-1)
        if token.kind=='command' and (token.name=='bibitem' or token.name=='bib' and ams_depth):
            matches.append((token.start, token.name))
    for index, (start, name) in enumerate(matches):
        end = matches[index + 1][0] if index + 1 < len(matches) else len(raw)
        fragment = raw[start:end]
        try:
            if name == 'bib':
                key, entry, complete = _ams_reference(fragment, arxiv_id)
                issues = []
            else:
                pos = len(r"\bibitem")
                pos=_tex_space(fragment,pos)
                if pos<len(fragment) and fragment[pos]=='[':_,pos=_tex_group(fragment,pos)
                pos=_tex_space(fragment,pos)
                key,pos=_tex_group(fragment,pos)
                key = key.strip()
                if not key: raise ValueError("Empty bibitem key")
                body = _bibitem_body(fragment[pos:])
                lines = [line.strip() for line in body.splitlines() if line.strip()]
                year = _YEAR.search(body)
                doi = re.search(r"(?:doi:|doi\.org/)(10\.\S+)", body, re.I)
                quoted_title = re.search(r"``([^\n]+?)''|[“\"]([^”\"]+)[”\"]", body)
                line_title = None
                if len(lines) >= 2 and lines[0].endswith((",", ":")):
                    candidate = lines[1].strip(" ,.;")
                    if candidate and (lines[0].endswith(":") or
                                      (lines[1].endswith(",") and len(lines) >= 3)):
                        line_title = candidate
                formatted = re.search(r"\\(?:textit|emph)\s*{([^{}]+)}|{\\it\s+([^{}]+)}", body)
                if line_title and formatted and line_title.startswith(("\\", "{")):
                    line_title = formatted.group(1) or formatted.group(2)
                elif not line_title and formatted and formatted.start() < (year.start() if year else len(body)):
                    # A formatted phrase immediately after the author is evidence for a title.
                    prefix = body[:formatted.start()].strip()
                    if prefix.endswith((",", ":")) and "\n" not in prefix:
                        line_title = formatted.group(1) or formatted.group(2)
                title = (quoted_title.group(1) or quoted_title.group(2)) if quoted_title else line_title
                if quoted_title and body[quoted_title.end():].strip():title=title.rstrip(' ,')
                if quoted_title:
                    year = _YEAR.search(body, quoted_title.end()) or re.search(r'(?<=\()(?:19|20)\d{2}(?=\))', body[:quoted_title.start()])
                elif line_title and (title_start := body.find(line_title)) >= 0:
                    year = _YEAR.search(body, title_start + len(line_title))
                author_text = (lines[0].strip(" ,.;:") if line_title else
                               body[:quoted_title.start()].strip(" ,.;") if quoted_title else "")
                if line_title:
                    names = re.split(r",\s*(?:and\s+)?|\s+and\s+", author_text)
                    authors = [name.strip() for name in names if name.strip()]
                    complete = False
                else:
                    authors, complete = _authors(author_text) if author_text else ([], False)
                if authors and any(len(name.replace("~", " ").split()) < 2 for name in authors):
                    authors, complete = [], False
                journal_match = re.search(r"\\(?:emph|textit)\s*{([^{}]+)}", body)
                volume_journal = (re.search(r"^(.+?)\s+\d+\s*\(\d{4}\)", lines[2])
                                  if line_title and len(lines) >= 3 else None)
                entry = BibEntry(arxiv_id=arxiv_id, citation_key=key,
                                 title=title,
                                 authors=authors,
                                 year=int(year.group()) if year else None,
                                 doi=doi.group(1).rstrip(".,") if doi else None,
                                 journal=(journal_match.group(1) if journal_match and line_title and
                                          journal_match.group(1) != title else
                                          volume_journal.group(1).rstrip("\\").replace(r"\ ", " ").strip(" ,.;") if volume_journal else None))
                # Structured .bbl fields and plain BibTeX's newblock grammar are
                # stronger evidence than punctuation heuristics used above.
                explicit=_bib_fields(body)
                if explicit.get('title'):entry.title=_bib_plain(explicit['title'][0])
                if explicit.get('author'):
                    entry.authors=[_bib_plain(a) for a in explicit['author']]
                    complete=all(_authors(a)[1] for a in entry.authors)
                if explicit.get('journal'):entry.journal=_bib_plain(explicit['journal'][0])
                if explicit.get('year') and re.fullmatch(r'\d{4}',explicit['year'][0]):entry.year=int(explicit['year'][0])
                blocks=re.split(r'\\newblock\b',body)
                if len(blocks)>=2 and not quoted_title and not explicit.get('title'):
                    names,complete=_newblock_authors(blocks[0])
                    if names:
                        entry.authors=names
                    entry.title=_bib_plain(blocks[1].strip(' .\n')) or entry.title
                    if len(blocks)>=3:
                        publication_year = _YEAR.search(' '.join(blocks[2:]))
                        entry.year = int(publication_year.group()) if publication_year else None
                        journal=re.search(r'{\\(?:em|it)\s+([^{}]+)}|\\(?:emph|textit)\s*{([^{}]+)}',blocks[2])
                        if journal:entry.journal=journal[1] or journal[2]
                explicit_doi,explicit_url=_bib_links(body)
                if explicit_doi:entry.doi=explicit_doi
                if explicit_url:entry.url=explicit_url
                if not entry.url:
                    arxiv_ids = set(re.findall(r'\barXiv:\s*(\d{4}\.\d{4,5}|[a-z-]+(?:\.[a-z-]+)?/\d{7})'
                                               r'(?:v\d+)?(?![\w/-]|\.\d)', body, re.I))
                    if len(arxiv_ids)==1:
                        entry.url='https://arxiv.org/abs/'+arxiv_ids.pop()
                issues = []
        except (ValueError, IndexError, KeyError) as exc:
            key, entry, complete = None, None, False
            issues = [_issue(arxiv_id, version, str(exc))]
            result.diagnostics.extend(issues)
        spans = []
        flat_base = min((s.flat_start for s in source_spans if s.flat_start is not None), default=None)
        block_offset = 0
        for source in source_spans:
            if flat_base is not None and source.flat_start is not None and source.flat_end is not None:
                block_offset = source.flat_start - flat_base
                length = source.flat_end - source.flat_start
            else:
                length = source.end - source.start
            overlap_start, overlap_end = max(start, block_offset), min(end, block_offset + length)
            if overlap_start < overlap_end:
                spans.append(SourceSpan(path=source.path, start=source.start + overlap_start - block_offset,
                                        end=source.start + overlap_end - block_offset))
            block_offset += length
        result.occurrences.append(_occ(arxiv_id, version, fragment, key, entry, spans,
                                       source_fingerprint, complete, issues))
    return result


def extract_entries(gathered: GatherResult, tree: VersionTree, *, recovery: RecoveryStore | None = None) -> BibliographyExtraction:
    """Read only declared bibliography sources for the given version."""
    version = gathered.version_input
    if (version.arxiv_id, version.version) != (tree.arxiv_id, tree.version):
        raise ValueError("Gather/tree mismatch")
    result = BibliographyExtraction(arxiv_id=version.arxiv_id, version=version.version, occurrences=[],
                                    diagnostics=[*gathered.diagnostics, *tree.diagnostics])
    if gathered.status in {"failed", "empty_no_tex", "blocked_input"}: return result
    from .plain_tex import detect as plain_profile,supported as supported_plain
    profile=plain_profile(gathered.latex)
    if profile is not None and supported_plain(gathered):
        from .hierarchy import _SourceIndex
        source=_SourceIndex(gathered.source_map)
        for key,body,start,end in profile.references:
            parsed=parse_bibitems('\\bibitem{'+key+'}'+body,arxiv_id=version.arxiv_id,
                version=version.version,source_spans=[],source_fingerprint=version.source_fingerprint or '')
            item=parsed.occurrences[0]
            result.occurrences.append(_occ(version.arxiv_id,version.version,gathered.latex[start:end],
                key,item.entry,source.ranges(start,end),version.source_fingerprint or '',item.authors_complete,item.diagnostics))
            result.diagnostics.extend(parsed.diagnostics)
    missing = set()
    seen = set()
    for location in gathered.bib_paths:
        declaration = (location.kind, location.path)
        if declaration in seen:
            continue
        seen.add(declaration)
        root, relative = version.source_dir, Path(location.path)
        if not location.exists or root is None or relative.is_absolute() or ".." in relative.parts:
            missing.add(declaration)
            continue
        from .gather import read_source
        try:
            content, _ = read_source(root, location.path)
        except (ValueError, OSError):
            missing.add(declaration)
            continue
        if location.kind == 'bib':
            parsed = parse_bibtex(content, arxiv_id=version.arxiv_id, version=version.version,
                                  path=location.path, source_fingerprint=version.source_fingerprint or "")
        else:
            parsed = parse_bibitems(content, arxiv_id=version.arxiv_id, version=version.version,
                                    source_spans=[SourceSpan(path=location.path,start=0,end=len(content))],
                                    source_fingerprint=version.source_fingerprint or '')
        result.occurrences.extend(parsed.occurrences)
        result.diagnostics.extend(parsed.diagnostics)

    for block in tree.bibliography_blocks:
        parsed = parse_bibitems(block.raw, arxiv_id=version.arxiv_id, version=version.version,
                                source_spans=block.source_spans, source_fingerprint=version.source_fingerprint or "")
        result.occurrences.extend(parsed.occurrences)
        result.diagnostics.extend(parsed.diagnostics)

    if missing and recovery is not None:
        named_paths = {path for kind,path in missing if kind=='bbl'}
        root_fallback = any(kind=='bib' for kind,_ in missing)
        for path,content,digest in recovery.bibliographies(version,gathered.root_path,paths=named_paths,
                                                            allow_root=root_fallback):
            parsed = parse_bibitems(content, arxiv_id=version.arxiv_id, version=version.version,
                source_spans=[SourceSpan(path=path,start=0,end=len(content))],
                source_fingerprint=version.source_fingerprint or '')
            valid = bool(parsed.occurrences) and not any(d.severity=='error' for d in parsed.diagnostics)
            if path in named_paths:
                # An explicit include is part of the manuscript. Preserve even
                # repeated keys so the identity checker can detect conflicts.
                result.occurrences.extend(parsed.occurrences)
                if valid:
                    missing.discard(('bbl',path))
            elif valid:
                # The compiled bibliography supplies missing citation records.
                # It cannot recover uncited entries from missing .bib databases.
                known = {o.original_key for o in result.occurrences if o.original_key}
                result.occurrences.extend(o for o in parsed.occurrences if o.original_key not in known)
                missing_bib = sorted(name for kind,name in missing if kind=='bib')
                missing.difference_update({('bib',name) for name in missing_bib})
                result.diagnostics.append(Diagnostic(code='BIBLIOGRAPHY_COMPILED_ONLY',severity='warning',
                    message='Using verified compiled bibliography for missing databases: '+', '.join(missing_bib),
                    arxiv_id=version.arxiv_id,version=version.version,path=path))
            result.diagnostics.extend(parsed.diagnostics)
            if valid:
                result.diagnostics.append(Diagnostic(code='BIBLIOGRAPHY_RECOVERED',severity='warning',
                    message=f'Original-archive bibliography {path}; SHA-256 {digest}; recovery manifest {recovery.digest}',
                    arxiv_id=version.arxiv_id,version=version.version,path=path))

    for _,path in sorted(missing):
        result.diagnostics.append(Diagnostic(code="BIBLIOGRAPHY_MISSING", severity="error",
                                             message=f"Declared bibliography file missing: {path}", path=path,
                                             arxiv_id=version.arxiv_id, version=version.version,
                                             affected_versions=[version.version]))
    return result
