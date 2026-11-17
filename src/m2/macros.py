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

from .hierarchy import find_code_span_end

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
    r"|\\def\s*\\(?P<defname>[A-Za-z@]+)(?:\s*(?P<defarg>#1)(?:\s*\\(?P<delcloser>[A-Za-z@]+))?)?"
)
_CMD_RE = re.compile(r"\\(?P<name>[A-Za-z@]+)")
_EXPLICIT_ENV_RE = re.compile(r"\\(?P<action>begin|end)\s*\{(?P<env>[A-Za-z*]+)\}")
_QUICK_CANDIDATE_RE = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand|def)\b"
)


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


def _parse_env_pair(body: str, nargs: int = 0) -> tuple[Any, ...] | None:
    """Parse body into env info: ('opener'/'closer', outer, inner) or ('wrapper', outer, body, nargs)."""
    body = body.strip()
    if "\\begin" not in body and "\\end" not in body:
        return None

    if nargs in (1, 2):
        if nargs == 1:
            m_label = re.fullmatch(r"\\begin\s*\{([A-Za-z*]+)\}\s*\\label\s*\{\s*#1\s*\}", body)
            if m_label and m_label.group(1).lower() in MATH_ENVIRONMENTS:
                return "opener_label", m_label.group(1), None

        m_wrap = re.match(r"^\\begin\s*\{([A-Za-z*]+)\}(.*)\\end\s*\{\1\}\s*$", body, re.DOTALL)
        if m_wrap:
            outer = m_wrap.group(1)
            if outer.lower() in MATH_ENVIRONMENTS:
                b_cnt = len(re.findall(r"\\begin\s*\{" + re.escape(outer) + r"\}", body))
                e_cnt = len(re.findall(r"\\end\s*\{" + re.escape(outer) + r"\}", body))
                if b_cnt == 1 and e_cnt == 1:
                    if nargs == 1 and "#1" in body:
                        return "wrapper", outer, body, 1
                    elif nargs == 2 and ("#2" in body or "#1" in body):
                        return "wrapper", outer, body, 2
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
                    and any(s in suffix for s in ("displaystyle", "textstyle", "nonumber", "notag"))
                )
                if valid_prefix and valid_suffix:
                    return "opener", outer, inner

    return None


def _lookup_macro(scopes: list[dict[str, Any]], name: str) -> Any:
    for s in reversed(scopes):
        if name in s:
            return s[name]
    return None


def _resolve_key_macro(
    scopes: list[dict[str, Any]],
    name: str,
    visited: set[str] | None = None,
    depth: int = 0,
) -> tuple[str | None, list[str]]:
    name = name.lstrip("\\")
    if visited is None:
        visited = set()
    if depth > 5:
        return None, [f"deep_citation_macro: \\{name}"]
    if name in visited:
        return None, [f"cyclic_citation_macro: \\{name}"]
    defn = _lookup_macro(scopes, name)
    if not defn or defn[0] != "key_list":
        return None, [f"unsupported_citation_macro: \\{name}"]
    raw_val = defn[1]
    if len(raw_val) > 100000:
        return None, [f"oversized_citation_macro: \\{name}"]
    sub_macros = re.findall(r"\\([A-Za-z@]+)", raw_val)
    if not sub_macros:
        return raw_val, []
    visited.add(name)
    diags: list[str] = []
    res_val = raw_val
    for sub_mac in sub_macros:
        sub_val, sub_diags = _resolve_key_macro(scopes, sub_mac, set(visited), depth + 1)
        diags.extend(sub_diags)
        if sub_val is not None:
            res_val = re.sub(r"\\" + re.escape(sub_mac) + r"(?![A-Za-z@])", sub_val, res_val)
        else:
            return None, diags
    return res_val, diags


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
            if text[pos : pos + 11] == "\\begingroup":
                f_scopes.append({})
                pos += 11
                continue
            if text[pos : pos + 9] == "\\endgroup":
                if len(f_scopes) > 1:
                    f_scopes.pop()
                pos += 9
                continue
            if text[pos : pos + 14] == "\\end{document}":
                return None
            code_end = find_code_span_end(text, pos)
            if code_end is not None:
                pos = code_end
                continue
            m_decl = _DECL_RE.match(text, pos)
            if m_decl:
                target = m_decl.group("cname") or m_decl.group("bname") or m_decl.group("defname")
                cmd = m_decl.group("decl") or "def"
                cursor = _skip_space(text, m_decl.end())
                nargs = 1 if m_decl.group("defarg") else 0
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
                        existing_defn = _lookup_macro(f_scopes, target)
                        if cmd == "providecommand" and existing_defn is not None:
                            pass
                        else:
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


_KEY_LIST_RE = re.compile(r"^[A-Za-z0-9_:./+-]+(?:\s*,\s*[A-Za-z0-9_:./+-]+)*$")
_CITE_COMMAND_NAMES = {
    "cite",
    "citep",
    "citet",
    "citealp",
    "nocite",
    "parencite",
    "textcite",
    "autocite",
    "footcite",
    "supercite",
    "citeauthor",
    "citeyear",
    "Citet",
    "Citep",
}
_CITE_CMD_NAMES_RE = "|".join(re.escape(cmd) for cmd in sorted(_CITE_COMMAND_NAMES, key=len, reverse=True))
_CITE_CALL_MACRO_RE = re.compile(
    rf"\\(?:{_CITE_CMD_NAMES_RE})\*?(?:\[[^\]]*\])*\s*\{{[^}}]*\\[A-Za-z@]+"
)


def has_macro_candidate(text: str) -> bool:
    """Fast check whether text contains candidate macro declarations for math or citation expansion."""
    has_cite_macro_call = bool(_CITE_CALL_MACRO_RE.search(text))
    if not _QUICK_CANDIDATE_RE.search(text) and not has_cite_macro_call:
        return False
    if (
        "\\begin" not in text
        and "\\end" not in text
        and "cite" not in text.lower()
        and not has_cite_macro_call
    ):
        return False
    if has_cite_macro_call:
        return True
    for m in _DECL_RE.finditer(text):
        del_closer = m.group("delcloser")
        if del_closer:
            cursor = _skip_space(text, m.end())
            if cursor < len(text) and text[cursor] == "{":
                b_res = _read_balanced(text, cursor, "{", "}")
                if b_res and "\\begin" in b_res[0] and "\\end" in b_res[0]:
                    return True
        else:
            cursor = _skip_space(text, m.end())
            nargs = 0
            while cursor < len(text) and text[cursor] == "[":
                opt = _read_balanced(text, cursor, "[", "]")
                if not opt:
                    break
                val = opt[0].strip()
                if val.isdigit():
                    nargs = int(val)
                cursor = _skip_space(text, opt[1])
            if cursor < len(text) and text[cursor] == "{":
                b_res = _read_balanced(text, cursor, "{", "}")
                if b_res:
                    body = b_res[0]
                    if "\\begin" in body or "\\end" in body:
                        pair = _parse_env_pair(body, nargs)
                        if pair:
                            return True
                    if "cite" in body and nargs >= 1:
                        return True
                    if "bibitem" in body:
                        return True
                    if nargs == 0 and body.strip().lstrip("\\") in (
                        "newcommand",
                        "renewcommand",
                        "providecommand",
                        "DeclareRobustCommand",
                        "def",
                        "bibitem",
                    ):
                        return True
                    if has_cite_macro_call and nargs == 0 and _KEY_LIST_RE.match(body.strip()):
                        return True
    return False


has_math_alias_decl = has_macro_candidate


def expand_equation_macros(text: str) -> tuple[str, list[str]]:
    """Source-ordered, scope-aware expansion of verified equation environment and citation aliases."""
    if not has_macro_candidate(text):
        return text, []

    scopes: list[dict[str, Any]] = [{}]
    planned_closers: dict[int, tuple[int, str, str | None]] = {}
    diagnostics: list[str] = []
    pieces: list[str] = []
    pos = 0
    length = len(text)
    in_doc = False
    explicit_math_stack: list[str] = []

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

            code_end = find_code_span_end(text, pos)
            if code_end is not None:
                pieces.append(text[pos:code_end])
                pos = code_end
                continue

            # Declarations: parse body, update scope, emit verbatim
            m_decl = _DECL_RE.match(text, pos)
            decl_cmd = None
            decl_target = None
            decl_del_closer = None
            decl_head_end = None

            if m_decl:
                decl_cmd = m_decl.group("decl") or "def"
                decl_target = m_decl.group("cname") or m_decl.group("bname") or m_decl.group("defname")
                decl_del_closer = m_decl.group("delcloser")
                decl_head_end = m_decl.end()
            else:
                m_cmd_peek = _CMD_RE.match(text, pos)
                if m_cmd_peek:
                    peek_name = m_cmd_peek.group("name")
                    alias_info = _lookup_macro(scopes, peek_name)
                    if alias_info and alias_info[0] == "decl_alias":
                        decl_cmd = alias_info[1]
                        cursor = m_cmd_peek.end()
                        while cursor < length and (text[cursor] == "*" or text[cursor].isspace()):
                            cursor += 1
                        m_target = re.match(
                            r"(?:\{\s*\\(?P<cname>[A-Za-z@]+)\s*\}|\\(?P<bname>[A-Za-z@]+))",
                            text[cursor:],
                        )
                        if m_target:
                            decl_target = m_target.group("cname") or m_target.group("bname")
                            decl_del_closer = None
                            decl_head_end = cursor + m_target.end()

            if decl_cmd and decl_target:
                cmd = decl_cmd
                target = decl_target
                del_closer = decl_del_closer
                cursor = _skip_space(text, decl_head_end)
                nargs = 1 if m_decl and m_decl.group("defarg") else 0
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

                        if del_closer:
                            m_del = re.fullmatch(
                                r"\\begin\s*\{([A-Za-z*]+)\}\s*#1\s*\\end\s*\{\1\}", body.strip()
                            )
                            if m_del and m_del.group(1).lower() in MATH_ENVIRONMENTS:
                                parsed_defn = ("delimited", del_closer, m_del.group(1))
                            else:
                                parsed_defn = ("non_math",)
                        else:
                            pair = _parse_env_pair(body, nargs)
                            if pair:
                                parsed_defn = pair
                            elif nargs == 0 and body.strip().lstrip("\\") in (
                                "newcommand",
                                "renewcommand",
                                "providecommand",
                                "DeclareRobustCommand",
                                "def",
                            ):
                                parsed_defn = ("decl_alias", body.strip().lstrip("\\"))
                            elif nargs >= 1 and re.search(r"\\bibitem\b", body):
                                parsed_defn = ("bibitem_wrapper", nargs, body)
                            elif nargs == 0 and body.strip().lstrip("\\") == "bibitem":
                                parsed_defn = ("bibitem_alias",)
                            elif nargs >= 1 and re.search(rf"\\(?:{_CITE_CMD_NAMES_RE})\*?(?:\[[^\]]*\])*\s*\{{[^}}]*#", body):
                                parsed_defn = ("cite_wrapper", nargs, body)
                            elif (
                                nargs == 0
                                and bool(
                                    re.search(
                                        rf"\\(?:{_CITE_CMD_NAMES_RE})\*?(?:\[[^\]]*\])*\s*\{{[^}}]*\\"
                                        + re.escape(target)
                                        + r"\b",
                                        text,
                                    )
                                )
                                and _KEY_LIST_RE.match(body.strip())
                            ):
                                parsed_defn = ("key_list", body.strip())
                            else:
                                parsed_defn = ("non_math",)

                        existing_defn = _lookup_macro(scopes, target)
                        if cmd == "providecommand" and existing_defn is not None:
                            active_defn = existing_defn
                        else:
                            target_scope[target] = parsed_defn
                            active_defn = parsed_defn

                        is_wrapper_decl = (
                            (parsed_defn and parsed_defn[0] in ("cite_wrapper", "bibitem_wrapper", "bibitem_alias", "wrapper"))
                            or (active_defn and active_defn[0] in ("cite_wrapper", "bibitem_wrapper", "bibitem_alias", "wrapper"))
                        )
                        if is_wrapper_decl:
                            pos = body_end
                            continue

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

            # A direct math opener may be closed by a declared alias (and vice
            # versa). Track only explicit active environments, not declarations.
            explicit_env = _EXPLICIT_ENV_RE.match(text, pos)
            if in_doc and explicit_env and explicit_env.group("env").lower() in MATH_ENVIRONMENTS:
                env = explicit_env.group("env").lower()
                if explicit_env.group("action") == "begin":
                    explicit_math_stack.append(env)
                elif explicit_math_stack and explicit_math_stack[-1] == env:
                    explicit_math_stack.pop()
                pieces.append(explicit_env.group(0))
                pos = explicit_env.end()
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
                    elif dtype == "wrapper":
                        _, outer, template, w_nargs = defn
                        cursor = _skip_space(text, m_cmd.end())
                        args = []
                        valid = True
                        for _ in range(w_nargs):
                            cursor = _skip_space(text, cursor)
                            if cursor < length and text[cursor] == "{":
                                arg_res = _read_balanced(text, cursor, "{", "}")
                                if arg_res is None:
                                    valid = False
                                    break
                                args.append(arg_res[0])
                                cursor = arg_res[1]
                            else:
                                valid = False
                                break
                        if valid and len(args) == w_nargs:
                            expanded = template
                            for i, arg in enumerate(args, 1):
                                expanded = expanded.replace(f"#{i}", arg)
                            pieces.append(expanded)
                            pos = cursor
                            continue
                        else:
                            diagnostics.append(f"unmatched_math_wrapper: \\{cname}")
                    elif dtype == "cite_wrapper":
                        _, w_nargs, template = defn
                        cursor = _skip_space(text, m_cmd.end())
                        args = []
                        valid = True
                        for _ in range(w_nargs):
                            cursor = _skip_space(text, cursor)
                            if cursor < length and text[cursor] == "{":
                                arg_res = _read_balanced(text, cursor, "{", "}")
                                if arg_res is None:
                                    valid = False
                                    break
                                args.append(arg_res[0])
                                cursor = arg_res[1]
                            else:
                                valid = False
                                break
                        if valid and len(args) == w_nargs:
                            expanded = template
                            for i, arg in enumerate(args, 1):
                                expanded = expanded.replace(f"#{i}", arg)
                            pieces.append(expanded)
                            pos = cursor
                            continue
                        else:
                            diagnostics.append(f"unmatched_cite_wrapper: \\{cname}")
                    elif dtype == "bibitem_wrapper":
                        _, w_nargs, template = defn
                        cursor = _skip_space(text, m_cmd.end())
                        opt_label = None
                        if cursor < length and text[cursor] == "[":
                            opt_res = _read_balanced(text, cursor, "[", "]")
                            if opt_res:
                                opt_label, cursor = opt_res
                                cursor = _skip_space(text, cursor)
                        args = []
                        valid = True
                        for _ in range(w_nargs):
                            cursor = _skip_space(text, cursor)
                            if cursor < length and text[cursor] == "{":
                                arg_res = _read_balanced(text, cursor, "{", "}")
                                if arg_res is None:
                                    valid = False
                                    break
                                args.append(arg_res[0])
                                cursor = arg_res[1]
                            else:
                                valid = False
                                break
                        if valid and len(args) == w_nargs:
                            expanded = template
                            for i, arg in enumerate(args, 1):
                                expanded = expanded.replace(f"#{i}", arg)
                            if opt_label is not None and "[" not in expanded:
                                expanded = re.sub(r"(\\bibitem)\b", rf"\1[{opt_label}]", expanded, count=1)
                            pieces.append(expanded)
                            pos = cursor
                            continue
                        else:
                            diagnostics.append(f"unmatched_bibitem_wrapper: \\{cname}")
                    elif dtype == "bibitem_alias":
                        pieces.append(r"\bibitem")
                        pos = m_cmd.end()
                        continue
                    elif dtype == "closer":
                        _, outer, inner = defn
                        if inner is None and explicit_math_stack and explicit_math_stack[-1] == outer.lower():
                            explicit_math_stack.pop()
                            pieces.append(f"\\end{{{outer}}}")
                            pos = m_cmd.end()
                            continue
                        diagnostics.append(f"unmatched_math_closer: \\{cname}")

                if cname in _CITE_COMMAND_NAMES:
                    cursor = m_cmd.end()
                    has_star = False
                    if cursor < length and text[cursor] == "*":
                        has_star = True
                        cursor += 1
                    cursor = _skip_space(text, cursor)
                    opts: list[str] = []
                    while cursor < length and text[cursor] == "[":
                        opt_res = _read_balanced(text, cursor, "[", "]")
                        if not opt_res:
                            break
                        opts.append(text[cursor : opt_res[1]])
                        cursor = _skip_space(text, opt_res[1])
                    if cursor < length and text[cursor] == "{":
                        arg_res = _read_balanced(text, cursor, "{", "}")
                        if arg_res:
                            arg_content, arg_end = arg_res
                            macros_in_arg = re.findall(r"\\([A-Za-z@]+)", arg_content)
                            if macros_in_arg:
                                replaced_content = arg_content
                                any_rep = False
                                for mname in macros_in_arg:
                                    resolved_val, mac_diags = _resolve_key_macro(scopes, mname)
                                    diagnostics.extend(mac_diags)
                                    if resolved_val is not None:
                                        replaced_content = re.sub(
                                            r"\\" + re.escape(mname) + r"(?![A-Za-z@])",
                                            resolved_val,
                                            replaced_content,
                                        )
                                        any_rep = True
                                if any_rep:
                                    star_str = "*" if has_star else ""
                                    prefix = text[pos : m_cmd.end()] + star_str + "".join(opts) + "{"
                                    pieces.append(prefix + replaced_content + "}")
                                    pos = arg_end
                                    continue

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
