"""Module gather.py — Khánh / KH2.

Discovers compilation root and recursively traverses LaTeX include commands
(\\input, \\include) to produce a flattened LaTeX stream, accurate source spans,
and declared bibliography locations without modifying source files.
"""
from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
import re
from typing import Literal,Iterable
from .recovery import RecoveryStore

from .khang_lex import scan
from .conditionals import active_source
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
    if Path(clean).is_absolute():
        return None, "INCLUDE_MISSING"
    files = files if files is not None else tuple(source_inventory(root))
    inventory = set(files)
    variants = [clean] if clean.endswith(suffix) else [clean + suffix, clean]
    candidates = []
    bases=((root/current_file).parent,root) if current_first else (root,(root/current_file).parent)
    priorities={}
    for index,directory in enumerate(bases):
        for name in variants:
            path = (directory/name).resolve()
            if path.is_relative_to(root):
                relative = path.relative_to(root).as_posix()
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


def _parse_braced_arg(text: str, start_idx: int) -> tuple[str, int] | None:
    """Trích xuất nội dung trong cặp ngoặc { ... } cân bằng."""
    if start_idx >= len(text) or text[start_idx] != "{":
        return None
    depth = 0
    i = start_idx
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start_idx + 1:i], i + 1
        i += 1
    return None


def expand_includes(version: VersionInput, root_path: str, *, supplements: dict[str,tuple[str,str,str]] | None=None, known_files: Iterable[str]=()) -> GatherResult:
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

    def traverse(rel_path: str, recursion_stack: list[str], subfile: bool = False,
                 imported: bool = False) -> None:
        nonlocal current_flat_len
        try:
            if rel_path in supplements:
                file_text,encoding,digest=supplements[rel_path]
                source_file=SourceFile(path=rel_path,encoding=encoding,sha256=digest)
                diagnostics.append(Diagnostic(code='DEPENDENCY_RECOVERED',severity='warning',
                    message='Verified original-archive dependency: '+rel_path+' sha256='+digest,
                    arxiv_id=version.arxiv_id,version=version.version,path=rel_path))
            else:file_text, source_file = read_source(source_dir, rel_path)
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
            else:file_text, conditional_errors, resolved = active_source(file_text,known_files=existence_files)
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

        last_idx = body_start
        i = body_start
        in_escape = 0

        while i < body_end:
            ch = file_text[i]
            if ch == "\\":
                in_escape += 1
                i += 1
                continue

            if ch == "%":
                if in_escape % 2 == 0:
                    # Bắt đầu comment: bỏ qua tới cuối dòng
                    newline_idx = file_text.find("\n", i)
                    if newline_idx == -1:
                        i = len(file_text)
                    else:
                        i = newline_idx + 1
                    in_escape = 0
                    continue
                in_escape = 0
                i += 1
                continue

            in_escape = 0

            # Kiểm tra lệnh LaTeX bắt đầu bằng backslash
            if i > 0 and file_text[i - 1] == "\\":
                # Kiểm tra xem backslash đó có bị escape hay không
                # Đếm số backslash liền trước vị trí i-1
                slash_count = 1
                k = i - 2
                while k >= 0 and file_text[k] == "\\":
                    slash_count += 1
                    k -= 1
                if slash_count % 2 == 1:
                    cmd_match = re.match(r"^(subfileinclude|subimport|subfile|import|input|include|bibliography|addbibresource)\b", file_text[i:])
                    if cmd_match:
                        cmd_name = cmd_match.group(1)
                        cmd_start = i - 1  # vị trí dấu '\\'
                        after_cmd = i + len(cmd_name)

                        # Tìm đối số { ... }
                        after_space = after_cmd
                        while after_space < len(file_text) and file_text[after_space] in " \t":
                            after_space += 1

                        if after_space < len(file_text) and file_text[after_space] == "{":
                            res_arg = _parse_braced_arg(file_text, after_space)
                            if res_arg:
                                arg_str, cmd_end = res_arg
                                if cmd_name in ("import", "subimport"):
                                    second_start = cmd_end
                                    while second_start < len(file_text) and file_text[second_start] in " \t\r\n":
                                        second_start += 1
                                    second = _parse_braced_arg(file_text, second_start)
                                    if second is None:
                                        i = cmd_end
                                        continue
                                    file_arg, cmd_end = second
                                    arg_str = '/'.join(part for part in
                                                       (arg_str.rstrip('/'), file_arg.lstrip('/')) if part)

                                if cmd_name in ("input", "include", "subfile", "subfileinclude", "import", "subimport"):
                                    if verified_plain and arg_str.strip() in ('harvmac','harvmac.tex'):
                                        i=cmd_end;continue
                                    dependency=dependency_kind(arg_str)
                                    if dependency is not None:
                                        diagnostics.append(Diagnostic(code='EXTERNAL_'+dependency.upper()+'_DEPENDENCY',severity='warning',
                                            message='M1-excluded '+dependency+' dependency retained as source expression: '+arg_str,
                                            arxiv_id=version.arxiv_id,version=version.version,path=rel_path,offset=cmd_start))
                                        i=cmd_end;continue
                                    # Emit text trước lệnh include
                                    if cmd_start > last_idx:
                                        chunk = file_text[last_idx:cmd_start]
                                        span = SourceSpan(
                                            path=rel_path,
                                            start=last_idx,
                                            end=cmd_start,
                                            flat_start=current_flat_len,
                                            flat_end=current_flat_len + len(chunk),
                                        )
                                        source_map.append(span)
                                        flattened_parts.append(chunk)
                                        current_flat_len += len(chunk)

                                    # Kiểm tra xem có phải file .bbl hay không
                                    if arg_str.strip().endswith(".bbl"):
                                        bbl_clean = arg_str.strip()
                                        bbl_exists = (source_dir / bbl_clean).is_file()
                                        decl_span = SourceSpan(
                                            path=rel_path,
                                            start=cmd_start,
                                            end=cmd_end,
                                            flat_start=current_flat_len,
                                            flat_end=current_flat_len,
                                        )
                                        bib_paths.append(
                                            BibliographyLocation(
                                                path=bbl_clean,
                                                kind="bbl",
                                                declared_at=decl_span,
                                                exists=bbl_exists,
                                            )
                                        )
                                    else:
                                        # Resolve và expand include
                                        resolved, err_code = _resolve_source_path(
                                            source_dir, arg_str, rel_path, ".tex", inventory_files,
                                            current_first=(imported and cmd_name != 'import') or cmd_name in ("subimport", "subfile", "subfileinclude"),
                                        )
                                        if err_code in ("INCLUDE_PATH_FALLBACK", "SOURCE_PATH_CASE_FALLBACK") and resolved:
                                            diagnostics.append(
                                                Diagnostic(
                                                    code=err_code,
                                                    severity="warning",
                                                    message=f"Include path resolved via relative fallback: {arg_str} -> {resolved}",
                                                    arxiv_id=version.arxiv_id,
                                                    version=version.version,
                                                    path=rel_path,
                                                    affected_versions=[version.version],
                                                )
                                            )

                                        if not resolved:
                                            diagnostics.append(
                                                Diagnostic(
                                                    code=err_code or "INCLUDE_MISSING",
                                                    severity="error",
                                                    message=f"Could not resolve include '{arg_str}' from {rel_path}",
                                                    arxiv_id=version.arxiv_id,
                                                    version=version.version,
                                                    path=rel_path,
                                                    offset=cmd_start,
                                                    affected_versions=[version.version],
                                                )
                                            )
                                        elif resolved in recursion_stack:
                                            diagnostics.append(
                                                Diagnostic(
                                                    code="INCLUDE_CYCLE",
                                                    severity="error",
                                                    message=f"Include cycle detected: {' -> '.join(recursion_stack)} -> {resolved}",
                                                    arxiv_id=version.arxiv_id,
                                                    version=version.version,
                                                    path=rel_path,
                                                    offset=cmd_start,
                                                    affected_versions=[version.version],
                                                )
                                            )
                                        else:
                                            # Thêm newline phân cách nếu cần
                                            if flattened_parts and not flattened_parts[-1].endswith("\n"):
                                                flattened_parts.append("\n")
                                                current_flat_len += 1

                                            recursion_stack.append(resolved)
                                            traverse(resolved, recursion_stack,
                                                     subfile=cmd_name in ('subfile', 'subfileinclude'),
                                                     imported=imported or cmd_name in ('import', 'subimport', 'subfile', 'subfileinclude'))
                                            recursion_stack.pop()

                                            if flattened_parts and not flattened_parts[-1].endswith("\n"):
                                                flattened_parts.append("\n")
                                                current_flat_len += 1

                                    last_idx = cmd_end
                                    i = cmd_end
                                    continue

                                elif cmd_name in ("bibliography", "addbibresource"):
                                    # Ghi nhận bibliography location
                                    decl_span = SourceSpan(
                                        path=rel_path,
                                        start=cmd_start,
                                        end=cmd_end,
                                        flat_start=current_flat_len + (cmd_start - last_idx),
                                        flat_end=current_flat_len + (cmd_end - last_idx),
                                    )
                                    for bib_item in arg_str.split(","):
                                        item_clean = bib_item.strip().strip('"').strip("'")
                                        if item_clean:
                                            if not item_clean.endswith(".bib"):
                                                bib_file = f"{item_clean}.bib"
                                            else:
                                                bib_file = item_clean
                                            resolved_bib, bib_warning = _resolve_source_path(
                                                source_dir, item_clean, rel_path, '.bib', inventory_files)
                                            exists = resolved_bib is not None
                                            if resolved_bib is not None:
                                                bib_file = resolved_bib
                                            if exists and bib_warning:
                                                diagnostics.append(Diagnostic(
                                                    code=bib_warning, severity='warning',
                                                    message=f'Bibliography path resolved: {item_clean} -> {bib_file}',
                                                    arxiv_id=version.arxiv_id, version=version.version,
                                                    path=rel_path, affected_versions=[version.version]))
                                            bib_paths.append(
                                                BibliographyLocation(
                                                    path=bib_file,
                                                    kind="bib",
                                                    declared_at=decl_span,
                                                    exists=exists,
                                                )
                                            )
                                    # KHÔNG bỏ qua lệnh bibliography khỏi body: tiếp tục duyệt bình thường!
            i += 1

        # Emit phần text còn lại của file
        if body_end > last_idx:
            chunk = file_text[last_idx:body_end]
            span = SourceSpan(
                path=rel_path,
                start=last_idx,
                end=body_end,
                flat_start=current_flat_len,
                flat_end=current_flat_len + len(chunk),
            )
            source_map.append(span)
            flattened_parts.append(chunk)
            current_flat_len += len(chunk)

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

    gathered=expand_includes(version, root,supplements=supplements,known_files=known_files)
    for evidence in root_evidence:
        gathered.diagnostics.append(Diagnostic(code='ROOT_FROM_METADATA',severity='warning',
            message='Unique manuscript title matches M1 metadata: '+str(evidence),
            arxiv_id=version.arxiv_id,version=version.version,path=root))
    if root_override:
        gathered.diagnostics.append(Diagnostic(code='ROOT_FROM_RECOVERY',severity='warning',
            message='Root selected from verified original-archive metadata: '+root,
            arxiv_id=version.arxiv_id,version=version.version))
    return gathered
