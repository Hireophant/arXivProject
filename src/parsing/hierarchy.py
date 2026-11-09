"""Occurrence hierarchy from gathered LaTeX (Khang / KG1, KG3).

The scanner keeps raw offsets, opaque arguments, math and literal regions. An
indexed source map maps every occurrence back to its source, including repeated
includes. No gathering, macro expansion, normalization or deduplication here.
Unsupported content stays in the raw tree with an error rather than disappearing.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import replace
import re

from .contracts import BibliographyBlock, Diagnostic, GatherResult, RawNode, SourceSpan, VersionTree
from .khang_lex import MATH_ENVS, FLOAT_ENVS, Token, scan, group_end, _layout_list_options, _supported_list_options
from .khang_macros import Declarations, declarations, safe_body_declarations
from .sentences import _sentence_ranges
from .dependency_kinds import kind as dependency_kind
from .list_semantics import counter_actions

_HEADINGS = {'part': 0, 'chapter': 0, 'section': 1, 'subsection': 2,
             'subsubsection': 3, 'paragraph': 4, 'subparagraph': 5}
_HEADINGS.update({'acknowledgments': 1, 'acknowledgements': 1, 'acks': 1})
_LISTS = frozenset(('itemize', 'enumerate', 'description', 'compactitem', 'compactenum','enumerate*','itemize*','inparaenum','inparaitem'))
_FLOATS = FLOAT_ENVS
_METADATA_ENVS = frozenset(('icmlauthorlist', 'arxivauthorlist', 'CCSXML'))
_TRANSPARENT = frozenset(('center', 'flushleft', 'flushright', 'quote', 'quotation',
                          'abstract', 'proof', 'theorem', 'lemma', 'proposition',
                          'corollary', 'definition', 'remark', 'example', 'claim',
                          'conjecture', 'solution', 'acknowledgements', 'acknowledgments',
                          'appendix', 'appendices', 'subequations'))
_TRANSPARENT = _TRANSPARENT | frozenset(('minipage','sloppypar','centering','widetext',
    'frontmatter','titlepage','samepage','multicols','ack','acks','acknowledgement',
    'IEEEkeywords','keywords','keyword','highlights','credits'))
_TRANSPARENT = _TRANSPARENT | frozenset(('tcolorbox', 'tcblisting', 'rqbox', 'attackerbox', 'classbox', 'tbox', 'mybox', 'strip', 'IEEEbiography', 'IEEEbiographynophoto', 'IEEEproof', 'subappendices', 'adjustwidth', 'contribution', 'restatable', 'outline', 'suppinfo', 'cotbox', 'defenderbox', 'assumption', 'mycomment', 'small', 'footnotesize', 'scriptsize', 'tiny', 'large', 'Large', 'normalsize'))
_METADATA = frozenset(('label', 'bibliography', 'bibliographystyle', 'addbibresource',
                       'printbibliography', 'nocite', 'maketitle', 'tableofcontents',
                       'listoffigures', 'listoftables', 'appendix', 'appendices', 'newpage',
                       'clearpage', 'cleardoublepage', 'pagebreak', 'noindent',
                       'centering', 'raggedright', 'raggedleft', 'smallskip',
                       'medskip', 'bigskip', 'vspace', 'hspace', 'vfill', 'hfill',
                       'setcounter', 'pagestyle', 'thispagestyle', 'FloatBarrier'))
_METADATA = _METADATA | frozenset(('bfseries', 'itshape', 'scshape', 'rmfamily',
    'sffamily', 'ttfamily', 'normalfont', 'small', 'large', 'Large', 'tiny',
    'footnotesize', 'scriptsize', 'normalsize'))
_METADATA = _METADATA | frozenset(('icmltitle', 'icmlsetsymbol', 'icmlauthor', 'shorttitle', 'shortauthors',
    'icmlaffiliation', 'icmlcorrespondingauthor', 'icmlkeywords',
    'arxivtitle', 'arxivsetsymbol', 'arxivaffiliation', 'arxivcorrespondingauthor',
    'arxivkeywords', 'printAffiliationsAndNotice', 'onecolumn', 'flushbottom', 'ninept', 'quad'))
_METADATA = _METADATA | frozenset(('markboth', 'IEEEpubid', 'IEEEpubidadjcol', 'IEEEpeerreviewmaketitle', 'begingroup', 'endgroup', 'thefootnote', 'orcid', 'cortext', 'fntext', 'preprint', 'correspondingauthor', 'defcitealias', 'crefalias', 'startcontents', 'printcontents', 'tikzset',
    '\\', 'vskip', 'hskip', 'hrule', 'flushleft', 'icmltitlerunning', 'icmlauthorrunning', 'icmlEqualContribution', 'setstretch', 'facilities', 'software', 'lefttitle', 'righttitle', 'jnlPage', 'jnlDoiYr', 'doival', 'articletitt', 'corresp', 'address', 'arxivauthor', 'extrafootertext', 'authornote', 'authornotemark', 'Description', 'ccsdesc', 'fancyhf', 'fancyhead', 'fancyfoot', 'onecolumngrid', 'twocolumngrid', 'makeatletter', 'makeatother', 'blfootnote', 'maketitlesupplementary', 'IEEEdisplaynontitleabstractindextext', 'IEEEtitleabstractindextext', 'setlength', 'squeezetable', 'IEEEcompsocitemizethanks', 'IEEEcompsocthanksitem', 'IEEEraisesectionheading', 'addtocounter'))
_METADATA = _METADATA | frozenset(('doublespacing', 'sloppy', 'justifying', 'raggedbottom', 'leavevmode'))
_METADATA_ARITIES = {'icmlsetsymbol': 2, 'icmlauthor': 2,
                     'icmlaffiliation': 2, 'icmlcorrespondingauthor': 2, 'icmlEqualContribution': 0,
                      'arxivsetsymbol': 2, 'arxivauthor': 2, 'arxivaffiliation': 2,
                      'arxivcorrespondingauthor': 2,
                     'jnlPage': 2, 'jnlDoiYr': 2, 'doival': 1, 'articletitt': 1, 'corresp': 1,
                     'lefttitle': 1, 'righttitle': 1, 'facilities': 1, 'software': 1, 'setstretch': 1,
                     'address': 1, 'authornote': 1, 'authornotemark': 1, 'Description': 1,
                     'ccsdesc': 1, 'extrafootertext': 1, 'blfootnote': 1, 'setlength': 2, 'IEEEcompsocitemizethanks': 1, 'addtocounter': 2}
_METADATA = _METADATA | frozenset(('definecolor','addtolength','it','bf','rm'))
_METADATA_ARITIES.update(definecolor=3,addtolength=2)
# These commands are preserved raw; Danh owns actual cleanup and citation rewrite.
_PROSE_COMMANDS = frozenset(('textbf', 'textit', 'emph', 'textrm', 'textsf', 'texttt',
    'textsc', 'textnormal', 'text', 'underline', 'mbox', 'makebox', 'fbox','centerline',
    'ref', 'eqref', 'autoref', 'cref', 'Cref', 'pageref', 'url', 'href', 'path', 'nolinkurl',
    'cite', 'citep', 'citet', 'citealt', 'citealp', 'citeauthor', 'citeyear', 'citeyearpar',
    'Citep', 'Citet', 'Cite', 'autocite', 'parencite', 'textcite', 'footcite', 'smartcite',
    'footnote', 'footnotetext', 'thanks', 'LaTeX', 'TeX', 'ldots', 'dots', 'textbackslash', 'textasciitilde',
    'textasciicircum', 'textpercent', 'textendash', 'textemdash', 'textquotedblleft',
    'textquotedblright', 'textquoteleft', 'textquoteright', 'textregistered', 'copyright',
    'textsuperscript', 'textsubscript', 'ensuremath', 'protect', 'relax', 'normalfont',
    'bfseries', 'itshape', 'scshape', 'rmfamily', 'sffamily', 'ttfamily', 'small', 'large',
    'Large', 'tiny', 'footnotesize', 'scriptsize', 'normalsize', 'color', 'textcolor',
    'index', 'hypertarget', 'hyperref', 'newline', 'linebreak'))
_PROSE_COMMANDS = _PROSE_COMMANDS | frozenset(('textup','textsl','title','author','date',
    'affiliation','affil','email','altaffiliation','ead','keywords','keyword','thanks','qed'))
_PROSE_COMMANDS = _PROSE_COMMANDS | frozenset(('citetalias', 'citepalias', 'citenum', 'citeonline', 'onlinecite', 'bf', 'it', 'rm', 'sf', 'tt', 'sc', 'sl', 'em', 'cal', 'bm', 'subref', 'SI', 'si', 'num', 'ang', 'romannumeral', 'Roman', 'roman', 'IEEEPARstart', 'big', 'Big', 'bigg', 'Bigg', 'overline', 'underline', 'captionof', 'sep', 'proof', 'enquote', 'Msun', 'AA', 'circled',
    'alpha', 'beta', 'gamma', 'delta', 'epsilon', 'varepsilon', 'zeta', 'eta', 'theta', 'vartheta', 'iota', 'kappa', 'lambda', 'mu', 'nu', 'xi', 'pi', 'varpi', 'rho', 'varrho', 'sigma', 'varsigma', 'tau', 'upsilon', 'phi', 'varphi', 'chi', 'psi', 'omega', 'Gamma', 'Delta', 'Theta', 'Lambda', 'Xi', 'Pi', 'Sigma', 'Upsilon', 'Phi', 'Psi', 'Omega',
    'degree', 'textless', 'textgreater', 'yrcite', 'phantomsection', 'farcs', 'mypar', 'Paragraph', 'looseness', 'slash', 'sout', 'eg', 'ie', 'cf', 'etc', 'vs', 'etal', 'onedot', 'Eg', 'Ie', 'Etal', 'answerYes', 'answerNo', 'answerNA'))
_LAYOUT_DECLARATION_TARGETS = frozenset(('arraystretch', 'theadfont', 'multirowsetup', 'thefootnote', 'baselinestretch', 'tabcolsep', 'extrarowheight', 'abovecaptionskip', 'belowcaptionskip',
    'thesection', 'thesubsection', 'thesubsubsection', 'theparagraph', 'thesubparagraph', 'thefigure', 'thetable', 'theequation', 'thepage', 'thealgorithm', 'theHalgorithm', 'theHsection', 'theHfigure', 'theHtable', 'theHequation',
    'parindent', 'bibindent', 'headrulewidth', 'WriteBookmarks', 'floatpagepagefraction', 'textpagefraction', 'cprime', 'labelitemi', 'labelitemii', 'labelitemiii', 'labelitemiv', 'labelenumi', 'labelenumii', 'labelenumiii', 'labelenumiv', 'arxivconsists of font', '@noticestring', 'noticestring', '@oldmaketitle', '@maketitle', 'oldmaketitle', 'maketitle'))
from .latex_semantics import (METADATA_ARITIES as PACKAGE_METADATA, TEXT_ARITIES,
    ARITIES as PACKAGE_ARITIES, SYMBOLS, ACRONYM_COMMANDS, ACRONYM_DEFS,
    TRANSPARENT_ENVS, arguments, validate_unit_call, BOX_ENVS, box_header, numbering_definition, layout_let_end, FLOAT_COMMANDS, CITATION_SINGLE, CITATION_MULTI, empty_prose, macro_arguments)
_METADATA = _METADATA | frozenset(PACKAGE_METADATA)
_METADATA_ARITIES = {**PACKAGE_METADATA, **_METADATA_ARITIES}
_PROSE_COMMANDS = _PROSE_COMMANDS | CITATION_SINGLE | CITATION_MULTI | frozenset((*TEXT_ARITIES,*SYMBOLS,*ACRONYM_COMMANDS,*ACRONYM_DEFS))
_TRANSPARENT = _TRANSPARENT | TRANSPARENT_ENVS | frozenset(('__texgroup__',))

_REF_TITLES = frozenset(('references', 'bibliography', 'literature cited', r'\refname', r'\bibname'))


def _icml_frontmatter(text: str) -> bool:
    """Only skip the known metadata-only form of twocolumn's optional box."""
    title = False
    environments = []
    for token in scan(text, arities=_METADATA_ARITIES):
        if token.malformed:
            return False
        if token.kind == 'text':
            if text[token.start:token.end].strip():
                return False
            continue
        if token.kind == 'command':
            if token.name not in _METADATA:
                return False
            title |= token.name in ('icmltitle', 'arxivtitle')
        elif token.kind in ('begin', 'end'):
            if token.name not in _METADATA_ENVS:
                return False
            if token.kind == 'begin':
                environments.append(token.name)
            elif not environments or environments.pop() != token.name:
                return False
        elif token.kind not in ('comment', 'layout', 'break'):
            return False
    return title and not environments


def _tokens(text: str, declared: Declarations) -> list[Token]:
    r"""Open standalone TeX groups containing structure, never command arguments.

    A formatting scope such as {\small \begin{table}...} must still yield a
    figure. Ordinary prose groups stay opaque to the sentence splitter.
    """
    def expand(token: Token, depth: int) -> list[Token]:
        from .latex_semantics import literal_roman, static_layout_end
        if declared.plain_family=='harvmac' and token.kind=='command' and token.name in ('Date','listrefs','bye'):
            return [replace(token,kind='layout')]
        if declared.plain_family=='harvmac' and token.kind=='command' and token.name=='ifig':
            return [replace(token,kind='float_command')]
        if declared.plain_family=='harvmac' and token.kind=='declaration' and token.name=='let':
            raw=text[token.start:token.end]
            binding=re.fullmatch(r'\\let\s*\\([A-Za-z@]+)\s*=?\s*\\if(?:true|false)',raw)
            if binding and not re.search(r'\\'+re.escape(binding[1])+r'(?![A-Za-z@])',text[token.end:]):
                return [replace(token,kind='layout')]
        if token.kind=='begin' and token.name in declared.environment_headers:
            from .environment_semantics import header
            try:
                end,title,_=header(text,token,declared)
                token=replace(token,end=end,rendered_argument=title)
            except ValueError:token=replace(token,malformed=True)
        if token.kind in ('command','declaration') and token.name=='let':
            end=layout_let_end(text,token.start)
            if end is not None:return [replace(token,kind='layout',end=end)]
        if token.kind=='command' and token.name=='input' and token.argument:
            dependency=dependency_kind(text[slice(*token.argument)])
            if dependency:return [replace(token,kind='float_command' if dependency=='drawing' else 'layout')]
        if token.kind=='command':
            current=declared.at(token.start)
            if token.name not in current.bodies and token.name not in current.opaque_macros:
                layout_end=static_layout_end(text,token.start,token.name)
                if layout_end is not None:
                    return [replace(token,kind='layout',end=layout_end)]
                if token.name=='uppercase' and not ({'expandafter','romannumeral'} & (current.bodies.keys() | current.opaque_macros)):
                    roman=literal_roman(text,token.start)
                    if roman:
                        return [replace(token,kind='text',end=roman[1])]
                if token.name=='twocolumn' and depth<64:
                    from .khang_lex import _argument_space
                    start=_argument_space(text,token.start+len(r'\twocolumn'))
                    if start<len(text) and text[start]=='[':
                        end,valid=group_end(text,start,'[',']')
                        if valid and not _icml_frontmatter(text[start+1:end-1]):
                            inner=[replace(t,start=t.start+start+1,end=t.end+start+1,
                                           argument=tuple(p+start+1 for p in t.argument) if t.argument else None)
                                   for t in scan(text[start+1:end-1],arities=declared.arities,optional_names=declared.defaults,literal_envs=declared.listings)]
                            if not any(t.malformed for t in inner) and len(_environment_pairs(inner)[1])==0:
                                return [Token('group_delimiter',token.start,start+1),
                                        *(part for t in inner for part in expand(t,depth+1)),
                                        Token('group_delimiter',end-1,end)]
            if (current.arities.get(token.name)==1 and token.name not in current.defaults
                    and current.inline(token.name)):
                # A wrapper that renders exactly #1 may expose its argument's
                # actual structure before sentence splitting. No invented text
                # or synthetic source offsets are needed.
                from .normalize import _clean,_content_tokens
                from .latex_semantics import expand_package_overrides
                body=current.bodies[token.name]
                try:proof=expand_package_overrides(body.replace('#1','M2PARAMETER'),current,depth=1)
                except ValueError:proof=''
                if body.count('#1')==1 and _content_tokens(_clean(proof))==_content_tokens('M2PARAMETER'):
                    try:_,_,spans=macro_arguments(text,token.start,token.name,current)
                    except ValueError:spans=[]
                    if len(spans)==1:
                        a,b=spans[0]
                        inner=[replace(t,start=t.start+a,end=t.end+a,
                            argument=(t.argument[0]+a,t.argument[1]+a) if t.argument else None)
                            for t in scan(text[a:b],arities=declared.arities,optional_names=declared.defaults,literal_envs=declared.listings)]
                        if any(t.kind in ('begin','end','block','break') or
                                t.kind=='command' and t.name in _HEADINGS.keys()|FLOAT_COMMANDS|current.math_wrappers|current.math_aliases.keys()|{'item'} for t in inner):
                            return [Token('group_delimiter',token.start,a),
                                *(part for t in inner for part in expand(t,depth+1)),
                                Token('group_delimiter',b,token.end)]
        if token.kind=='command' and token.name.isspace():return [replace(token,kind='layout')]
        if token.kind=='command' and token.name in ('begingroup','endgroup'):
            return [replace(token,kind='begin' if token.name=='begingroup' else 'end',name='__texgroup__')]
        if token.kind=='command' and token.name in ('looseness','hyphenpenalty','exhyphenpenalty','clubpenalty','widowpenalty'):
            match=re.match(r'\\[A-Za-z]+\s*=?\s*[+-]?\d+(?![\w.])',text[token.start:])
            if match:return [replace(token,kind='layout',end=token.start+match.end())]
        if token.kind=='begin' and token.name in BOX_ENVS:
            end,_,known=box_header(text,token.argument[1]+1 if token.argument else token.end)
            if known:token=replace(token,end=end)
        if token.kind == 'command' and token.name == 'abstract' and token.argument and token.name not in declared.bodies and token.name not in declared.opaque_macros:
            a,b = token.argument
            body=[replace(t,start=t.start+a,end=t.end+a,
                          argument=(t.argument[0]+a,t.argument[1]+a) if t.argument else None)
                  for t in scan(text[a:b], arities=declared.arities,optional_names=declared.defaults,literal_envs=declared.listings)]
            return [Token('begin',token.start,a,'abstract'),
                    *(part for t in body for part in expand(t,depth+1)),
                    Token('end',b,token.end,'abstract')]
        if token.kind == 'command' and token.name in ('acknowledgments','acknowledgements') and token.name not in declared.bodies and token.name not in declared.opaque_macros:
            return [replace(token,kind='literal_heading')]
        if token.kind=='command' and token.name=='bmhead' and token.argument and token.name not in declared.bodies and token.name not in declared.opaque_macros:
            return [replace(token,name='section')]
        if token.kind == 'command' and token.name in FLOAT_COMMANDS and token.name not in declared.bodies and token.name not in declared.opaque_macros:
            return [replace(token,kind='float_command')]
        if token.kind=='command' and token.name in declared.math_wrappers:
            return [replace(token,kind='block')]
        if token.kind=='command' and token.name in declared.math_aliases:
            kind,name=declared.math_aliases[token.name]
            token=replace(token,kind=kind,name=name)
        elif token.kind=='command' and token.name in declared.heading_aliases:
            prefix,suffix=declared.heading_templates.get(token.name,('',''))
            try:values,_,_=macro_arguments(text,token.start,token.name,declared);title=prefix+values['1']+suffix
            except (ValueError,KeyError):title=None
            token=replace(token,name=declared.heading_aliases[token.name],rendered_argument=title)
        if token.kind=='command' and token.name in _HEADINGS and token.argument and empty_prose(_title(text,token)):
            return [replace(token,name='par',argument=None)]
        if token.kind=='command' and token.name in ('mbox','textbf','textit','emph','textnormal','textup','texttt') and token.argument and empty_prose(text[slice(*token.argument)]):
            return [replace(token,kind='layout')]
        if token.kind!='group' or token.malformed or depth>=64:
            return [token]
        inner=[replace(t,start=t.start+token.start+1,end=t.end+token.start+1,
                       argument=(t.argument[0]+token.start+1,t.argument[1]+token.start+1) if t.argument else None)
               for t in scan(text[token.start+1:token.end-1],arities=declared.arities,optional_names=declared.defaults,literal_envs=declared.listings)]
        opened=[]
        for child in inner:
            opened.extend(expand(child,depth+1))
        if not any(t.kind in ('begin','end','block') or
                   (t.kind=='command' and (t.name in _HEADINGS or t.name=='item')) for t in opened):
            return [token]
        return [Token('group_delimiter',token.start,token.start+1), *opened,
                Token('group_delimiter',token.end-1,token.end)]
    result=[];covered=-1
    for token in scan(text,arities={**_METADATA_ARITIES,**declared.arities},optional_names=declared.defaults,literal_envs=declared.listings):
        if token.start<covered:continue
        parts=expand(token,0);result.extend(parts);covered=max(t.end for t in parts)
    return result


class _SourceIndex:
    def __init__(self, spans: list[SourceSpan]):
        self.spans = sorted((s for s in spans if s.flat_start is not None and s.flat_end is not None),
                            key=lambda s: s.flat_start)
        self.ends = [s.flat_end for s in self.spans]

    def ranges(self, start: int, end: int) -> list[SourceSpan]:
        result = []
        i = bisect_right(self.ends, start)
        while i < len(self.spans):
            span = self.spans[i]
            if span.flat_start >= end:
                break
            a, b = max(start, span.flat_start), min(end, span.flat_end)
            if a < b:
                result.append(SourceSpan(path=span.path, start=span.start+a-span.flat_start,
                    end=span.start+b-span.flat_start, flat_start=a, flat_end=b))
            i += 1
        return result


def _environment_pairs(tokens: list[Token]) -> tuple[dict[int, int], list[Token]]:
    pairs, stack, errors = {}, [], []
    for i,t in enumerate(tokens):
        if t.kind == 'begin':
            stack.append(i)
        elif t.kind == 'end':
            if stack and tokens[stack[-1]].name == t.name:
                begin = stack.pop()
                pairs[begin] = i
            else:
                errors.append(t)
    errors.extend(tokens[i] for i in stack)
    return pairs, errors


def _title(text: str, token: Token) -> str:
    if token.rendered_argument is not None:return token.rendered_argument.strip()
    return text[slice(*token.argument)].strip() if token.argument else ''


def _bib_ranges(text: str, tokens: list[Token], pairs: dict[int,int]) -> list[tuple[int,int]]:
    """Environment ranges plus unwrapped bibitems, bounded by the next heading."""
    ranges = []
    inside_until = -1
    boundaries = [i for i,t in enumerate(tokens) if (t.kind == 'command' and
        (t.name in _HEADINGS or t.name in ('appendix', 'appendices'))) or (t.kind == 'end' and t.name == 'document')]
    for i,t in enumerate(tokens):
        if t.start < inside_until:
            continue
        if t.kind == 'begin' and t.name in ('thebibliography', 'bibdiv', 'biblist'):
            end = tokens[pairs[i]].end if i in pairs else next(
                (tokens[j].start for j in boundaries if j > i), len(text))
            ranges.append((t.start,end)); inside_until=end
        elif t.kind == 'command' and t.name == 'bibitem':
            j = bisect_right(boundaries, i)
            end = tokens[boundaries[j]].start if j < len(boundaries) else len(text)
            ranges.append((t.start,end)); inside_until=end
    # References sometimes use unwrapped prose rather than bibitem. Keep that
    # evidence for extraction without letting it become body sentences.
    for k,i in enumerate(boundaries):
        t=tokens[i]
        if t.kind!='command' or t.name not in _HEADINGS or _title(text,t).casefold() not in _REF_TITLES:
            continue
        last=boundaries[k+1] if k+1<len(boundaries) else len(tokens)
        end=tokens[last].start if last<len(tokens) else len(text)
        if any(a < end and b > t.end for a,b in ranges):
            continue
        active=any(x.kind not in ('comment','break') and
                   (x.kind!='text' or text[x.start:x.end].strip()) and
                   not (x.kind=='command' and x.name in _METADATA)
                   for x in tokens[i+1:last])
        if active:
            ranges.append((t.end,end))
    return sorted(ranges)


def extract_bibliography_blocks(gathered: GatherResult) -> list[BibliographyBlock]:
    """Keep active thebibliography/bibitem blocks verbatim, never an appendix.

    Literal/comment examples do not declare references. Missing external bib
    declarations stay in gathered.bib_paths for Nguyên; they are not fake blocks.
    """
    tokens = _tokens(gathered.latex, declarations(gathered.latex))
    pairs,_ = _environment_pairs(tokens)
    source = _SourceIndex(gathered.source_map)
    return [BibliographyBlock(raw=gathered.latex[a:b], source_spans=source.ranges(a,b))
            for a,b in _bib_ranges(gathered.latex,tokens,pairs)]


class _Parser:
    def __init__(self, gathered: GatherResult, declared: Declarations):
        self.g = gathered
        self.text = gathered.latex
        self.declared = declared
        from .plain_tex import prepare as prepare_plain
        self.plain=prepare_plain(gathered,declared)
        self.safe_body_declarations = safe_body_declarations(self.text, declared)
        self.tokens = _tokens(self.text, declared)
        if self.plain:
            self.tokens.extend((Token('begin',self.plain.start-1,self.plain.start,'document'),
                                Token('end',self.plain.end,self.plain.end,'document')))
            self.tokens.sort(key=lambda t:(t.start,0 if t.kind in ('begin','end') and t.start==t.end else 1))
        self.starts = [t.start for t in self.tokens]
        self.pairs, self.env_errors = _environment_pairs(self.tokens)
        self.source = _SourceIndex(gathered.source_map)
        self.nodes: list[RawNode] = []
        self.children: dict[str,list[RawNode]] = defaultdict(list)
        self.diagnostics = list(gathered.version_input.diagnostics)
        self.diagnostics.extend(d for d in gathered.diagnostics if d not in self.diagnostics)
        self.bibs = _bib_ranges(self.text,self.tokens,self.pairs)
        self.bib_by_start = {a:b for a,b in self.bibs}
        # A References heading is omitted, but the next real heading/appendix
        # resumes the body. Unwrapped reference prose remains raw for review.
        boundaries = [i for i,t in enumerate(self.tokens) if
            (t.kind=='command' and (t.name in _HEADINGS or t.name=='appendix')) or
            (t.kind=='end' and t.name=='document')]
        self.reference_sections = {}
        for k,i in enumerate(boundaries):
            t = self.tokens[i]
            if t.kind=='command' and t.name in _HEADINGS and _title(self.text,t).casefold() in _REF_TITLES:
                end = self.tokens[boundaries[k+1]].start if k+1<len(boundaries) else len(self.text)
                self.reference_sections[t.start] = end
        self.layout_command_ends = {}
        for t in self.tokens:
            if t.kind != 'command' or t.name != 'twocolumn':
                continue
            after = t.end
            while after < len(self.text) and self.text[after].isspace():
                after += 1
            if after < len(self.text) and self.text[after] == '[':
                end, valid = group_end(self.text, after, '[', ']')
                if valid and _icml_frontmatter(self.text[after+1:end-1]):
                    self.layout_command_ends[t.start] = end
            else:
                self.layout_command_ends[t.start] = t.end
        for match in re.finditer(
                r'\\ifCLASSOPTIONcaptionsoff\b\s*\\(?:newpage|clearpage)\b\s*\\fi\b', self.text):
            self.layout_command_ends[match.start()] = match.end()
        self.cjk_body_starts = {}
        for i,t in enumerate(self.tokens):
            if t.kind != 'begin' or t.name != 'CJK*' or i not in self.pairs:
                continue
            after = t.end
            for _ in range(2):
                while after < len(self.text) and self.text[after].isspace():
                    after += 1
                if after >= len(self.text) or self.text[after] != '{':
                    break
                after, valid = group_end(self.text, after)
                if not valid:
                    break
            else:
                if after <= self.tokens[self.pairs[i]].start:
                    self.cjk_body_starts[t.start] = after
        self.restatable_macros = set()
        for i,t in enumerate(self.tokens):
            if t.kind != 'begin' or t.name != 'restatable' or i not in self.pairs:
                continue
            # The merged lexer consumes the complete restatable header. Read
            # its arguments from the source instead of expecting group tokens
            # after begin, preserving the upstream generated-command policy.
            pos=t.argument[1]+1 if t.argument else t.end
            while pos<len(self.text) and self.text[pos].isspace():pos+=1
            if pos<len(self.text) and self.text[pos]=='[':
                pos,valid=group_end(self.text,pos,'[',']')
                if not valid:continue
            groups=[]
            for _ in range(2):
                while pos<len(self.text) and self.text[pos].isspace():pos+=1
                if pos>=len(self.text) or self.text[pos]!='{':break
                end,valid=group_end(self.text,pos)
                if not valid:break
                groups.append(self.text[pos+1:end-1].strip());pos=end
            if len(groups)==2 and groups[1].isidentifier():
                self.restatable_macros.add(groups[1])
        self.mask = []
        leaf_end = 0
        metadata_end = 0
        layout_end = 0
        cjk_args_end = 0
        for i,t in enumerate(self.tokens):
            if t.start < max(metadata_end,layout_end,cjk_args_end):
                continue
            if t.kind=='begin' and (t.name in MATH_ENVS or
                    (t.name in _FLOATS|self.declared.floats and t.name not in self.declared.environments)):
                closing=self.pairs.get(i)
                leaf_end=max(leaf_end,self.tokens[closing].end if closing is not None else len(self.text))
            if t.start < leaf_end:
                # Formula/float leaves keep their exact raw content. Their
                # containers must keep the same labels/layout/comments too.
                continue
            if t.kind == 'begin' and t.name in _LISTS:
                after = t.end
                while after < len(self.text) and self.text[after].isspace():
                    after += 1
                if after < len(self.text) and self.text[after] == '[':
                    end, valid = group_end(self.text, after, '[', ']')
                    if valid and _layout_list_options(self.text[after+1:end-1]):
                        layout_end = end
                        self.mask.append((after, end))
                        continue
            if t.start in self.layout_command_ends:
                layout_end = self.layout_command_ends[t.start]
                self.mask.append((t.start,layout_end))
                continue
            if t.start in self.cjk_body_starts:
                cjk_args_end = self.cjk_body_starts[t.start]
                self.mask.append((t.end,cjk_args_end))
                continue
            if t.kind == 'begin' and t.name in _METADATA_ENVS and i in self.pairs:
                metadata_end = self.tokens[self.pairs[i]].end
                self.mask.append((t.start,metadata_end))
                continue
            if (t.kind=='command' and t.name=='textcolor' and
                    t.name not in self.declared.bodies and t.name not in self.declared.opaque_macros):
                try:
                    spans,stop=arguments(self.text,t.start,t.name)
                    if not self.text[slice(*spans[1])].strip():
                        self.mask.append((t.start,stop));continue
                except ValueError:pass
            if t.kind in ('comment','group_delimiter','declaration','layout') or (t.kind == 'command' and t.name in _METADATA and not (t.name in PACKAGE_METADATA and (t.name in self.declared.at(t.start).bodies or t.name in self.declared.at(t.start).opaque_macros))):
                self.mask.append((t.start,t.end))
        self.mask_ends = [b for a,b in self.mask]
        self.reported = set()

    def report(self, token: Token, message: str, code: str = 'UNSUPPORTED_CONTENT', *, severity: str = 'error') -> None:
        key = token.start,message,code
        if key in self.reported:
            return
        self.reported.add(key)
        spans = self.source.ranges(token.start,token.end)
        self.diagnostics.append(Diagnostic(code=code,severity=severity,message=message,
            arxiv_id=self.g.version_input.arxiv_id,version=self.g.version_input.version,
            path=spans[0].path if spans else None,offset=spans[0].start if spans else None))

    def content(self, start: int, end: int) -> str:
        """Mask inactive material with spaces, keeping the original offset grid."""
        parts = []
        cursor = start
        i = bisect_right(self.mask_ends,start)
        while i < len(self.mask):
            a,b = self.mask[i]
            if a >= end:
                break
            a,b = max(start,a),min(end,b)
            parts.append(self.text[cursor:a])
            parts.append(''.join('\n' if c=='\n' else '\r' if c=='\r' else ' ' for c in self.text[a:b]))
            cursor=b; i+=1
        parts.append(self.text[cursor:end])
        return ''.join(parts)

    def add(self, kind: str, parent: str | None, start: int, end: int, *,
            content: str | None = None, level: int | None = None, subtype: str | None = None) -> RawNode:
        local = 'r' if parent is None else f'n{len(self.nodes):06d}'
        node = RawNode(local_id=local,parent_local_id=parent,kind=kind,
            content=self.content(start,end).strip() if content is None else content,
            position=len(self.children[parent]),source_spans=self.source.ranges(start,end),
            heading_level=level,subtype=subtype)
        self.nodes.append(node)
        self.children[parent].append(node)
        return node

    def prose(self, start: int, end: int, parent: str) -> None:
        text = self.content(start,end)
        a,b=0,len(text)
        while a < b and text[a].isspace(): a+=1
        while b > a and text[b-1].isspace(): b-=1
        if a == b:
            return
        paragraph = self.add('paragraph',parent,start+a,start+b,content=text[a:b])
        for x,y in _sentence_ranges(text[a:b],literal_envs=self.declared.listings):
            self.add('sentence',paragraph.local_id,start+a+x,start+a+y,content=text[a+x:a+y])

    def check_prose_token(self, t: Token) -> None:
        """Apply the same supported-command policy to prose and explicit labels."""
        declared=self.declared.at(t.start)
        if t.kind=='literal' and t.name=='tcblisting':
            self.report(t, 'Verbatim tcblisting retained for review')
            return
        if t.kind=='command' and t.name in PACKAGE_ARITIES and (t.name in declared.bodies or t.name in declared.opaque_macros):
            if declared.inline(t.name) and t.name not in declared.opaque_macros:
                self.report(t,'Source-defined package override retained: '+t.name,'MACRO_PRESERVED',severity='warning')
            else:self.report(t,'Unsupported package-command override: '+t.name)
            return
        if t.kind=='command' and t.name in ACRONYM_COMMANDS:
            try:
                spans,_=arguments(self.text,t.start,t.name)
                key=self.text[slice(*spans[0])].strip()
                if key not in declared.acronyms or key in declared.ambiguous_acronyms:
                    raise ValueError('Acronym has no unique source definition: '+key)
            except ValueError as exc:self.report(t,str(exc))
            return
        if t.kind=='command' and t.name in TEXT_ARITIES:
            try:
                arguments(self.text,t.start,t.name)
                if t.name in ('SI','qty','SIrange','qtyrange','si','unit','num','numrange','numlist','ce'):
                    validate_unit_call(self.text,t.start,t.name,self.declared)
            except ValueError as exc:self.report(t,str(exc))
            return
        if t.kind=='command' and t.name not in _PROSE_COMMANDS and t.name not in _METADATA and len(t.name)>1:
            if t.name in declared.environments:
                self.report(t,'Declared environment command retained: '+t.name,'MACRO_PRESERVED',severity='warning')
            elif declared.inline(t.name):
                self.report(t,'Declared inline macro \\'+t.name+' retained with its raw arguments',
                            'MACRO_PRESERVED',severity='warning')
            elif t.name in self.restatable_macros:
                self.report(t, 'Restatable theorem command \\' + t.name + ' retained in prose',
                            'MACRO_PRESERVED', severity='warning')
            else:
                self.report(t,'Unexpanded command \\'+t.name+'; raw arguments retained')
        elif t.kind=='declaration':
            if numbering_definition(self.text,t):
                self.report(t,'Counter/layout definition retained: '+self.text[t.start:t.end],
                            'LAYOUT_PRESERVED',severity='warning')
                return
            if t.start in self.safe_body_declarations:
                self.report(t,'Source declaration retained with proven use/scope',
                            'MACRO_PRESERVED',severity='warning')
                return
            raw = self.text[slice(*t.argument)] if t.argument else ''
            target_name = raw.lstrip('\\').strip('{ }\\')
            if target_name in _LAYOUT_DECLARATION_TARGETS:
                self.report(t, 'Layout declaration \\' + target_name + ' retained in source; spacing needs normalization', 'LAYOUT_PRESERVED', severity='warning')
            elif target_name and declared.inline(target_name):
                self.report(t, 'Declared inline macro \\' + target_name + ' retained in source', 'MACRO_PRESERVED', severity='warning')
            else:
                self.report(t,'Body-local macro definition retained in source; dynamic scope needs review')

    def body(self, lo: int, hi: int, parent: str, *, headings: bool = True) -> None:
        i = bisect_right(self.starts,lo-1)
        cursor = lo
        heading_stack: list[tuple[int,str]] = []
        def current():
            return heading_stack[-1][1] if heading_stack else parent
        while i < len(self.tokens) and self.tokens[i].start < hi:
            t=self.tokens[i]
            if t.start < cursor:
                i+=1; continue
            layout_end = self.layout_command_ends.get(t.start)
            if layout_end is not None:
                self.prose(cursor,t.start,current())
                cursor=min(layout_end,hi)
                i=bisect_right(self.starts,cursor-1)
                continue
            skip = self.bib_by_start.get(t.start)
            reference_end = self.reference_sections.get(t.start)
            if reference_end is not None:
                self.prose(cursor,t.start,current())
                cursor=min(reference_end,hi)
                i=bisect_right(self.starts,cursor-1)
                continue
            structural = skip is not None or t.kind in ('block','begin','end','break','float_command','literal_heading') or (
                t.kind=='command' and (t.name in _HEADINGS or t.name in ('par','appendix','appendices','item')))
            if t.malformed:
                self.report(t,'Unterminated '+(t.name or t.kind))
            if structural:
                self.prose(cursor,t.start,current())
                if skip is not None:
                    cursor=min(skip,hi)
                    i=bisect_right(self.starts,cursor-1); continue
                if t.kind=='command' and t.name in _HEADINGS:
                    title=t.name.capitalize() if t.name in ('acknowledgments','acknowledgements') else _title(self.text,t)
                    if title.casefold() not in _REF_TITLES:
                        level=_HEADINGS[t.name]
                        while heading_stack and heading_stack[-1][0]>=level: heading_stack.pop()
                        h=self.add('heading',current(),t.start,t.end,content=title,level=level)
                        if not title:
                            self.report(t,'Heading has no readable title')
                        heading_stack.append((level,h.local_id))
                    cursor=t.end
                elif t.kind=='literal_heading':
                    heading_stack.clear()
                    h=self.add('heading',parent,t.start,t.end,content='Acknowledgments',level=1)
                    heading_stack.append((1,h.local_id));cursor=t.end
                elif t.kind=='float_command':
                    try:
                        if self.declared.plain_family=='harvmac' and t.name=='ifig':macro_arguments(self.text,t.start,t.name,self.declared)
                        else:arguments(self.text,t.start,t.name)
                    except ValueError as exc:self.report(t,str(exc))
                    self.add('figure',current(),t.start,t.end,content=self.text[t.start:t.end],subtype=t.name)
                    cursor=t.end
                elif t.kind=='block':
                    self.add('block_formula',current(),t.start,t.end,content=self.text[t.start:t.end],subtype=t.name)
                    cursor=t.end
                elif t.kind=='begin':
                    close=self.pairs.get(i)
                    close_token=self.tokens[close] if close is not None else None
                    stop=min(close_token.end if close_token else hi,hi)
                    inner_end=min(close_token.start if close_token else hi,hi)
                    if t.name in _METADATA_ENVS and close_token is not None:
                        pass
                    elif t.name=='CJK*' and t.start in self.cjk_body_starts:
                        self.body(self.cjk_body_starts[t.start],inner_end,current(),headings=headings)
                    elif t.name in MATH_ENVS or (t.name in _FLOATS|self.declared.floats and t.name not in self.declared.environments):
                        kind='block_formula' if t.name in MATH_ENVS and t.name!='math' else 'figure'
                        if t.name=='math':
                            self.prose(t.start,stop,current())
                        else:
                            subtype='table' if t.name.lower().startswith(('table','tabular','longtable','deluxetable','sidewaystable','wraptable')) else t.name
                            self.add(kind,current(),t.start,stop,content=self.text[t.start:stop],subtype=subtype)
                            if not self.text[t.start:t.end].startswith('\\begin'):
                                self.report(t,'Declared math alias parsed as '+t.name+'; raw delimiters need normalization',
                                            'MATH_ALIAS_PRESERVED',severity='warning')
                    elif t.name in _LISTS:
                        self.list_body(i,close,current(),stop)
                    elif t.name=='document':
                        self.body(t.end,inner_end,current())
                    else:
                        if t.name in self.declared.environment_headers and t.rendered_argument:
                            paragraph=self.add('paragraph',current(),t.start,t.end,content=t.rendered_argument)
                            self.add('sentence',paragraph.local_id,t.start,t.end,content=t.rendered_argument)
                        if t.name in BOX_ENVS:
                            # Token.end includes options only after they have been
                            # proved static; recover title from the original header.
                            opening=self.text.find('}',t.start)+1
                            _,title,known=box_header(self.text,opening)
                            if not known:self.report(t,'Unsupported dynamic box options retained')
                            if known and title:self.body(*title,current(),headings=False)
                        if t.name not in _TRANSPARENT and t.name not in self.declared.environments:
                            self.report(t,'Unsupported environment '+t.name+'; raw body retained')
                        self.body(t.end,inner_end,current(),headings=headings)
                    cursor=stop
                    i=bisect_right(self.starts,cursor-1); continue
                elif t.kind=='end':
                    self.report(t,'Unexpected environment end '+t.name)
                    cursor=t.end
                elif t.kind=='command' and t.name=='item':
                    self.report(t,'Item outside a list')
                    cursor=t.end
                elif t.kind=='command' and t.name in ('appendix','appendices'):
                    heading_stack.clear()
                    cursor=t.end
                else:
                    cursor=t.end
            else:
                self.check_prose_token(t)
            i+=1
        self.prose(cursor,hi,current())

    def list_body(self, begin: int, close: int | None, parent: str, stop: int) -> None:
        t=self.tokens[begin]
        last=close if close is not None else bisect_right(self.starts,stop-1)
        inner_end=self.tokens[close].start if close is not None else stop
        list_node=self.add('itemize',parent,t.start,stop,subtype=t.name)
        actions=counter_actions(self.text[t.start:stop])
        restored=list(list_node.content)
        for _,_,_,a,b in actions:restored[a:b]=self.text[t.start+a:t.start+b]
        list_node.content=''.join(restored)
        valid_counters={t.start+a for _,_,_,a,b in actions}
        items=[]; i=begin+1
        while i < last:
            token=self.tokens[i]
            if token.kind=='command' and token.name=='item':
                items.append(i)
            if t.name in ('enumerate','compactenum','enumerate*','inparaenum') and token.kind=='command' and token.name=='setcounter' and token.start not in valid_counters:
                self.report(token,'Enumeration counter change requires review')
            if token.kind=='begin' and i in self.pairs:
                i=self.pairs[i]+1
            else:
                i+=1
        first=self.tokens[items[0]].start if items else inner_end
        prefix=self.content(t.end,first).strip()
        # List placement options are not prose. Any genuine pre-item text must survive.
        prefix=re.sub(r'^\[[^\]]*\]\s*','',prefix)
        option_start=self.text.find('[',t.argument[1]+1 if t.argument else t.end,t.end)
        if option_start>=0:
            option=self.text[option_start+1:t.end-1]
            legacy_numbering=(t.name in ('enumerate','compactenum') and
                              re.fullmatch(r'\((?:\{?[A-Za-z]\}?\d*|[ivxIVX]+)\)',option.strip()))
            if not _supported_list_options(option) and not legacy_numbering:
                self.report(t,'Semantic list options retained in raw content; normalizer support required')
        if prefix:
            self.report(t,'Text before first list item retained in a synthetic item')
            item=self.add('item',list_node.local_id,t.end,first,content=prefix)
            self.prose(t.end,first,item.local_id)
        for offset,idx in enumerate(items):
            it=self.tokens[idx]
            end=self.tokens[items[offset+1]].start if offset+1<len(items) else inner_end
            # Labels are semantic content; make them an explicit first sentence.
            a=it.argument[0] if it.argument else it.end
            content=self.content(a,end).strip()
            if it.argument:
                label=_title(self.text,it)
                content=label+' '+self.content(it.end,end).strip()
                label_raw=self.text[slice(*it.argument)]
                for label_token in scan(label_raw,arities=self.declared.arities,optional_names=self.declared.defaults):
                    shifted=replace(label_token,start=it.argument[0]+label_token.start,end=it.argument[0]+label_token.end)
                    if label_token.malformed or label_token.kind in ('begin','end','block'):
                        self.report(shifted,'Unsupported structure or malformed content in item label')
                    else:
                        self.check_prose_token(shifted)
                self.report(it,'Explicit item label retained in item content', 'LIST_LABEL_PRESERVED',severity='warning')
            if not content:
                self.report(it,'Empty list item omitted from semantic tree')
                continue
            item=self.add('item',list_node.local_id,a,end,content=content)
            if it.argument:
                label=_title(self.text,it)
                if label:
                    self.add('sentence',item.local_id,*it.argument,content=label)
            self.body(it.end,end,item.local_id,headings=False)
            if not self.children[item.local_id]:
                self.report(it,'Item contains only empty structural wrappers; omitted from semantic tree')
                self.nodes.remove(item)
                self.children[list_node.local_id].remove(item)
        if not self.children[list_node.local_id]:
            self.report(t,'Empty list has no semantic items')
            self.nodes.remove(list_node)
            self.children[parent].remove(list_node)

    def run(self) -> VersionTree:
        starts=[i for i,t in enumerate(self.tokens) if t.kind=='begin' and t.name=='document']
        if not starts:
            self.report(Token('text',0,len(self.text)),'No document environment in gathered source','PARSE_FATAL')
            return self.finish('failed',None)
        begin=starts[0]; token=self.tokens[begin]; close=self.pairs.get(begin)
        hi=self.tokens[close].start if close is not None else len(self.text)
        self.add('document',None,token.end,hi,content=f'Version {self.g.version_input.version} root')
        for t in self.env_errors:
            if token.start<=t.start<=hi:
                self.report(t,'Unbalanced environment '+t.name)
        self.body(token.end,hi,'r')
        status='partial' if self.g.status=='partial' or any(d.severity=='error' for d in self.diagnostics) else 'parsed'
        return self.finish(status,'r')

    def finish(self, status: str, root: str | None) -> VersionTree:
        v=self.g.version_input
        return VersionTree(arxiv_id=v.arxiv_id,version=v.version,root_local_id=root,nodes=self.nodes,
            bibliography_blocks=[BibliographyBlock(raw=self.text[a:b],source_spans=self.source.ranges(a,b)) for a,b in self.bibs],
            status=status,source_fingerprint=v.source_fingerprint,diagnostics=self.diagnostics)


def parse_version(gathered: GatherResult, *, macro_context: Declarations | None = None) -> VersionTree:
    """Build an ordered occurrence tree, preserving raw component content and spans.

    Production IDs are r/n000001/... in preorder. Inline math stays in sentences;
    display math and figures/tables are leaves. References are retained separately.
    parsed here is provisional: bibliography, normalization and final validation
    determine publication quality. The input and raw files are never modified.
    """
    v=gathered.version_input
    status = ('empty_no_tex' if v.source_status=='no_tex' else
              'blocked_input' if v.source_status=='blocked' else
              gathered.status if gathered.status in ('empty_no_tex','blocked_input','failed') else None)
    if status:
        diagnostics=list(v.diagnostics)
        diagnostics.extend(d for d in gathered.diagnostics if d not in diagnostics)
        return VersionTree(arxiv_id=v.arxiv_id,version=v.version,root_local_id=None,nodes=[],bibliography_blocks=[],
                           status=status,source_fingerprint=v.source_fingerprint,diagnostics=diagnostics)
    declared = macro_context if macro_context is not None else declarations(gathered.latex)
    parser = _Parser(gathered, declared)
    try:
        return parser.run()
    except RecursionError:
        # TeX can nest arbitrarily. Do not publish a truncated, seemingly valid
        # tree or crash the remaining publications at Python's recursion limit.
        parser.nodes.clear()
        parser.report(Token('text',0,len(gathered.latex)),
                      'Structural nesting exceeds the supported recursion depth','PARSE_FATAL')
        return parser.finish('failed',None)
