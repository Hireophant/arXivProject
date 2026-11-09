"""Source-ordered inline macro bindings, including lexical scopes and let snapshots.

Only explicit, pure inline definitions with a stable invocation signature qualify.
Structural, conditional, unknown or arity-changing definitions remain diagnostics.
"""
from __future__ import annotations
import re
from .khang_lex import scan


def install_bindings(text,context,baseline):
    from .khang_macros import declarations,_CONTROL,_space
    from .latex_semantics import visible_tokens,ARITIES
    stream=list(scan(text));stack=[];pairs={}
    for t in stream:
        if t.kind=='begin':stack.append(t)
        elif t.kind=='end' and stack and stack[-1].name==t.name:pairs[stack.pop().start]=t.end
    scope=[];conditional=0;pending=[];safe=set()
    for t in stream:
        if t.kind=='begin':scope.append((t.name,pairs.get(t.start,len(text))));continue
        if t.kind=='end':
            if scope and scope[-1][0]==t.name:scope.pop()
            continue
        if t.kind=='command' and t.name.startswith('if') and t.name!='iff' and t.name not in context.bodies:
            conditional+=1
        elif t.kind=='command' and t.name=='fi':conditional=max(0,conditional-1)
        if not scope or scope[0][0]!='document' or conditional or t.kind!='declaration' or t.malformed:continue
        fragment=text[t.start:t.end]
        if t.name in ('newenvironment','newtcolorbox'):
            from .environment_semantics import definition
            environment=definition(fragment,context)
            if environment:
                name,header=environment
                uses=list(re.finditer(r'\\begin\s*\{'+re.escape(name)+r'\}',text))
                if (name not in context.environments and all(t.end<=u.start()<scope[-1][1] for u in uses)
                        and len(re.findall(r'\\(?:newenvironment|renewenvironment|newtcolorbox|renewtcolorbox)\s*\{'+re.escape(name)+r'\}',text))==1):
                    context.environment_headers[name]=header;context.environments.add(name);safe.add(t.start)
            continue
        if t.name=='newtheorem':
            candidate=declarations(fragment)
            if candidate.environments:context.environments.update(candidate.environments);safe.add(t.start)
            continue
        if t.name not in ('newcommand','renewcommand','providecommand','DeclareRobustCommand','def','let'):continue
        target=re.match(r'\\[A-Za-z]+\*?\s*\{?\s*\\([A-Za-z@]+)',fragment)
        if not target:continue
        name=target[1]
        if t.name in ('newcommand','providecommand','DeclareRobustCommand','def'):
            from .khang_lex import _ARITIES,_NO_ARGS
            outside=text[:t.start]+text[t.end:]
            if (name not in ARITIES and name not in _ARITIES and name not in _NO_ARGS and '@' not in name
                    and not name.startswith(('the','if'))
                    and not re.search(r'\\'+re.escape(name)+r'(?![A-Za-z@])',outside)
                    and not re.search(r'\\(?:csname|catcode)\b',outside)):
                safe.add(t.start);continue
        # Structural aliases keep the existing, separate proof and parser path.
        if name in context.heading_aliases or name in context.math_aliases or name in context.math_wrappers:continue
        candidate=declarations(fragment)
        if t.name!='let' and (0,len(fragment)) not in candidate.ranges:continue
        if t.name=='let':
            source=re.fullmatch(r'\\let\s*\\[A-Za-z@]+\s*=?\s*\\([A-Za-z@]+)\s*',fragment)
            if not source:continue
            # Resolve the source against earlier lexical bindings, never a future
            # redefinition; the copied replacement text remains a snapshot.
            local=_trial(context,baseline,pending,t.start)
            if not local.inline(source[1]):continue
            candidate.bodies[name]=local.bodies[source[1]]
            candidate.arities[name]=local.arities.get(source[1],0)
            if source[1] in local.defaults:candidate.defaults[name]=local.defaults[source[1]]
        if name not in candidate.bodies:continue
        local=_trial(context,baseline,pending,t.start)
        if t.name=='renewcommand' and name not in local.bodies and name not in ARITIES:continue
        if t.name in ('newcommand','DeclareRobustCommand') and name in local.bodies:continue
        if t.name=='providecommand' and name in local.bodies:
            safe.add(t.start);continue
        local.bodies[name]=candidate.bodies[name];local.arities[name]=candidate.arities.get(name,0)
        local.defaults.pop(name,None)
        if name in candidate.defaults:local.defaults[name]=candidate.defaults[name]
        local._inline_cache.clear()
        if not local.inline(name):continue
        end=scope[-1][1]
        pending.append((t.end,end,name,local.arities[name],local.bodies[name],local.defaults.get(name),t.start))
    signatures={}
    for b in pending:signatures.setdefault(b[2],set()).add((b[3],b[5] is not None))
    # An earlier call must never be scanned with a later definition's arity.
    allowed={name for name,sigs in signatures.items() if len(sigs)==1 and
        (name not in baseline[1] or baseline[1][name]==next(iter(sigs))[0])}
    for start,end,name,arity,body,default,definition in pending:
        if name not in allowed:continue
        context.bindings.append((start,end,name,arity,body,default));safe.add(definition)
        context.arities[name]=arity
        if default is not None:context.defaults[name]=default
    context._baseline=baseline;context._scope_cache.clear()
    # These immutable call positions let parent and child nodes independently
    # resolve the same invocation, including nodes spanning several definitions.
    call_names=allowed|{b[2] for b in context.bindings}|set(context.bodies)
    for token,offset in visible_tokens(text,context=context):
        if token.kind=='command' and token.name in call_names:
            context.call_sites.setdefault(token.name,[]).append(offset+token.start)
        if token.kind=='begin' and token.name in context.environment_headers:
            context.environment_calls.setdefault(token.name,[]).append(offset+token.start)
    return frozenset(safe)


def _trial(context,baseline,pending,offset):
    from dataclasses import replace
    bodies,arities,defaults,opaque=baseline
    trial=replace(context,bodies=dict(bodies),arities=dict(arities),defaults=dict(defaults),
        opaque_macros=set(opaque),bindings=[],_inline_cache={},_scope_cache={})
    for start,end,name,arity,body,default,_ in pending:
        if start<=offset<end:
            trial.bodies[name]=body;trial.arities[name]=arity;trial.defaults.pop(name,None)
            if default is not None:trial.defaults[name]=default
    return trial
