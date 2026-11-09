"""Private lexical scanner shared by Khang's hierarchy and sentence modules.

Offsets always refer to the original Unicode string. This is a bounded LaTeX
scanner, not a TeX interpreter: no macro expansion, catcode changes or file I/O.
Opaque arguments/math/literals keep structural lookalikes out of the token stream.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import re
from typing import Iterator

_COMMAND = re.compile(r'\\([A-Za-z@]+|[^A-Za-z@])')
_NEWLINE = re.compile(r'\r\n|\r|\n')
_NL = r'(?:\r\n|\r(?!\n)|(?<!\r)\n)'
_BLANK = re.compile(_NL+r'[ \t]*'+_NL+r'(?:[ \t]*'+_NL+r')*')
_LENGTH = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*(?:pt|pc|in|bp|cm|mm|dd|cc|sp|ex|em)(?![A-Za-z])'
_LAYOUT_LENGTH = re.compile(r'\s*'+_LENGTH)
_STRETCH = r'(?:'+_LENGTH+r'|[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*fil{1,3}(?![A-Za-z]))'
_LAYOUT_GLUE = re.compile(r'\s*'+_LENGTH+r'(?:\s+plus\s+'+_STRETCH+r')?(?:\s+minus\s+'+_STRETCH+r')?')
_LIST_LAYOUT_KEYS = frozenset(('itemindent','labelindent','labelwidth','labelsep',
    'left','leftmargin','rightmargin','listparindent','itemsep','parsep','topsep','partopsep',
    'nosep','noitemsep'))
LITERAL_ENVS = frozenset(('verbatim', 'verbatim*', 'Verbatim', 'lstlisting', 'minted', 'comment', 'tcblisting'))
MATH_ENVS = frozenset(('equation', 'equation*', 'displaymath', 'align', 'align*',
                       'alignat', 'alignat*', 'gather', 'gather*', 'multline', 'multline*',
                       'eqnarray', 'eqnarray*', 'flalign', 'flalign*', 'math', 'numcases', 'subnumcases', 'subcases'))
FLOAT_ENVS = frozenset(('figure','figure*','table','table*','tabular','tabular*','longtable',
    'Figure','deluxetable','deluxetable*','tabularx','tabularx*','tabulary','sidewaystable',
    'sidewaystable*','sidewaysfigure','wrapfigure','wraptable','algorithm','algorithm*',
    'algorithm2e','algorithmic','algorithmicx','tikzpicture','tikzcd','strip','teaserfigure','tocentry','longtblr','tblr'))
_HEADINGS = frozenset(('part', 'chapter', 'section', 'subsection', 'subsubsection', 'paragraph', 'subparagraph'))
_NO_ARGS = frozenset(('appendix', 'par', 'maketitle', 'centering', 'noindent', 'newpage',
                      'clearpage', 'smallskip', 'medskip', 'bigskip', 'hfill', 'vfill',
                      'relax', 'protect', 'bfseries', 'itshape', 'rmfamily', 'sffamily',
                      'ttfamily', 'small', 'large', 'Large', 'tiny', 'footnotesize',
                      'normalsize', 'scriptsize', 'makeatletter', 'makeatother'))
_NO_ARGS = _NO_ARGS | frozenset(('tableofcontents','listoffigures','listoftables',
    'cleardoublepage','raggedright','raggedleft','normalfont','scshape','phantomsection','slash','maketitlesupplementary','IEEEdisplaynontitleabstractindextext','IEEEtitleabstractindextext','answerYes','answerNo','answerNA','squeezetable','IEEEraisesectionheading'))
_NO_ARGS = _NO_ARGS | frozenset(('doublespacing', 'sloppy', 'justifying', 'raggedbottom', 'leavevmode'))
_ARITIES = {name:1 for name in ('textbf','textit','textup','textsl','textsc','textsf','textrm',
    'texttt','emph','textnormal','underline','section','subsection','subsubsection','chapter',
    'paragraph','subparagraph','caption','label','ref','eqref','autoref','cref','Cref','cite',
    'citep','citet','citealt','citealp','citeauthor','citeyear','citeyearpar','url','path','nolinkurl',
    'title','author','date','email','affiliation','affil','keywords','footnote','footnotetext',
    'thanks','bibliography','bibliographystyle','bibitem','ensuremath','sqrt','mathrm','mathbf',
    'mathcal','mathbb','text','operatorname','hat','bar','tilde','vec','dot','ddot')}
_ARITIES.update({'href':2,'frac':2,'dfrac':2,'tfrac':2,'textcolor':2,'setlength':2,
                 'addtolength':2,'setcounter':2,'addtocounter':2,'includegraphics':1,'addcontentsline':3,
                 'crefalias':2,'startcontents':1,'printcontents':3,
                 'setstretch':1,'facilities':1,'software':1,'jnlPage':2,'jnlDoiYr':2,'doival':1,
                 'articletitt':1,'corresp':1,'lefttitle':1,'righttitle':1,'address':1,'authornote':1,
                 'authornotemark':1,'Description':1,'ccsdesc':1,'arxivauthor':2,'extrafootertext':1,
                 'fancyhead':1,'fancyfoot':1,'fancyhf':1,'blfootnote':1,'acks':1,'sout':1})
_DECLARATIONS = frozenset(('newcommand','renewcommand','providecommand','DeclareRobustCommand',
                          'DeclareMathOperator','DeclareSIUnit','newtheorem','newenvironment','renewenvironment',
                          'newtcolorbox','renewtcolorbox','newtcblisting','renewtcblisting'))
_OPTIONAL = _HEADINGS | _DECLARATIONS | frozenset(('cite','citep','citet','citealt','citealp',
    'citeauthor','citeyear','citeyearpar','Cite','Citep','Citet','autocite','parencite',
    'textcite','footcite','smartcite','item','bibitem','sqrt','includegraphics',
    'footnote','footnotetext','author','title','lstinline'))
_OPTIONAL = _OPTIONAL | frozenset(('printbibliography','addbibresource','documentclass','answerYes','answerNo','answerNA','acks','startcontents','printcontents'))


@dataclass(frozen=True)
class Token:
    kind: str
    start: int
    end: int
    name: str = ''
    argument: tuple[int, int] | None = None
    malformed: bool = False
    rendered_argument: str | None = None


def line_end(text: str, start: int) -> int:
    """First physical newline, preserving LF/CRLF/CR offsets without conversion."""
    match=_NEWLINE.search(text,start)
    return match.start() if match else len(text)


def _argument_space(text: str, start: int) -> int:
    """TeX ignores comments as well as whitespace before command arguments."""
    while start<len(text):
        if text[start].isspace(): start+=1
        elif text[start]=='%': start=line_end(text,start)
        else: break
    return start


def group_end(text: str, start: int, opener: str = '{', closer: str = '}', *, comments: bool = True) -> tuple[int, bool]:
    """Balanced group, excluding escaped delimiters and comments from nesting."""
    depth = 1
    braces = 0
    i = start + 1
    while i < len(text):
        char = text[i]
        if char == '\\':
            # A verbatim command can contain literal braces and percent signs.
            m = _COMMAND.match(text, i)
            if m and m[1] == 'verb':
                end, ok = _verb_end(text, m.end())
                i = end
                if not ok:
                    return i, False
            elif m and m[1] in ('url', 'path', 'nolinkurl', 'href'):
                p = _argument_space(text, m.end())
                if p < len(text) and text[p] == '{':
                    i, ok = group_end(text, p, comments=False)
                    if not ok:
                        return i, False
                else:
                    i = m.end()
            else:
                i += 2
            continue
        if char == '%' and comments:
            i = line_end(text,i)
            continue
        if opener in ('[','('):
            if char == '{':
                braces += 1
            elif char == '}':
                braces -= 1
            if braces or char == '}':
                i += 1
                continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return i + 1, True
        i += 1
    return len(text), False


def _supported_list_options(options: str) -> bool:
    """Static enumitem label/ref/start semantics can be preserved verbatim.

    Cross-list state (resume/series), arbitrary macros and malformed groups still
    need review. This does not execute or erase numbering instructions.
    """
    literal=options.strip()
    if literal and '=' not in literal and literal.casefold() not in ('resume','resume*','series','start'):
        if re.fullmatch(r'(?:[-–—•]+|[([]?(?:[aAiI1]|iv|IV)[).:]?[)]?)',literal):return True
    parts = []
    start = i = 0
    while i < len(options):
        if options[i] in '{[':
            i, valid = group_end(options, i, options[i], '}' if options[i] == '{' else ']')
            if not valid:
                return False
        elif options[i] == ',':
            parts.append(options[start:i]); i += 1; start = i
        else:
            i += 1
    parts.append(options[start:])
    for part in parts:
        if not part.strip() or _layout_list_options(part):
            continue
        key, separator, value = part.partition('=')
        key, value = key.strip(), value.strip()
        if key == 'start' and separator and re.fullmatch(r'[+-]?\d+', value):
            continue
        if key in ('label', 'label*', 'ref') and separator and value:
            commands = re.findall(r'\\([A-Za-z@]+|[^A-Za-z])', value)
            if all(command in ('alph','Alph','roman','Roman','arabic','textbf','textit','textnormal')
                   or len(command) == 1 for command in commands):
                continue
        return False
    return True


def _layout_list_options(options: str) -> bool:
    """Accept only known spacing keys; semantic label/start/resume options need review."""
    if re.fullmatch(r'\\hspace\{\\setalign\}\s*•', options.strip()):
        return True  # Decorative bullet used by the prepared compactitem source.
    parts=[];start=i=0
    while i<len(options):
        if options[i] in '{[':
            i,ok=group_end(options,i,options[i],'}' if options[i]=='{' else ']')
            if not ok: return False
        elif options[i]==',':
            parts.append(options[start:i]);i+=1;start=i
        else: i+=1
    parts.append(options[start:])
    return all(not part.strip() or part.split('=',1)[0].strip() in _LIST_LAYOUT_KEYS for part in parts)


def _verb_end(text: str, start: int) -> tuple[int, bool]:
    i = start + (start < len(text) and text[start] == '*')
    if i >= len(text) or text[i].isspace():
        return i, False
    end = text.find(text[i], i + 1)
    return (len(text), False) if end < 0 else (end + 1, True)


_END_INLINE_MATH = re.compile(r'\\end\s*\{\s*math\s*\}')


@lru_cache(maxsize=64)
def listing_end(name: str) -> re.Pattern[str]:
    return re.compile(r'(?m)^[ \t]*\\end\s*\{\s*'+re.escape(name)+r'\s*\}[ \t]*(?=\r?$)')


def _delimited_end(text: str, start: int, closing: str | re.Pattern[str]) -> tuple[int, bool]:
    i = start
    pattern = closing if isinstance(closing, re.Pattern) else None
    while i < len(text):
        if pattern is not None:
            match = pattern.match(text, i)
            if match:
                return match.end(), True
        elif text.startswith(closing, i):
            return i + len(closing), True
        if text[i] == '%':
            i = line_end(text,i)
        elif text[i] == '\\':
            i += 2
        else:
            i += 1
    return len(text), False


def _declaration_end(text: str, offset: int, name: str) -> tuple[int, tuple[int,int] | None, bool]:
    """Consume exactly the declaration grammar, never following prose groups."""
    end=offset
    if end<len(text) and text[end]=='*':end+=1
    cursor=_argument_space(text,end);argument=None
    if name=='DeclareSIUnit' and cursor<len(text) and text[cursor]=='[':
        end,valid=group_end(text,cursor,'[',']')
        if not valid:return end,None,True
        cursor=_argument_space(text,end)
    commands=name in ('newcommand','renewcommand','providecommand','DeclareRobustCommand','DeclareMathOperator','DeclareSIUnit')
    if commands and cursor<len(text) and text[cursor]=='\\':
        target=_COMMAND.match(text,cursor)
        if not target:return end,None,True
        end=target.end()
    elif cursor<len(text) and text[cursor]=='{':
        end,valid=group_end(text,cursor)
        if not valid:return end,None,True
        argument=(cursor+1,end-1)
    else:return end,None,True
    if name!='DeclareMathOperator':
        for _ in range(2):
            cursor=_argument_space(text,end)
            if cursor>=len(text) or text[cursor]!='[':break
            end,valid=group_end(text,cursor,'[',']')
            if not valid:return end,argument,True
    for _ in range(2 if name in ('newenvironment','renewenvironment') else 1):
        cursor=_argument_space(text,end)
        if cursor>=len(text) or text[cursor]!='{':return end,argument,True
        end,valid=group_end(text,cursor)
        if not valid:return end,argument,True
    if name=='newtheorem':
        cursor=_argument_space(text,end)
        if cursor<len(text) and text[cursor]=='[':
            end,valid=group_end(text,cursor,'[',']')
            if not valid:return end,argument,True
    return end,argument,False


def scan(text: str, *, arities: dict[str,int] | None = None, optional_names=(), literal_envs=()) -> Iterator[Token]:
    """Scan once; command arguments are opaque and never cleaned or expanded."""
    from .latex_semantics import ARITIES, OPTIONAL, ENV_ARGUMENTS, BOX_ENVS, CITATION_MULTI, multi_citation_spans, math_layout_end
    optional = _OPTIONAL | OPTIONAL | frozenset(optional_names)
    literals = LITERAL_ENVS | frozenset(literal_envs)
    i, plain = 0, 0
    while i < len(text):
        token = None
        char = text[i]
        if char == '%':
            token = Token('comment', i, line_end(text,i))
        elif char == '$' or text.startswith(('\\(', '\\['), i):
            opening = '$$' if text.startswith('$$', i) else text[i:i+2] if char == '\\' else '$'
            closing = {'\\(': '\\)', '\\[': '\\]'}.get(opening, opening)
            end, ok = _delimited_end(text, i + len(opening), closing)
            token = Token('block' if opening in ('$$', '\\[') else 'inline', i, end, opening, malformed=not ok)
        elif char == '\\':
            m = _COMMAND.match(text, i)
            if m is None:
                token = Token('command', i, i+1, malformed=True)
            else:
                name, end = m[1], m.end()
                if (layout_end:=math_layout_end(text,i)) is not None:
                    token=Token('layout',i,layout_end,name)
                elif name=='let':
                    target=_COMMAND.match(text,_argument_space(text,end))
                    if target:
                        p=_argument_space(text,target.end())
                        if p<len(text) and text[p]=='=':p=_argument_space(text,p+1)
                        value=_COMMAND.match(text,p)
                        stop=value.end() if value else p+1 if p<len(text) else p
                        token=Token('declaration',i,stop,name,argument=(target.start(1),target.end(1)),malformed=p>=len(text))
                    else:token=Token('declaration',i,end,name,malformed=True)
                elif name in ('vskip','hskip','vglue','hglue','kern') and (length := (_LAYOUT_LENGTH if name=='kern' else _LAYOUT_GLUE).match(text,end)):
                    token=Token('layout',i,length.end(),name)
                elif name in ('def','gdef','edef','xdef'):
                    p=_argument_space(text,end)
                    target=_COMMAND.match(text,p)
                    opening=text.find('{',target.end()) if target else -1
                    arg=(target.start(1), target.end(1)) if target else None
                    if opening>=0:
                        end,ok=group_end(text,opening)
                        token=Token('declaration',i,end,name,argument=arg,malformed=not ok)
                    else:
                        token=Token('declaration',i,end,name,argument=arg,malformed=True)
                elif name in CITATION_MULTI:
                    try:
                        spans,end=multi_citation_spans(text,i)
                        token=Token('command',i,end,name,spans[0])
                    except ValueError:
                        token=Token('command',i,end,name,malformed=True)
                elif name in _DECLARATIONS:
                    end,argument,malformed=_declaration_end(text,end,name)
                    token=Token('declaration',i,end,name,argument,malformed)
                elif name in ('verb','lstinline'):
                    if name=='lstinline':
                        p=end
                        while p<len(text) and text[p].isspace(): p+=1
                        if p<len(text) and text[p]=='[':
                            end,_=group_end(text,p,'[',']')
                    end, ok = _verb_end(text, end)
                    token = Token('literal', i, end, name, malformed=not ok)
                else:
                    if end < len(text) and text[end] == '*' and (
                            name not in (arities or {}) or name in _HEADINGS or name in _DECLARATIONS or name in optional):
                        end += 1
                    argument = None
                    malformed = False
                    # begin/end consume only the environment name, not body groups.
                    # A zero-argument layout redefinition of section often
                    # forwards its following title to @startsection. Preserve
                    # the intrinsic structural signature of known commands.
                    limit = _ARITIES.get(name,(arities or {}).get(name,ARITIES.get(name,1)))
                    if name in _NO_ARGS or len(name)==1: limit=0
                    if limit==0 and name in optional:
                        p=_argument_space(text,end)
                        if p<len(text) and text[p]=='[':
                            end,ok=group_end(text,p,'[',']')
                            malformed=malformed or not ok
                    if name in _DECLARATIONS: limit=1000000
                    if name=='item': limit=1
                    count = 0
                    while count < limit:
                        p = _argument_space(text,end)
                        if p >= len(text):
                            break
                        if name in _DECLARATIONS and count == 0 and text[p] == '\\':
                            m = _COMMAND.match(text, p)
                            if m:
                                if argument is None: argument = (m.start(1), m.end(1))
                                end = m.end()
                                count += 1
                                continue
                        if text[p] not in ('{', '['):
                            if name in (arities or {}) and text[p] not in '}%':
                                value=_COMMAND.match(text,p)
                                end=value.end() if value else p+1
                                if argument is None:argument=(p,end)
                                count+=1;continue
                            break
                        if text[p]=='[' and name not in optional:
                            break
                        if name == 'startcontents' and text[p] != '[':
                            break
                        if name == 'item' and text[p] != '[':
                            break
                        opener = text[p]
                        literal_url = name in ('url','path','nolinkurl') or (name=='href' and argument is None)
                        q, ok = group_end(text, p, opener, '}' if opener == '{' else ']', comments=not literal_url)
                        if argument is None and (opener == '{' or name == 'item'):
                            argument = (p + 1, q - 1 if ok else q)
                        end, malformed = q, malformed or not ok
                        if opener=='{' or name=='item': count += 1
                        if name in _HEADINGS and opener == '{':
                            break
                        if not ok:
                            break
                    if name in ('begin', 'end') and argument is not None:
                        env = text[argument[0]:argument[1]].strip()
                        if name=='begin' and env in ('itemize','enumerate','description','compactitem','compactenum','enumerate*','itemize*','inparaenum','inparaitem','minipage',
                                                     'tcolorbox','tcblisting','strip','wrapfigure','wraptable',
                                                     'acronym','spacing','restatable','adjustwidth*',*BOX_ENVS,'adjustwidth','IEEEbiography','IEEEbiographynophoto','longtblr','tblr'):
                            p=_argument_space(text,end)
                            if p<len(text) and text[p]=='[':
                                end,ok=group_end(text,p,'[',']')
                                malformed=malformed or not ok
                            if env in ('minipage','IEEEbiography','IEEEbiographynophoto','restatable','longtblr','tblr'):
                                for _ in range(2 if env == 'restatable' else 1):
                                    p=_argument_space(text,end)
                                    if p<len(text) and text[p]=='{':
                                        end,ok=group_end(text,p)
                                        malformed=malformed or not ok
                        if name=='begin' and env in ENV_ARGUMENTS:
                            for _ in range(ENV_ARGUMENTS[env]):
                                p=_argument_space(text,end)
                                if p>=len(text) or text[p]!='{':malformed=True;break
                                end,ok=group_end(text,p);malformed=malformed or not ok
                        if name == 'begin' and env == 'math':
                            stop, ok = _delimited_end(text, end, _END_INLINE_MATH)
                            token = Token('inline', i, stop, env, malformed=not ok)
                        elif name == 'begin' and env in literals and env not in LITERAL_ENVS:
                            closing = listing_end(env).search(text,end)
                            token = Token('literal',i,closing.end() if closing else len(text),env,
                                          malformed=closing is None)
                        elif name == 'begin' and env in literals:
                            closing = '\\end{' + env + '}'
                            stop = text.find(closing, end)
                            token = Token('comment' if env == 'comment' else 'literal', i,
                                          len(text) if stop < 0 else stop+len(closing), env, malformed=stop < 0)
                        else:
                            token = Token(name, i, end, env, argument, malformed)
                    else:
                        token = Token('declaration' if name in _DECLARATIONS else 'command', i, end, name, argument, malformed)
        elif char == '{':
            end, ok = group_end(text, i)
            token = Token('group', i, end, malformed=not ok)
        elif char == '\n' or char == '\r':
            m = _BLANK.match(text, i)
            if m:
                token = Token('break', i, m.end())
        if token is None:
            i += 1
            continue
        if plain < i:
            yield Token('text', plain, i)
        yield token
        i = plain = token.end
    if plain < len(text):
        yield Token('text', plain, len(text))
