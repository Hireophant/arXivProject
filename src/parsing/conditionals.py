"""Offset-preserving evaluation of explicit TeX booleans, without executing TeX.

Unknown tests stay visible with an error. Includes invalidate locally known flags:
this pass never assumes that a dependency cannot modify a boolean.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import re
from .khang_lex import scan, group_end, _argument_space

_CONTROL=re.compile(r'\\([A-Za-z@]+)')
_DEPENDENCIES = frozenset(('input','include','import','subimport','subfile','subfileinclude',
                           'IfFileExists','InputIfFileExists'))


@dataclass
class ConditionalBindings:
    flags: dict[str, bool | None] = field(default_factory=dict)
    values: dict[str, str | None] = field(default_factory=dict)
    ordinary: set[str] = field(default_factory=set)
    defined: set[str] = field(default_factory=set)
    effects: dict[str, frozenset[str]] = field(default_factory=dict)


def _constant_definition(fragment: str):
    """Only a zero-argument, literal character can justify a TeX char test."""
    match=re.fullmatch(r'\\(?:def|gdef|newcommand\*?|renewcommand\*?|providecommand\*?)'
        r'\s*\{?\\([A-Za-z@]+)\}?\s*\{\s*([A-Za-z0-9])\s*\}\s*',fragment)
    return (match[1],match[2]) if match else None


def _char(text: str,pos: int,values):
    pos=_argument_space(text,pos)
    control=_CONTROL.match(text,pos)
    if control:return values.get(control[1]),control.end()
    if pos<len(text) and text[pos].isalnum():return text[pos],pos+1
    return None,pos


def _format_only_end(text: str,start: int, *, literal_envs=()) -> int | None:
    """Prove layout-only branches without assuming an engine/package boolean."""
    end=next((token for token in scan(text[start:],literal_envs=literal_envs) if token.kind=='command' and token.name=='fi'),None)
    if not end:return None
    stop=start+end.end;fragment=text[start:stop]
    pdf=re.fullmatch(r'\\ifdefined\s*\\(?P<setting>pdfminorversion|pdfobjcompresslevel)\s*'
                     r'\\(?P=setting)\s*=?\s*\d+\s*\\fi',fragment)
    if pdf:return stop
    header=_CONTROL.match(fragment)
    body=fragment[header.end():end.start]
    boilerplate=re.match(r'\s*\\csname\s+(natexlab|urlstyle)\s*\\endcsname\s*\\relax',body)
    if header[1]=='ifx':
        # Exact RevTeX fallback renderers. The citation parser already reads
        # their contents; arbitrary conditional macro bodies stay unresolved.
        font=re.fullmatch(r'\s*\\csname\s+(?P<name>bibnamefont|bibfnamefont|citenamefont)'
            r'\s*\\endcsname\s*\\relax\s*\\def\\(?P=name)#1\{#1\}\s*',body)
        url=re.fullmatch(r'\s*\\csname\s+url\s*\\endcsname\s*\\relax\s*'
            r'\\def\\url#1\{\\texttt\{#1\}\}\s*',body)
        prefix=re.fullmatch(r'\s*\\csname\s+urlprefix\s*\\endcsname\s*\\relax\s*'
            r'\\def\\urlprefix\{URL \}\s*',body)
        href=re.fullmatch(r'\s*\\csname\s+href\s*\\endcsname\s*\\relax\s*'
            r'\\def\\href#1#2\{#2\}\s*\\def\\path#1\{#1\}\s*',body)
        if font or url or prefix or href:return stop
    if header[1]=='ifx' and boilerplate:
        body=body[boilerplate.end():]
        for token in scan(body):
            if token.kind=='declaration':
                declaration=body[token.start:token.end]
                if not re.match(r'\\(?:def|providecommand)\s*\{?\s*\\(?:natexlab|doi)\b',declaration):return None
                if re.search(r'\\(?:bibitem|cite|input|include|if[A-Za-z@]*)\b',declaration):return None
            elif token.kind in ('comment','break') or (token.kind=='text' and not body[token.start:token.end].strip()):continue
            elif token.kind=='command' and token.name=='else':continue
            else:return None
        return stop
    # These exact presentation packages/options can vary without changing
    # scientific prose, citation keys or image identities. Read their complete
    # signature here; the general lexer does not consume usepackage options.
    body=re.sub(r'\\usepackage(?:\[(?:pdftex|dvips|dvipdfm|nocompress)\])?\{(?:graphicx|cite)\}', '',body)
    for token in scan(body):
        if token.kind in ('comment','break') or (token.kind=='text' and not body[token.start:token.end].strip()):continue
        if token.kind=='command' and token.name in ('else','DeclareGraphicsExtensions','newpage','clearpage','pagebreak'):continue
        return None
    return stop


def _file_choices(text,known_files,*,literal_envs=()):
    """Expose a branch only when a retained/verified file proves existence.

    Absence from M1's whitelist cannot prove absence from a TeX installation.
    Unknown calls stay opaque and invalidate mutable flags in active_source.
    """
    view=list(text);resolved=0
    for token in scan(text,literal_envs=literal_envs):
        if token.kind!='command' or token.name!='IfFileExists':continue
        pos=token.start+len('\\IfFileExists');groups=[]
        for _ in range(3):
            pos=_argument_space(text,pos)
            if pos>=len(text) or text[pos]!='{':break
            end,valid=group_end(text,pos)
            if not valid:break
            groups.append((pos,end));pos=end
        if len(groups)!=3:continue
        target=text[groups[0][0]+1:groups[0][1]-1].strip()
        if target not in known_files:continue
        start,end=groups[1]
        for a,b in ((token.start,start+1),(end-1,pos)):
            for i in range(a,b):
                if view[i] not in '\r\n':view[i]=' '
        resolved+=1
    return ''.join(view),resolved


def active_source(text: str, *, known_files=(), ordinary_commands=(), literal_envs=(),
                  bindings: ConditionalBindings | None = None, on_input=None,
                  uncertain_dependencies: set[int] | None = None) -> tuple[str,list[tuple[str,int]],int]:
    text,file_resolved=_file_choices(text,frozenset(known_files),literal_envs=literal_envs)
    flags=dict(bindings.flags) if bindings else {}
    values=dict(bindings.values) if bindings else {}
    ordinary=set(ordinary_commands)|(bindings.ordinary if bindings else set())
    defined=set(ordinary_commands)|(bindings.defined if bindings else set())
    effects=dict(bindings.effects) if bindings else {}
    scopes=[];stack=[];masks=[];errors=[];cursor=0;skip_until=0;resolved=0
    def active():
        state=True
        for condition,branch,seen_else in stack:
            value=condition if branch else (None if condition is None else not condition)
            if value is False:return False
            if value is None:state=None
        return state

    def may_change_bindings(commands) -> bool:
        pending=list(commands)
        seen=set()
        while pending:
            command=pending.pop()
            if command in seen:
                continue
            seen.add(command)
            if command in ('global','globaldefs','catcode','csname','def','gdef','xdef','edef',
                           'let','newcommand','renewcommand','newif','input','include'):
                return True
            suffix='true' if command.endswith('true') else 'false' if command.endswith('false') else None
            if suffix and 'if'+command[:-len(suffix)] in flags:
                return True
            pending.extend(effects.get(command, ()))
        return False

    def invalidate() -> None:
        flags.update({name:None for name in flags})
        values.update({name:None for name in values})
        defined.clear()

    for token in scan(text,literal_envs=literal_envs):
        if token.start<skip_until:continue
        state=active()
        if token.kind=='begin':
            if state is not False:
                scopes.append((token.name,dict(flags),dict(values),set(ordinary),set(defined),dict(effects)))
            continue
        if token.kind=='end':
            if state is not False and scopes and scopes[-1][0]==token.name:
                _,flags,values,ordinary,defined,effects=scopes.pop()
            continue
        if token.kind=='group' and state is not False and (flags or values or defined):
            if may_change_bindings(_CONTROL.findall(text[token.start:token.end])):
                invalidate()
            continue
        if token.kind=='declaration':
            target=re.match(r'\\[A-Za-z]+\*?\s*\{?\s*\\([A-Za-z@]+)',text[token.start:token.end])
            if target and state is not False:
                ordinary.add(target[1])
                if state is True and token.name!='let':defined.add(target[1])
                elif token.name!='providecommand':defined.discard(target[1])
                effect = frozenset(_CONTROL.findall(text[token.start+target.end():token.end]))
                if token.name!='providecommand' or target[1] not in effects:
                    effects[target[1]] = effect if state is True else effect | effects.get(target[1],frozenset())
                definition=_constant_definition(text[token.start:token.end])
                if not text[token.start:token.end].startswith('\\providecommand') or target[1] not in values:
                    values[target[1]]=definition[1] if definition and state is True and token.name!='providecommand' else None
                if token.name in ('gdef','xdef'):
                    for _,_,outer_values,_,outer_defined,outer_effects in scopes:
                        outer_values[target[1]]=values[target[1]]
                        outer_effects[target[1]]=effects[target[1]]
                        if state is True:outer_defined.add(target[1])
                        else:outer_defined.discard(target[1])
            continue
        if token.kind!='command':continue
        name=token.name;state=active();stop=token.end
        control=False;mask_control=True
        if state is not False and (flags or values or defined) and name in effects and may_change_bindings(effects[name]):
            invalidate()
        if (state is not False and (flags or values or defined) and token.argument
                and name not in _DEPENDENCIES | {'url','path','nolinkurl','href'}):
            if may_change_bindings(_CONTROL.findall(text[slice(*token.argument)])):
                invalidate()
        if name=='global' and state is not False:
            for _,outer_flags,outer_values,_,outer_defined,_ in scopes:
                outer_flags.update({key:None for key in outer_flags})
                outer_values.update({key:None for key in outer_values})
                outer_defined.clear()
        if name.startswith('if') and name!='iff' and name not in ordinary:
            formatting_end=_format_only_end(text,token.start,literal_envs=literal_envs)
            if formatting_end is not None:
                masks.append((token.start,formatting_end));skip_until=formatting_end;resolved+=1
                continue
        if name=='newif':
            target=_CONTROL.match(text,_argument_space(text,token.end))
            if target and target[1].startswith('if'):
                if state is True:
                    flags[target[1]]=False
                    defined.update((target[1],target[1][2:]+'true',target[1][2:]+'false'))
                elif state is None:flags[target[1]]=None
                stop=target.end();skip_until=stop;control=True
        elif (name=='if' or name.startswith('if') and len(name)>2) and name not in ordinary and name!='iff':
            value=True if name=='iftrue' else False if name=='iffalse' else flags.get(name)
            if name=='if':
                left,after=_char(text,token.end,values);right,stop=_char(text,after,values)
                value=left==right if left is not None and right is not None else None
                skip_until=stop
            elif name=='ifdefined':
                target=_CONTROL.match(text,_argument_space(text,token.end))
                if target:
                    stop=target.end();skip_until=stop
                    value=True if target[1] in defined else None
            if value is None and state is not False:
                errors.append(('Conditional value is not established by source: \\'+name,token.start))
            if state is False:masks.append((cursor,token.start))
            mask_control=value is not None or state is False
            stack.append((value,True,False));control=True
        elif name in ('else','fi'):
            if not stack:
                errors.append(('Unmatched conditional \\'+name,token.start));continue
            if state is False:masks.append((cursor,token.start))
            mask_control=stack[-1][0] is not None or state is False
            if name=='else':
                if stack[-1][2]:errors.append(('Repeated conditional else',token.start))
                stack[-1]=(stack[-1][0],not stack[-1][1],True)
            else:stack.pop()
            control=True
        elif name.endswith(('true','false')):
            base=name[:-4] if name.endswith('true') else name[:-5];key='if'+base
            if key in flags:
                if state is True:flags[key]=name.endswith('true')
                elif state is None:flags[key]=None
                control=True
        elif name in _DEPENDENCIES and state is not False:
            child=ConditionalBindings(dict(flags),dict(values),set(ordinary),set(defined),dict(effects))
            if name=='input' and state is True and on_input is not None and on_input(token,child):
                flags,values,ordinary,defined=child.flags,child.values,child.ordinary,child.defined
                effects=child.effects
            else:
                invalidate()
                if state is None and uncertain_dependencies is not None:
                    uncertain_dependencies.add(token.start)
        if control:
            # Non-conditional controls also need to account for inactive text.
            if state is False:masks.append((cursor,token.start))
            if mask_control:masks.append((token.start,stop));resolved+=1
            cursor=stop
    if active() is False:masks.append((cursor,len(text)))
    if stack:errors.append(('Unclosed conditional scope',len(text)))
    chars=list(text)
    for a,b in masks:
        for i in range(a,b):
            if chars[i] not in '\r\n':chars[i]=' '
    if bindings is not None:
        bindings.flags,bindings.values,bindings.ordinary,bindings.defined=flags,values,ordinary,defined
        bindings.effects=effects
    return ''.join(chars),errors,resolved+file_resolved
