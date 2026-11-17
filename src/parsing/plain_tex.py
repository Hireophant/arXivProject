"""A bounded, source-preserving reader for the audited Harvmac Plain TeX protocol.

The layout library is never executed or inserted into manuscript prose. Counter
and reference behavior is enabled only for the exact audited library revision;
unknown styles and redefinitions remain diagnostics, rather than guessed TeX.
"""
from __future__ import annotations
from dataclasses import dataclass
import re
from types import SimpleNamespace
from .khang_lex import scan

HARVMAC_SHA256='d6b711cb1b80412bf5cc49b522bb76da9d987d7c2e24c30e767cd6ff6e9e71da'
_SIGNATURES=dict(Title=2,Date=1,newsec=1,subsec=1,eqn=2,lref=2,refs=1,listrefs=0,bye=0,ifig=3)

@dataclass
class Harvmac:
    start:int
    end:int
    references:list
    equations:list


def _protocol_tokens(text,offset=0,depth=0):
    if depth>=32:raise ValueError('Plain TeX wrapper nesting exceeds supported depth')
    from dataclasses import replace
    from .latex_semantics import macro_arguments
    signatures={**_SIGNATURES,'foot':1,'centerline':1,'hbox':1,'vbox':1}
    context=SimpleNamespace(arities=signatures,defaults={})
    for token in scan(text,arities=signatures):
        yield replace(token,start=token.start+offset,end=token.end+offset,
            argument=(token.argument[0]+offset,token.argument[1]+offset) if token.argument else None)
        if token.kind=='command' and token.name in ('foot','centerline','hbox','vbox'):
            try:_,_,spans=macro_arguments(text,token.start,token.name,context)
            except ValueError:continue
            for a,b in spans:yield from _protocol_tokens(text[a:b],offset+a,depth+1)
        elif token.kind=='group':yield from _protocol_tokens(text[token.start+1:token.end-1],offset+token.start+1,depth+1)


def detect(text):
    if not re.search(r'(?m)^\s*\\input\s+(?:harvmac(?:\.tex)?\b|\{harvmac(?:\.tex)?\})',text):return None
    from .latex_semantics import macro_arguments
    context=SimpleNamespace(arities=_SIGNATURES,defaults={})
    title=None;end=None;references=[];equations=[];section=0;number=1
    sequential=any(t.kind=='command' and t.name=='sequentialequations' for t in scan(text))
    for token in _protocol_tokens(text):
        if token.kind!='command':continue
        if token.name in ('listrefs','bye') and title is not None:
            if end is None:end=token.start
            continue
        if token.name=='newsec':
            section+=1
            if not sequential:number=1
        if token.name not in ('Title','lref','eqn'):continue
        try:values,stop,spans=macro_arguments(text,token.start,token.name,context)
        except ValueError:continue
        if token.name=='Title' and title is None:title=stop
        if token.name in ('lref','eqn') and re.fullmatch(r'\\[A-Za-z@]+',values['1']):
            key=values['1'][1:]
            if token.name=='lref':references.append((key,values['2'],token.start,stop))
            else:
                label=f'({section}.{number})' if section and not sequential else f'({number})'
                equations.append((key,label,token.start));number+=1
    if title is None or end is None or not any(t.kind=='command' and t.name=='bye' for t in scan(text)):return None
    return Harvmac(title,end,references,equations)


def supported(gathered):
    return any(f.path.rsplit('/',1)[-1]=='harvmac.tex' and f.sha256==HARVMAC_SHA256 for f in gathered.source_files)


def prepare(gathered,context):
    profile=detect(gathered.latex)
    if profile is None or not supported(gathered):return None
    # A local replacement of these protocol operations invalidates the adapter.
    if any(name in context.bodies or name in context.opaque_macros for name in ('newsec','subsec','eqn','lref','Title','refs','foot')):return None
    if re.search(r'\\(?:secno|meqno)\s*=|\\advance\s*\\(?:secno|meqno)',gathered.latex):return None
    if any(re.search(r'\\(?:newsec|eqn|sequentialequations)\b',body) for body in context.bodies.values()):return None
    context.plain_family='harvmac';context.plain_equation_labels={e[0] for e in profile.equations}
    context.arities.update(_SIGNATURES)
    context.heading_aliases.update(newsec='section',subsec='subsection')
    context.bodies['eqn']=r'\begin{equation}#2\end{equation}';context.math_wrappers.add('eqn')
    context.bodies['refs']='#1'
    context.bodies['foot']=r'\footnote{#1}';context.arities['foot']=1
    for key,_,_,_ in profile.references:
        context.bodies[key]='\\cite{'+key+'}';context.arities[key]=0
    for key,label,start in profile.equations:
        context.arities[key]=0
        context.bindings.append((start,profile.end,key,0,label,None))
    return profile


def replace_labels(text,context):
    from .normalize import _protected_end,_COMMAND
    parts=[];i=0
    while i<len(text):
        protected=_protected_end(text,i)
        if protected is not None:parts.append(text[i:protected]);i=protected;continue
        token=_COMMAND.match(text,i)
        if token and token[1] in context.plain_equation_labels:
            if token[1] in context.bodies:
                parts.append(context.bodies[token[1]]);i=token.end();continue
        if token:parts.append(token[0]);i=token.end()
        else:parts.append(text[i]);i+=1
    return ''.join(parts)


def aligned_rows(text):
    """Translate the audited plain eqalign rows, retaining every cell and row."""
    pieces=[];cursor=0
    for token in scan(text,arities={'eqalign':1}):
        if token.kind!='command' or token.name!='eqalign' or not token.argument:continue
        a,b=token.argument;body=aligned_rows(text[a:b])
        body=re.sub(r'\\cr\b',lambda _:r'\\',body)
        pieces.extend((text[cursor:token.start],r'\begin{aligned}'+body+r'\end{aligned}'));cursor=token.end
    pieces.append(text[cursor:]);return ''.join(pieces)
