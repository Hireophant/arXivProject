"""Discover and expand verified equation environment macro aliases before hierarchy building.

Authors frequently define shorthand macros for math environments, such as:
    \\newcommand{\\be}{\\begin{equation}}
    \\newcommand{\\ee}{\\end{equation}}
    \\newcommand{\\ba}{\\begin{eqnarray}}
    \\newcommand{\\ea}{\\end{eqnarray}}
    \\newcommand{\\bea}{\\begin{equation}\\begin{aligned}}
    \\newcommand{\\eea}{\\end{aligned}\\end{equation}}
    \\def\\al#1\\eal{\\begin{align}#1\\end{align}}

This module uses a source-ordered, scope-aware tokenizer to track active macro
definitions and expand verified math opener/closer pairs and delimited macros
into standard LaTeX block math environments before structural parsing and sentence
splitting.

Guarantees:
1. Macro declarations (\\newcommand, \\renewcommand, \\def, etc.) are never modified.
2. Macro redefinitions (e.g. \\renewcommand{\\be}{B}) deactivate previous math aliases in scope.
3. \\providecommand does not overwrite existing active definitions.
4. Definitions are strictly source-ordered and do not retroactively affect preceding text.
5. Macro scoping respects groups ({...}, \\begingroup...\\endgroup).
6. Comments and verbatim blocks are preserved without macro replacement.
7. Unmatched math openers/closers remain untouched and emit diagnostic warnings.
"""

from __future__ import annotations

import re
from typing import Any

MATH_ENVIRONMENTS = {
    "equation",
    "equation*",
    "align",
    "align*",
    "alignat",
    "alignat*",
    "gather",
    "gather*",
    "multline",
    "multline*",
    "eqnarray",
    "eqnarray*",
    "displaymath",
}

INNER_MATH_ENVIRONMENTS = {
    "aligned",
    "alignedat",
    "split",
    "cases",
    "gathered",
}

_DECL_RE = re.compile(
    r"\\(?P<decl>newcommand|renewcommand|providecommand|DeclareRobustCommand)\*?\s*"
    r"(?:\{\s*\\(?P<cname>[A-Za-z@]+)\s*\}|\\(?P<bname>[A-Za-z@]+))"
    r"|\\def\s*\\(?P<defname>[A-Za-z@]+)(?:#1\s*\\(?P<delcloser>[A-Za-z@]+))?"
)
_CMD_RE = re.compile(r"\\(?P<name>[A-Za-z@]+)")


def _read_balanced(text: str, start: int, opener: str, closer: str) -> tuple[str, int] | None:
    if start >= len(text) or text[start] != opener:
        return None
    depth = 1
    index = start + 1
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return text[start + 1 : index], index + 1
        index += 1
    return None


def _skip_space(text: str, index: int) -> int:
    while index < len(text) and text[index].isspace():
        index += 1
    return index


def _parse_env_pair(body: str, nargs: int = 0) -> tuple[str, str, str | None] | None:
    """Parse body into (kind, outer_env, inner_env). kind is 'opener', 'closer', or 'opener_label'."""
    body = body.strip()
    if "\\begin" not in body and "\\end" not in body:
        return None

    if nargs == 1:
        m_label = re.fullmatch(r"\\begin\s*\{([A-Za-z*]+)\}\s*\\label\s*\{\s*#1\s*\}", body)
        if m_label and m_label.group(1).lower() in MATH_ENVIRONMENTS:
            return "opener_label", m_label.group(1), None
        return None

    m = re.fullmatch(r"\\(begin|end)\s*\{([A-Za-z*]+)\}", body)
    if m:
        action = "opener" if m.group(1).lower() == "begin" else "closer"
        env = m.group(2)
        if env.lower() in MATH_ENVIRONMENTS:
            return action, env, None

    m_nested_begin = re.fullmatch(r"\\begin\s*\{([A-Za-z*]+)\}\s*\\begin\s*\{([A-Za-z*]+)\}", body)
    if m_nested_begin:
        outer, inner = m_nested_begin.group(1), m_nested_begin.group(2)
        if outer.lower() in MATH_ENVIRONMENTS and inner.lower() in INNER_MATH_ENVIRONMENTS:
            return "opener", outer, inner

    m_nested_end = re.fullmatch(r"\\end\s*\{([A-Za-z*]+)\}\s*\\end\s*\{([A-Za-z*]+)\}", body)
    if m_nested_end:
        inner, outer = m_nested_end.group(1), m_nested_end.group(2)
        if outer.lower() in MATH_ENVIRONMENTS and inner.lower() in INNER_MATH_ENVIRONMENTS:
            return "closer", outer, inner

    # Opener with prefix formatting (e.g. \arraycolsep=1.5pt\begin{eqnarray})
    # or suffix displaystyle (e.g. \begin{eqnarray}\displaystyle)
    if "\\begin" in body:
        m_flex = re.match(
            r"^\s*(?P<prefix>.*?)\\begin\s*\{(?P<outer>[A-Za-z*]+)\}(?:\s*\\begin\s*\{(?P<inner>[A-Za-z*]+)\})?(?P<suffix>.*)$",
            body,
            re.DOTALL,
        )
        if m_flex:
            prefix = m_flex.group("prefix").strip()
            outer = m_flex.group("outer")
            inner = m_flex.group("inner")
            suffix = m_flex.group("suffix").strip()
            if outer.lower() in MATH_ENVIRONMENTS:
                valid_prefix = not prefix or bool(
                    re.fullmatch(r"(?:\\[a-zA-Z]+(?:=[0-9.]+[a-zA-Z]*|\{[^{}]*\})?\s*)+", prefix)
                )
                valid_suffix = not suffix or (
                    bool(re.fullmatch(r"(?:\\[a-zA-Z]+\s*)+", suffix))
                    and any(s in suffix for s in ("displaystyle", "textstyle"))
                )
                if valid_prefix and valid_suffix:
                    return "opener", outer, inner

    return None


def _lookup_macro(scopes: list[dict[str, Any]], name: str) -> Any:
    for s in reversed(scopes):
        if name in s:
            return s[name]
    return None


def _find_matching_closer(
    text: str,
    start: int,
    scopes: list[dict[str, Any]],
    outer: str,
    inner: str | None,
) -> tuple[int, int, str] | None:
    """Scan forward from start to find matching math closer without intervening conflicting opener."""
    pos = start
    length = len(text)
    f_scopes = [dict(s) for s in scopes]
    while pos < length:
        char = text[pos]
        if char == "%":
            nl = text.find("\n", pos)
            pos = length if nl == -1 else nl + 1
            continue
        if char == "{":
            f_scopes.append({})
            pos += 1
            continue
        if char == "}":
            if len(f_scopes) > 1:
                f_scopes.pop()
            pos += 1
            continue
        if char == "\\":
            if text[pos : pos + 14] == "\\end{document}":
                return None
            if text[pos : pos + 6] == "\\begin" and re.match(
                r"\\begin\{(?:verbatim\*?|lstlisting)\}", text[pos:]
            ):
                m_v = re.match(
                    r"\\begin\{(?P<env>verbatim\*?|lstlisting)\}.*?\\end\{(?P=env)\}",
                    text[pos:],
                    re.DOTALL,
                )
                if m_v:
                    pos += len(m_v.group(0))
                    continue
            m_decl = _DECL_RE.match(text, pos)
            if m_decl:
                target = m_decl.group("cname") or m_decl.group("bname") or m_decl.group("defname")
                cursor = _skip_space(text, m_decl.end())
                nargs = 0
                while cursor < length and text[cursor] == "[":
                    opt = _read_balanced(text, cursor, "[", "]")
                    if not opt:
                        break
                    val = opt[0].strip()
                    if val.isdigit():
                        nargs = int(val)
                    cursor = _skip_space(text, opt[1])
                if cursor < length and text[cursor] == "{":
                    b_res = _read_balanced(text, cursor, "{", "}")
                    if b_res:
                        body, body_end = b_res
                        pair = _parse_env_pair(body, nargs)
                        if pair:
                            f_scopes[-1][target] = pair
                        else:
                            f_scopes[-1][target] = ("non_math",)
                        pos = body_end
                        continue
            m = _CMD_RE.match(text, pos)
            if m:
                cname = m.group("name")
                defn = _lookup_macro(f_scopes, cname)
                if defn:
                    dtype = defn[0]
                    if (
                        dtype in ("opener", "opener_label")
                        and defn[1].lower() == outer.lower()
                        and (defn[2] or "").lower() == (inner or "").lower()
                    ):
                        # Another opener of the same type encountered before closing
                        return None
                    if (
                        dtype == "closer"
                        and defn[1].lower() == outer.lower()
                        and (defn[2] or "").lower() == (inner or "").lower()
                    ):
                        return pos, m.end(), cname
                pos = m.end()
                continue
        pos += 1
    return None


def expand_equation_macros(text: str) -> tuple[str, list[str]]:
    """Source-ordered, scope-aware expansion of verified equation environment aliases."""
    scopes: list[dict[str, Any]] = [{}]
    planned_closers: dict[int, tuple[int, str, str | None]] = {}
    diagnostics: list[str] = []
    pieces: list[str] = []
    pos = 0
    length = len(text)
    in_doc = False

    while pos < length:
        # Check if current pos is an already planned closer matching an earlier opener
        if pos in planned_closers:
            c_end, outer, inner = planned_closers[pos]
            if inner:
                pieces.append(f"\\end{{{inner}}}\\end{{{outer}}}")
            else:
                pieces.append(f"\\end{{{outer}}}")
            pos = c_end
            continue

        char = text[pos]

        # 1. Comments: emit untouched
        if char == "%":
            nl = text.find("\n", pos)
            end = length if nl == -1 else nl + 1
            pieces.append(text[pos:end])
            pos = end
            continue

        # 2. LaTeX Backslash commands & declarations
        if char == "\\":
            if text[pos : pos + 16] == "\\begin{document}":
                in_doc = True
                pieces.append("\\begin{document}")
                pos += 16
                continue

            if text[pos : pos + 5] == "\\verb":
                m_verb = re.match(r"\\verb\*?([^a-zA-Z\s])(?:.*?)\1", text[pos:])
                if m_verb:
                    pieces.append(m_verb.group(0))
                    pos += len(m_verb.group(0))
                    continue

            if text[pos : pos + 6] == "\\begin" and re.match(
                r"\\begin\{(?:verbatim\*?|lstlisting)\}", text[pos:]
            ):
                m_v = re.match(
                    r"\\begin\{(?P<env>verbatim\*?|lstlisting)\}.*?\\end\{(?P=env)\}",
                    text[pos:],
                    re.DOTALL,
                )
                if m_v:
                    pieces.append(m_v.group(0))
                    pos += len(m_v.group(0))
                    continue

            # Declarations: parse body, update scope, emit verbatim
            m_decl = _DECL_RE.match(text, pos)
            if m_decl:
                cmd = m_decl.group("decl") or "def"
                target = m_decl.group("cname") or m_decl.group("bname") or m_decl.group("defname")
                del_closer = m_decl.group("delcloser")
                cursor = _skip_space(text, m_decl.end())
                nargs = 0
                while cursor < length and text[cursor] == "[":
                    opt = _read_balanced(text, cursor, "[", "]")
                    if not opt:
                        break
                    val = opt[0].strip()
                    if val.isdigit():
                        nargs = int(val)
                    cursor = _skip_space(text, opt[1])
                if cursor < length and text[cursor] == "{":
                    b_res = _read_balanced(text, cursor, "{", "}")
                    if b_res:
                        body, body_end = b_res
                        decl_text = text[pos:body_end]
                        target_scope = scopes[-1]

                        if cmd == "providecommand" and _lookup_macro(scopes, target) is not None:
                            # Do not overwrite existing definition
                            pass
                        elif del_closer:
                            m_del = re.fullmatch(
                                r"\\begin\s*\{([A-Za-z*]+)\}\s*#1\s*\\end\s*\{\1\}", body.strip()
                            )
                            if m_del and m_del.group(1).lower() in MATH_ENVIRONMENTS:
                                target_scope[target] = ("delimited", del_closer, m_del.group(1))
                            else:
                                target_scope[target] = ("non_math",)
                        else:
                            pair = _parse_env_pair(body, nargs)
                            if pair:
                                target_scope[target] = pair
                            else:
                                target_scope[target] = ("non_math",)

                        pieces.append(decl_text)
                        pos = body_end
                        continue

            if text[pos : pos + 11] == "\\begingroup":
                scopes.append({})
                pieces.append("\\begingroup")
                pos += 11
                continue
            if text[pos : pos + 9] == "\\endgroup":
                if len(scopes) > 1:
                    scopes.pop()
                pieces.append("\\endgroup")
                pos += 9
                continue

            # Command call
            m_cmd = _CMD_RE.match(text, pos)
            if m_cmd:
                cname = m_cmd.group("name")
                defn = _lookup_macro(scopes, cname)
                if defn:
                    dtype = defn[0]
                    if dtype == "delimited":
                        _, del_closer, env = defn
                        pat = re.compile(r"\\" + re.escape(del_closer) + r"(?![A-Za-z@])")
                        m_c = pat.search(text, m_cmd.end())
                        if m_c:
                            body = text[m_cmd.end() : m_c.start()]
                            pieces.append(f"\\begin{{{env}}}\n{body}\n\\end{{{env}}}")
                            pos = m_c.end()
                            continue
                        else:
                            diagnostics.append(f"unmatched_delimited_macro: \\{cname}")
                    elif dtype == "opener":
                        _, outer, inner = defn
                        closer_info = _find_matching_closer(text, m_cmd.end(), scopes, outer, inner)
                        if closer_info:
                            c_start, c_end, _ = closer_info
                            planned_closers[c_start] = (c_end, outer, inner)
                            if inner:
                                pieces.append(f"\\begin{{{outer}}}\\begin{{{inner}}}")
                            else:
                                pieces.append(f"\\begin{{{outer}}}")
                            pos = m_cmd.end()
                            continue
                        else:
                            diagnostics.append(f"unmatched_math_opener: \\{cname}")
                    elif dtype == "opener_label":
                        _, outer, inner = defn
                        cursor = _skip_space(text, m_cmd.end())
                        if cursor < length and text[cursor] == "{":
                            arg_res = _read_balanced(text, cursor, "{", "}")
                            if arg_res:
                                label_val, arg_end = arg_res
                                closer_info = _find_matching_closer(text, arg_end, scopes, outer, inner)
                                if closer_info:
                                    c_start, c_end, _ = closer_info
                                    planned_closers[c_start] = (c_end, outer, inner)
                                    pieces.append(f"\\begin{{{outer}}}\\label{{{label_val}}}")
                                    pos = arg_end
                                    continue
                                else:
                                    diagnostics.append(f"unmatched_math_opener: \\{cname}")
                    elif dtype == "closer":
                        diagnostics.append(f"unmatched_math_closer: \\{cname}")

                pieces.append(m_cmd.group(0))
                pos = m_cmd.end()
                continue

        # 3. Scope delimiters: groups (both preamble and inside document)
        if char == "{":
            scopes.append({})
            pieces.append("{")
            pos += 1
            continue
        if char == "}":
            if len(scopes) > 1:
                scopes.pop()
            pieces.append("}")
            pos += 1
            continue

        pieces.append(char)
        pos += 1

    return "".join(pieces), diagnostics


def discover_equation_aliases(
    text: str,
) -> tuple[dict[str, str], dict[str, tuple[str, str]], list[tuple[int, int]], list[str]]:
    """Legacy helper for backward compatibility."""
    _, diags = expand_equation_macros(text)
    return {}, {}, [], diags
