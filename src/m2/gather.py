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
from typing import Any

ENCODINGS = ("utf-8", "cp1252", "latin-1")
TEX_SUFFIXES = {".tex", ".ltx", ".inc"}
MAX_INCLUDE_DEPTH = 32
MAX_TEXT_CHARS = 40_000_000

# Environments whose body TeX reads verbatim, so ``%`` is not a comment there.
VERBATIM_ENVIRONMENTS = (
    "verbatim", "verbatim*", "Verbatim", "lstlisting", "lstlisting*", "minted", "minted*", "alltt"
)

_VERBATIM_COMMAND_RE = re.compile(r"\\(verb\*?|lstinline\*?|url|path)(?![A-Za-z@])")
_ROOT_RE = re.compile(r"\\document(?:class|style)(?![A-Za-z@])")
_BEGIN_DOCUMENT_RE = re.compile(r"\\begin\s*\{document\}")
_END_DOCUMENT_RE = re.compile(r"\\end\s*\{document\}")
_SUBFILES_CLASS_RE = re.compile(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{(?:subfiles|standalone)\}")
_VERBATIM_BEGIN_RE = re.compile(
    r"\\begin\s*\{(" + "|".join(re.escape(name) for name in VERBATIM_ENVIRONMENTS) + r")\}"
)
_COMMENT_ENV_RE = re.compile(r"\\begin\s*\{comment\}.*?\\end\s*\{comment\}", re.DOTALL)
_COMMENT_BEGIN_RE = re.compile(r"\\begin\s*\{comment\}")
_COMMENT_END_RE = re.compile(r"\\end\s*\{comment\}")
_ENDINPUT_RE = re.compile(r"\\endinput(?![A-Za-z@])")
_CONDITIONAL_RE = re.compile(r"\\(?P<name>if[A-Za-z@]*|else|fi)(?![A-Za-z@])")
_CONDITIONAL_SCAN_RE = re.compile(r"\\(?P<name>ifthenelse|if[A-Za-z@]*|else|fi)(?![A-Za-z@])")
_IFTHENELSE_RE = re.compile(r"\\ifthenelse(?![A-Za-z@])")
_IFNUM_EXPR_RE = re.compile(r"\s*([+-]?[0-9]{1,9})\s*([<=>])\s*([+-]?[0-9]{1,9})(?:\s+|\\relax\b)")
_TITLE_CMD_RE = re.compile(r"\\title(?![A-Za-z@])")
# Commands that start with ``\if`` but are not TeX conditionals closed by ``\fi``.
_NOT_CONDITIONALS = {"iff", "ifthenelse", "ifboolexpr", "ifstrequal", "ifblank", "ifdefined@"}

_RESOURCE_SUFFIXES = frozenset({
    ".pgf", ".tikz", ".pdf_tex", ".pdf_t", ".pstex_t", ".eps_tex", ".ps_tex",
    ".txt", ".dat", ".csv", ".sty", ".cls", ".clo", ".def", ".fd", ".cfg",
    ".ldf", ".aux", ".tikzstyles", ".tikzdefs", ".rty", ".bblx", ".inp",
    ".tpx", ".set", ".conf",
})
_DISTRIBUTION_INPUTS = frozenset({
    "xy", "xypic", "diagxy", "epsf", "epsfig", "psfig", "amssym", "mssymb",
    "txdtools", "glyphtounicode", "pdf-trans", "tcilatex", "rotate", "insbox",
    "pictex", "prepictex", "postpictex", "texdraw", "eplain", "miniltx",
    "todonotes", "physics", "cite",
})
_PREAMBLE_MACRO_STEMS = frozenset({
    "macros", "macro", "defs", "definitions", "preamble", "packages", "commands",
    "newcommands", "notation", "style", "styles", "header", "settings", "config",
    "custom", "abbreviations", "shortcuts", "math_commands", "local", "mydefs",
    "mymacros", "setup", "layout", "theorems", "environments",
})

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
    r"supp?|(^|[_\-\s])si($|[_\-\s])|appendi|elsdoc|response|rebuttal|reply|cover|checklist"
    r"|summary|poster|slide|abstract|highlight|graphical|standalone|tikz|figure|table"
    r"|review|diff|old|backup|copy|save|template|sample|example|instruction|readme",
    re.IGNORECASE,
)
_SECONDARY_PATH_PART_RE = re.compile(r"^_(?:minted|build|cache)(?:[-_].*)?$", re.IGNORECASE)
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


def _scan_inline_bracket_opt(text: str, start: int, end_limit: int) -> int:
    """Scan optional ``[...]`` options on ``\\lstinline``, respecting nested ``{...}``."""
    brace_depth = 0
    idx = start + 1
    while idx < end_limit:
        ch = text[idx]
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            if brace_depth > 0:
                brace_depth -= 1
        elif ch == "]" and brace_depth == 0:
            return idx + 1
        idx += 1
    return end_limit


def _scan_verbatim_braces(text: str, start: int, end_limit: int) -> int | None:
    """Scan balanced ``{...}`` for ``\\lstinline{...}`` (backslashes are literal)."""
    depth = 1
    idx = start + 1
    while idx < end_limit:
        ch = text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return idx + 1
        idx += 1
    return None


def _comment_start(line: str) -> int:
    """Return the index of the first real ``%`` in ``line`` or -1.

    ``\\%`` is an escaped percent sign. ``\\verb|..|``, ``\\lstinline|..|``,
    ``\\url{..}`` and ``\\path{..}`` read their argument verbatim, so a ``%``
    inside them is not a comment either.
    """

    index = 0
    length = len(line)
    while index < length:
        char = line[index]
        if char == "\\":
            match = _VERBATIM_COMMAND_RE.match(line, index)
            if match:
                cmd = match.group(1)
                start = match.end()
                if cmd.startswith("lstinline"):
                    while start < length and line[start] in " \t":
                        start += 1
                    if start < length and line[start] == "[":
                        start = _scan_inline_bracket_opt(line, start, length)
                        while start < length and line[start] in " \t":
                            start += 1
                    if start < length and line[start] == "{":
                        end_pos = _scan_verbatim_braces(line, start, length)
                        index = length if end_pos is None else end_pos
                        continue
                    if start < length and not line[start].isspace():
                        close = line.find(line[start], start + 1)
                        index = length if close < 0 else close + 1
                        continue
                elif cmd.startswith("verb") and start < length:
                    close = line.find(line[start], start + 1)
                    index = length if close < 0 else close + 1
                    continue
                elif start < length and line[start] == "{":
                    end_pos = _read_balanced_group(line, start)
                    if end_pos is not None:
                        index = end_pos[1]
                    else:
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
            if re.search(r"(?:^|[^\\])(?:\\\\)*\\[A-Za-z@]+$", prefix):
                output.append(" ")
            joining = True
        else:
            output.append(line + "\n")
    # split() yields one more piece than there are newlines, and every kept
    # piece was given a newline above; drop the one added after the last piece.
    if output and output[-1].endswith("\n"):
        output[-1] = output[-1][:-1]
    return "".join(output)


def _find_code_spans(text: str) -> list[tuple[int, int]]:
    """Return sorted non-overlapping ``(start, end)`` spans of verbatim/code blocks and commands."""
    if "\\" not in text:
        return []
    spans: list[tuple[int, int]] = []
    index = 0
    length = len(text)
    while index < length:
        pos = text.find("\\", index)
        if pos < 0:
            break
        if pos + 1 < length and text[pos + 1] == "\\":
            index = pos + 2
            continue
        env_match = _VERBATIM_BEGIN_RE.match(text, pos)
        if env_match:
            end_re = re.compile(r"\\end\s*\{" + re.escape(env_match.group(1)) + r"\}")
            end_match = end_re.search(text, env_match.end())
            end_pos = length if end_match is None else end_match.end()
            spans.append((pos, end_pos))
            index = end_pos
            continue
        cmd_match = _VERBATIM_COMMAND_RE.match(text, pos)
        if cmd_match:
            cmd = cmd_match.group(1)
            cursor = cmd_match.end()
            if cmd.startswith("lstinline"):
                while cursor < length and text[cursor] in " \t":
                    cursor += 1
                if cursor < length and text[cursor] == "[":
                    cursor = _scan_inline_bracket_opt(text, cursor, length)
                    while cursor < length and text[cursor] in " \t":
                        cursor += 1
                if cursor < length and text[cursor] == "{":
                    end_pos = _scan_verbatim_braces(text, cursor, length)
                    if end_pos is not None:
                        spans.append((pos, end_pos))
                        index = end_pos
                        continue
                elif cursor < length and text[cursor] not in " \t\r\n":
                    nl = text.find("\n", cursor + 1)
                    limit = length if nl < 0 else nl
                    close = text.find(text[cursor], cursor + 1, limit)
                    if close >= 0:
                        spans.append((pos, close + 1))
                        index = close + 1
                        continue
            elif cmd.startswith("verb"):
                if cursor < length and text[cursor] not in "\r\n":
                    nl = text.find("\n", cursor + 1)
                    limit = length if nl < 0 else nl
                    close = text.find(text[cursor], cursor + 1, limit)
                    end_pos = limit if close < 0 else close + 1
                    spans.append((pos, end_pos))
                    index = end_pos
                    continue
            else:  # \url, \path
                while cursor < length and text[cursor] in " \t":
                    cursor += 1
                if cursor < length and text[cursor] == "{":
                    grp = _read_balanced_group(text, cursor)
                    if grp is not None:
                        spans.append((pos, grp[1]))
                        index = grp[1]
                        continue
        index = pos + 1
    return spans


def _strip_comment_envs_outside_code(text: str) -> str:
    """Remove ``\\begin{comment}...\\end{comment}`` outside verbatim/code spans."""
    if "\\begin" not in text or "comment" not in text:
        return text
    code_spans = _find_code_spans(text)
    output: list[str] = []
    pos = 0
    code_idx = 0
    num_spans = len(code_spans)
    while pos < len(text):
        match = _COMMENT_BEGIN_RE.search(text, pos)
        if match is None:
            output.append(text[pos:])
            break
        while code_idx < num_spans and code_spans[code_idx][1] <= match.start():
            code_idx += 1
        if code_idx < num_spans and code_spans[code_idx][0] <= match.start() < code_spans[code_idx][1]:
            c_end = code_spans[code_idx][1]
            output.append(text[pos:c_end])
            pos = c_end
            continue
        output.append(text[pos : match.start()])
        end_match = _COMMENT_END_RE.search(text, match.end())
        pos = end_match.end() if end_match else len(text)
    return "".join(output)


def _merge_spans(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not spans:
        return []
    ordered = sorted(spans)
    merged: list[tuple[int, int]] = [ordered[0]]
    for s, e in ordered[1:]:
        if s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def _protected_preprocess_spans(text: str) -> list[tuple[int, int]]:
    code_spans = _find_code_spans(text)
    decl_spans: list[tuple[int, int]] = []
    for decl in _iter_declarations(text):
        if any(s <= decl.header_span[0] < e for s, e in code_spans):
            continue
        decl_spans.extend(decl.body_spans)
    return _merge_spans(code_spans + decl_spans)


def _evaluate_conditionals(text: str) -> str:
    """Evaluate ``\\iffalse``/``\\if0``/``\\iftrue``/integer ``\\ifnum`` outside code and macro defs."""
    if "\\if" not in text:
        return text
    protected = _protected_preprocess_spans(text)
    p_idx = 0
    num_prot = len(protected)
    output: list[str] = []
    frames: list[list[Any]] = []
    position = 0
    length = len(text)

    def _active() -> bool:
        return all(frame[0] != "false" for frame in frames)

    while position < length:
        match = _CONDITIONAL_SCAN_RE.search(text, position)
        if match is None:
            if _active():
                output.append(text[position:])
            break
        start = match.start()
        while p_idx < num_prot and protected[p_idx][1] <= start:
            p_idx += 1
        if p_idx < num_prot and protected[p_idx][0] <= start < protected[p_idx][1]:
            p_end = protected[p_idx][1]
            if _active():
                output.append(text[position:p_end])
            position = p_end
            continue

        if _active():
            output.append(text[position:start])

        name = match.group("name")
        if name == "ifthenelse":
            cursor = match.end()
            ok = True
            for _ in range(3):
                grp = _read_balanced_group(text, cursor)
                if grp is None:
                    ok = False
                    break
                cursor = grp[1]
            if ok:
                if _active():
                    output.append(text[start:cursor])
                position = cursor
            else:
                if _active():
                    output.append(match.group(0))
                position = match.end()
            continue

        if name in _NOT_CONDITIONALS:
            if _active():
                output.append(match.group(0))
            position = match.end()
            continue

        if name == "fi":
            if frames:
                kind, _ = frames.pop()
                if kind == "unknown" and _active():
                    output.append(match.group(0))
            elif _active():
                output.append(match.group(0))
            position = match.end()
            continue

        if name == "else":
            if frames:
                top = frames[-1]
                if top[0] == "unknown":
                    if _active():
                        output.append(match.group(0))
                elif not top[1]:
                    top[1] = True
                    top[0] = "false" if top[0] == "true" else "true"
            elif _active():
                output.append(match.group(0))
            position = match.end()
            continue

        if name == "iffalse":
            frames.append(["false", False])
            position = match.end()
            continue

        if name == "iftrue":
            frames.append(["true", False])
            position = match.end()
            continue

        if name == "if":
            m_zero = re.match(r"\s*0(?![0-9])", text[match.end() :])
            if m_zero:
                frames.append(["false", False])
                position = match.end() + m_zero.end()
                continue

        if name == "ifnum":
            m_num = _IFNUM_EXPR_RE.match(text, match.end())
            if m_num:
                lhs = int(m_num.group(1))
                op = m_num.group(2)
                rhs = int(m_num.group(3))
                cond = (lhs < rhs) if op == "<" else ((lhs == rhs) if op == "=" else (lhs > rhs))
                frames.append(["true" if cond else "false", False])
                position = m_num.end()
                continue

        if _active():
            output.append(match.group(0))
        frames.append(["unknown", False])
        position = match.end()

    return "".join(output)


def remove_iffalse(text: str) -> str:
    """Drop ``\\iffalse ... \\fi`` blocks, keeping an ``\\else`` branch if present."""
    return _evaluate_conditionals(text)


def preprocess(text: str) -> str:
    """Remove text TeX never typesets before includes are followed."""

    text = strip_comments(text)
    text = _strip_comment_envs_outside_code(text)
    text = _evaluate_conditionals(text)
    if "\\endinput" in text:
        protected = _protected_preprocess_spans(text)
        for end in _ENDINPUT_RE.finditer(text):
            if not any(s <= end.start() < e for s, e in protected):
                return text[: end.start()]
    return text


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


def _find_ifthenelse_spans(text: str, protected: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return ``(start, end)`` spans covering ``\\ifthenelse{cond}{then}{else}`` outside protected spans."""
    if "\\ifthenelse" not in text:
        return []
    spans: list[tuple[int, int]] = []
    for match in _IFTHENELSE_RE.finditer(text):
        start = match.start()
        if any(s <= start < e for s, e in protected):
            continue
        cursor = match.end()
        ok = True
        for _ in range(3):
            grp = _read_balanced_group(text, cursor)
            if grp is None:
                ok = False
                break
            cursor = grp[1]
        if ok:
            spans.append((start, cursor))
    return spans


def _first_active_match(
    pattern: re.Pattern[str], text: str, protected: list[tuple[int, int]]
) -> int | None:
    for match in pattern.finditer(text):
        start = match.start()
        if not any(s <= start < e for s, e in protected):
            return start
    return None


class _Flattener:
    """Expand includes for one root file inside one version directory."""

    def __init__(
        self, version_dir: Path, tex_files: list[Path], cache: dict[Path, tuple[str, str]]
    ) -> None:
        self.version_dir = version_dir
        self.tex_files = tex_files
        self.cache = cache
        self.used: list[Path] = []
        self.missing: list[str] = []
        self.cyclic: list[str] = []
        self.warnings: list[str] = []
        self.include_only: set[str] | None = None
        self.size = 0
        self._by_lower = {_relative(path, version_dir).lower(): path for path in tex_files}
        self._by_name: dict[str, list[Path]] = {}
        for path in tex_files:
            self._by_name.setdefault(path.name.lower(), []).append(path)

    def load(self, path: Path) -> str:
        if path not in self.cache:
            raw, encoding = read_tex(path)
            self.cache[path] = (preprocess(raw), encoding)
        return self.cache[path][0]

    def _inside(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.version_dir.resolve())
        except (OSError, ValueError):
            return False
        return True

    def resolve(self, name: str, bases: list[Path]) -> Path | None:
        name = name.strip().strip('"').strip()
        if not name:
            return None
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
                key = _relative((base / candidate).resolve(), self.version_dir.resolve()).lower()
                if key in self._by_lower:
                    return self._by_lower[key]
        for candidate in candidates:
            matches = self._by_name.get(Path(candidate).name.lower(), [])
            if len(matches) == 1:
                return matches[0]
        return None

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
            code_spans = _find_code_spans(text)
            if any(s <= m.start() < e for s, e in code_spans) or _in_macro_declaration(text, m.start()):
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

    def expand(
        self,
        path: Path,
        stack: tuple[Path, ...],
        import_dir: Path,
        is_root: bool,
        in_body: bool = False,
    ) -> str:
        expanded, _ = self._expand_with_state(path, stack, import_dir, is_root, in_body=in_body)
        return expanded

    def _expand_with_state(
        self,
        path: Path,
        stack: tuple[Path, ...],
        import_dir: Path,
        is_root: bool,
        in_body: bool = False,
        plain_tex: bool | None = None,
    ) -> tuple[str, bool]:
        if path not in self.used:
            self.used.append(path)
        text = self.load(path)
        ancestor_has_begin = (
            any(
                _first_active_match(_BEGIN_DOCUMENT_RE, self.load(anc), _protected_preprocess_spans(self.load(anc)))
                is not None
                for anc in stack[:-1]
            )
            if len(stack) > 1
            else False
        )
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

        code_spans = _find_code_spans(text)
        protected = _protected_preprocess_spans(text)
        ifthenelse_spans = _find_ifthenelse_spans(text, protected)
        begin_doc_pos = _first_active_match(_BEGIN_DOCUMENT_RE, text, protected)
        has_root_decl = _first_active_match(_ROOT_RE, text, protected) is not None
        file_plain = (not has_root_decl and begin_doc_pos is None) if plain_tex is None else (plain_tex and not has_root_decl and begin_doc_pos is None)
        current_in_body = in_body

        def replace(match: re.Match[str]) -> str:
            nonlocal current_in_body
            m_start = match.start()
            if any(s <= m_start < e for s, e in code_spans):
                return match.group(0)
            if any(s <= m_start < e for s, e in ifthenelse_spans):
                warn = "unsupported_conditional: \\ifthenelse"
                if warn not in self.warnings:
                    self.warnings.append(warn)
                return match.group(0)

            at_in_body = current_in_body or (begin_doc_pos is not None and m_start > begin_doc_pos)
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
                    if _in_macro_declaration(text, m_start):
                        if _declared_include_is_invoked(text, m_start):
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
                raw_name = name.strip()
                if len(raw_name) > 1 and raw_name[0] == raw_name[-1] == '"':
                    raw_name = raw_name[1:-1].strip()
                suffix = Path(raw_name).suffix.lower()
                stem = Path(raw_name).stem.lower()
                bare_tex_name = Path(raw_name).name.removesuffix(".tex").removesuffix(".TEX")
                if suffix == ".bbl":
                    self.warnings.append(f"missing_bbl: {raw_name}")
                    return ""
                if suffix in _RESOURCE_SUFFIXES or (suffix and suffix not in TEX_SUFFIXES):
                    self.warnings.append(f"missing_input: {raw_name}")
                    return ""
                if "/" not in raw_name and "\\" not in raw_name and bare_tex_name in _DISTRIBUTION_INPUTS:
                    self.warnings.append(f"missing_distribution_input: {raw_name}")
                    return ""
                if not at_in_body and not file_plain and suffix in ("", ".tex") and stem in _PREAMBLE_MACRO_STEMS:
                    self.warnings.append(f"missing_preamble_input: {raw_name}")
                    return ""
                if suffix in TEX_SUFFIXES or not suffix:
                    self.missing.append(raw_name)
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
            content, child_ended_in_body = self._expand_with_state(
                target,
                stack + (target,),
                child_import_dir,
                False,
                in_body=at_in_body,
                plain_tex=file_plain,
            )
            if child_ended_in_body:
                current_in_body = True
            self.size += len(content)
            # \include starts a new page, i.e. it always ends the paragraph.
            return f"\n{content}\n" if command == "include" else content

        expanded = _INCLUDE_RE.sub(replace, text)
        return expanded, current_in_body or (begin_doc_pos is not None)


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


def _title_words(text: str) -> tuple[str, ...]:
    cleaned = re.sub(r"\\(?:[A-Za-z]+|.)", " ", text)
    return tuple(re.findall(r"[^\W_]+", cleaned.lower()))


def _declared_title(preprocessed_text: str) -> tuple[str, ...]:
    if "\\title" not in preprocessed_text:
        return ()
    protected = _protected_preprocess_spans(preprocessed_text)
    for match in _TITLE_CMD_RE.finditer(preprocessed_text):
        start = match.start()
        if any(s <= start < e for s, e in protected):
            continue
        cursor = _read_bracket_group(preprocessed_text, match.end())
        grp = _read_balanced_group(preprocessed_text, cursor)
        if grp is None:
            continue
        raw_title = re.sub(r"(?<!\\)%[^\n]*", " ", grp[0])
        words = _title_words(raw_title)
        if words:
            return words
    return ()


def find_root(version_dir: str | Path, title_hint: str | None = None) -> Path | None:
    """Return the compilation root of a version directory, or ``None``."""

    version_dir = Path(version_dir)
    tex_files = _list_tex_files(version_dir)
    return _choose_root(version_dir, tex_files, {}, title_hint=title_hint)[0]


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
    version_dir: Path,
    tex_files: list[Path],
    cache: dict[Path, tuple[str, str]],
    title_hint: str | None = None,
) -> tuple[Path | None, list[Path], list[str]]:
    if not tex_files:
        return None, [], []
    diagnostics: list[str] = []
    probe = _Flattener(version_dir, tex_files, cache)
    reachable: dict[Path, set[Path]] = {}
    expanded: dict[Path, str] = {}
    for candidate in tex_files:
        flattener = _Flattener(version_dir, tex_files, cache)
        exp = flattener.expand(candidate, (candidate,), candidate.parent, True)
        reachable[candidate] = set(flattener.used) - {candidate}
        expanded[candidate] = exp
        if flattener.cyclic:
            for c in flattener.cyclic:
                diag = f"cyclic_include: {c}"
                if diag not in diagnostics:
                    diagnostics.append(diag)

    in_degree = {p: sum(1 for o, u in reachable.items() if o != p and p in u) for p in tex_files}

    def _rank_candidate(p: Path) -> tuple:
        stem = p.stem
        exp = expanded[p]
        direct = probe.load(p)
        has_begin = bool(_BEGIN_DOCUMENT_RE.search(exp))
        has_root = bool(_ROOT_RE.search(exp))
        body_len = len(_document_body(exp)) if has_begin else 0
        return (
            in_degree[p] == 0,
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

    def _group_distinct(candidates: list[Path]) -> list[Path]:
        grouped_reps: dict[tuple[str, tuple], Path] = {}
        for p in candidates:
            sig = (
                hashlib.sha256(expanded[p].encode()).hexdigest(),
                _bib_scope_signature(version_dir, expanded[p]),
            )
            if sig not in grouped_reps or _rank_candidate(p) > _rank_candidate(grouped_reps[sig]):
                grouped_reps[sig] = p
        return list(grouped_reps.values())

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
        distinct_candidates = _group_distinct(active)

        if len(distinct_candidates) > 1 and title_hint:
            wanted = _title_words(title_hint)
            if wanted:
                by_title = [
                    p for p in distinct_candidates
                    if (_declared_title(probe.load(p)) or _declared_title(expanded[p])) == wanted
                ]
                if len(by_title) == 1:
                    best = by_title[0]
                    diagnostics.append(f"root_selected_by_title: {best.name}")
                    return best, independent, diagnostics
                if len(by_title) > 1:
                    non_sec_title = [p for p in by_title if not _is_named_secondary(p, version_dir)]
                    if len(non_sec_title) == 1:
                        best = non_sec_title[0]
                        diagnostics.append(f"root_selected_by_name: {best.name}")
                        return best, independent, diagnostics
                    distinct_candidates = by_title
                    active = by_title

        best = max(active, key=_rank_candidate)
        if len(distinct_candidates) > 1:
            diagnostics.append(f"multiple_root_candidates: {', '.join(p.name for p in distinct_candidates)}")
        elif len(main_candidates) > 1 and len(non_secondary) == 1 and len(_group_distinct(main_candidates)) > 1:
            diagnostics.append(f"root_selected_by_name: {best.name}")
        return best, independent, diagnostics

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
        return best, independent, diagnostics

    # 3. Plain TeX fallback
    independent = [p for p in tex_files if in_degree[p] == 0] or tex_files
    best = max(independent, key=lambda p: (
        not _SECONDARY_NAME_RE.search(p.stem),
        bool(_MAIN_NAME_RE.search(p.stem)),
        p.parent == version_dir,
        bool(re.search(r"\\(?:bye|end)\b", expanded[p])),
        len(expanded[p]),
    ))
    return best, independent, diagnostics


def flatten(version_dir: str | Path, title_hint: str | None = None) -> GatherResult:
    """Gather the compilation path of ``version_dir`` into one string."""

    version_dir = Path(version_dir)
    tex_files = _list_tex_files(version_dir) if version_dir.is_dir() else []
    cache: dict[Path, tuple[str, str]] = {}
    root, candidates, root_diags = _choose_root(version_dir, tex_files, cache, title_hint=title_hint)
    if root is None:
        return GatherResult(None, [], [], "")

    flattener = _Flattener(version_dir, tex_files, cache)
    text = flattener.expand(root, (root,), root.parent, True)
    used = set(flattener.used)
    diags = list(root_diags)
    for w in flattener.warnings:
        if w not in diags:
            diags.append(w)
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
