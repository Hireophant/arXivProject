"""Pure ``str -> str`` text standardization used after the hierarchy is built.

``run_m2.py`` applies the functions to every node in the order
``rename_cites -> normalize_math -> clean``, so cleaned content is what the
store hashes for cross-version deduplication. ``split_sentences`` runs earlier,
inside ``hierarchy.build_tree``, on raw (uncleaned) LaTeX prose.

References used while writing this module:

* LaTeX math modes: L. Lamport, *LaTeX: A Document Preparation System*, 2nd ed.,
  sec. 3.3, and the ``amsmath`` user's guide (https://ctan.org/pkg/amsmath).
* natbib/biblatex citation commands: https://ctan.org/pkg/natbib and
  https://ctan.org/pkg/biblatex.
* Abbreviation-aware sentence splitting follows the idea of Punkt
  (T. Kiss and J. Strunk, Computational Linguistics 32(4), 2006), reduced to a
  fixed abbreviation list because the corpus is English scientific prose.
"""

from __future__ import annotations

import re
from functools import lru_cache

from .gather import strip_comments
from .hierarchy import find_code_span_end

# ---------------------------------------------------------------------------
# Sentence splitting
# ---------------------------------------------------------------------------

# Lower-case abbreviations (without the final period) that never end a sentence
# when followed by more text. "etc" is deliberately absent: it usually does.
ABBREVIATIONS = {
    "e.g", "i.e", "ie", "cf", "c.f", "vs", "viz", "resp", "approx", "w.r.t", "a.k.a",
    "et al", "al", "fig", "figs", "eq", "eqs", "eqn", "eqns", "sec", "secs", "sect",
    "tbl", "refs", "thm", "thms", "lem", "lems", "defn", "props", "algo", "appx",
    "chap", "eds", "dr", "mr", "mrs", "ms", "prof", "jr", "sr", "dept", "univ", "ibid",
    "jan", "feb", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
}
# Abbreviations that are also ordinary words ("a mobile app.", "the answer is no.")
# and are only treated as abbreviations before a number or a reference.
NUMBERED_ABBREVIATIONS = {
    "no", "nos", "p", "pp", "vol", "vols", "ch", "pt", "ex", "def", "rem", "prop",
    "cor", "ref", "tab", "alg", "app", "art", "obs", "ass", "conj", "claim", "step",
}

# Inline formatting whose argument is ordinary running text: a sentence may end
# inside it (``\textbf{Contributions.} We ...``).
TEXT_FORMAT_COMMANDS = {
    "emph", "textbf", "textit", "textsl", "textsc", "texttt", "textrm", "textsf",
    "textup", "textmd", "textnormal", "underline", "uline",
}
# Commands whose argument may contain a period that ends nothing in the prose,
# for example ``end of sentence.\footnote{Text. More text.} Next``.
TRAILING_COMMANDS = {
    "footnote", "footnotemark", "footnotetext", "label", "ref", "eqref", "cref", "Cref",
    "autoref", "url", "href", "thanks",
}
MATH_ENVIRONMENTS = {
    "math", "displaymath", "equation", "equation*", "align", "align*", "alignat",
    "alignat*", "flalign", "flalign*", "gather", "gather*", "multline", "multline*",
    "eqnarray", "eqnarray*",
}

_COMMAND_RE = re.compile(r"\\([A-Za-z@]+)\*?")
_ENV_NAME_RE = re.compile(r"\s*\{([^{}]+)\}")
_URL_RE = re.compile(r"(?:https?://|ftp://|www\.)[^\s{}]*[^\s{}.,;:!?)\]'\"]")
_TERMINATOR_RE = re.compile(r"[.!?]+")
_PARAGRAPH_BREAK_RE = re.compile(r"\n[ \t]*\n\s*")
_CLOSERS = "\"')]}’”"
_WHITESPACE_RE = re.compile(r"\s+")


def _is_escaped(text: str, pos: int) -> bool:
    """Return True if character at ``pos`` is preceded by an odd number of backslashes."""
    count = 0
    i = pos - 1
    while i >= 0 and text[i] == "\\":
        count += 1
        i -= 1
    return (count % 2) == 1


def _skip_balanced(text: str, start: int, opener: str, closer: str) -> int:
    """Return the index after the group opened at ``start`` (or ``len(text) + 1`` if unbalanced)."""

    if start >= len(text) or text[start] != opener or _is_escaped(text, start):
        return len(text) + 1

    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char == "\\":
            bs_start = index
            while index < len(text) and text[index] == "\\":
                index += 1
            bs_count = index - bs_start
            if bs_count % 2 == 1:
                # Odd number of backslashes escapes the following character (e.g. \{ or \})
                index += 1
                continue
        if index >= len(text):
            break
        char = text[index]
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return len(text) + 1


def _find_unescaped(text: str, needle: str, start: int) -> int:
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


def _protected_spans(text: str) -> tuple[bytearray, dict[int, int]]:
    """Mark characters where a sentence may not end.

    Returns a byte mask (1 = protected) and, for trailing commands such as
    ``\\footnote``, a map from the command start to the end of its arguments.
    """

    length = len(text)
    mask = bytearray(length)
    command_ends: dict[int, int] = {}

    def protect(start: int, end: int) -> None:
        end = min(end, length)
        mask[start:end] = b"\x01" * (end - start)

    for url in _URL_RE.finditer(text):
        protect(url.start(), url.end())

    index = 0
    while index < length:
        char = text[index]
        if char == "$":
            if text.startswith("$$", index):
                close = _find_unescaped(text, "$$", index + 2)
                end = length if close < 0 else close + 2
            else:
                close = _find_unescaped(text, "$", index + 1)
                end = length if close < 0 else close + 1
            protect(index, end)
            index = end
            continue
        if char != "\\" or index + 1 >= length:
            index += 1
            continue
        code_end = find_code_span_end(text, index)
        if code_end is not None:
            protect(index, code_end)
            index = code_end
            continue
        following = text[index + 1]
        if following in "([":
            close = _find_unescaped(text, "\\)" if following == "(" else "\\]", index + 2)
            end = length if close < 0 else close + 2
            protect(index, end)
            index = end
            continue
        command = _COMMAND_RE.match(text, index)
        if command is None:
            index += 2  # escaped character such as \. \% \$
            continue
        name = command.group(1)
        end = command.end()
        if name == "begin":
            environment = _ENV_NAME_RE.match(text, end)
            if environment and environment.group(1).strip() in MATH_ENVIRONMENTS:
                env = re.escape(environment.group(1).strip())
                close = re.compile(r"\\end\s*\{" + env + r"\}").search(text, environment.end())
                end = length if close is None else close.end()
                protect(index, end)
                index = end
                continue
            index = environment.end() if environment else end
            continue
        if name in TEXT_FORMAT_COMMANDS:
            index = end
            continue
        # Protect the command's own optional and mandatory arguments.
        cursor = end
        while cursor < length:
            probe = cursor
            while probe < length and text[probe] in " \t":
                probe += 1
            if probe < length and text[probe] == "[" and name not in {"item"}:
                cursor = _skip_balanced(text, probe, "[", "]")
            elif probe < length and text[probe] == "{":
                cursor = _skip_balanced(text, probe, "{", "}")
            else:
                break
        protect(index, cursor)
        if name in TRAILING_COMMANDS or "cite" in name.lower():
            command_ends[index] = cursor
        index = max(cursor, index + 1)
    return mask, command_ends


def _word_before(text: str, index: int) -> str:
    """Return the token ending at ``index`` (letters and inner periods)."""

    start = index
    while start > 0 and (text[start - 1].isalpha() or text[start - 1] == "."):
        start -= 1
    word = text[start:index].lower()
    # "et al." is written as two tokens.
    if word == "al" and text[max(0, start - 3) : start].lower().strip() == "et":
        return "et al"
    return word


def _is_boundary(text: str, mask: bytearray, command_ends: dict[int, int], match: re.Match[str]) -> int:
    """Return the cut position after the terminator ``match`` or -1."""

    start, end = match.start(), match.end()
    if mask[start]:
        return -1
    length = len(text)
    # Closing quotes, brackets and trailing \footnote{...}/\cite{...} commands
    # belong to the sentence that just ended.
    while end < length:
        if text[end] in _CLOSERS or text.startswith("''", end):
            end += 1
        elif end in command_ends:
            end = command_ends[end]
        else:
            break
    if end >= length:
        return length
    if not text[end].isspace():
        return -1
    following = end
    while following < length and text[following].isspace():
        following += 1
    if following >= length:
        return length
    nxt = text[following]
    if nxt.islower() or nxt in ",;:":
        return -1
    if text[start] == ".":
        word = _word_before(text, start)
        if word in ABBREVIATIONS:
            return -1
        if word in NUMBERED_ABBREVIATIONS and (nxt.isdigit() or nxt in "\\([~"):
            return -1
        # A single capital letter is an initial ("J. Smith") or an enumerator.
        if len(word) == 1 and text[start - 1].isupper():
            return -1
    return end


def split_sentences(text: str) -> list[str]:
    """Split LaTeX prose into sentences.

    No split happens inside math (``$..$``, ``\\(..\\)``, ``\\[..\\]``, math
    environments), inside command arguments such as ``\\cite{..}`` or
    ``\\footnote{..}``, inside URLs, after known abbreviations (``e.g.``,
    ``et al.``, ``Fig. 1``), after initials, or inside decimal numbers. A blank
    line (paragraph break) always ends a sentence.
    """

    if not text or not text.strip():
        return []
    mask, command_ends = _protected_spans(text)
    cuts = [0]
    for match in _TERMINATOR_RE.finditer(text):
        cut = _is_boundary(text, mask, command_ends, match)
        if cut > cuts[-1]:
            cuts.append(cut)
    for match in _PARAGRAPH_BREAK_RE.finditer(text):
        if not mask[match.start()]:
            cuts.append(match.start())
    cuts = sorted(set(cuts + [len(text)]))
    sentences: list[str] = []
    for begin, end in zip(cuts, cuts[1:]):
        sentence = _WHITESPACE_RE.sub(" ", text[begin:end]).strip()
        if sentence:
            sentences.append(sentence)
    return sentences


# ---------------------------------------------------------------------------
# Math normalization
# ---------------------------------------------------------------------------

BLOCK_MATH_ENVIRONMENTS = (
    "equation", "displaymath", "align", "alignat", "flalign", "gather", "multline", "eqnarray",
)
_BLOCK_ENV_RE = re.compile(
    r"\\begin\s*\{(?P<env>"
    + "|".join(BLOCK_MATH_ENVIRONMENTS)
    + r")\*?\}\s*(?P<body>.*?)\s*"
    r"\\end\s*\{(?P=env)\*?\}",
    re.DOTALL | re.IGNORECASE,
)
_ALIGNAT_COLS_RE = re.compile(r"^\s*\{\s*(\d+)\s*\}")
_INLINE_ENV_RE = re.compile(r"\\begin\s*\{math\}\s*(.*?)\s*\\end\s*\{math\}", re.DOTALL)
_BRACKET_DISPLAY_RE = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_DOUBLE_DOLLAR_RE = re.compile(r"(?<!\\)\$\$(.+?)(?<!\\)\$\$", re.DOTALL)
_EQUATION_PADDING_RE = re.compile(r"(\\begin\{equation\})\s+|\s+(\\end\{equation\})")
_INNER_MATH_STRUCTURE_RE = re.compile(
    r"\\begin\s*\{(?:aligned|alignedat|split|cases|array|matrix|pmatrix|bmatrix|"
    r"Bmatrix|vmatrix|Vmatrix|smallmatrix|gathered)\*?\}",
    re.IGNORECASE,
)
_UNESCAPED_ALIGNMENT_RE = re.compile(r"(?<!\\)&|(?<!\\)\\\\")


def _normalized_equation(body: str, wrapper: str | None = None, wrapper_arg: str = "") -> str:
    body = body.strip()
    if wrapper is None and _UNESCAPED_ALIGNMENT_RE.search(body) and not _INNER_MATH_STRUCTURE_RE.search(body):
        wrapper = "aligned"
    if wrapper:
        body = f"\\begin{{{wrapper}}}{wrapper_arg}{body}\\end{{{wrapper}}}"
    return f"\\begin{{equation}}{body}\\end{{equation}}"


def _replace_math_delimiters(text: str) -> str:
    """Convert ``\\(..\\)`` (non-empty) to ``$..$`` and unmatched ``\\[``/``\\]``."""
    output: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        backslash = text.find("\\", index)
        if backslash < 0:
            output.append(text[index:])
            break
        if backslash > index:
            output.append(text[index:backslash])
        if backslash + 1 >= length:
            output.append("\\")
            break
        nxt = text[backslash + 1]
        if nxt == "\\":
            # Keep ``\\`` intact so ``\\[2pt]`` or ``\\(`` is never misread.
            output.append("\\\\")
            index = backslash + 2
        elif nxt == "(":
            close = _find_unescaped(text, "\\)", backslash + 2)
            if close >= 0:
                body = text[backslash + 2 : close]
                if body.strip():
                    output.append(f"${body}$")
                else:
                    # Retain empty math delimiters to avoid turning them into $$.
                    output.append(text[backslash : close + 2])
                index = close + 2
            else:
                output.append("$")
                index = backslash + 2
        elif nxt == ")":
            output.append("$")
            index = backslash + 2
        elif nxt == "[":
            output.append("\\begin{equation}")
            index = backslash + 2
        elif nxt == "]":
            output.append("\\end{equation}")
            index = backslash + 2
        else:
            output.append(text[backslash : backslash + 2])
            index = backslash + 2
    return "".join(output)


def normalize_math(text: str) -> str:
    """Unify math delimiters.

    Inline math (``\\(..\\)``, ``\\begin{math}``) becomes ``$..$``. Display math
    (``$$..$$``, ``\\[..\\]``, ``equation*``, ``align(*)``, ``gather(*)``,
    ``multline(*)``, ``eqnarray(*)``, ``flalign(*)``, ``alignat(*)``,
    ``displaymath``) becomes ``\\begin{equation}..\\end{equation}``. Inner
    structures such as ``aligned``/``alignedat``/``split``/``cases`` are kept.
    Multi-line alignment markers are wrapped in ``aligned`` or ``gathered`` so
    the resulting ``equation`` environment remains valid LaTeX.
    """

    if "\\" not in text and "$" not in text:
        return text

    from .hierarchy import find_code_spans

    code_spans = find_code_spans(text)
    if code_spans:
        parts: list[str] = []
        last = 0
        for s, e in code_spans:
            if s > last:
                parts.append(normalize_math(text[last:s]))
            parts.append(text[s:e])
            last = e
        if last < len(text):
            parts.append(normalize_math(text[last:]))
        return "".join(parts)

    text = _INLINE_ENV_RE.sub(
        lambda match: f"${match.group(1)}$" if match.group(1).strip() else match.group(0),
        text,
    )

    def block_environment(match: re.Match[str]) -> str:
        environment = match.group("env").lower()
        body = match.group("body")
        if environment == "alignat":
            cols = _ALIGNAT_COLS_RE.match(body)
            arg = f"{{{cols.group(1)}}}" if cols else ""
            inner_body = body[cols.end() :].strip() if cols else body
            return _normalized_equation(inner_body, "alignedat", arg)
        if environment in {"align", "flalign", "eqnarray"}:
            return _normalized_equation(body, "aligned")
        if environment in {"gather", "multline"}:
            wrapper = "aligned" if re.search(r"(?<!\\)&", body) else "gathered"
            return _normalized_equation(body, wrapper)
        return _normalized_equation(body)

    text = _BLOCK_ENV_RE.sub(block_environment, text)
    text = _BRACKET_DISPLAY_RE.sub(
        lambda match: _normalized_equation(match.group(1)) if match.group(1).strip() else match.group(0),
        text,
    )
    text = _replace_math_delimiters(text)
    text = _DOUBLE_DOLLAR_RE.sub(
        lambda match: _normalized_equation(match.group(1)) if match.group(1).strip() else match.group(0),
        text,
    )
    return _EQUATION_PADDING_RE.sub(lambda match: match.group(1) or match.group(2), text)


# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------

# Commands without arguments that only change layout or font.
FORMATTING_SWITCHES = (
    "centering", "raggedright", "raggedleft", "noindent", "indent", "par", "newpage",
    "clearpage", "cleardoublepage", "pagebreak", "linebreak", "nolinebreak", "allowbreak",
    "hline", "toprule", "midrule", "bottomrule", "hfill", "vfill", "hfil", "vfil",
    "smallskip", "medskip", "bigskip", "FloatBarrier", "maketitle", "protect", "sloppy",
    "fussy", "selectfont", "normalsize", "small", "footnotesize", "scriptsize", "tiny",
    "large", "Large", "LARGE", "huge", "Huge", "bfseries", "itshape", "slshape",
    "scshape", "upshape", "mdseries", "rmfamily", "sffamily", "ttfamily", "normalfont",
    "em", "bf", "it", "rm", "sf", "tt", "sc", "sl", "nonumber", "notag", "xspace",
    "frenchspacing", "nopagebreak", "endgraf", "strut", "unskip", "ignorespaces",
    "tabularnewline", "relax",
)
# Commands removed together with their arguments: (name, optional args, mandatory args).
REMOVED_WITH_ARGUMENTS = (
    ("label", 0, 1), ("vspace", 0, 1), ("hspace", 0, 1), ("addvspace", 0, 1),
    ("nocite", 0, 1),
    ("setlength", 0, 2), ("addtolength", 0, 2), ("cmidrule", 1, 1),
    ("cline", 0, 1), ("specialrule", 0, 3), ("rowcolor", 1, 1), ("cellcolor", 1, 1),
    ("arrayrulecolor", 1, 1), ("captionsetup", 1, 1), ("fontsize", 0, 2),
    ("linespread", 0, 1), ("pagestyle", 0, 1), ("thispagestyle", 0, 1),
    ("enlargethispage", 0, 1), ("addlinespace", 1, 0), ("needspace", 0, 1),
    ("rule", 1, 2), ("color", 1, 1), ("definecolor", 0, 3), ("phantomsection", 0, 0),
    ("renewcommand", 0, 2), ("setcounter", 0, 2), ("addtocounter", 0, 2),
)
# Commands replaced by their last mandatory argument: (name, optional, mandatory).
UNWRAPPED_COMMANDS = (
    ("textbf", 0, 1), ("textit", 0, 1), ("emph", 0, 1), ("textsl", 0, 1),
    ("texttt", 0, 1), ("textrm", 0, 1), ("textsf", 0, 1), ("textsc", 0, 1),
    ("textup", 0, 1), ("textmd", 0, 1), ("textnormal", 0, 1), ("underline", 0, 1),
    ("uline", 0, 1), ("mbox", 0, 1), ("resizebox", 0, 3), ("scalebox", 1, 2),
    ("adjustbox", 0, 2), ("textcolor", 1, 2),
)
FLOAT_ENVIRONMENTS = (
    "figure", "table", "wrapfigure", "wraptable", "sidewaysfigure", "sidewaystable",
    "longtable", "subfigure", "subtable", "algorithm",
)

_SWITCH_RE = re.compile(
    r"\\(?:" + "|".join(sorted(FORMATTING_SWITCHES, key=len, reverse=True)) + r")\*?(?![A-Za-z@])"
)
_FLOAT_OPTIONS_RE = re.compile(
    r"(\\begin\s*\{(?:" + "|".join(FLOAT_ENVIRONMENTS) + r")\*?\})"
    r"(?:\s*\[[^\[\]]*\])?"
)
_WRAP_ARGUMENTS_RE = re.compile(
    r"(\\begin\s*\{(?:wrapfigure|wraptable)\})\s*\{[^{}]*\}\s*\{(?:[^{}]|\{[^{}]*\})*\}"
)
# ``{\bf Heading}``: a TeX group opened only to hold a font switch.
_SWITCH_GROUP_RE = re.compile(
    r"\{\s*\\(?:" + "|".join(sorted(FORMATTING_SWITCHES, key=len, reverse=True)) + r")\*?(?![A-Za-z@])\s*"
)
_COMMAND_BEFORE_RE = re.compile(r"\\([A-Za-z@]+)\*?\s*$")
_TRAILING_CONTROL_WORD_RE = re.compile(r"(?:^|[^\\])(?:\\\\)*\\[A-Za-z@]+$")
# Zero-argument math/symbol commands that do not take a trailing ``{...}`` argument,
# so ``\alpha{\bf x}`` unwraps as ``\alpha x`` rather than treating ``{\bf x}`` as an argument.
_NO_ARG_COMMANDS = frozenset({
    "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta", "theta", "vartheta",
    "iota", "kappa", "lambda", "mu", "nu", "xi", "pi", "varpi", "rho", "varrho", "sigma", "varsigma",
    "tau", "upsilon", "phi", "varphi", "chi", "psi", "omega",
    "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon", "Phi", "Psi", "Omega",
    "partial", "nabla", "infty", "forall", "exists", "neg", "pm", "mp", "times", "div", "cdot",
    "ast", "star", "circ", "bullet", "oplus", "otimes", "leq", "le", "geq", "ge", "neq", "ne",
    "approx", "equiv", "sim", "simeq", "cong", "propto", "subset", "supset", "subseteq", "supseteq",
    "in", "notin", "ni", "cup", "cap", "setminus", "to", "rightarrow", "leftarrow", "leftrightarrow",
    "Rightarrow", "Leftarrow", "Leftrightarrow", "mapsto", "ell", "hbar", "Re", "Im", "wp",
})
# ``~`` is a non-breaking space, except inside URLs (``\url{http://x.edu/~me}``).
_TILDE_RE = re.compile(r"\\(?:url|href)\s*\{[^{}]*\}|(?:https?|ftp)://[^\s{}]+|(?<!\\)~")
_SPACING_RE = re.compile(r"\\[@/](?![A-Za-z])")


def _emit_with_cmd_boundary(output: list[str], chunk: str) -> None:
    if not chunk:
        return
    if (chunk[0].isalpha() or chunk[0] == "@") and output:
        tail = (output[-2] if len(output) >= 2 and len(output[-1]) < 32 else "") + output[-1]
        if _TRAILING_CONTROL_WORD_RE.search(tail):
            output.append(" ")
    output.append(chunk)


def _parse_arguments(text: str, start: int, optional: int, mandatory: int) -> tuple[list[str], int] | None:
    """Read up to ``optional`` ``[..]`` and exactly ``mandatory`` ``{..}`` groups."""

    index = start
    for _ in range(optional):
        probe = index
        while probe < len(text) and text[probe].isspace():
            probe += 1
        if probe < len(text) and text[probe] == "[":
            index = _skip_balanced(text, probe, "[", "]")
    if optional and text.startswith("(", index):
        # \cmidrule(lr){2-3}: trimming specification in parentheses.
        close = text.find(")", index)
        index = index if close < 0 else close + 1
    arguments: list[str] = []
    for _ in range(mandatory):
        probe = index
        while probe < len(text) and text[probe].isspace():
            probe += 1
        if probe >= len(text) or text[probe] != "{":
            return None
        end = _skip_balanced(text, probe, "{", "}")
        arguments.append(text[probe + 1 : end - 1])
        index = end
    return arguments, index


@lru_cache(maxsize=None)
def _command_pattern(specs: tuple[tuple[str, int, int], ...]) -> re.Pattern[str]:
    names = sorted((name for name, _, _ in specs), key=len, reverse=True)
    return re.compile(r"\\(" + "|".join(names) + r")\*?(?![A-Za-z@])")


def _rewrite_commands(text: str, specs: tuple[tuple[str, int, int], ...], keep_last: bool) -> str:
    names = {name: (optional, mandatory) for name, optional, mandatory in specs}
    pattern = _command_pattern(specs)
    if not pattern.search(text):
        return text

    code_spans: list[tuple[int, int]] = []
    if "\\verb" in text or "\\lstinline" in text or "\\begin" in text:
        pos = 0
        length = len(text)
        while pos < length:
            idx = text.find("\\", pos)
            if idx < 0:
                break
            span_end = find_code_span_end(text, idx)
            if span_end is not None:
                code_spans.append((idx, span_end))
                pos = span_end
            else:
                pos = idx + 1

    output: list[str] = []
    position = 0
    code_idx = 0
    num_spans = len(code_spans)
    while True:
        match = pattern.search(text, position)
        if match is None:
            _emit_with_cmd_boundary(output, text[position:])
            return "".join(output)
        while code_idx < num_spans and code_spans[code_idx][1] <= match.start():
            code_idx += 1
        if code_idx < num_spans and code_spans[code_idx][0] <= match.start() < code_spans[code_idx][1]:
            c_start, c_end = code_spans[code_idx]
            _emit_with_cmd_boundary(output, text[position:c_end])
            position = c_end
            continue
        optional, mandatory = names[match.group(1)]
        parsed = _parse_arguments(text, match.end(), optional, mandatory)
        _emit_with_cmd_boundary(output, text[position : match.start()])
        if parsed is None:
            # Malformed use: keep it unchanged rather than guess.
            _emit_with_cmd_boundary(output, match.group(0))
            position = match.end()
            continue
        arguments, end = parsed
        if keep_last and arguments:
            # Unwrapped arguments may themselves contain removable commands.
            _emit_with_cmd_boundary(output, _rewrite_commands(arguments[-1], specs, keep_last))
        position = end


def _unwrap_switch_groups(text: str) -> str:
    """``{\\bf Title}. Text`` -> ``Title. Text``.

    Removing only the switch would leave ``{ Title}``. The braces are kept when
    they are an argument: after a command (``\\footnote{\\bf x}``), a ``]`` or
    ``}`` (optional/second argument), or ``_``/``^`` in math (``f_{\\rm sed}``).
    """

    match = _SWITCH_GROUP_RE.search(text)
    if match is None:
        return text
    output: list[str] = []
    position = 0
    while match is not None:
        start = match.start()
        if _is_escaped(text, start):
            _emit_with_cmd_boundary(output, text[position : match.end()])
            position = match.end()
            match = _SWITCH_GROUP_RE.search(text, position)
            continue
        before = text[:start].rstrip()
        end = _skip_balanced(text, start, "{", "}")
        cmd_before = _COMMAND_BEFORE_RE.search(text, max(0, start - 40), start)
        is_arg_cmd = cmd_before is not None and cmd_before.group(1) not in _NO_ARG_COMMANDS
        is_argument = (before and before[-1] in "_^]}") or is_arg_cmd
        is_valid_group = (
            start < end <= len(text)
            and text[end - 1] == "}"
            and not _is_escaped(text, end - 1)
        )
        if is_argument or not is_valid_group:
            _emit_with_cmd_boundary(output, text[position : match.end()])
            position = match.end()
        else:
            _emit_with_cmd_boundary(output, text[position:start])
            _emit_with_cmd_boundary(output, _unwrap_switch_groups(text[match.end() : end - 1]))
            position = end
        match = _SWITCH_GROUP_RE.search(text, position)
    _emit_with_cmd_boundary(output, text[position:])
    return "".join(output)


def clean(text: str) -> str:
    """Remove formatting that has no semantic meaning and normalize spacing.

    Examples: ``\\centering``, ``[htpb]`` after ``\\begin{figure}``, booktabs
    rules (``\\toprule``/``\\midrule``/``\\bottomrule``), ``\\vspace{..}``,
    ``\\label{..}``, font size and font switches, ``\\textbf{x} -> x``,
    ``\\resizebox{..}{..}{x} -> x``, ``~ -> space``. Line breaks ``\\\\`` and
    alignment ``&`` are kept because they carry table/equation structure.
    """

    if not text:
        return ""

    from .hierarchy import find_code_spans

    code_spans = find_code_spans(text)
    if code_spans:
        parts: list[str] = []
        last = 0
        for s, e in code_spans:
            if s > last:
                parts.append(clean(text[last:s]))
            parts.append(text[s:e])
            last = e
        if last < len(text):
            parts.append(clean(text[last:]))
        return " ".join(p for p in parts if p)

    if "%" in text:
        text = strip_comments(text)
    if "\\" in text:
        text = _FLOAT_OPTIONS_RE.sub(r"\1", text)
        text = _WRAP_ARGUMENTS_RE.sub(r"\1", text)
        text = _rewrite_commands(text, REMOVED_WITH_ARGUMENTS, keep_last=False)
        text = _rewrite_commands(text, UNWRAPPED_COMMANDS, keep_last=True)
        text = _unwrap_switch_groups(text)
        text = _SWITCH_RE.sub(" ", text)
        if "\\@" in text or "\\/" in text:
            def _strip_spacing(match: re.Match[str]) -> str:
                nxt = text[match.end() : match.end() + 1]
                if nxt and (nxt.isalpha() or nxt == "@") and _TRAILING_CONTROL_WORD_RE.search(text[: match.start()]):
                    return " "
                return ""
            text = _SPACING_RE.sub(_strip_spacing, text)
    if "~" in text:
        text = _TILDE_RE.sub(lambda match: " " if match.group(0) == "~" else match.group(0), text)
    return _WHITESPACE_RE.sub(" ", text).strip()


# ---------------------------------------------------------------------------
# Citation renaming
# ---------------------------------------------------------------------------

# Matches \cite, \citep, \citet, \citealp, \citeauthor, \citeyear, \Citet,
# \parencite, \textcite, \autocite, \footcite, \supercite, \nocite and the
# biblatex multi-cite forms (\cites, \parencites, ...).
_CITE_RE = re.compile(
    r"\\(?P<cmd>[A-Za-z]*[Cc]ite[A-Za-z]*)\*?(?![A-Za-z@])"
    r"(?P<opts>(?:\s*\[[^\[\]]*\])*)"
    r"(?P<groups>(?:\s*\{[^{}]*\})+)"
)
_CITE_GROUP_RE = re.compile(r"(\s*)\{([^{}]*)\}")
_NOCITE_RE = re.compile(r"\\nocite(?![A-Za-z@])\s*\{([^{}]*)\}")
_NOT_CITE_COMMANDS = {
    "citestyle",
    "citeindextrue",
    "citeindexfalse",
    "citetext",
    "bstctlcite",
    "setcitestyle",
    "defcitealias",
}
_DEFCITEALIAS_RE = re.compile(r"\\defcitealias\s*\{([^{}]+)\}\s*\{([^{}]+)\}")


def defcitealias_map(text: str) -> dict[str, str]:
    """Map display label -> citation key from \\defcitealias{key}{label}."""
    mapping: dict[str, str] = {}
    for m in _DEFCITEALIAS_RE.finditer(text):
        key = m.group(1).strip()
        label = m.group(2).strip()
        if key and label:
            mapping[label] = key
    return mapping


_CITE_EVENT_RE = re.compile(
    r"\\defcitealias\s*\{([^{}]+)\}\s*\{([^{}]+)\}"
    r"|\\(?P<cmd>[A-Za-z]*[Cc]ite[A-Za-z]*)\*?(?![A-Za-z@])(?P<opts>(?:\s*\[[^\[\]]*\])*)(?P<groups>(?:\s*\{[^{}]*\})+)"
    r"|(?P<open>\{)"
    r"|(?P<close>\})"
)


def cite_keys(text: str) -> list[str]:
    """Return every citation key used in ``text`` in order of appearance."""

    if not text or ("cite" not in text and "Cite" not in text):
        return []

    from .hierarchy import find_code_spans

    code_spans = find_code_spans(text)
    scopes: list[dict[str, str]] = [{}]
    keys: list[str] = []
    code_idx = 0
    num_spans = len(code_spans)

    for m in _CITE_EVENT_RE.finditer(text):
        m_start = m.start()
        while code_idx < num_spans and code_spans[code_idx][1] <= m_start:
            code_idx += 1
        if code_idx < num_spans and code_spans[code_idx][0] <= m_start < code_spans[code_idx][1]:
            continue
        if m.group("open"):
            scopes.append(dict(scopes[-1]))
        elif m.group("close"):
            if len(scopes) > 1:
                scopes.pop()
        elif m.group(1) and m.group(2):
            # \defcitealias{key}{label} defines label for key
            key = m.group(1).strip()
            label = m.group(2).strip()
            if key and label:
                scopes[-1][label] = key
        elif m.group("cmd"):
            cmd = m.group("cmd")
            if cmd.lower() in _NOT_CITE_COMMANDS:
                continue
            groups = _CITE_GROUP_RE.findall(m.group("groups"))
            if not cmd.lower().endswith("cites"):
                groups = groups[:1]
            for _, content in groups:
                for raw_key in content.split(","):
                    k = raw_key.strip()
                    if not k or k.startswith("#"):
                        continue
                    keys.append(k)
    return keys


def nocite_keys(text: str) -> list[str]:
    """Keys requested only for the bibliography, without a printed citation."""
    if "\\nocite" not in text:
        return []
    from .hierarchy import find_code_spans

    spans = find_code_spans(text)
    return [
        key.strip()
        for match in _NOCITE_RE.finditer(text)
        if not any(start <= match.start() < end for start, end in spans)
        for key in match.group(1).split(",")
        if key.strip() and key.strip() != "*"
    ]


def rename_cites(text: str, rename_map: dict[str, str]) -> str:
    """Rename keys inside citation commands according to ``rename_map``.

    ``\\cite{a, b,c}`` with ``{"a": "x", "c": "x"}`` becomes ``\\cite{x,b}``:
    keys are renamed, repeated keys are collapsed, and the separator spacing is
    normalized so cleanup-time deduplication is not affected by it.
    """

    if not text or ("cite" not in text and "Cite" not in text):
        return text

    rename_map = rename_map or {}

    from .hierarchy import find_code_spans

    code_spans = find_code_spans(text)

    def rename_group(content: str) -> str:
        seen: list[str] = []
        for key in content.split(","):
            key = key.strip()
            if not key:
                continue
            if rename_map:
                key = rename_map.get(key, key)
            if key not in seen:
                seen.append(key)
        return ",".join(seen)

    code_idx = 0
    num_spans = len(code_spans)

    def replace(match: re.Match[str]) -> str:
        nonlocal code_idx
        m_start = match.start()
        while code_idx < num_spans and code_spans[code_idx][1] <= m_start:
            code_idx += 1
        if code_idx < num_spans and code_spans[code_idx][0] <= m_start < code_spans[code_idx][1]:
            return match.group(0)

        command = match.group("cmd")
        if command.lower() in _NOT_CITE_COMMANDS:
            return match.group(0)
        groups = match.group("groups")
        if command.lower().endswith("cites"):
            renamed = _CITE_GROUP_RE.sub(lambda group: "{" + rename_group(group.group(2)) + "}", groups)
        else:
            # Only the first group holds keys for single-cite commands.
            first = _CITE_GROUP_RE.match(groups)
            renamed = "{" + rename_group(first.group(2)) + "}" + groups[first.end() :]
        prefix = match.group(0)[: match.start("groups") - match.start()]
        return prefix + renamed

    return _CITE_RE.sub(replace, text)
