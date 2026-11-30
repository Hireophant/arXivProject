"""Find the compilation root of one TeX version and inline its included files.

``flatten(version_dir)`` returns the text TeX would actually read: comments,
``comment`` environments and ``\\iffalse`` blocks are removed, and every
``\\input``/``\\include``/``\\subfile``/``\\import`` reachable from the root is
replaced by the content of the target file. Files outside this compilation path
are reported as unused so the report can count redundant sources.

References used while writing this module:

* TeX comment and end-of-line rules: D. E. Knuth, *The TeXbook*, ch. 8.
* ``\\include``/``\\includeonly``: L. Lamport, *LaTeX: A Document Preparation
  System*, 2nd ed., sec. 4.4.
* ``import`` package (``\\import``/``\\subimport``):
  https://ctan.org/pkg/import
* ``subfiles`` package: https://ctan.org/pkg/subfiles
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

ENCODINGS = ("utf-8", "cp1252", "latin-1")
TEX_SUFFIXES = {".tex", ".ltx", ".inc"}
MAX_INCLUDE_DEPTH = 32
MAX_TEXT_CHARS = 40_000_000

# Environments whose body TeX reads verbatim, so ``%`` is not a comment there.
VERBATIM_ENVIRONMENTS = ("verbatim", "verbatim*", "Verbatim", "lstlisting", "minted", "alltt")

_VERBATIM_COMMAND_RE = re.compile(r"\\(verb\*?|url|path)(?![A-Za-z@])")
_ROOT_RE = re.compile(r"\\document(?:class|style)(?![A-Za-z@])")
_BEGIN_DOCUMENT_RE = re.compile(r"\\begin\s*\{document\}")
_END_DOCUMENT_RE = re.compile(r"\\end\s*\{document\}")
_SUBFILES_CLASS_RE = re.compile(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{(?:subfiles|standalone)\}")
_VERBATIM_BEGIN_RE = re.compile(
    r"\\begin\s*\{(" + "|".join(re.escape(name) for name in VERBATIM_ENVIRONMENTS) + r")\}"
)
_COMMENT_ENV_RE = re.compile(r"\\begin\s*\{comment\}.*?\\end\s*\{comment\}", re.DOTALL)
_ENDINPUT_RE = re.compile(r"\\endinput(?![A-Za-z@])")
_CONDITIONAL_RE = re.compile(r"\\(?P<name>if[A-Za-z@]*|else|fi)(?![A-Za-z@])")
# Commands that start with ``\if`` but are not TeX conditionals closed by ``\fi``.
_NOT_CONDITIONALS = {"iff", "ifthenelse", "ifboolexpr", "ifstrequal", "ifblank", "ifdefined@"}

_INCLUDE_RE = re.compile(
    r"\\(?P<cmd>input|include|subfile)(?![A-Za-z@])\s*\{(?P<name>[^{}]+)\}"
    r"|\\(?P<icmd>import|subimport|inputfrom|subinputfrom|includefrom|subincludefrom)\*?"
    r"\s*\{(?P<dir>[^{}]*)\}\s*\{(?P<iname>[^{}]+)\}"
    # Plain TeX form: ``\input file`` without braces.
    r"|\\input(?![A-Za-z@{])[ \t]+(?P<bare>[^\s{}\\%]+)"
)
_INCLUDEONLY_RE = re.compile(r"\\includeonly\s*\{(?P<names>[^{}]*)\}")

_MAIN_NAME_RE = re.compile(r"^(main|ms|paper|manuscript|arxiv|article|root)|main", re.IGNORECASE)
_SECONDARY_NAME_RE = re.compile(
    r"supp?|(^|[_\-\s])si($|[_\-\s])|appendi|elsdoc|response|rebuttal|reply|letter|cover|checklist"
    r"|summary|poster|slide|abstract|highlight|graphical|standalone|tikz|figure|table"
    r"|review|diff|old|backup|copy|save|template|sample|example|instruction|readme",
    re.IGNORECASE,
)
_SECONDARY_PATH_PART_RE = re.compile(r"^(?:_(?:minted|build|cache)|doc|docs)(?:[-_].*)?$", re.IGNORECASE)
_COMMAND_DECLARATION_RE = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand)\*?\s*"
)
_ENV_DECLARATION_RE = re.compile(r"\\(?:newenvironment|renewenvironment)\*?\s*")
_DEF_DECLARATION_RE = re.compile(r"\\(?:g|x|e)?def\s*\\[A-Za-z@]+")


@dataclass(slots=True)
class GatherResult:
    """Flattened compilation path of one version.

    Paths are POSIX strings relative to the version directory so the per-version
    statistics written by ``run_m2.py`` are portable between machines.
    """

    root: str | None
    used_files: list[str]
    unused_files: list[str]
    text: str
    missing_files: list[str] = field(default_factory=list)
    cyclic_includes: list[str] = field(default_factory=list)
    non_utf8_files: list[str] = field(default_factory=list)
    root_candidates: list[str] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)


def read_tex(path: Path) -> tuple[str, str]:
    """Decode a TeX file, falling back from UTF-8 to legacy 8-bit encodings."""

    data = path.read_bytes()
    for encoding in ENCODINGS:
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        return text.removeprefix("\ufeff"), encoding
    # latin-1 decodes every byte, so this line is only reached on an empty list.
    return data.decode("utf-8", errors="replace"), "utf-8-replace"


def _is_escaped(text: str, index: int) -> bool:
    backslashes = 0
    index -= 1
    while index >= 0 and text[index] == "\\":
        backslashes += 1
        index -= 1
    return bool(backslashes % 2)


def _comment_start(line: str) -> int:
    """Return the index of the first real ``%`` in ``line`` or -1.

    ``\\%`` is an escaped percent sign. ``\\verb|..|`` and ``\\url{..}`` read
    their argument verbatim, so a ``%`` inside them is not a comment either.
    """

    index = 0
    length = len(line)
    while index < length:
        char = line[index]
        if char == "\\":
            match = _VERBATIM_COMMAND_RE.match(line, index)
            if match:
                start = match.end()
                if match.group(1).startswith("verb") and start < length:
                    close = line.find(line[start], start + 1)
                    index = length if close < 0 else close + 1
                    continue
                if start < length and line[start] == "{":
                    close = line.find("}", start + 1)
                    index = length if close < 0 else close + 1
                    continue
            index += 2
            continue
        if char == "%":
            return index
        index += 1
    return -1


def strip_comments(text: str) -> str:
    """Remove TeX comments with TeX's end-of-line semantics.

    A comment also swallows its end of line and the leading blanks of the next
    line, as TeX does, so ``word%\\n  next`` becomes ``wordnext``. A blank line
    after a comment still ends the paragraph. Verbatim environments are kept.
    """

    output: list[str] = []
    joining = False
    verbatim_end: re.Pattern[str] | None = None
    for line in text.split("\n"):
        if verbatim_end is not None:
            output.append(line + "\n")
            if verbatim_end.search(line):
                verbatim_end = None
            continue
        if joining:
            if line.strip():
                line = line.lstrip(" \t")
            else:
                output.append("\n")
            joining = False

        begin = _VERBATIM_BEGIN_RE.search(line)
        cut = _comment_start(line) if "%" in line else -1
        if begin and (cut < 0 or begin.start() < cut):
            environment = re.escape(begin.group(1))
            end_re = re.compile(r"\\end\s*\{" + environment + r"\}")
            if not end_re.search(line, begin.end()):
                verbatim_end = end_re
            output.append(line + "\n")
            continue
        if cut >= 0:
            prefix = line[:cut]
            output.append(prefix)
            # TeX already tokenized a control word before seeing `%`; avoid
            # merging it with letters on the next line after flattening.
            if re.search(r"\\[A-Za-z@]+$", prefix):
                output.append(" ")
            joining = True
        else:
            output.append(line + "\n")
    # split() yields one more piece than there are newlines, and every kept
    # piece was given a newline above; drop the one added after the last piece.
    if output and output[-1].endswith("\n"):
        output[-1] = output[-1][:-1]
    return "".join(output)


def remove_iffalse(text: str) -> str:
    """Drop ``\\iffalse ... \\fi`` blocks, keeping an ``\\else`` branch if present."""

    if "\\iffalse" not in text and "\\if0" not in text:
        return text
    output: list[str] = []
    position = 0
    pattern = re.compile(r"\\iffalse(?![A-Za-z@])|\\if\s*0(?![0-9])")
    while True:
        match = pattern.search(text, position)
        if match is None:
            output.append(text[position:])
            return "".join(output)
        output.append(text[position : match.start()])
        depth = 1
        cursor = match.end()
        else_at: int | None = None
        for token in _CONDITIONAL_RE.finditer(text, cursor):
            name = token.group("name")
            if name == "fi":
                depth -= 1
                if depth == 0:
                    if else_at is not None:
                        output.append(text[else_at : token.start()])
                    position = token.end()
                    break
            elif name == "else":
                if depth == 1 and else_at is None:
                    else_at = token.end()
            elif name not in _NOT_CONDITIONALS:
                depth += 1
        else:
            # Unterminated \iffalse: TeX would skip to the end of the file.
            return "".join(output)


def preprocess(text: str) -> str:
    """Remove text TeX never typesets before includes are followed."""

    text = strip_comments(text)
    text = _COMMENT_ENV_RE.sub("", text)
    text = remove_iffalse(text)
    end = _ENDINPUT_RE.search(text)
    return text[: end.start()] if end else text


def _document_body(text: str) -> str:
    begin = _BEGIN_DOCUMENT_RE.search(text)
    if not begin:
        return text
    ends = list(_END_DOCUMENT_RE.finditer(text, begin.end()))
    return text[begin.end() : ends[-1].start() if ends else len(text)]


def _read_balanced_group(text: str, start: int) -> tuple[str, int] | None:
    length = len(text)
    idx = start
    while idx < length and text[idx].isspace():
        idx += 1
    if idx >= length or text[idx] != "{":
        return None
    depth = 0
    content_start = idx + 1
    while idx < length:
        ch = text[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == "%":
            nl = text.find("\n", idx)
            idx = length if nl == -1 else nl + 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[content_start:idx], idx + 1
        idx += 1
    return None


def _in_verbatim(text: str, index: int) -> bool:
    """Whether ``index`` is inside an environment TeX reads literally."""

    cursor = 0
    while True:
        begin = _VERBATIM_BEGIN_RE.search(text, cursor)
        if begin is None or begin.start() > index:
            return False
        end = re.compile(r"\\end\s*\{" + re.escape(begin.group(1)) + r"\}").search(text, begin.end())
        if end is None or index < end.end():
            return True
        cursor = end.end()


@dataclass(slots=True)
class _Declaration:
    kind: str
    name: str
    header_span: tuple[int, int]
    body_spans: list[tuple[int, int]]


def _read_bracket_group(text: str, start: int) -> int:
    idx = start
    while idx < len(text) and text[idx].isspace():
        idx += 1
    if idx >= len(text) or text[idx] != "[":
        return start
    depth = 0
    while idx < len(text):
        ch = text[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return idx + 1
        idx += 1
    return len(text)


def _in_comment(text: str, index: int) -> bool:
    line_start = text.rfind("\n", 0, index) + 1
    prefix = text[line_start:index]
    idx = 0
    while idx < len(prefix):
        ch = prefix[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == "%":
            return True
        idx += 1
    return False


def _iter_declarations(text: str) -> list[_Declaration]:
    declarations: list[_Declaration] = []
    for match in (*_COMMAND_DECLARATION_RE.finditer(text), *_ENV_DECLARATION_RE.finditer(text)):
        is_environment = bool(_ENV_DECLARATION_RE.match(text, match.start()))
        cursor = match.end()
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        if cursor >= len(text):
            continue
        if text[cursor] == "{":
            name_group = _read_balanced_group(text, cursor)
            if name_group is None:
                continue
            declared_name = name_group[0].strip().lstrip("\\")
            cursor = name_group[1]
        elif text[cursor] == "\\":
            name_match = re.match(r"\\[A-Za-z@]+", text[cursor:])
            if not name_match:
                continue
            declared_name = name_match.group(0)[1:]
            cursor += len(name_match.group(0))
        else:
            continue

        while True:
            while cursor < len(text) and text[cursor].isspace():
                cursor += 1
            if cursor >= len(text) or text[cursor] != "[":
                break
            cursor = _read_bracket_group(text, cursor)

        header_span = (match.start(), cursor)
        body_spans: list[tuple[int, int]] = []
        for _ in range(2 if is_environment else 1):
            while cursor < len(text) and text[cursor].isspace():
                cursor += 1
            body = _read_balanced_group(text, cursor)
            if body is None:
                break
            body_spans.append((cursor, body[1]))
            cursor = body[1]

        if body_spans and declared_name:
            declarations.append(
                _Declaration(
                    kind="environment" if is_environment else "command",
                    name=declared_name,
                    header_span=header_span,
                    body_spans=body_spans,
                )
            )

    for match in _DEF_DECLARATION_RE.finditer(text):
        declared_name = match.group(0).split("\\")[-1].split("#")[0].strip()
        brace = text.find("{", match.end())
        if brace >= 0 and declared_name:
            body = _read_balanced_group(text, brace)
            if body is not None:
                declarations.append(
                    _Declaration(
                        kind="command",
                        name=declared_name,
                        header_span=(match.start(), brace),
                        body_spans=[(brace, body[1])],
                    )
                )

    return declarations


def _declaration_at(text: str, index: int) -> _Declaration | None:
    """Return the command/environment whose definition body contains index."""
    for decl in _iter_declarations(text):
        for start, end in decl.body_spans:
            if start <= index < end:
                return decl
    return None


def _in_macro_declaration(text: str, index: int) -> bool:
    return _declaration_at(text, index) is not None


def _declared_include_is_invoked(text: str, index: int) -> bool:
    declaration = _declaration_at(text, index)
    if declaration is None or not declaration.name:
        return False
    pattern = (
        re.compile(r"\\begin\s*\{" + re.escape(declaration.name) + r"\}")
        if declaration.kind == "environment"
        else re.compile(r"\\" + re.escape(declaration.name) + r"(?![A-Za-z@])")
    )
    for match in pattern.finditer(text):
        m_start = match.start()
        if declaration.header_span[0] <= m_start < declaration.header_span[1]:
            continue
        if _in_verbatim(text, m_start):
            continue
        if _in_comment(text, m_start):
            continue
        if _in_macro_declaration(text, m_start):
            continue
        return True
    return False


def _relative(path: Path, base: Path) -> str:
    try:
        return path.relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


class _IncludeResolver:
    """Share filesystem lookups across compilation paths in one version."""

    def __init__(self, version_dir: Path, tex_files: list[Path]) -> None:
        self.version_dir = version_dir
        self._resolved_version_dir = version_dir.resolve()
        self._by_lower = {_relative(path, version_dir).lower(): path for path in tex_files}
        self._by_name: dict[str, list[Path]] = {}
        for path in tex_files:
            self._by_name.setdefault(path.name.lower(), []).append(path)
        self._targets: dict[tuple[str, tuple[str, ...]], Path | None] = {}

    def _inside(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self._resolved_version_dir)
        except (OSError, ValueError):
            return False
        return True

    def resolve(self, name: str, bases: list[Path]) -> Path | None:
        name = name.strip().strip('"').strip()
        if not name:
            return None
        key = name, tuple(str(base) for base in bases)
        if key not in self._targets:
            self._targets[key] = self._resolve(name, bases)
        return self._targets[key]

    def _resolve(self, name: str, bases: list[Path]) -> Path | None:
        candidates = [name]
        if Path(name).suffix.lower() not in TEX_SUFFIXES:
            candidates.insert(0, name + ".tex")
        for base in bases:
            for candidate in candidates:
                path = base / candidate
                if path.is_file() and self._inside(path):
                    return path
        # Fall back to case-insensitive and, if unique, basename matching. Both
        # cover archives packed on case-insensitive or flattened file systems.
        for base in bases:
            for candidate in candidates:
                key = _relative((base / candidate).resolve(), self._resolved_version_dir).lower()
                if key in self._by_lower:
                    return self._by_lower[key]
        for candidate in candidates:
            matches = self._by_name.get(Path(candidate).name.lower(), [])
            if len(matches) == 1:
                return matches[0]
        return None


class _Flattener:
    """Expand includes for one root, keeping its TeX state private."""

    def __init__(self, resolver: _IncludeResolver, cache: dict[Path, tuple[str, str]]) -> None:
        self.version_dir = resolver.version_dir
        self.resolve = resolver.resolve
        self.cache = cache
        self.used: list[Path] = []
        self.missing: list[str] = []
        self.cyclic: list[str] = []
        self.include_only: set[str] | None = None
        self.size = 0

    def load(self, path: Path) -> str:
        if path not in self.cache:
            raw, encoding = read_tex(path)
            self.cache[path] = (preprocess(raw), encoding)
        return self.cache[path][0]

    def _resolve_conditional_includes(self, text: str, bases: list[Path]) -> str:
        """Resolve \\IfFileExists{filename}{true_branch}{false_branch} constructs.

        When filename is a statically identifiable TeX file (not containing dynamic
        macro arguments like #2, and not an uninstalled system package .sty/.cls):
        - if the file exists on disk, the true branch is evaluated;
        - if the file does not exist, the false (fallback) branch is evaluated.
        """
        pattern = re.compile(r"\\IfFileExists\b")
        pos = 0
        while pos < len(text):
            m = pattern.search(text, pos)
            if not m:
                break
            if _in_verbatim(text, m.start()) or _in_macro_declaration(text, m.start()):
                pos = m.end()
                continue
            g1 = _read_balanced_group(text, m.end())
            if not g1:
                pos = m.end()
                continue
            target, p1 = g1
            g2 = _read_balanced_group(text, p1)
            if not g2:
                pos = m.end()
                continue
            true_b, p2 = g2
            g3 = _read_balanced_group(text, p2)
            if not g3:
                pos = m.end()
                continue
            false_b, p3 = g3

            target_clean = target.strip().strip('"').strip()
            # Dynamic filename parameter (e.g. #2 in macro definition): leave untouched
            if "#" in target_clean or not target_clean:
                pos = p3
                continue

            suffix = Path(target_clean).suffix.lower()
            if suffix in (".sty", ".cls"):
                # System package check: if present locally, expand true branch;
                # otherwise do not assume false for LaTeX system packages
                if self.resolve(target_clean, bases) is not None:
                    replacement = true_b
                else:
                    pos = p3
                    continue
            else:
                # TeX file / candidate document include
                if self.resolve(target_clean, bases) is not None:
                    replacement = true_b
                else:
                    replacement = false_b

            text = text[:m.start()] + replacement + text[p3:]
            # A selected branch can itself contain a static conditional.
            pos = m.start()

        return text

    def expand(self, path: Path, stack: tuple[Path, ...], import_dir: Path, is_root: bool) -> str:
        if path not in self.used:
            self.used.append(path)
        text = self.load(path)
        ancestor_has_begin = any(_BEGIN_DOCUMENT_RE.search(self.load(anc)) for anc in stack[:-1]) if len(stack) > 1 else False
        if not is_root and _BEGIN_DOCUMENT_RE.search(text) and ancestor_has_begin:
            # Subfiles and standalone children: only the body is typeset if an ancestor already has \begin{document}.
            text = _document_body(text)
        if is_root:
            include_only = _INCLUDEONLY_RE.search(text)
            if include_only:
                names = [name.strip() for name in include_only.group("names").split(",")]
                self.include_only = {name.removesuffix(".tex") for name in names if name}
        root_dir = stack[0].parent if stack else path.parent
        bases = [import_dir, root_dir, path.parent]
        text = self._resolve_conditional_includes(text, bases)

        def replace(match: re.Match[str]) -> str:
            command = match.group("cmd") or match.group("icmd") or "input"
            if match.group("icmd"):
                directory = match.group("dir").strip()
                name = match.group("iname")
                if command.startswith("sub"):
                    bases = [path.parent / directory]
                else:
                    bases = [import_dir / directory, root_dir / directory]
            else:
                name = match.group("name") or match.group("bare")
                # A formal macro parameter is not a file path. Keep an
                # uncalled declaration intact; an active dynamic include stays
                # a critical missing dependency rather than being ignored.
                if re.search(r"#[1-9]", name):
                    if _in_macro_declaration(text, match.start()):
                        if _declared_include_is_invoked(text, match.start()):
                            self.missing.append(name.strip())
                        return match.group(0)
                    self.missing.append(name.strip())
                    return ""
                # LaTeX resolves \input against the root directory; some authors
                # assume the including file's directory instead, so try both.
                bases = [import_dir, root_dir, path.parent]
            if command == "include" and self.include_only is not None:
                if name.strip().removesuffix(".tex") not in self.include_only:
                    return ""
            target = self.resolve(name, bases)
            if target is None:
                suffix = Path(name.strip()).suffix.lower()
                if suffix in TEX_SUFFIXES or not suffix:
                    self.missing.append(name.strip())
                return ""
            if target in stack:
                self.cyclic.append(_relative(target, self.version_dir))
                return ""
            if len(stack) >= MAX_INCLUDE_DEPTH or self.size > MAX_TEXT_CHARS:
                return ""
            if target.name.lower() in ("harvmac.tex", "epsf.tex"):
                if target not in self.used:
                    self.used.append(target)
                return ""
            child_import_dir = target.parent if match.group("icmd") or command == "subfile" else import_dir
            content = self.expand(target, stack + (target,), child_import_dir, False)
            self.size += len(content)
            # \include starts a new page, i.e. it always ends the paragraph.
            return f"\n{content}\n" if command == "include" else content

        return _INCLUDE_RE.sub(replace, text)


def _list_tex_files(version_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in version_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in TEX_SUFFIXES
    )


def _root_rank(path: Path, text: str, reachable_chars: int, version_dir: Path) -> tuple:
    stem = path.stem
    return (
        bool(_BEGIN_DOCUMENT_RE.search(text)),
        not _SUBFILES_CLASS_RE.search(text),
        not _SECONDARY_NAME_RE.search(stem),
        bool(_MAIN_NAME_RE.search(stem)),
        path.parent == version_dir,
        reachable_chars,
    )


def find_root(version_dir: str | Path) -> Path | None:
    """Return the compilation root of a version directory, or ``None``."""

    version_dir = Path(version_dir)
    tex_files = _list_tex_files(version_dir)
    return _choose_root(version_dir, tex_files, {})[0]


_DOC_OR_TEMPLATE_RE = re.compile(
    r"\\title\s*(?:\[[^\]]*\])?\s*\{[^}]*(?:documentation|guideline|template for \*acl|cas templates: a documentation)"
    r"|\\def\\@pdftitle\{CAS templates: A documentation\}"
    r"|\\def\\@pdfsubject\{Document formatting with CAS template\}",
    re.IGNORECASE,
)
_EMPTY_TEMPLATE_TITLE_RE = re.compile(r"\\title\s*(?:\[[^\]]*\])?\s*\{\s*\}")
_TEMPLATE_COMMENT_MARKER_RE = re.compile(r"(?i)template article for|part of the ['\"]?cas bundle")
_BIB_DECL_RE = re.compile(r"\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")


def _bib_scope_signature(version_dir: Path, text: str) -> tuple:
    bib_files = []
    for m in _BIB_DECL_RE.finditer(text):
        for name in m.group(1).split(","):
            name = name.strip()
            if not name:
                continue
            if not name.endswith(".bib"):
                name += ".bib"
            f = version_dir / name
            if f.is_file():
                try:
                    bib_files.append((name, hashlib.sha256(f.read_bytes()).hexdigest()))
                except OSError:
                    bib_files.append((name, None))
            else:
                matches = list(version_dir.rglob(Path(name).name))
                if matches and matches[0].is_file():
                    try:
                        bib_files.append((name, hashlib.sha256(matches[0].read_bytes()).hexdigest()))
                    except OSError:
                        bib_files.append((name, None))
                else:
                    bib_files.append((name, "missing"))
    return tuple(sorted(bib_files))


def _is_auxiliary_candidate(
    p: Path, exp: str, direct: str, raw: str, version_dir: Path
) -> bool:
    if bool(_SUBFILES_CLASS_RE.search(direct)) or bool(_SUBFILES_CLASS_RE.search(exp)):
        return True
    if _DOC_OR_TEMPLATE_RE.search(direct) or _DOC_OR_TEMPLATE_RE.search(exp) or _DOC_OR_TEMPLATE_RE.search(raw):
        return True
    if _EMPTY_TEMPLATE_TITLE_RE.search(direct) or _EMPTY_TEMPLATE_TITLE_RE.search(raw):
        if _TEMPLATE_COMMENT_MARKER_RE.search(raw):
            return True
    return False


def _is_named_secondary(path: Path, version_dir: Path) -> bool:
    """Recognize a standalone supplement/template only beside a better root."""

    if _SECONDARY_NAME_RE.search(path.stem):
        return True
    try:
        return any(_SECONDARY_PATH_PART_RE.match(part) for part in path.relative_to(version_dir).parts[:-1])
    except ValueError:
        return False


def _choose_root(
    version_dir: Path, tex_files: list[Path], cache: dict[Path, tuple[str, str]],
    *, resolver: _IncludeResolver | None = None,
    selected_expansion: list[tuple[str, _Flattener]] | None = None,
) -> tuple[Path | None, list[Path], list[str]]:
    if not tex_files:
        return None, [], []
    diagnostics: list[str] = []
    resolver = resolver or _IncludeResolver(version_dir, tex_files)
    probe = _Flattener(resolver, cache)
    reachable: dict[Path, set[Path]] = {}
    expanded: dict[Path, str] = {}
    root_states: dict[Path, _Flattener] = {}
    for candidate in tex_files:
        flattener = _Flattener(resolver, cache)
        exp = flattener.expand(candidate, (candidate,), candidate.parent, True)
        reachable[candidate] = set(flattener.used) - {candidate}
        expanded[candidate] = exp
        if selected_expansion is not None:
            root_states[candidate] = flattener
        if flattener.cyclic:
            for c in flattener.cyclic:
                diag = f"cyclic_include: {c}"
                if diag not in diagnostics:
                    diagnostics.append(diag)

    included_files = set().union(*reachable.values())

    def finish(root: Path, candidates: list[Path]) -> tuple[Path, list[Path], list[str]]:
        # Reuse the winning traversal, including its ordered files and diagnostics.
        if selected_expansion is not None:
            selected_expansion.append((expanded[root], root_states[root]))
        return root, candidates, diagnostics

    def _rank_candidate(p: Path) -> tuple:
        stem = p.stem
        exp = expanded[p]
        direct = probe.load(p)
        has_begin = bool(_BEGIN_DOCUMENT_RE.search(exp))
        has_root = bool(_ROOT_RE.search(exp))
        body_len = len(_document_body(exp)) if has_begin else 0
        return (
            p not in included_files,
            has_begin and has_root,
            not _SUBFILES_CLASS_RE.search(exp),
            not _SECONDARY_NAME_RE.search(stem),
            bool(_MAIN_NAME_RE.search(stem)),
            bool(_BEGIN_DOCUMENT_RE.search(direct)),
            bool(_ROOT_RE.search(direct)),
            p.parent == version_dir,
            body_len,
            len(exp),
        )

    # 1. Candidates that yield both \documentclass and \begin{document}
    latex_docs = [
        p for p in tex_files
        if _ROOT_RE.search(expanded[p]) and _BEGIN_DOCUMENT_RE.search(expanded[p])
    ]
    if latex_docs:
        independent = [
            p for p in latex_docs
            if not any(p in reachable[other] for other in latex_docs if other != p)
        ] or latex_docs

        # R268-04: Distinguish main manuscript from auxiliary standalone figures, doc, and templates
        main_candidates = [
            p for p in independent
            if not _is_auxiliary_candidate(
                p,
                expanded[p],
                probe.load(p),
                p.read_text(errors="replace"),
                version_dir,
            )
        ]
        # A standalone SI/template may deliberately contain \documentclass,
        # but it is auxiliary when an independent non-secondary manuscript is
        # present. Do not use this filename rule when it would remove every root.
        non_secondary = [p for p in main_candidates if not _is_named_secondary(p, version_dir)]
        active = non_secondary or main_candidates or independent

        # R268-05: Group identical compilation paths (same expanded SHA256 and bib scope)
        grouped_reps: dict[tuple[str, tuple], Path] = {}
        for p in active:
            sig = (
                hashlib.sha256(expanded[p].encode()).hexdigest(),
                _bib_scope_signature(version_dir, expanded[p]),
            )
            if sig not in grouped_reps or _rank_candidate(p) > _rank_candidate(grouped_reps[sig]):
                grouped_reps[sig] = p

        distinct_candidates = list(grouped_reps.values())

        best = max(active, key=_rank_candidate)
        if len(distinct_candidates) > 1:
            diagnostics.append(f"multiple_root_candidates: {', '.join(p.name for p in distinct_candidates)}")
        return finish(best, independent)

    # 2. LaTeX declarations present, but no \begin{document} in any compilation path
    has_any_root = any(_ROOT_RE.search(expanded[p]) for p in tex_files)
    if has_any_root:
        diagnostics.append("no_document_body: LaTeX declaration without \\begin{document}")
        cands = [p for p in tex_files if _ROOT_RE.search(expanded[p])]
        independent = [
            p for p in cands
            if not any(p in reachable[other] for other in cands if other != p)
        ] or cands
        best = max(independent, key=_rank_candidate)
        return finish(best, independent)

    # 3. Plain TeX fallback
    independent = [p for p in tex_files if p not in included_files] or tex_files
    best = max(independent, key=lambda p: (
        not _SECONDARY_NAME_RE.search(p.stem),
        bool(_MAIN_NAME_RE.search(p.stem)),
        p.parent == version_dir,
        bool(re.search(r"\\(?:bye|end)\b", expanded[p])),
        len(expanded[p]),
    ))
    return finish(best, independent)


def flatten(version_dir: str | Path) -> GatherResult:
    """Gather the compilation path of ``version_dir`` into one string."""

    version_dir = Path(version_dir)
    tex_files = _list_tex_files(version_dir) if version_dir.is_dir() else []
    if not tex_files:
        return GatherResult(None, [], [], "")
    cache: dict[Path, tuple[str, str]] = {}
    resolver = _IncludeResolver(version_dir, tex_files)
    selected_expansion: list[tuple[str, _Flattener]] = []
    root, candidates, root_diags = _choose_root(
        version_dir, tex_files, cache, resolver=resolver, selected_expansion=selected_expansion,
    )
    if root is None:
        return GatherResult(None, [], [], "")

    text, flattener = selected_expansion[0]
    used = set(flattener.used)
    diags = list(root_diags)
    for m in flattener.missing:
        diags.append(f"missing_include: {m}")
    for c in flattener.cyclic:
        diag = f"cyclic_include: {c}"
        if diag not in diags:
            diags.append(diag)

    return GatherResult(
        root=_relative(root, version_dir),
        used_files=[_relative(path, version_dir) for path in flattener.used],
        unused_files=[_relative(path, version_dir) for path in tex_files if path not in used],
        text=text,
        missing_files=sorted(set(flattener.missing)),
        cyclic_includes=sorted(set(flattener.cyclic)),
        non_utf8_files=[
            _relative(path, version_dir) for path in flattener.used if cache[path][1] != "utf-8"
        ],
        root_candidates=[_relative(path, version_dir) for path in candidates],
        diagnostics=diags,
    )
