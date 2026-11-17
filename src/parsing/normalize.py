"""Semantic cleanup, version-specific citations and D3 component content (Danh / DA1).

Uses a protected-context scanner and indexed iterative postorder; raw trees are never
mutated. Unsupported/uncovered content is retained with error diagnostics. C3 identity
belongs to reference_dedup; this module only consumes its version-specific key map.
"""
from __future__ import annotations

import re
from collections import defaultdict
from copy import deepcopy
from dataclasses import replace
from typing import Iterator

from .contracts import Diagnostic
from .contracts import ParseConfig, RawNode, UnifiedBibliography, VersionTree
from .khang_lex import _layout_list_options, _argument_space, scan, group_end, FLOAT_ENVS, LITERAL_ENVS
from .khang_macros import Declarations
from .list_semantics import counter_actions
from .latex_semantics import SYMBOLS, arguments, ACRONYM_DEFS, expand_acronyms, TRANSPARENT_ENVS, BOX_ENVS, box_header, expand_package_overrides, expand_unit_aliases, ENV_ARGUMENTS, CITATION_SINGLE, CITATION_MULTI, multi_citation_spans, math_layout_end, macro_arguments, literal_roman, static_layout_end

_CITES = frozenset(('cite', 'citep', 'citet', 'citealt', 'citealp', 'citeauthor',
                    'citeyear', 'citeyearpar', 'Citep', 'Citet', 'Cite', 'nocite',
                    'autocite', 'parencite', 'textcite', 'footcite', 'smartcite',
                    'citetalias', 'citepalias', 'citenum', 'citeonline', 'onlinecite'))
_CITES = _CITES | CITATION_SINGLE | CITATION_MULTI
_WRAPPERS = frozenset(('textbf', 'textit', 'emph', 'textrm', 'textsf', 'texttt',
                       'textnormal', 'textup', 'textsl', 'underline', 'mbox', 'abstract','centerline','footnote','footnotetext'))
_HEADING_WRAPPERS = frozenset(('part','chapter','section','subsection','subsubsection','paragraph','subparagraph'))
_WRAPPERS = _WRAPPERS | _HEADING_WRAPPERS
_COMMAND = re.compile(r'\\([A-Za-z@]+|[^A-Za-z])')
_BEGIN = re.compile(r'\\begin\s*\{\s*([^{}]+?)\s*\}')
_END = re.compile(r'\\end\s*\{\s*([^{}]+?)\s*\}')
_LIST_WRAPPER = re.compile(r'\\(?:begin|end)\{(?:itemize\*?|description|enumerate\*?|compactitem|compactenum|inparaenum|inparaitem)\}|\\item\b')
_MATH_ENVS = {'equation', 'equation*', 'displaymath', 'align', 'align*',
              'gather', 'gather*', 'eqnarray', 'eqnarray*', 'multline', 'multline*',
              'alignat', 'alignat*', 'flalign', 'flalign*', 'numcases', 'subnumcases', 'subcases'}
_TRANSPARENT_WRAP = re.compile(r'\\(?:begin|end)\{(?:center|flushleft|flushright|sloppypar|minipage)\}|\\(?:centering|raggedright|raggedleft)\b')


def _balanced(text: str, start: int, opener: str = '{', closer: str = '}') -> int:
    """Return exclusive end, respecting nested braces, escapes and comments."""
    if start >= len(text) or text[start] != opener:
        raise ValueError(f'Expected {opener} at {start}')
    end,valid=group_end(text,start,opener,closer)
    if not valid:raise ValueError(f'Unclosed {opener} at {start}')
    return end


def _skip_space(text: str, i: int) -> int:
    return _argument_space(text,i)


def _protected_end(text: str, i: int) -> int | None:
    """Comments, literal environments, verb, URL arguments (math is scanned separately)."""
    if text[i] == '%':
        end = text.find('\n', i)
        return len(text) if end < 0 else end + 1
    if text[i] != '\\': return None
    match = _COMMAND.match(text, i)
    if not match: return None
    name, end = match.group(1), match.end()
    if name == 'verb':
        if end < len(text) and text[end] == '*': end += 1
        if end >= len(text): raise ValueError('Unclosed verb')
        stop = text.find(text[end], end + 1)
        if stop < 0: raise ValueError('Unclosed verb')
        return stop + 1
    env = _BEGIN.match(text, i)
    if env and env.group(1) in LITERAL_ENVS:
        closing = '\\end{' + env.group(1) + '}'
        stop = text.find(closing, env.end())
        if stop < 0: raise ValueError('Unclosed literal environment')
        return stop + len(closing)
    if name in ('url', 'path', 'nolinkurl', 'href'):
        start = _skip_space(text, end)
        if start < len(text) and text[start] == '{':
            stop, valid = group_end(text,start,comments=False)
            if not valid: raise ValueError('Unclosed URL argument')
            return stop
    return None


def _citation_spans(text: str) -> Iterator[tuple[int, int, list[str]]]:
    """Yield key-group ranges only; consumers share the same context-aware scanner."""
    i = 0
    while i < len(text):
        protected = _protected_end(text, i)
        if protected is not None:
            i = protected
            continue
        match = _COMMAND.match(text, i)
        if not match:
            i += 1
            continue
        name, i = match.group(1), match.end()
        if name in CITATION_MULTI:
            groups,end=multi_citation_spans(text,match.start())
            for a,b in groups:yield a-1,b+1,[key.strip() for key in text[a:b].split(',')]
            i=end;continue
        if name not in _CITES: continue
        if i < len(text) and text[i] == '*': i += 1
        i = _skip_space(text, i)
        while i < len(text) and text[i] == '[':
            i = _skip_space(text, _balanced(text, i, '[', ']'))
        if i >= len(text) or text[i] != '{': raise ValueError('Citation missing key group')
        end = _balanced(text, i)
        keys = [key.strip() for key in text[i+1:end-1].split(',')]
        yield i, end, keys
        i = end


def _math_end(text: str, i: int, closing: str) -> int:
    cursor = i
    while cursor < len(text):
        if text.startswith(closing, cursor): return cursor
        if text[cursor] == '\\': cursor += 2
        elif text[cursor] == '%':
            end = text.find('\n', cursor)
            cursor = len(text) if end < 0 else end + 1
        else: cursor += 1
    raise ValueError('Unclosed math delimiter')


def _environment_end(text: str, start: int, name: str) -> int:
    depth,i = 1,start
    while i < len(text):
        end = _protected_end(text,i)
        if end is not None: i = end;continue
        begin = _BEGIN.match(text,i)
        closing = _END.match(text,i)
        if begin and begin.group(1) == name:
            depth += 1;i = begin.end();continue
        if closing and closing.group(1) == name:
            depth -= 1
            if depth == 0: return i
            i = closing.end();continue
        command = _COMMAND.match(text,i)
        i = command.end() if command else i+1
    raise ValueError('Unclosed math environment')


def _math_atom(text: str, command: re.Match[str], context: Declarations | None,
               seen: frozenset[str]) -> tuple[str, int] | None:
    """Expand only substitutions that preserve the surrounding TeX argument shape."""
    name = command[1]
    if (context is None or name in seen or name not in context.bodies
            or any(binding[2]==name for binding in context.bindings) or not context.inline(name)):
        return None
    values, end, _ = macro_arguments(text, command.start(), name, context)
    template = context.bodies[name]
    if any(number not in values for number in re.findall(r'#([1-9])',template)):
        return None
    body = re.sub(r'#([1-9])', lambda m:values[m[1]], template).strip()
    # A single token or an already braced group can replace a control sequence
    # even in an unbraced argument. Adding new braces would change semantics.
    atom = re.fullmatch(r'\\(?:[A-Za-z@]+|[^A-Za-z@])|[^\s\\%${}&#_^]', body)
    braced = body.startswith('{') and group_end(body,0)==(len(body),True)
    if not (atom or braced) or re.search(r'(?<!\\)\$|\\[\[(]',body):
        return None
    rendered = _math_body(body, context, seen | {name})
    if re.search(r'\\[A-Za-z@]+$',rendered) and re.match(r'[A-Za-z@]',text[end:]):
        rendered += ' '
    return rendered, end


def _math_body(text: str, context: Declarations | None = None, seen: frozenset[str] = frozenset()) -> str:
    # TeX comments consume the newline; remove them before trimming so the
    # emitted closing delimiter cannot accidentally become part of a comment.
    parts,i = [],0
    while i < len(text):
        end = _protected_end(text,i)
        if end is not None:
            if text[i] != '%': parts.append(text[i:end])
            i = end;continue
        command = _COMMAND.match(text,i)
        if command:
            if command[1]=='uppercase' and _intrinsic_roman(context):
                roman=literal_roman(text,i)
                if roman:
                    rendered,i=roman
                    parts.append(rendered)
                    continue
            replacement = _math_atom(text, command, context, seen)
            if replacement:
                rendered, i = replacement
                parts.append(rendered)
            else:
                parts.append(command.group());i = command.end()
        else: parts.append(text[i]);i += 1
    return ''.join(parts).strip()


def _intrinsic_roman(context: Declarations | None) -> bool:
    return context is None or not ({'uppercase','expandafter','romannumeral'} & (context.bodies.keys() | context.opaque_macros))


def _case_rows(text: str, context: Declarations | None) -> str:
    """Convert cases-package LR explanations into text cells and retain row breaks."""
    start = _skip_space(text, 0)
    if start >= len(text) or text[start] != '{':
        raise ValueError('Numbered cases requires a braced left-hand side')
    end = _balanced(text, start)
    lhs = _math_body(text[start+1:end-1], context)
    body = text[end:]
    result = []
    row_start = 0
    separator = None

    def row(stop: int) -> str:
        if separator is None:
            return _math_body(body[row_start:stop], context)
        formula = _math_body(body[row_start:separator], context)
        explanation = _clean(body[separator+1:stop], math_context=context)
        return formula + r'&\text{' + explanation + '}'

    for token in scan(body):
        if token.start < row_start:
            continue
        if token.malformed or token.kind=='block':
            raise ValueError('Malformed cell in numbered cases')
        if token.kind=='command' and token.name in ('label','tag','nonumber','notag'):
            raise ValueError('Explicit row numbering in cases needs source context')
        if token.kind=='text':
            for match in re.finditer('&', body[token.start:token.end]):
                if separator is not None:
                    raise ValueError('Numbered cases accepts at most two columns')
                separator = token.start+match.start()
        if token.kind=='command' and token.name=='\\':
            result.append(row(token.start))
            stop = token.end
            optional = _skip_space(body, stop)
            if optional < len(body) and body[optional]=='[':
                stop = _balanced(body,optional,'[',']')
            result.append(body[token.start:stop])
            row_start, separator = stop, None
    if body[row_start:].strip():
        result.append(row(len(body)))
    return lhs + r'\begin{cases}' + ''.join(result) + r'\end{cases}'


def _clean(text: str, *, table: bool = False, trim: bool = True,
           math_context: Declarations | None = None) -> str:
    """Normalize prose fragments without rewriting whitespace inside protected fragments."""
    out: list[str] = []
    i = 0
    table_depth=0
    while i < len(text):
        end = _protected_end(text, i)
        if end is not None:
            if text[i] != '%': out.append(text[i:end])
            i = end
            continue
        if text[i].isspace():
            if not out or not out[-1].endswith(' '): out.append(' ')
            i += 1
            continue
        drawing = _BEGIN.match(text,i)
        if drawing and drawing.group(1) == 'math':
            end = _environment_end(text, drawing.end(), 'math')
            out.append('$' + _math_body(text[drawing.end():end], math_context) + '$')
            i = _END.match(text,end).end()
            continue
        if drawing and (drawing.group(1) in ('tikzpicture','tikzcd') or
                        math_context is not None and drawing.group(1) in math_context.floats):
            # Drawing programs may bind names such as \color as loop variables.
            # Preserve the program instead of treating those tokens as prose.
            end=_environment_end(text,drawing.end(),drawing.group(1))
            end=_END.match(text,end).end()
            out.append(text[i:end]);i=end;continue
        delimiter = next((x for x in ('$$', '\\[', '\\(', '$') if text.startswith(x, i)), None)
        if delimiter:
            closing = {'$$':'$$', '\\[':'\\]', '\\(':'\\)', '$':'$'}[delimiter]
            end = _math_end(text, i + len(delimiter), closing)
            body = _math_body(text[i+len(delimiter):end], math_context)
            out.append('$'+body+'$' if delimiter in ('$', '\\(') else '\\begin{equation}'+body+'\\end{equation}')
            i = end + len(closing)
            continue
        match = _COMMAND.match(text, i)
        if not match:
            out.append(text[i]); i += 1
            continue
        name = match.group(1)
        if name=='uppercase' and _intrinsic_roman(math_context):
            roman=literal_roman(text,i)
            if roman:
                rendered,i=roman
                out.append(rendered)
                continue
        if math_context is None or (name not in math_context.bodies and name not in math_context.opaque_macros):
            layout_end=static_layout_end(text,i,name)
            if layout_end is not None:
                i=layout_end
                continue
        opening_table=_BEGIN.match(text,i);closing_table=_END.match(text,i)
        tables=('table','table*','tabular','tabular*','tabularx','tabulary','longtable',
                'longtblr','tblr','deluxetable','deluxetable*','sidewaystable')
        if opening_table and opening_table.group(1) in tables:table_depth+=1
        if closing_table and closing_table.group(1) in tables:table_depth=max(0,table_depth-1)
        if name.isspace():
            out.append(' '); i=match.end(); continue
        if name == 'par':
            out.append(' '); i=match.end(); continue
        layout_end=math_layout_end(text,i)
        if layout_end is not None:i=layout_end;continue
        start = _skip_space(text, match.end())
        if name == 'ensuremath' and start < len(text) and text[start]=='{':
            end = _balanced(text,start)
            out.append('$' + _math_body(text[start+1:end-1],math_context) + '$')
            i = end
            continue
        if name in ('bfseries','itshape','scshape','rmfamily','sffamily','ttfamily','normalfont','noindent',
                    'sf','tt','sc','sl','em','bf','it','rm','small','large','Large','LARGE','huge','Huge',
                    'tiny','scriptsize','footnotesize','normalsize','selectfont'):
            i=match.end();continue
        if name=='xspace':out.append(' ');i=match.end();continue
        if name in ('color','fontsize','scalefont'):
            _,i=arguments(text,i,name);continue
        if name in ACRONYM_DEFS and name != 'DeclareAcronym':
            spans,end=arguments(text,i,name)
            values=[text[a:b] for a,b in spans]
            short,long=(values[1],values[2]) if name=='newacronym' else (values[0],values[1])
            between=_skip_space(text,spans[0][1]+1)
            if name!='newacronym' and between<len(text) and text[between]=='[':
                stop=_balanced(text,between,'[',']');short=text[between+1:stop-1]
            out.append(_clean(short,math_context=math_context)+': '+_clean(long,math_context=math_context)+'; ');i=end;continue
        if name in ('begingroup','endgroup'):
            i=match.end();continue
        if name in SYMBOLS:
            out.append(SYMBOLS[name]);i=match.end();continue
        if name in ('IEEEPARstart','texorpdfstring','textcolor'):
            spans,end=arguments(text,i,name)
            chosen=spans if name=='IEEEPARstart' else spans[:1] if name=='texorpdfstring' else spans[1:]
            out.append(''.join(_clean(text[a:b],trim=False,math_context=math_context) for a,b in chosen));i=end;continue
        if name in ('SI','si','SIrange'):
            canonical={'SI':'qty','si':'unit','SIrange':'qtyrange'}[name]
            out.append('\\'+canonical);i=match.end();continue
        if name in ('scalebox','resizebox','rotatebox','raisebox','parbox'):
            spans,end=arguments(text,i,name)
            out.append(_clean(text[slice(*spans[-1])],table=table,trim=False,math_context=math_context));i=end;continue
        if name == 'item' and start < len(text) and text[start] == '[':
            end = _balanced(text,start,'[',']')
            out.append('\\item {'+_clean(text[start+1:end-1],table=table,math_context=math_context)+'} ')
            i = end
            continue
        if name == 'item':
            out.append('\\item '); i=match.end(); continue
        if name in _WRAPPERS and start < len(text) and text[start] == '{':
            end = _balanced(text, start)
            fragment = _clean(text[start+1:end-1], table=table, trim=False, math_context=math_context)
            if name in _HEADING_WRAPPERS: fragment=' '+fragment+' '
            if out and out[-1].endswith(' '): fragment = fragment.lstrip(' ')
            if fragment: out.append(fragment)
            i = end
            continue
        if name == 'centering' or ((table or table_depth) and name in ('midrule', 'toprule', 'bottomrule', 'hline')):
            i = match.end()
            if (table or table_depth) and name != 'centering' and start < len(text) and text[start] == '[':
                i = _balanced(text,start,'[',']')
            continue
        env = _BEGIN.match(text, i)
        if env and env.group(1)=='minipage':
            i=env.end();p=_skip_space(text,i)
            for _ in range(3):
                if p<len(text) and text[p]=='[':
                    i=_balanced(text,p,'[',']');p=_skip_space(text,i)
                else:break
            if p<len(text) and text[p]=='{':i=_balanced(text,p)
            out.append(' ');continue
        if env and env.group(1) in TRANSPARENT_ENVS | {'quote','quotation','center','flushleft','flushright'}:
            if env.group(1) in BOX_ENVS:
                end,title,known=box_header(text,env.end())
                if known:
                    out.append(' ')
                    if title:out.append(_clean(text[slice(*title)],math_context=math_context)+' ')
                    i=end;continue
            else:
                i=env.end()
                if env.group(1)=='acronym':
                    start=_skip_space(text,i)
                    if start<len(text) and text[start]=='[':i=_balanced(text,start,'[',']')
                for _ in range(ENV_ARGUMENTS.get(env.group(1),0)):
                    start=_skip_space(text,i);i=_balanced(text,start)
                continue
        closing_env=_END.match(text,i)
        if closing_env and closing_env.group(1) in TRANSPARENT_ENVS | {'quote','quotation','center','flushleft','flushright'}:
            if closing_env.group(1) in BOX_ENVS:out.append(' ')
            i=closing_env.end();continue
        if env and env.group(1) in ('itemize','description','enumerate','compactitem','compactenum','enumerate*','itemize*','inparaenum','inparaitem'):
            out.append(env.group());i=env.end()
            start=_skip_space(text,i)
            if start<len(text) and text[start]=='[':
                end=_balanced(text,start,'[',']')
                if _layout_list_options(text[start+1:end-1]): i=end
            continue
        if env and env.group(1) in _MATH_ENVS:
            name = env.group(1)
            closing = '\\end{' + name + '}'
            end = _environment_end(text,env.end(),name)
            raw_body = text[env.end():end]
            base = name.rstrip('*')
            body = (_case_rows(raw_body, math_context) if base in ('numcases','subnumcases')
                    else _math_body(raw_body, math_context))
            inner = {'align':'aligned', 'eqnarray':'aligned', 'gather':'gathered', 'alignat':'alignedat', 'flalign':'aligned'}.get(base)
            if inner: body = '\\begin{'+inner+'}'+body+'\\end{'+inner+'}'
            # multline keeps its explicit rows in gathered form, never flattens to a single row.
            if base == 'multline': body = '\\begin{gathered}'+body+'\\end{gathered}'
            out.append('\\begin{equation}'+body+'\\end{equation}')
            i = _END.match(text,end).end()
            continue
        if env and env.group(1).rstrip('*') in ('figure', 'table'):
            out.append(env.group()); i = env.end()
            start = _skip_space(text, i)
            if start < len(text) and text[start] == '[': i = _balanced(text, start, '[', ']')
            continue
        out.append(match.group()); i = match.end()
    result = ''.join(out)
    return result.strip() if trim else result


def _content_tokens(text: str) -> list[tuple[str,object]]:
    # Comparison only. Ignore prose grouping/list wrappers, but preserve math and
    # literal bytes: x^{ab} must never compare equal to x^ab at the coverage gate.
    result,prose = [],[]
    i = 0
    label_ends=set()
    def protected(fragment: str) -> None:
        if prose:
            normalized = re.findall(r'\\[A-Za-z@]+|\\.|[^\W_]+|[^\w\s]', ''.join(prose))
            if normalized: result.append(('prose',normalized))
            prose.clear()
        result.append(('protected',fragment))
    while i < len(text):
        if i in label_ends:
            prose.append(' ');i+=1;continue
        end = _protected_end(text,i)
        if end is not None:
            protected(text[i:end]);i = end;continue
        delimiter = next((d for d in ('$$','\\[','\\(','$') if text.startswith(d,i)),None)
        if delimiter:
            closing = {'$$':'$$','\\[':'\\]','\\(':'\\)','$':'$'}[delimiter]
            end = _math_end(text,i+len(delimiter),closing)+len(closing)
            protected(text[i:end]);i = end;continue
        env = _BEGIN.match(text,i)
        if env and env.group(1) in _MATH_ENVS | FLOAT_ENVS:
            closing = '\\end{'+env.group(1)+'}'
            end = _environment_end(text,env.end(),env.group(1))
            end = _END.match(text,end).end();protected(text[i:end]);i = end;continue
        # Environment scaffolding is not manuscript prose. Unknown environment
        # semantics remain an error in hierarchy; arguments are never erased here.
        closing = _END.match(text,i)
        if env or closing:
            prose.append(' ');i=(env or closing).end();continue
        tw = _TRANSPARENT_WRAP.match(text,i)
        if tw:
            prose.append(' ')
            i = tw.end();continue
        wrapper = _LIST_WRAPPER.match(text,i)
        if wrapper:
            # List boundaries separate fragments even without source whitespace:
            # \end{itemize}After. must not compare as Inner.After.
            prose.append(' ')
            i = wrapper.end()
            if wrapper.group()=='\\item':
                p=_skip_space(text,i)
                if p<len(text) and text[p]=='[':
                    end=_balanced(text,p,'[',']')
                    label_ends.add(end-1);i=p+1
            if wrapper.group().startswith('\\begin'):
                p = _skip_space(text, i)
                if p < len(text) and text[p] == '[':
                    opt_end = _balanced(text, p, '[', ']')
                    if _layout_list_options(text[p+1:opt_end-1]):
                        i = opt_end
            continue
        match = _COMMAND.match(text,i)
        if match and match[1]=='setcounter':
            try:spans,end=arguments(text,i,'setcounter',arity=2)
            except ValueError:pass
            else:
                if re.fullmatch(r'enum(?:i|ii|iii|iv)',text[slice(*spans[0])].strip()) and re.fullmatch(r'[+-]?\d+',text[slice(*spans[1])].strip()):
                    prose.append(' ');i=end;continue
        if match:
            prose.append(match.group());i = match.end();continue
        if text[i] not in '{}': prose.append(text[i])
        i += 1
    if prose:
        normalized = re.findall(r'\\[A-Za-z@]+|\\.|[^\W_]+|[^\w\s]', ''.join(prose))
        if normalized: result.append(('prose',normalized))
    return result


def _unsupported_cites(text: str) -> list[str]:
    names,i = [],0
    while i < len(text):
        end = _protected_end(text,i)
        if end is not None: i = end;continue
        match = _COMMAND.match(text,i)
        if match:
            name = match.group(1)
            if re.search(r'(?:^|auto|paren|text|foot|smart|online|no|super)cite', name.lower()) and name not in _CITES and 'compsoc' not in name.lower(): names.append(name)
            i = match.end()
        else: i += 1
    return names


def _lower_citation_keys(key_map: dict[tuple[int,str],str]) -> dict[tuple[int,str],str]:
    candidates: dict[tuple[int, str], set[str]] = defaultdict(set)
    for (version,key), target in key_map.items():
        candidates[version,key.casefold()].add(target)
    return {pair:next(iter(targets)) for pair,targets in candidates.items() if len(targets)==1}


def rewrite_citations(text: str, *, version: int, bibliography: UnifiedBibliography,
                      lower_map: dict[tuple[int,str],str] | None = None) -> str:
    """Chỉ đổi keys trong citation commands được hỗ trợ bằng key_map theo version.
    Scan balanced braces và optional args; hỗ trợ cite/citep/citet cùng star/multi-key có test.
    Không thay key xuất hiện trong prose, URL, verbatim hoặc comment; giữ optional args và thứ tự keys.
    Không map được thì giữ nguyên key; normalize_tree phát CITATION_UNRESOLVED có vị trí.
    Không tự gộp entry; chỉ dùng UnifiedBibliography của Nguyên.
    """
    parts, cursor = [], 0
    if lower_map is None:
        lower_map = _lower_citation_keys(bibliography.key_map)

    for start, end, keys in _citation_spans(text):
        parts.extend((text[cursor:start], '{'+','.join(
            bibliography.key_map.get((version, key),
                lower_map.get((version, key.casefold()), key)) for key in keys)+'}'))
        cursor = end
    parts.append(text[cursor:])
    return ''.join(parts)


def normalize_leaf(node: RawNode, *, version: int, bibliography: UnifiedBibliography, config: ParseConfig,
                   math_context: Declarations | None = None,
                   lower_map: dict[tuple[int,str],str] | None = None) -> RawNode:
    """Trả COPY không mutate node/source input. Rewrite cites rồi cleanup theo kind.
    Bỏ wrapper formatting nhưng giữ text; bỏ centering/placement/midrule đúng ngữ cảnh.
    Inline math -> $...$; block -> equation wrapper thống nhất, align giữ hàng và alignment semantics.
    Không dùng replace toàn văn làm hỏng math/escape/verbatim/table cells.
    Giữ source_spans/position/kind/heading_level/subtype. Heading cleanup title không ghép body.
    Cleanup idempotent; helper nhận raw node để rewrite một lần. Dùng normalize_tree khi gọi lặp:
    normalized_with phân biệt canonical keys với raw keys có thể trùng tên nhưng chỉ tài liệu khác.
    Không thể suy trạng thái raw/canonical chỉ từ một chuỗi không có provenance marker.
    """
    text = rewrite_citations(node.content, version=version, bibliography=bibliography, lower_map=lower_map)
    return replace(node, content=_clean(text, table=node.subtype == 'table', math_context=math_context),
                   source_spans=deepcopy(node.source_spans))


def _canonical_listings(text: str, context: Declarations) -> str:
    if not context.listings:
        return text
    from .listing_semantics import render
    parts = []
    cursor = 0
    for token in scan(text,literal_envs=context.listings):
        if token.kind!='literal' or token.name not in context.listings:
            continue
        opening = _BEGIN.match(text,token.start)
        if token.malformed or opening is None:
            raise ValueError('Unclosed source-declared literal listing')
        parts.append(text[cursor:token.start])
        parts.append(render(text,opening,token.end,context.listings[token.name]))
        cursor = token.end
    parts.append(text[cursor:])
    return ''.join(parts)


def _expand_math_aliases(text: str, context: Declarations, depth: int = 0, origin: int = 0) -> str:
    """Expand only math aliases proved by gathered preamble declarations.

    Literal/URL/command argument tokens remain opaque. This is not general TeX
    expansion: unsafe/body-local definitions stay unsupported in hierarchy.
    """
    if depth >= 32: raise ValueError('Math alias expansion cycle/depth exceeded')
    parts=[];cursor=0
    for token in scan(text,arities=context.arities,optional_names=context.defaults):
        if context.plain_family=='harvmac' and token.kind in ('inline','block'):
            from .plain_tex import replace_labels
            expanded=replace_labels(text[token.start:token.end],context.at(origin+token.start))
            parts.extend((text[cursor:token.start],expanded));cursor=token.end;continue
        if token.kind!='command' or (token.name not in context.math_aliases and token.name not in context.math_wrappers): continue
        kind,environment=context.math_aliases.get(token.name,('wrapper','equation'))
        body=context.bodies.get(token.name)
        if body is None:
            # Exact delimited display macros: the opener/terminator are tokens,
            # not executable commands with arguments of their own.
            expanded='\\'+kind+'{'+environment+'}'
        else:
            if '##' in body: raise ValueError('Unsupported literal parameter in math alias')
            arguments,end,_=macro_arguments(text,token.start,token.name,context)
            body=re.sub(r'#([1-9])',lambda match:arguments.get(match[1],match[0]),body)
            if context.plain_family=='harvmac':
                from .plain_tex import replace_labels,aligned_rows
                body=aligned_rows(replace_labels(body,context.at(origin+token.start)))
            expanded=_expand_math_aliases(body,context,depth+1,origin+token.start)+text[end:token.end]
        parts.extend((text[cursor:token.start],expanded));cursor=token.end
    parts.append(text[cursor:])
    return ''.join(parts)


def rebuild_component_content(nodes: list[RawNode]) -> list[RawNode]:
    """Bottom-up theo occurrence tree, không theo thứ tự list tùy ý; trả copies.
    D3: paragraph nối sentences bằng space, block/list bằng newline; item nối paragraphs bằng blank line;
    itemize wrapper chuẩn và mỗi item một dòng; heading chỉ title; document nhãn Version N root đã đặt.
    Order lấy position theo parent_local_id; list lồng giữ wrapper; không join mọi children bằng space.
    Không gộp container rỗng có body bị thiếu; cấu trúc không hợp lệ -> ValueError để normalize_tree diagnostic.
    Cây fixture có container raw content đầy đủ để kiểm không mất text ngoài child coverage.
    """
    copied = [replace(node, source_spans=deepcopy(node.source_spans)) for node in nodes]
    index = {n.local_id:n for n in copied}
    if len(index) != len(copied): raise ValueError('Duplicate local IDs')
    children: dict[str | None, list[RawNode]] = defaultdict(list)
    for node in copied:
        if node.parent_local_id is not None and node.parent_local_id not in index: raise ValueError('Orphan node')
        children[node.parent_local_id].append(node)
    if copied and len(children[None]) != 1: raise ValueError('Expected one occurrence root')
    for siblings in children.values():
        siblings.sort(key=lambda n:n.position)
        if len({n.position for n in siblings}) != len(siblings): raise ValueError('Duplicate sibling position')
    # Iterative postorder also detects disconnected cycles and handles deep lists.
    rendered_headings: dict[str,str] = {}
    visited: set[str] = set()
    stack = [(children[None][0], False)] if copied else []
    while stack:
        node, exiting = stack.pop()
        if not exiting:
            if node.local_id in visited: raise ValueError('Cycle')
            visited.add(node.local_id)
            stack.append((node, True))
            stack.extend((child, False) for child in reversed(children.get(node.local_id, [])))
            continue
        fragments = children.get(node.local_id, [])
        if node.kind=='heading':
            rendered_headings[node.local_id]='\n'.join([node.content,*[
                rendered_headings.get(c.local_id,c.content) for c in fragments]])
            continue
        if node.kind not in ('paragraph', 'item', 'itemize') or not fragments: continue
        if node.kind == 'itemize':
            if any(c.kind != 'item' for c in fragments): raise ValueError('Non-item in itemize')
            wrapper = 'enumerate' if node.subtype in ('enumerate','compactenum','enumerate*','inparaenum') else 'itemize'
            options = ''
            opening = _BEGIN.match(node.content)
            if opening:
                start = _skip_space(node.content, opening.end())
                if start < len(node.content) and node.content[start] == '[':
                    end = _balanced(node.content, start, '[', ']')
                    if not _layout_list_options(node.content[start+1:end-1]):options = node.content[start:end]
            actions=defaultdict(list)
            for before,name,value,_,_ in counter_actions(node.content):
                actions[before].append('\\setcounter{'+name+'}{'+str(value)+'}')
            lines=[f'\\begin{{{wrapper}}}'+options]
            for offset,child in enumerate(fragments):
                lines.extend(actions.get(offset,()))
                lines.append('\\item {'+child.content+'}')
            lines.extend(actions.get(len(fragments),()))
            lines.append(f'\\end{{{wrapper}}}')
            content='\n'.join(lines)
        else:
            parts = []
            for offset, child in enumerate(fragments):
                if offset:
                    previous = fragments[offset-1]
                    separator = ' ' if previous.kind == child.kind == 'sentence' else '\n'
                    if node.kind == 'item' and previous.kind == child.kind == 'paragraph': separator = '\n\n'
                    parts.append(separator)
                parts.append(rendered_headings.get(child.local_id,child.content))
            content = ''.join(parts)
        if node.content and node.content != content and _content_tokens(node.content) != _content_tokens(content):
            raise ValueError(f'Uncovered or inconsistent component body: {node.local_id}')
        node.content = content
    if len(visited) != len(copied): raise ValueError('Unreachable nodes or cycle')
    return copied


def normalize_tree(tree: VersionTree, bibliography: UnifiedBibliography, config: ParseConfig, *,
                   macro_context: Declarations | None = None) -> VersionTree:
    """API chính; không gọi hierarchy/bibliography. Nhận fixtures raw tree/unified bib.
    Kiểm arxiv_id, rewrite/cleanup leaves và headings, rebuild containers bottom-up.
    Giữ diagnostics gốc và bổ sung cite unresolved/unsupported; bibliography errors propagate theo affected_versions.
    Empty/blocked/failed vẫn giữ version và state; không sinh fake root.
    Set normalized_with=config.normalization_version, cây raw không bị mutate.
    Status chưa là kết luận cuối; validation.finalize_publication xử lý sau assemble.
    Test S4/S7/S11: hai sentences chỉ khác cite key sau rewrite phải có cùng normalized content.
    Optional macro_context comes from the same version's gathered preamble; it
    allows declared math aliases without guessing delimiters or changing wire schemas.
    """
    if tree.arxiv_id != bibliography.arxiv_id: raise ValueError('Publication identity mismatch')
    if tree.normalized_with is not None and tree.normalized_with != config.normalization_version:
        raise ValueError('Normalization revision changed; rebuild from the raw occurrence tree')
    # A canonical key can also be an unrelated old key in this version. The
    # existing tree provenance marker, rather than string heuristics, prevents
    # applying that raw-key rewrite to an already normalized tree a second time.
    rewrite_bibliography = replace(bibliography,key_map={}) if tree.normalized_with is not None else bibliography
    diagnostics = deepcopy(tree.diagnostics)
    diagnostic_keys = {issue.identity() for issue in diagnostics}

    def append_diagnostic(issue: Diagnostic) -> None:
        key = issue.identity()
        if key not in diagnostic_keys:
            diagnostic_keys.add(key)
            diagnostics.append(issue)

    for diagnostic in bibliography.diagnostics:
        if diagnostic.version == tree.version or tree.version in diagnostic.affected_versions or (
                diagnostic.version is None and not diagnostic.affected_versions):
            if diagnostic.identity() not in diagnostic_keys:
                append_diagnostic(deepcopy(diagnostic))
    nodes = []
    canonical = {entry.citation_key for entry in bibliography.entries}
    key_map_lower = _lower_citation_keys(rewrite_bibliography.key_map)
    expansion_failed = False
    for node in tree.nodes:
        def report(code: str, message: str) -> None:
            span = node.source_spans[0] if node.source_spans else None
            issue = Diagnostic(code=code, severity='error', message=message, arxiv_id=tree.arxiv_id,
                               version=tree.version, path=span.path if span else None, offset=span.start if span else None)
            append_diagnostic(issue)
        try:
            expanded = replace(node,content=_expand_math_aliases(_canonical_listings(node.content,macro_context),macro_context,origin=min((s.flat_start for s in node.source_spans if s.flat_start is not None),default=0))) if macro_context else node
            if macro_context and macro_context.environment_headers:
                from .environment_semantics import expand_headers
                expanded=replace(expanded,content=expand_headers(expanded.content,macro_context,node.source_spans))
            if macro_context and node.kind!='block_formula':
                expanded=replace(expanded,content=expand_package_overrides(expanded.content,macro_context,source_spans=node.source_spans))
                expanded=replace(expanded,content=expand_unit_aliases(expanded.content,macro_context))
                expanded=replace(expanded,content=expand_acronyms(expanded.content,macro_context,node.source_spans))
            cleaned = normalize_leaf(expanded, version=tree.version, bibliography=rewrite_bibliography, config=config,
                                     math_context=macro_context if tree.normalized_with is None else None,
                                     lower_map=key_map_lower)
            if node.kind=='block_formula' and node.subtype in _MATH_ENVS and not cleaned.content.startswith('\\begin{equation}'):
                report('UNSUPPORTED_CONTENT','Math alias requires matching gathered declaration context')
            if node.kind == 'document': cleaned.content = f'Version {tree.version} root'
            for _, _, keys in _citation_spans(expanded.content):
                for key in keys:
                    if key == '*': continue
                    resolved = (key in canonical if tree.normalized_with is not None else
                                (tree.version, key) in rewrite_bibliography.key_map
                                or (tree.version, key.casefold()) in key_map_lower)
                    if not resolved:
                        report('CITATION_UNRESOLVED', f'Unresolved citation {key!r} in {node.local_id}')
            # Unsupported cite families are preserved and explicitly need review.
            if _unsupported_cites(expanded.content): report('UNSUPPORTED_CONTENT', 'Unsupported citation command')
            nodes.append(cleaned)
        except ValueError as exc:
            report('UNSUPPORTED_CONTENT', str(exc))
            expansion_failed = True
            nodes.append(deepcopy(node))
    if expansion_failed:
        # A container and its children must use the same transformation policy.
        # Keep the original semantic errors, but roll back package expansions
        # for this version so a failed call cannot create artificial D3 loss.
        try:
            nodes=[normalize_leaf(node,version=tree.version,bibliography=rewrite_bibliography,config=config,
                                  lower_map=key_map_lower)
                   for node in tree.nodes]
        except ValueError:
            nodes=deepcopy(tree.nodes)
        for node in nodes:
            if node.kind=='document':node.content=f'Version {tree.version} root'
    # Pure macros may render no text (e.g. an empty revision marker). Remove
    # proven empty leaves and then empty containers, rather than storing empty
    # elements. Source and diagnostics remain available; nonempty children stay.
    removed=set()
    siblings=defaultdict(list)
    for n in nodes:siblings[n.parent_local_id].append(n)
    for group in siblings.values():group.sort(key=lambda n:n.position)
    for n in nodes:
        if n.kind!='heading' or n.content.strip():continue
        group=siblings[n.parent_local_id];offset=group.index(n)
        promoted=siblings[n.local_id]
        group[offset:offset+1]=promoted
        for child in promoted:child.parent_local_id=n.parent_local_id
        siblings[n.local_id]=[];removed.add(n.local_id)
    for group in siblings.values():
        for position,n in enumerate(group):n.position=position
    while True:
        parents={n.parent_local_id for n in nodes if n.local_id not in removed}
        empty=set()
        for n in nodes:
            if n.local_id in removed or n.kind=='document' or n.local_id in parents:continue
            try:proven_empty=not n.content.strip() or n.kind=='itemize' and not _content_tokens(n.content)
            except ValueError:proven_empty=False
            if proven_empty:empty.add(n.local_id)
        if not empty:break
        removed.update(empty)
    if removed:
        nodes=[n for n in nodes if n.local_id not in removed]
        siblings=defaultdict(list)
        for n in nodes:siblings[n.parent_local_id].append(n)
        for group in siblings.values():
            for position,n in enumerate(sorted(group,key=lambda n:n.position)):n.position=position
        diagnostics.append(Diagnostic(code='EMPTY_CONTENT_OMITTED',severity='warning',
            message=f'{len(removed)} nodes with proven empty normalized content omitted',
            arxiv_id=tree.arxiv_id,version=tree.version))
    try:
        nodes = rebuild_component_content(nodes)
    except ValueError as exc:
        issue = Diagnostic(code='INVALID_STRUCTURE', severity='error', message=str(exc), arxiv_id=tree.arxiv_id, version=tree.version)
        append_diagnostic(issue)
    return replace(tree, nodes=nodes, bibliography_blocks=deepcopy(tree.bibliography_blocks),
                   diagnostics=diagnostics, normalized_with=config.normalization_version)

