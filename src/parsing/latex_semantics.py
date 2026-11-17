"""Explicit package syntax and source-backed acronym expansion; no TeX execution.

Command signatures follow the acronym/acro and siunitx manuals on CTAN. Unknown
unit expressions and undefined acronyms are retained as errors, never guessed.
"""
from __future__ import annotations
import re
from collections import defaultdict, deque
from .khang_lex import scan, group_end, _argument_space

METADATA_ARITIES = dict(address=1, subjclass=1, preprint=1, correspondingauthor=1,
    markboth=2, IEEEpubid=1, providecolor=3, crefalias=2, affiliation=1,
    email=1, affil=1, ead=1, acknowledgments=0, acknowledgements=0,
    balance=0, raggedbottom=0, sloppy=0, fussy=0, sep=0, nolinenumbers=0,
    linenumbers=0, pagenumbering=1, firstpage=1, journal=1,
    shorttitle=1,shortauthors=1,tnotetext=1,cortext=1,fntext=1,credit=1,
    tnotemark=0,cormark=0,fnmark=0,corref=1,fnref=1,WriteBookmarks=0,
    phantom=1,hphantom=1,vphantom=1,sisetup=1,makeatletter=0,makeatother=0,typeout=1)
TEXT_ARITIES = dict(abstract=1, IEEEPARstart=2, texorpdfstring=2, textcolor=2, ensuremath=1,
    nameref=1, hyperlink=2, rule=2, ion=2,
    SI=2, qty=2, SIrange=3, qtyrange=3, num=1, numrange=2, numlist=1,
    si=1, unit=1, ce=1, bmhead=1)
SYMBOLS = dict(AA='Å', aa='å', AE='Æ', ae='æ', OE='Œ', oe='œ', ss='ß',
    textdegree='°', degree='°', textperthousand='‰', textmu='µ',
    texttimes='×', textsimeq='≃', textless='<', textgreater='>', pounds='£')
ACRONYM_COMMANDS = frozenset(('ac','acs','acl','acf','acp','acsp','aclp','acfp',
    'Ac','Acs','Acl','Acf','Acp','Acsp','Aclp','Acfp',
    'gls','Gls','glspl','Glspl','glsentryshort','glsentrylong',
    'acfi','Acfi','acfip','Acfip','acsu','aclu','Aclu'))
ACRONYM_DEFS = dict(acro=2, newacro=2, newacronym=3, acrodef=2, DeclareAcronym=2)
PLURAL_DEFS=frozenset(('acroplural','newacroplural','acrodefplural'))
ACRONYM_STATE=dict(acreset=1,acresetall=0,acused=1,acusedall=0,
    glsreset=1,glsresetall=0,glsunset=1,glsunsetall=0)
METADATA_ARITIES.update({name:arity for name,arity in ACRONYM_DEFS.items() if name!='acro'})
METADATA_ARITIES.update({name:2 for name in PLURAL_DEFS})
METADATA_ARITIES.update(ACRONYM_STATE)
CITATION_SINGLE=frozenset(('citetalias','citepalias','citenum','onlinecite','shortcite','citeA',
    'citeposs','npautocite','citetitle','citeyear','citeauthor','citeyearpar','Cite','Citep','Citet'))
CITATION_MULTI=frozenset(('cites','parencites','textcites','autocites','footcites','smartcites'))
METADATA_ARITIES.update(dict(defcitealias=2,bstctlcite=1,setcitestyle=1))
METADATA_ARITIES.update(dict(institute=1,authorrunning=1,titlerunning=1,
    pacs=1,subtitle=1,printcredits=0,backmatter=0,frontmatter=0,
    qedhere=0,indent=0,allowbreak=0,selectfont=0,allowdisplaybreaks=0,
    captionsetup=1,hypersetup=1,lhead=1,rhead=1,chead=1,lfoot=1,rfoot=1,cfoot=1,
    numberwithin=2,refstepcounter=1,enlargethispage=1,theoremstyle=1,collaboration=1,printccsdesc=0))
METADATA_ARITIES.update({name:0 for name in ('LARGE','huge','Huge','sf','tt','sc','sl','em','bf','it','rm')})
ARITIES = {**METADATA_ARITIES, **TEXT_ARITIES, **{k:0 for k in SYMBOLS},
           **{k:1 for k in ACRONYM_COMMANDS}, **ACRONYM_DEFS,
           'includegraphics':1, 'captionof':2, 'href':2, 'begingroup':0, 'endgroup':0,
    'subfloat':1,'subcaptionbox':2,'resizebox':3,'scalebox':2,'rotatebox':2,
    'raisebox':2,'parbox':2,
    'color':1,'fontsize':2,'scalefont':1,'addcontentsline':3,'counterwithin':2,'counterwithout':2,
    'addtocontents':2,'DeclareFloatingEnvironment':1,'teaser':1,
           **{name:1 for name in CITATION_SINGLE|CITATION_MULTI}}
FLOAT_COMMANDS=frozenset(('includegraphics','captionof','subfloat','subcaptionbox','resizebox','scalebox','rotatebox','teaser'))
OPTIONAL = frozenset((*CITATION_SINGLE,*CITATION_MULTI,*ACRONYM_COMMANDS, *ACRONYM_DEFS,*PLURAL_DEFS,*FLOAT_COMMANDS,
    'tnotetext','cortext','fntext','tnotemark','cormark','fnmark','affiliation', 'SI','qty','SIrange',
    'qtyrange','num','numrange','numlist','si','unit','ce','captionof','includegraphics','subjclass','textcolor'))
OPTIONAL = OPTIONAL | frozenset(('captionsetup','allowdisplaybreaks','enlargethispage'))
OPTIONAL = OPTIONAL | frozenset(('color','raisebox','parbox','rule','collaboration','DeclareFloatingEnvironment'))
TRANSPARENT_ENVS = frozenset(('small','large','Large','scriptsize','footnotesize',
    'normalsize','tiny','acronym','spacing','tcolorbox','mdframed','adjustwidth','adjustwidth*','landscape'))
UNIT_COMMANDS = frozenset(('metre','meter','second','ampere','kelvin','mole','candela',
    'gram','kilogram','hertz','newton','pascal','joule','watt','coulomb','volt','farad',
    'ohm','siemens','weber','tesla','henry','lumen','lux','becquerel','gray','sievert',
    'katal','radian','steradian','degree','degreeCelsius','celsius','liter','litre',
    'minute','hour','day','year','electronvolt','dalton','atomicmassunit','angstrom',
    'bar','barn','bohr','clight','debye','hartree','neper','bel','decibel','percent',
    'arcminute','arcsecond','astronomicalunit','nauticalmile','knot','hectare','tonne',
    'bit','byte','baud','sample','pixel','rpm','ppm','ppb','torr','mmHg','gauss',
    'kilo','mega','giga','tera','peta','exa','zetta','yotta','ronna','quetta','hecto','deca',
    'deci','centi','milli','micro','nano','pico','femto','atto','zepto','yocto','ronto','quecto',
    'kibi','mebi','gibi','tebi','per','squared','cubed','tothe','raiseto','of','cancel',
    'square','cubic','s','m','kg','g','K','A','Hz','J','W','V','Pa','N','eV',
    'mm','cm','km','ms','us','ns','nm','um','kHz','MHz','GHz','dB','dBm',
    'text','mathrm','mathsf','mathit','textnormal'))
_COMMAND = re.compile(r'\\([A-Za-z@]+|[^A-Za-z@])')

_MATH_LAYOUT = re.compile(r'\\(?:arraycolsep|jot|leftskip|rightskip|baselineskip|abovedisplayskip|belowdisplayskip|'
    r'abovedisplayshortskip|belowdisplayshortskip)\b\s*=?\s*'
    r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*(?:pt|pc|in|bp|cm|mm|dd|cc|sp|ex|em)(?![A-Za-z])')


def math_layout_end(text: str,start: int) -> int | None:
    """Only literal spacing assignments; never consume following prose."""
    match=_MATH_LAYOUT.match(text,start)
    return match.end() if match else None


def literal_roman(text: str, start: int) -> tuple[str, int] | None:
    """Evaluate the literal Roman-number idiom, never an arbitrary expansion."""
    match = re.match(r'\\uppercase\s*\\expandafter\s*\{\s*\\romannumeral\s*([0-9]{1,4})'
                     r'\s*(?:\\relax\s*)?\}', text[start:start+100])
    if not match or not 0 < int(match[1]) < 4000:
        return None
    number = int(match[1])
    parts = []
    for value, symbol in ((1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),
                          (50,'L'),(40,'XL'),(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')):
        count, number = divmod(number, value)
        parts.append(symbol * count)
    return ''.join(parts), start+match.end()


def static_layout_end(text: str, start: int, name: str) -> int | None:
    """Recognize non-body counter and table-of-contents directives."""
    if name not in ('addcontentsline','addtocontents','counterwithin','counterwithout','vspace','hspace'):
        return None
    try:
        spans, end = arguments(text, start, name, arity=1 if name in ('vspace','hspace') else None)
    except ValueError:
        return None
    values = [text[a:b].strip() for a,b in spans]
    if name in ('vspace','hspace'):
        return end if re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*(?:pt|pc|in|bp|cm|mm|dd|cc|sp|ex|em)',values[0]) else None
    if name == 'addcontentsline':
        destinations = {'toc':{'part','chapter','section','subsection','subsubsection','paragraph'},
                        'lof':{'figure'},'lot':{'table'}}
        return end if values[1] in destinations.get(values[0], ()) else None
    if name == 'addtocontents':
        counter = re.fullmatch(r'(?:\\protect\s*)?\\setcounter\s*\{tocdepth\}\s*\{[+-]?\d+\}',values[1])
        return end if values[0]=='toc' and counter else None
    return end if all(re.fullmatch(r'[A-Za-z@]+',value) for value in values) else None


def empty_prose(text: str,depth: int=0) -> bool:
    """Prove that formatting contributes no visible text; unknown calls aren't empty."""
    if depth>=32:return False
    wrappers={'mbox','textbf','textit','textup','textsl','textsc','textrm','textsf','texttt','emph','textnormal','underline'}
    for token in scan(text):
        if token.kind=='comment' or (token.kind=='text' and not text[token.start:token.end].strip()):continue
        if token.kind=='group' and empty_prose(text[token.start+1:token.end-1],depth+1):continue
        if token.kind=='command' and token.name in wrappers|{'textcolor','texorpdfstring'}:
            try:spans,_=arguments(text,token.start,token.name,arity=2 if token.name in ('textcolor','texorpdfstring') else 1)
            except ValueError:return False
            visible=spans[1] if token.name=='textcolor' else spans[0]
            if empty_prose(text[slice(*visible)],depth+1):continue
        return False
    return True


def arguments(text: str, start: int, name: str, *, arity: int | None = None) -> tuple[list[tuple[int,int]], int]:
    """Read mandatory group spans, retaining optional groups and all raw offsets."""
    command = _COMMAND.match(text, start)
    if command is None: raise ValueError('Expected command')
    cursor = command.end()
    if cursor < len(text) and text[cursor] == '*': cursor += 1
    spans=[]
    for _ in range(ARITIES.get(name,1) if arity is None else arity):
        cursor=_argument_space(text,cursor)
        while cursor<len(text) and text[cursor]=='[' and name in OPTIONAL:
            cursor,valid=group_end(text,cursor,'[',']')
            if not valid: raise ValueError('Unclosed optional argument')
            cursor=_argument_space(text,cursor)
        if cursor>=len(text):raise ValueError('Missing argument for \\'+name)
        if text[cursor]!='{':
            if name not in ('texorpdfstring','textcolor','IEEEPARstart') or text[cursor] in '}%':
                raise ValueError('Missing argument for \\'+name)
            control=_COMMAND.match(text,cursor)
            end=control.end() if control else cursor+1
            spans.append((cursor,end));cursor=end
            continue
        end,valid=group_end(text,cursor)
        if not valid: raise ValueError('Unclosed argument for \\'+name)
        spans.append((cursor+1,end-1));cursor=end
    return spans,cursor


def macro_arguments(text: str,start: int,name: str,context):
    """Read source-declared defaults and mandatory TeX tokens without execution.

    Explicit spans retain invocation provenance; an omitted default has no
    invented span. Parameter numbers continue after optional parameter #1.
    """
    command=_COMMAND.match(text,start)
    if command is None:raise ValueError('Expected declared macro')
    cursor=command.end();values={};spans=[];number=1
    if name in context.defaults:
        cursor=_argument_space(text,cursor)
        if cursor<len(text) and text[cursor]=='[':
            end,valid=group_end(text,cursor,'[',']')
            if not valid:raise ValueError('Unclosed macro optional argument')
            values['1']=text[cursor+1:end-1];spans.append((cursor+1,end-1));cursor=end
        else:values['1']=context.defaults[name]
        number=2
    for number in range(number,number+context.arities.get(name,0)):
        cursor=_argument_space(text,cursor)
        if cursor>=len(text) or text[cursor] in '}%':raise ValueError('Missing argument for \\'+name)
        if text[cursor]=='{':
            end,valid=group_end(text,cursor)
            if not valid:raise ValueError('Unclosed argument for \\'+name)
            span=(cursor+1,end-1)
        else:
            token=_COMMAND.match(text,cursor);end=token.end() if token else cursor+1
            span=(cursor,end)
        values[str(number)]=text[slice(*span)];spans.append(span);cursor=end
    return values,cursor,spans


def visible_tokens(text: str, offset: int=0, depth: int=0, context=None):
    """Visit prose arguments, excluding definitions, literal/math/URL content."""
    if depth>=64:raise ValueError('Prose nesting exceeds supported depth')
    from .khang_macros import MATH_ENVS
    arities={**ARITIES,**(context.arities if context else {})}
    math_depth=0
    float_depth=0
    for token in scan(text,arities=arities,optional_names=context.defaults if context else ()):
        if context and token.name in context.floats:
            if token.kind=='begin':float_depth+=1
            if token.kind=='end':float_depth=max(0,float_depth-1)
            continue
        if float_depth:
            continue
        if context and token.kind=='command' and token.name in context.math_aliases:
            kind,_=context.math_aliases[token.name]
            yield token,offset
            math_depth=max(0,math_depth+(1 if kind=='begin' else -1));continue
        if token.kind=='begin' and token.name in MATH_ENVS:
            yield token,offset
            math_depth+=1;continue
        if token.kind=='end' and token.name in MATH_ENVS:
            yield token,offset
            math_depth=max(0,math_depth-1);continue
        if math_depth:continue
        yield token,offset
        if context and token.kind=='command' and token.name in context.math_wrappers:continue
        if token.kind=='begin' and token.name in BOX_ENVS:
            _,title,known=box_header(text,token.argument[1]+1 if token.argument else token.end)
            if known and title:
                a,b=title;yield from visible_tokens(text[a:b],offset+a,depth+1,context)
        if token.kind=='begin' and context and token.name in context.environment_headers:
            from .environment_semantics import header
            try:_,_,spans=header(text,token,context)
            except ValueError:spans=[]
            for a,b in spans:yield from visible_tokens(text[a:b],offset+a,depth+1,context)
        if token.kind=='group':
            yield from visible_tokens(text[token.start+1:token.end-1],offset+token.start+1,depth+1,context)
        elif token.kind=='command' and token.name=='item' and token.argument:
            # The scanner owns the optional label. It is visible manuscript
            # content, so expand its inline macros in both list and item views.
            a,b=token.argument
            yield from visible_tokens(text[a:b],offset+a,depth+1,context)
        elif token.kind=='command' and (context and token.name in context.bodies or token.name not in (*METADATA_ARITIES,*ACRONYM_DEFS,
                *ACRONYM_COMMANDS,'url','path','nolinkurl','SI','qty','SIrange','qtyrange','si','unit','num','numrange','numlist','ce')):
            try:
                if context and token.name in context.bodies:
                    _,_,spans=macro_arguments(text,token.start,token.name,context)
                else:spans,_=arguments(text,token.start,token.name,arity=arities.get(token.name,1))
            except ValueError: continue
            for a,b in spans:
                if token.name in ('href','textcolor') and (a,b)==spans[0]: continue
                if token.name=='texorpdfstring' and (a,b)!=spans[0]: continue
                yield from visible_tokens(text[a:b],offset+a,depth+1,context)


def populate_acronyms(text: str, context) -> None:
    """Definitions are source evidence; first-use plans are immutable per document."""
    for token in scan(text,arities=ARITIES):
        if token.kind!='command' or token.name not in ACRONYM_DEFS: continue
        try: spans,_=arguments(text,token.start,token.name)
        except ValueError: continue
        values=[text[a:b].strip() for a,b in spans]
        key=values[0]
        if token.name=='newacronym': short,long=values[1:]
        elif token.name=='DeclareAcronym':
            fields={}
            # Balanced field splitting; declarations may use braces in values.
            cursor=0;start=0;parts=[];body=values[1]
            while cursor<len(body):
                if body[cursor]=='{': cursor,_=group_end(body,cursor)
                elif body[cursor]==',':parts.append(body[start:cursor]);cursor+=1;start=cursor
                else:cursor+=1
            parts.append(body[start:])
            for part in parts:
                k,sep,v=part.partition('=')
                if sep:fields[k.strip()]=v.strip().strip('{}')
            short,long=fields.get('short',''),fields.get('long','')
        else:
            short,long=key,values[1]
            # acronym's optional short form appears between key and long form.
            cursor=_argument_space(text,spans[0][1]+1)
            if cursor<len(text) and text[cursor]=='[':
                end,valid=group_end(text,cursor,'[',']')
                if valid:short=text[cursor+1:end-1]
        if key and short and long:
            value=(short,long)
            if key in context.acronyms and context.acronyms[key]!=value:
                context.ambiguous_acronyms.add(key)
            context.acronyms[key]=value
    for token in scan(text,arities=ARITIES):
        if token.kind!='command' or token.name not in PLURAL_DEFS:continue
        try:spans,_=arguments(text,token.start,token.name)
        except ValueError:continue
        key=text[slice(*spans[0])].strip();short=key+'s';long=text[slice(*spans[1])].strip()
        cursor=_argument_space(text,spans[0][1]+1)
        if cursor<len(text) and text[cursor]=='[':
            end,valid=group_end(text,cursor,'[',']')
            if valid:short=text[cursor+1:end-1]
        context.acronym_plurals[key]=(short,long)
    used=set()
    for token,offset in visible_tokens(text,context=context):
        if token.kind!='command':continue
        if token.name in ACRONYM_STATE:
            if token.name.endswith('all'):
                if 'reset' in token.name:used.clear()
                else:used.update(context.acronyms)
            else:
                try:state_args,_=arguments(text,offset+token.start,token.name)
                except ValueError:continue
                key=text[slice(*state_args[0])].strip()
                if 'reset' in token.name:used.discard(key)
                else:used.add(key)
            continue
        if token.name not in ACRONYM_COMMANDS:continue
        try:spans,end=arguments(text,offset+token.start,token.name)
        except ValueError:continue
        key=text[slice(*spans[0])].strip()
        if key not in context.acronyms or key in context.ambiguous_acronyms:continue
        short,long=context.acronyms[key];name=token.name.lower()
        plural=name.endswith('p') or name.endswith('pl')
        if plural:short,long=context.acronym_plurals.get(key,(short+'s',long+'s'))
        if name in ('acs','acsp','acsu','glsentryshort'):replacement=short
        elif name in ('acl','aclp','aclu','glsentrylong'):replacement=long
        elif name in ('acf','acfp','acfi','acfip') or key not in used:replacement=f'{long} ({short})'
        else:replacement=short
        if token.name[0].isupper():replacement=replacement[:1].upper()+replacement[1:]
        command=_COMMAND.match(text,offset+token.start)
        starred=text[command.end():command.end()+1]=='*'
        if not starred and name not in ('acs','acl','acsp','aclp','glsentryshort','glsentrylong'):
            used.add(key)
        context.acronym_events.append((offset+token.start,end,token.name,key,replacement))


def expand_acronyms(text: str, context, spans) -> str:
    choices=defaultdict(deque)
    for a,b,name,key,replacement in context.acronym_events:
        if any(s.flat_start is not None and s.flat_end is not None and s.flat_start<=a and b<=s.flat_end for s in spans):
            choices[(name,key)].append(replacement)
    edits=[]
    for token,offset in visible_tokens(text,context=context):
        if token.kind!='command' or token.name not in ACRONYM_COMMANDS:continue
        # Read the invocation against the original string at its global offset.
        args,end=arguments(text,offset+token.start,token.name)
        key=text[slice(*args[0])].strip();queue=choices[(token.name,key)]
        if not queue:raise ValueError('Acronym definition/use provenance unavailable: '+key)
        edits.append((offset+token.start,end,queue.popleft()))
    for a,b,value in reversed(sorted(edits)):text=text[:a]+value+text[b:]
    return text


def validate_unit_call(text: str, start: int, name: str, context) -> None:
    spans,_=arguments(text,start,name)
    for a,b in spans:
        for command in _COMMAND.findall(text[a:b]):
            if len(command)>1 and command not in UNIT_COMMANDS and not context.inline(command):
                raise ValueError('Unsupported unit/quantity argument command \\'+command)


BOX_ENVS=frozenset(('tcolorbox','mdframed'))
_BOX_KEYS=frozenset(('title','colback','colframe','coltitle','colbacktitle','fonttitle','fontupper','fontlower',
    'boxrule','boxsep','arc','outer arc','width','height','left','right','top','bottom',
    'before skip','after skip','enhanced','breakable','sharp corners','rounded corners',
    'titlerule','toptitle','bottomtitle','attach title to upper','title filled'))


def box_header(text: str, start: int) -> tuple[int,tuple[int,int]|None,bool]:
    """Read a box's static styling and its visible title, retaining title offsets."""
    start=_argument_space(text,start)
    if start>=len(text) or text[start]!='[':return start,None,True
    end,valid=group_end(text,start,'[',']')
    if not valid:return end,None,False
    title=None;known=True;cursor=first=start+1
    parts=[]
    while cursor<end-1:
        if text[cursor]=='{':cursor,valid=group_end(text,cursor)
        elif text[cursor]==',':parts.append((first,cursor));cursor+=1;first=cursor
        else:cursor+=1
    parts.append((first,end-1))
    for a,b in parts:
        key,separator,value=text[a:b].partition('=');key=key.strip()
        if not key:continue
        if key not in _BOX_KEYS:known=False
        if key=='title' and separator:
            v=a+text[a:b].index('=')+1
            while v<b and text[v].isspace():v+=1
            while b>v and text[b-1].isspace():b-=1
            if v<b and text[v]=='{':
                stop,ok=group_end(text,v)
                if not ok or stop!=b:known=False
                else:v+=1;b-=1
            title=(v,b)
    return end,title,known


def numbering_definition(text: str, token) -> bool:
    """Recognize only explicit counter-format/layout definitions, never prose macros."""
    from .khang_macros import declarations
    fragment=text[token.start:token.end];candidate=declarations(fragment)
    title_page = candidate.bodies.get('ps@titlepage')
    if title_page is not None:
        for part in scan(title_page):
            source=title_page[part.start:part.end].strip()
            if part.kind in ('comment','break') or not source:
                continue
            if (re.fullmatch(r'\\def\s*\\@(?:odd|even)(?:head|foot)\s*\{\s*\}',source)
                    or re.fullmatch(r'\\let\s*\\@mkboth\s*=?\s*\\@gobbletwo',source)
                    or re.fullmatch(r'\\let\s*\\(?:sub)?sectionmark\s*=?\s*\\Empty(?:Sub)?Sectionmark',source)):
                continue
            return False
        return True
    counters=('equation','figure','table','algorithm','footnote','section','subsection',
              'subsubsection','page','enumi','enumii','enumiii','enumiv')
    names={prefix+name for prefix in ('the','theH') for name in counters}
    for name,body in candidate.bodies.items():
        if candidate.arities.get(name,0)!=0:return False
        if name in ('arraystretch','baselinestretch') and re.fullmatch(r'\s*\d+(?:\.\d+)?\s*',body):return True
        if name not in names:return False
        allowed=names|{'arabic','roman','Roman','alph','Alph','fnsymbol'}
        if all(len(command)==1 or command in allowed for command in _COMMAND.findall(body)):return True
    return False


def layout_let_end(text: str, start: int) -> int | None:
    """PDF-bookmark/footnote-format bindings have no manuscript-body arguments."""
    match=re.match(r'\\let\s*\\([A-Za-z@]+)\s*=?\s*\\([A-Za-z@]+)',text[start:])
    if not match:return None
    targets={'WriteBookmarks','thefootnote','theHfootnote','oldthefootnote','oldtheHfootnote'}
    if match[1] in targets and match[2] in targets|{'relax'}:return start+match.end()
    return None


def expand_package_overrides(text: str,context,depth: int=0, source_spans=None) -> str:
    """Expand proven inline definitions; source signatures override package ones."""
    if depth>=32:raise ValueError('Package override expansion cycle/depth exceeded')
    edits=[];covered=-1;choices={};opaque_depth=0;opaque_until=-1
    if context.bindings:
        ranges=[(s.flat_start,s.flat_end) for s in (source_spans or [])
            if s.flat_start is not None and s.flat_end is not None]
        choices={name:deque(pos for pos in positions if any(a<=pos<b for a,b in ranges))
                 for name,positions in context.call_sites.items()}

    for token,offset in visible_tokens(text,context=context):
        start=offset+token.start;current=context
        from .khang_lex import FLOAT_ENVS
        if token.kind=='begin' and token.name in FLOAT_ENVS:opaque_depth+=1
        if token.kind=='end' and token.name in FLOAT_ENVS:opaque_depth=max(0,opaque_depth-1)
        if token.kind=='command' and token.name in FLOAT_COMMANDS:opaque_until=max(opaque_until,offset+token.end)
        if token.kind!='command':continue
        if context.bindings and token.name in context.call_sites:
            queue=choices.get(token.name)
            if not queue:raise ValueError('Macro scope provenance unavailable: '+token.name)
            current=context.at(queue.popleft())
        if start<covered:continue
        if token.name in current.opaque_macros:
            if token.name in ARITIES:raise ValueError('Opaque package-command redefinition: '+token.name)
            continue
        if token.name not in current.bodies:continue
        if not current.inline(token.name):
            if token.name in ARITIES:raise ValueError('Structural package-command override requires its declared context: '+token.name)
            continue
        values,end,_=macro_arguments(text,start,token.name,current)
        if re.search(r'#(?![1-9])',current.bodies[token.name]):raise ValueError('Unsupported literal macro parameter')
        from .khang_macros import _UNSAFE
        from .hierarchy import _PROSE_COMMANDS
        used=set(re.findall(r'#([1-9])',current.bodies[token.name]))
        for number in used:
            if number not in values:raise ValueError('Undeclared macro parameter #'+number)
            for part,_ in (() if opaque_depth or start<opaque_until else visible_tokens(values[number],context=current)):
                if (part.kind in ('begin','end','block','declaration','break') or
                        part.kind=='command' and _UNSAFE.search('\\'+part.name)):
                    raise ValueError('Structural inline argument needs hierarchy expansion: '+token.name)
                if (part.kind=='command' and len(part.name)>1 and part.name not in _PROSE_COMMANDS
                        and part.name not in UNIT_COMMANDS and not current.inline(part.name)):
                    raise ValueError('Unsupported command in inline argument: '+part.name)
        body=re.sub(r'#([1-9])',lambda m:values[m[1]],current.bodies[token.name])
        edits.append((start,end,expand_package_overrides(body,current,depth+1)));covered=end
    for a,b,body in reversed(edits):text=text[:a]+body+text[b:]
    return text


ENV_ARGUMENTS={'spacing':1,'adjustwidth':2,'adjustwidth*':2}


def expand_unit_aliases(text: str,context) -> str:
    """Expand only source-defined, nonstructural unit macros inside unit calls."""
    def expand(fragment,depth=0):
        if depth>=32:raise ValueError('Unit macro cycle/depth exceeded')
        parts=[];cursor=0
        for match in _COMMAND.finditer(fragment):
            if match.start()<cursor or match[1] not in context.bodies:continue
            if not context.inline(match[1]):raise ValueError('Unproved unit macro: '+match[1])
            values,end,_=macro_arguments(fragment,match.start(),match[1],context)
            body=re.sub(r'#([1-9])',lambda m:values[m[1]],context.bodies[match[1]])
            parts.extend((fragment[cursor:match.start()],expand(body,depth+1)));cursor=end
        parts.append(fragment[cursor:]);return ''.join(parts)
    edits=[]
    for token,offset in visible_tokens(text,context=context):
        if token.kind!='command' or token.name not in ('SI','qty','SIrange','qtyrange','si','unit'):continue
        spans,_=arguments(text,offset+token.start,token.name)
        a,b=spans[-1];edits.append((a,b,expand(text[a:b])))
    for a,b,value in reversed(edits):text=text[:a]+value+text[b:]
    return text


def multi_citation_spans(text: str,start: int) -> tuple[list[tuple[int,int]],int]:
    """BibLaTeX multicites: preserve global/local notes, return only key ranges."""
    command=_COMMAND.match(text,start)
    if command is None:raise ValueError('Expected multicite command')
    cursor=command.end();keys=[]
    if cursor<len(text) and text[cursor]=='*':cursor+=1
    for _ in range(2):
        p=_argument_space(text,cursor)
        if p<len(text) and text[p]=='(':
            cursor,valid=group_end(text,p,'(',')')
            if not valid:raise ValueError('Unclosed global citation note')
    for _ in range(4096):
        p=_argument_space(text,cursor);local_notes=False
        while p<len(text) and text[p]=='[':
            local_notes=True
            p,valid=group_end(text,p,'[',']')
            if not valid:raise ValueError('Unclosed citation note')
            p=_argument_space(text,p)
        if p>=len(text) or text[p]!='{':
            if not keys or local_notes:raise ValueError('Multicite missing key group')
            return keys,cursor
        end,valid=group_end(text,p)
        if not valid:raise ValueError('Unclosed citation key group')
        keys.append((p+1,end-1));cursor=end
    raise ValueError('Multicite exceeds key-group limit')
