"""Static source-declared environment headers and visible box titles.

Only formatting wrappers with a proven body-preserving shape are registered.
Callbacks, arbitrary prefix/suffix prose and unknown style options stay errors.
"""
from __future__ import annotations
from dataclasses import dataclass
import re
from .khang_lex import scan,group_end,_argument_space

@dataclass(frozen=True)
class Environment:
    arity:int
    default:str|None
    title:str|None
    dependencies:frozenset[str]


def _group(text,pos,opening='{',closing='}'):
    pos=_argument_space(text,pos)
    if pos>=len(text) or text[pos]!=opening:raise ValueError('Missing environment declaration argument')
    end,valid=group_end(text,pos,opening,closing)
    if not valid:raise ValueError('Unclosed environment declaration argument')
    return text[pos+1:end-1],end


def definition(fragment,context):
    from .latex_semantics import box_header,BOX_ENVS,expand_package_overrides
    from .normalize import _clean,_content_tokens
    command=re.match(r'\\(newenvironment|renewenvironment|newtcolorbox|renewtcolorbox)\*?',fragment)
    if not command:return None
    try:
        name,pos=_group(fragment,command.end());arity=0;default=None
        if not re.fullmatch(r'[A-Za-z@][A-Za-z@0-9*_-]*',name):return None
        p=_argument_space(fragment,pos)
        if p<len(fragment) and fragment[p]=='[':
            number,pos=_group(fragment,p,'[',']')
            if not number.isdigit() or not 0<=int(number)<=9:return None
            arity=int(number);p=_argument_space(fragment,pos)
            if p<len(fragment) and fragment[p]=='[':
                if arity==0:return None
                default,pos=_group(fragment,p,'[',']');arity-=1
        before,pos=_group(fragment,pos)
        if 'tcolorbox' in command[1]:before='\\begin{tcolorbox}['+before+']';after='\\end{tcolorbox}'
        else:after,pos=_group(fragment,pos)
        if fragment[pos:].strip():return None
        title=None
        for token in scan(before):
            if token.kind=='begin' and token.name in BOX_ENVS:
                _,span,known=box_header(before,token.argument[1]+1)
                if not known:return None
                if span:title=before[slice(*span)]
        parameters=arity+(default is not None)
        if any(int(n)>parameters for n in re.findall(r'#([1-9])',before+after)):return None
        # Bind primitive formatting dependencies, rather than silently treating a
        # source-defined replacement of a font command as intrinsic layout.
        dependencies=frozenset(re.findall(r'\\([A-Za-z@]+)',before+after))
        if any(n in context.bodies or n in context.opaque_macros for n in dependencies):return None
        marker='M2ENVIRONMENTBODY'
        normalized=_clean(before+marker+after)
        expected=_clean((title or '')+' '+marker)
        if _content_tokens(normalized)!=_content_tokens(expected):return None
        return name,Environment(arity,default,title,dependencies)
    except ValueError:return None


def header(text,token,context):
    info=context.environment_headers[token.name]
    current=context.at(token.start)
    if any(n in current.bodies or n in current.opaque_macros for n in info.dependencies):
        raise ValueError('Environment formatter has a source redefinition: '+token.name)
    pos=token.argument[1]+1;values={};spans=[];number=1
    if info.default is not None:
        p=_argument_space(text,pos)
        if p<len(text) and text[p]=='[':
            _,end=_group(text,p,'[',']');values['1']=text[p+1:end-1];spans.append((p+1,end-1));pos=end
        else:values['1']=info.default
        number=2
    for number in range(number,number+info.arity):
        p=_argument_space(text,pos);value,end=_group(text,p)
        values[str(number)]=value;spans.append((p+1,end-1));pos=end
    title=re.sub(r'#([1-9])',lambda m:values[m[1]],info.title) if info.title is not None else None
    return pos,title,spans


def expand_headers(text,context,source_spans=()):
    from collections import deque
    ranges=[(s.flat_start,s.flat_end) for s in source_spans if s.flat_start is not None and s.flat_end is not None]
    choices={name:deque(pos for pos in positions if any(a<=pos<b for a,b in ranges))
        for name,positions in context.environment_calls.items()}
    edits=[];covered=-1
    for token in scan(text,arities=context.arities,optional_names=context.defaults):
        if token.start<covered or token.name not in context.environment_headers:continue
        if token.kind=='begin':
            queue=choices.get(token.name)
            if not queue:raise ValueError('Environment scope provenance unavailable: '+token.name)
            end,title,_=header(text,token,context.at(queue.popleft()))
            edits.append((token.start,end,' '+(title or '')+' '));covered=end
        elif token.kind=='end':edits.append((token.start,token.end,' '))
    for a,b,value in reversed(edits):text=text[:a]+value+text[b:]
    return text
