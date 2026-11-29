"""Module gather.py — Khánh / KH2.

Discovers compilation root and recursively traverses LaTeX include commands
(\\input, \\include) to produce a flattened LaTeX stream, accurate source spans,
and declared bibliography locations without modifying source files.
"""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import re
from typing import Literal,Iterable
from .recovery import RecoveryStore

from .khang_lex import Token, _argument_space, group_end, scan
from .conditionals import ConditionalBindings, active_source
from .root_evidence import class_in_all_file_branches,metadata_root
from .dependency_kinds import kind as dependency_kind
from .plain_tex import detect as plain_profile,HARVMAC_SHA256
try:
    from ..source_paths import source_inventory,source_path
except ImportError:
    from source_paths import source_inventory,source_path

from .contracts import (
    BibliographyLocation,
    Diagnostic,
    GatherResult,
    GatherStatus,
    SourceFile,
    SourceSpan,
    VersionInput,
)


def read_source(source_dir: Path, relative_path: str) -> tuple[str, SourceFile]:
    """Đọc bytes chỉ dưới source root, không theo symlink/đường dẫn thoát root.

    Decode UTF-8-SIG trước (loại bỏ BOM nếu có), fallback Latin-1 strict.
    Offsets tính theo chuỗi Unicode đã decode.
    """
    source_dir = Path(source_dir).resolve()
    target = source_path(source_dir,relative_path).resolve()

    if not target.is_relative_to(source_dir):
        raise ValueError(f"Path escapes source root: {relative_path}")
    if not target.is_file():
        raise FileNotFoundError(f"Source file not found: {relative_path}")

    raw_bytes = target.read_bytes()
    sha256_hash = hashlib.sha256(raw_bytes).hexdigest()

    try:
        text = raw_bytes.decode("utf-8-sig")
        encoding = "utf-8-sig"
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")
        encoding = "latin-1"

    rel_posix = relative_path
    return text, SourceFile(path=rel_posix, encoding=encoding, sha256=sha256_hash)


def _resolve_source_path(source_dir: Path, target: str, current_file: str, suffix: str,
                         files: tuple[str, ...] | None = None, current_first: bool = False) -> tuple[str | None, str | None]:
    """Resolve exact paths first, then an unambiguous case-only spelling fallback.

    The actual inventory, rather than the host filesystem's case rules, decides
    the filename. Never substitute a different basename or escape the source root.
    """
    clean = target.strip().strip('"').strip("'")
    if "\\" in clean:
        return None, "UNSUPPORTED_CONTENT"
    root = source_dir.resolve()
    if clean.startswith("/") or Path(clean).is_absolute():
        return None, "INCLUDE_MISSING"
    files = files if files is not None else tuple(source_inventory(root))
    inventory = set(files)
    variants = [clean] if clean.endswith(suffix) else [clean + suffix, clean]
    candidates = []
    bases=((root/current_file).parent,root) if current_first else (root,(root/current_file).parent)
    priorities={}
    for index,directory in enumerate(bases):
        for name in variants:
            lexical = Path(os.path.abspath(directory / name))
            resolved = (directory / name).resolve()
            if lexical.is_relative_to(root) and resolved.is_relative_to(root):
                relative = lexical.relative_to(root).as_posix()
                if relative not in candidates:
                    candidates.append(relative)
                    priorities[relative]=index
    for relative in candidates:
        if relative in inventory:
            fallback = priorities[relative]!=0
            return relative, 'INCLUDE_PATH_FALLBACK' if fallback else None
    matches = {name for relative in candidates for name in files
               if name.casefold() == relative.casefold()}
    if len(matches) == 1:
        return next(iter(matches)), 'SOURCE_PATH_CASE_FALLBACK'
    return None, 'INCLUDE_MISSING'


def _resolve_include_path(source_dir: Path, raw_target: str, current_file: str,
                          current_first: bool = False) -> tuple[str | None, str | None]:
    return _resolve_source_path(source_dir, raw_target, current_file, '.tex',current_first=current_first)


def _has_active_documentclass(text: str) -> bool:
    """Recognize an active declaration, excluding literal/comment examples."""
    return class_in_all_file_branches(text)


def _is_subfiles_document(text: str) -> bool:
    return any(t.kind == 'command' and t.name == 'documentclass' and t.argument is not None
               and text[slice(*t.argument)].strip() == 'subfiles' for t in scan(text))


def find_root(source_dir: Path, *, evidence_log: list | None = None, known_files: Iterable[str]=()) -> str:
    """Trả root path relative POSIX có documentclass đang có hiệu lực.

    Đọc các file .tex, bỏ qua comment/verbatim; không strip phần sau escaped percent.
    Nếu 0 hoặc nhiều hơn 1 candidate -> raise ValueError rõ ràng.
    """
    source_dir = Path(source_dir).resolve()
    if not source_dir.exists():
        raise ValueError(f"Source directory does not exist: {source_dir}")

    inventory=source_inventory(source_dir)
    candidates: list[str] = []
    texts: dict[str, str] = {}
    for rel_posix in sorted(p for p in inventory if PurePosixPath(p).suffix.lower()=='.tex'):
        try:
            text, _ = read_source(source_dir, rel_posix)
            text, _, _ = active_source(text,known_files=set(inventory)|set(known_files))
            texts[rel_posix] = text
            if _has_active_documentclass(text):
                candidates.append(rel_posix)
        except Exception:
            continue

    if len(candidates) > 1:
        main_candidates = [path for path in candidates if not _is_subfiles_document(texts[path])]
        if main_candidates:
            candidates = main_candidates

    if len(candidates) == 1:
        declaration = candidates[0]
        if not any(t.kind == 'begin' and t.name == 'document' for t in scan(texts[declaration])):
            tokens = {path: list(scan(text)) for path, text in texts.items()}
            document_files = {path for path, stream in tokens.items()
                              if any(t.kind == 'begin' and t.name == 'document' for t in stream)}
            # A package fragment can own documentclass while its unique parent
            # owns the actual document. Follow active include evidence, not names.
            parents: dict[str, set[str]] = {}
            for path, stream in tokens.items():
                for token in stream:
                    if token.kind == 'command' and token.name in ('input', 'include') and token.argument:
                        target, _ = _resolve_include_path(source_dir, texts[path][slice(*token.argument)], path)
                        if target is not None: parents.setdefault(target, set()).add(path)
            owners, seen, pending = set(), set(), [declaration]
            while pending:
                path = pending.pop()
                if path in seen: continue
                seen.add(path)
                for parent in parents.get(path, ()):
                    if parent in document_files: owners.add(parent)
                    pending.append(parent)
            if owners: candidates = sorted(owners)
    if len(candidates) > 1:
        document_candidates = []
        for candidate in candidates:
            classes = [texts[candidate][slice(*t.argument)].strip()
                       for t in scan(texts[candidate])
                       if t.kind == 'command' and t.name == 'documentclass' and t.argument]
            if classes and classes[0] not in ('standalone', 'tikz'):
                document_candidates.append(candidate)
        if document_candidates:
            candidates = document_candidates
    if len(candidates)>1:
        evidence=metadata_root(source_dir,texts,candidates)
        if evidence:
            if evidence_log is not None:evidence_log.append(dict(root=evidence[0],metadata_sha256=evidence[1],candidates=list(candidates)))
            candidates=[evidence[0]]
    if len(candidates) == 0:
        candidates=[name for name,text in texts.items() if plain_profile(text) is not None]
        if not candidates:raise ValueError(f"No active \\documentclass found in {source_dir}")
    if len(candidates) > 1:
        raise ValueError(f"Multiple active \\documentclass candidates found: {candidates}")

    return candidates[0]


_INCLUDE = frozenset(('input', 'include', 'subfile', 'subfileinclude', 'import', 'subimport'))
_BIBLIOGRAPHY = frozenset(('bibliography', 'addbibresource'))
_FILE_TESTS = frozenset(('IfFileExists', 'InputIfFileExists'))
_FILE_ARITIES = dict.fromkeys(_FILE_TESTS, 3)
_BARE_INPUT = re.compile(r'[A-Za-z0-9_./+@-]+')
_VISIBLE_WRAPPERS = frozenset(('textbf', 'textit', 'textnormal', 'emph', 'mbox',
                               'footnote', 'footnotetext', 'centerline'))


def _compilation_tokens(text: str, start: int, end: int, depth: int = 0, *, literal_envs=()):
    """Visit executable scopes and known visible arguments, never declarations or literals."""
    if depth > 64:
        raise ValueError('Compilation group nesting exceeds supported depth')
    for token in scan(text[start:end], arities=_FILE_ARITIES, literal_envs=literal_envs):
        a, b = start + token.start, start + token.end
        argument = tuple(start + i for i in token.argument) if token.argument else None
        yield Token(token.kind, a, b, token.name, argument, token.malformed)
        if token.malformed:
            continue
        if token.kind == 'group':
            yield from _compilation_tokens(text, a + 1, b - 1, depth + 1,literal_envs=literal_envs)
        elif token.kind == 'command' and token.name in _VISIBLE_WRAPPERS and argument:
            yield from _compilation_tokens(text, *argument, depth + 1,literal_envs=literal_envs)


def _include_key(value: str) -> str:
    return PurePosixPath(value.strip().removesuffix('.tex')).as_posix()


def _file_test_branches(text: str, token: Token) -> tuple[str, str] | None:
    if token.name != 'IfFileExists' or not token.argument or token.malformed:
        return None
    cursor = token.argument[1] + 1
    branches = []
    for _ in range(2):
        cursor = _argument_space(text, cursor)
        if cursor >= token.end or text[cursor] != '{':
            return None
        end, valid = group_end(text, cursor)
        if not valid:
            return None
        branches.append(text[cursor+1:end-1])
        cursor = end
    return branches[0], branches[1]


def _bibliography_alternatives(text: str, token: Token) -> tuple[str, str] | None:
    """Recognize a file test whose only effects are two literal bibliography declarations."""
    branches = _file_test_branches(text, token)
    if branches is None:
        return None
    paths = []
    for branch in branches:
        match = re.fullmatch(r'\s*\\bibliography\s*\{\s*([^{}\\#%,]+?)\s*\}\s*', branch)
        if not match:
            return None
        name = match[1]
        paths.append(name if name.lower().endswith('.bib') else name + '.bib')
    return paths[0], paths[1]


def _drawing_file_test(text: str, token: Token) -> bool:
    branches = _file_test_branches(text, token)
    if branches is None or not token.argument:
        return False
    path = text[slice(*token.argument)].strip()
    if PurePosixPath(path).suffix.lower() not in ('.pdf','.png','.jpg','.jpeg','.eps','.ps','.svg'):
        return False
    positive = [item for item in scan(branches[0]) if item.kind not in ('break','comment')
                and (item.kind!='text' or branches[0][item.start:item.end].strip())]
    return (len(positive)==1 and positive[0].name=='includegraphics' and not positive[0].malformed
            and not re.search(r'\\(?:input|include(?!graphics\b)|bibliography|bibitem|cite\w*|'
                              r'begin|end|section|chapter|def|write|csname)\b',branches[1]))


@dataclass
class _InputView:
    text: str
    source: SourceFile
    errors: list[tuple[str, int]]
    resolved: int
    children: dict[int, _InputView]
    uncertain: set[int]
    listings: dict


def expand_includes(version: VersionInput, root_path: str, *, supplements: dict[str,tuple[str,str,str]] | None=None,
                    known_files: Iterable[str]=(), compiled_bibliography: bool = False) -> GatherResult:
    """Theo input/include bắc cầu theo thứ tự; include lặp hợp lệ xuất hiện lại.

    Dùng recursion stack để chặn cycle, không dùng visited-set toàn cục.
    """
    source_dir = version.source_dir
    if not source_dir or not source_dir.exists():
        raise ValueError("Cannot expand includes without valid source_dir")

    flattened_parts: list[str] = []
    source_map: list[SourceSpan] = []
    source_files_map: dict[str, SourceFile] = {}
    supplements=supplements or {}
    inventory_files = tuple(set(source_inventory(source_dir))|set(supplements))
    existence_files=set(inventory_files)|set(known_files)
    bib_paths: list[BibliographyLocation] = []
    diagnostics: list[Diagnostic] = list(version.diagnostics)
    current_flat_len = 0
    include_only: set[str] | None = None
    document_started = False

    def source_listings(text: str) -> dict:
        if r'\newtcblisting' not in text:
            return {}
        from .listing_semantics import declarations as listing_declarations
        return listing_declarations(text)

    def plan_inputs(text: str, source: SourceFile, stack: list[str], bindings: ConditionalBindings,
                    listings: dict, *, imported: bool = False) -> _InputView:
        """Propagate explicit flags through verified, literal TeX input calls in order."""
        children = {}
        uncertain: set[int] = set()

        def on_input(token: Token, state: ConditionalBindings) -> bool:
            if len(stack) >= 64 or not token.argument or token.malformed:
                return False
            target = text[slice(*token.argument)]
            resolved, _ = _resolve_source_path(source_dir, target, source.path, '.tex', inventory_files,
                                               current_first=imported)
            if not resolved or resolved in stack or PurePosixPath(resolved).suffix.lower() != '.tex':
                return False
            try:
                raw, child_source = read_source(source_dir, resolved)
            except (ValueError,OSError):
                return False
            child_listings = {**listings, **source_listings(raw)}
            child = plan_inputs(raw, child_source, [*stack,resolved], state, child_listings, imported=imported)
            children[token.start] = child
            # Unknown or globally dynamic effects cannot establish the flags
            # that the caller will see after the child returns.
            return not child.errors and not re.search(r'\\(?:catcode|globaldefs|global|gdef|xdef|RequirePackage|usepackage)\b',raw)

        view, errors, resolved = active_source(text, known_files=existence_files, literal_envs=listings,
                                                bindings=bindings, on_input=on_input,
                                                uncertain_dependencies=uncertain)
        return _InputView(view,source,errors,resolved,children,uncertain,listings)

    def traverse(rel_path: str, recursion_stack: list[str], subfile: bool = False,
                 imported: bool = False, prepared: _InputView | None = None) -> None:
        nonlocal current_flat_len, include_only, document_started
        try:
            if prepared:
                file_text, source_file = prepared.text, prepared.source
            elif rel_path in supplements:
                file_text,encoding,digest=supplements[rel_path]
                source_file=SourceFile(path=rel_path,encoding=encoding,sha256=digest)
                diagnostics.append(Diagnostic(code='DEPENDENCY_RECOVERED',severity='warning',
                    message='Verified original-archive dependency: '+rel_path+' sha256='+digest,
                    arxiv_id=version.arxiv_id,version=version.version,path=rel_path))
            else:file_text, source_file = read_source(source_dir, rel_path)
            listings = prepared.listings if prepared else source_listings(file_text)
            plain=plain_profile(file_text) if rel_path==root_path else None
            verified_plain=False
            if plain:
                library,_=_resolve_source_path(source_dir,'harvmac',rel_path,'.tex',inventory_files)
                if library:
                    _,style=read_source(source_dir,library);source_files_map[library]=style
                    verified_plain=style.sha256==HARVMAC_SHA256
                if not verified_plain:
                    diagnostics.append(Diagnostic(code='UNSUPPORTED_CONTENT',severity='error',
                        message='Harvmac layout revision is not the audited protocol; no TeX execution attempted',
                        arxiv_id=version.arxiv_id,version=version.version,path=rel_path))
            if verified_plain:
                body,conditional_errors,resolved=active_source(file_text[plain.start:plain.end],known_files=existence_files,ordinary_commands={'ifig'})
                conditional_errors=[(message,offset+plain.start) for message,offset in conditional_errors]
                file_text=file_text[:plain.start]+body+file_text[plain.end:]
                diagnostics.append(Diagnostic(code='PLAIN_TEX_PROTOCOL',severity='warning',
                    message='Harvmac body boundaries and protocol verified against layout SHA-256 '+HARVMAC_SHA256,
                    arxiv_id=version.arxiv_id,version=version.version,path=library))
            else:
                prepared = prepared or plan_inputs(file_text,source_file,recursion_stack,ConditionalBindings(),
                                                   listings,imported=imported)
                file_text, conditional_errors, resolved = prepared.text, prepared.errors, prepared.resolved
            for message,offset in conditional_errors:
                diagnostics.append(Diagnostic(code='UNSUPPORTED_CONTENT',severity='error',
                    message=message,arxiv_id=version.arxiv_id,version=version.version,
                    path=rel_path,offset=offset))
            if resolved:
                diagnostics.append(Diagnostic(code='CONDITIONALS_RESOLVED',severity='warning',
                    message=f'{resolved} explicit conditional controls evaluated; offsets preserved',
                    arxiv_id=version.arxiv_id,version=version.version,path=rel_path))
            if rel_path not in source_files_map:
                source_files_map[rel_path] = source_file
        except Exception as e:
            diagnostics.append(
                Diagnostic(
                    code="INCLUDE_MISSING",
                    severity="error",
                    message=f"Failed to read file '{rel_path}': {e}",
                    arxiv_id=version.arxiv_id,
                    version=version.version,
                    path=rel_path,
                    affected_versions=[version.version],
                )
            )
            return

        body_start, body_end = 0, len(file_text)
        if subfile and _is_subfiles_document(file_text):
            tokens = list(scan(file_text))
            begin = next((t for t in tokens if t.kind == 'begin' and t.name == 'document'), None)
            end = next((t for t in tokens if t.kind == 'end' and t.name == 'document'
                        and begin is not None and t.start >= begin.end), None)
            if begin is None or end is None:
                diagnostics.append(Diagnostic(
                    code='UNSUPPORTED_CONTENT', severity='error',
                    message=f'Subfile has no complete document body: {rel_path}',
                    arxiv_id=version.arxiv_id, version=version.version, path=rel_path,
                    affected_versions=[version.version],
                ))
                return
            body_start, body_end = begin.end, end.start

        cursor = body_start

        def emit(start: int, end: int) -> None:
            nonlocal current_flat_len
            if start >= end:
                return
            flattened_parts.append(file_text[start:end])
            source_map.append(SourceSpan(path=rel_path, start=start, end=end,
                                         flat_start=current_flat_len, flat_end=current_flat_len + end - start))
            current_flat_len += end - start

        def separate() -> None:
            nonlocal current_flat_len
            if flattened_parts and not flattened_parts[-1].endswith('\n'):
                flattened_parts.append('\n')
                current_flat_len += 1

        def report(code: str, message: str, offset: int, *, severity: Literal['error', 'warning'] = 'error') -> None:
            diagnostics.append(Diagnostic(code=code, severity=severity, message=message,
                                          arxiv_id=version.arxiv_id, version=version.version,
                                          path=rel_path, offset=offset))

        figures = 0
        for token in _compilation_tokens(file_text, body_start, body_end,literal_envs=listings):
            if token.start < cursor:
                continue
            if token.kind == 'begin' and token.name == 'document':
                document_started = True
            if token.kind == 'end' and token.name == 'document':
                break
            if token.name in ('figure','figure*','wrapfigure','sidewaysfigure'):
                if token.kind=='begin':figures += 1
                if token.kind=='end':figures = max(0,figures-1)
            if token.kind != 'command' or token.name not in _INCLUDE | _BIBLIOGRAPHY | _FILE_TESTS | {'includeonly'}:
                continue
            name, start, end = token.name, token.start, token.end
            if prepared and start in prepared.uncertain:
                continue
            if name in _FILE_TESTS:
                if figures and _drawing_file_test(file_text, token):
                    report('EXTERNAL_DRAWING_DEPENDENCY', 'Graphic file test retained inside figure', start,
                           severity='warning')
                    continue
                alternatives = _bibliography_alternatives(file_text, token) if compiled_bibliography else None
                if alternatives and all(not _resolve_source_path(source_dir, path, rel_path, '.bib',
                                              tuple(existence_files))[0] for path in alternatives):
                    emit(cursor, start)
                    span = SourceSpan(path=rel_path, start=start, end=end,
                                      flat_start=current_flat_len, flat_end=current_flat_len)
                    bib_paths.extend(BibliographyLocation(path=path,kind='bib',exists=False,declared_at=span)
                                     for path in dict.fromkeys(alternatives))
                    report('BIBLIOGRAPHY_COMPILED_ALTERNATIVES',
                           'Verified root bibliography supplies references for an unresolved file test',
                           start,severity='warning')
                    cursor = end
                    separate()
                    continue
                report('UNSUPPORTED_CONTENT', 'File test has no proven compilation branch: \\' + name, start)
                continue
            if token.argument and not token.malformed:
                target = file_text[slice(*token.argument)]
            elif name == 'input':
                bare = _BARE_INPUT.match(file_text, _argument_space(file_text, end))
                if not bare:
                    report('UNSUPPORTED_CONTENT', 'Input requires a literal filename', start)
                    continue
                target, end = bare.group(), bare.end()
            else:
                report('UNSUPPORTED_CONTENT', 'Missing or malformed argument for \\' + name, start)
                continue
            if name == 'includeonly':
                if document_started or any(c in target for c in '\\{}#'):
                    report('UNSUPPORTED_CONTENT', 'includeonly requires literal preamble paths', start)
                else:
                    include_only = {_include_key(part) for part in target.split(',') if part.strip()}
                continue
            if name in ('import', 'subimport'):
                second = _argument_space(file_text, end)
                if second >= body_end or file_text[second] != '{':
                    report('UNSUPPORTED_CONTENT', 'Import requires a literal second argument', start)
                    continue
                end, valid = group_end(file_text, second)
                if not valid:
                    report('UNSUPPORTED_CONTENT', 'Unclosed import path', start)
                    continue
                target = target.rstrip('/') + '/' + file_text[second+1:end-1].lstrip('/') if target else file_text[second+1:end-1]
            if name in _BIBLIOGRAPHY:
                for item in target.split(','):
                    clean = item.strip().strip('"').strip("'")
                    if not clean:
                        continue
                    resolved, warning = _resolve_source_path(source_dir, clean, rel_path, '.bib', inventory_files)
                    path = resolved or (clean if clean.lower().endswith('.bib') else clean + '.bib')
                    if resolved and warning:
                        report(warning, f'Bibliography path resolved: {clean} -> {resolved}', start, severity='warning')
                    bib_paths.append(BibliographyLocation(path=path, kind='bib', exists=resolved is not None,
                        declared_at=SourceSpan(path=rel_path,start=start,end=end,
                            flat_start=current_flat_len + start - cursor,flat_end=current_flat_len + end - cursor)))
                continue
            if name in ('include', 'subfileinclude') and include_only is not None and _include_key(target) not in include_only:
                emit(cursor, start)
                separate()
                cursor = end
                continue
            if verified_plain and target.strip() in ('harvmac', 'harvmac.tex'):
                continue
            if verified_plain and start < plain.start and target.strip() in ('epsf','epsf.tex'):
                report('EXTERNAL_DRAWING_DEPENDENCY','Harvmac EPS layout library retained in source',start,
                       severity='warning')
                continue
            dependency = dependency_kind(target)
            if dependency is not None:
                report('EXTERNAL_' + dependency.upper() + '_DEPENDENCY',
                       'M1-excluded ' + dependency + ' dependency retained as source expression: ' + target,
                       start, severity='warning')
                continue
            emit(cursor, start)
            cursor = end
            current_first = (imported and name != 'import') or name in ('subimport', 'subfile', 'subfileinclude')
            if target.strip().lower().endswith('.bbl'):
                resolved, warning = _resolve_source_path(source_dir, target, rel_path, '.bbl', inventory_files,
                                                         current_first=current_first)
                archived, _ = _resolve_source_path(source_dir, target, rel_path, '.bbl', tuple(existence_files),
                                                   current_first=current_first)
                if resolved and warning:
                    report(warning, f'Bibliography path resolved: {target} -> {resolved}', start, severity='warning')
                bib_paths.append(BibliographyLocation(path=resolved or archived or target.strip(),
                    kind='bbl', exists=resolved is not None, declared_at=SourceSpan(path=rel_path,
                        start=start,end=end,flat_start=current_flat_len,flat_end=current_flat_len)))
                separate()
                continue
            resolved, warning = _resolve_source_path(source_dir, target, rel_path, '.tex', inventory_files,
                                                     current_first=current_first)
            if not resolved:
                report(warning or 'INCLUDE_MISSING', f"Could not resolve include '{target}' from {rel_path}", start)
            elif resolved in recursion_stack:
                report('INCLUDE_CYCLE', 'Include cycle detected: ' + ' -> '.join([*recursion_stack, resolved]), start)
            elif len(recursion_stack) >= 64:
                report('UNSUPPORTED_CONTENT', 'Include nesting exceeds supported depth', start)
            else:
                if warning:
                    report(warning, f'Include path resolved via relative fallback: {target} -> {resolved}',
                           start, severity='warning')
                separate()
                traverse(resolved, [*recursion_stack, resolved],
                         subfile=name in ('subfile', 'subfileinclude'),
                         imported=imported or name in ('import', 'subimport', 'subfile', 'subfileinclude'),
                         prepared=prepared.children.get(start) if prepared and name=='input' else None)
            separate()

        emit(cursor, body_end)

    # Bắt đầu duyệt từ root
    traverse(root_path, [root_path])
    full_latex = "".join(flattened_parts)

    has_errors = any(d.severity == "error" for d in diagnostics)
    if has_errors:
        status: GatherStatus = "partial" if full_latex.strip() else "failed"
    else:
        status = "ready"

    return GatherResult(
        version_input=version,
        root_path=root_path,
        latex=full_latex,
        source_map=source_map,
        bib_paths=bib_paths,
        source_files=list(source_files_map.values()),
        status=status,
        diagnostics=diagnostics,
    )


def gather_version(version: VersionInput, *, root_override: str | None = None, recovery: RecoveryStore | None=None) -> GatherResult:
    """API chính của module gather."""
    if version.source_status == "no_tex":
        return GatherResult(
            version_input=version,
            root_path=None,
            latex="",
            source_map=[],
            bib_paths=[],
            source_files=[],
            status="empty_no_tex",
            diagnostics=list(version.diagnostics),
        )

    if version.source_status == "blocked":
        return GatherResult(
            version_input=version,
            root_path=None,
            latex="",
            source_map=[],
            bib_paths=[],
            source_files=[],
            status="blocked_input",
            diagnostics=list(version.diagnostics),
        )

    if not version.source_dir or not version.source_dir.exists():
        diag = Diagnostic(
            code="SOURCE_MISSING",
            severity="error",
            message=f"Source directory missing for {version.arxiv_id} v{version.version}",
            arxiv_id=version.arxiv_id,
            version=version.version,
            affected_versions=[version.version],
        )
        return GatherResult(
            version_input=version,
            root_path=None,
            latex="",
            source_map=[],
            bib_paths=[],
            source_files=[],
            status="failed",
            diagnostics=list(version.diagnostics) + [diag],
        )

    try:
        root_evidence=[]
        supplements,known_files=recovery.sources(version) if recovery else ({},set())
        root = root_override or find_root(version.source_dir,evidence_log=root_evidence,known_files=known_files)
        if root_override:
            read_source(version.source_dir, root_override)  # containment and existence
    except Exception as e:
        diag = Diagnostic(
            code="ROOT_UNRESOLVED",
            severity="error",
            message=f"Failed to find root file: {e}",
            arxiv_id=version.arxiv_id,
            version=version.version,
            affected_versions=[version.version],
        )
        return GatherResult(
            version_input=version,
            root_path=None,
            latex="",
            source_map=[],
            bib_paths=[],
            source_files=[],
            status="failed",
            diagnostics=list(version.diagnostics) + [diag],
        )

    artifacts = recovery.entries.get(f'{version.arxiv_id}v{version.version}', {}).get('artifacts', ()) if recovery else ()
    root_bbl = PurePosixPath(root).with_suffix('.bbl').as_posix()
    compiled = any(a.get('role','bibliography')=='bibliography' and a['member']==root_bbl for a in artifacts)
    gathered=expand_includes(version, root,supplements=supplements,known_files=known_files,compiled_bibliography=compiled)
    for evidence in root_evidence:
        gathered.diagnostics.append(Diagnostic(code='ROOT_FROM_METADATA',severity='warning',
            message='Unique manuscript title matches M1 metadata: '+str(evidence),
            arxiv_id=version.arxiv_id,version=version.version,path=root))
    if root_override:
        gathered.diagnostics.append(Diagnostic(code='ROOT_FROM_RECOVERY',severity='warning',
            message='Root selected from verified original-archive metadata: '+root,
            arxiv_id=version.arxiv_id,version=version.version))
    return gathered
