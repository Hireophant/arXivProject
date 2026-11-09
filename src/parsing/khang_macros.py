"""Read explicit lexical declarations for Khang's structural scanner.

No text substitution or TeX execution. Preamble declarations supply command
arity, theorem environment names, and exact math begin/end aliases. Dynamic
catcodes, conditionals and general delimited arguments remain unsupported.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import re

from .khang_lex import MATH_ENVS, group_end, line_end, scan

_CONTROL = re.compile(r'\\([A-Za-z@]+|[^A-Za-z@])')
_DEFINERS = frozenset(('newcommand','renewcommand','providecommand','DeclareRobustCommand',
                      'def','gdef','edef','xdef','let','DeclareMathOperator','DeclareSIUnit','newtheorem'))
_DEFINERS = _DEFINERS | frozenset(('newenvironment','renewenvironment','newtcolorbox','renewtcolorbox'))
_UNSAFE = re.compile(r'\\(?:input|include|if(?!f\b)\w*|else|fi|catcode|csname|expandafter|'
                     r'newcommand|renewcommand|def|gdef|section|chapter|subsection|subsubsection|'
                     r'paragraph|subparagraph|part|begin|end|item|'
                     r'bibliography|bibitem)\b')
_INLINE = frozenset(('textbf','textit','textup','textsl','textsc','textsf','textrm','texttt',
    'emph','textnormal','text','underline','mbox','ensuremath','mathrm','mathbf','mathcal',
    'mathbb','mathsf','mathit','mathscr','boldsymbol','operatorname','left','right','middle',
    'frac','dfrac','tfrac','sqrt','hat','widehat','bar','overline','tilde','widetilde','vec',
    'dot','ddot','nabla','partial','ell','langle','rangle','lvert','rvert','lVert','rVert',
    'cdot','times','circ','prime','dagger','ast','sum','prod','int','max','min','sup','inf',
    'log','ln','exp','sin','cos','tan','lim','infty','alpha','beta','gamma','delta','epsilon',
    'varepsilon','zeta','eta','theta','vartheta','iota','kappa','lambda','mu','nu','xi',
    'pi','rho','varrho','sigma','tau','upsilon','phi','varphi','chi','psi','omega','Gamma',
    'Delta','Theta','Lambda','Xi','Pi','Sigma','Upsilon','Phi','Psi','Omega','leq','geq',
    'neq','sim','approx','equiv','in','notin','subset','subseteq','supset','cup','cap',
    'emptyset','to','mapsto','rightarrow','Rightarrow','quad','qquad','hspace','vspace',
    'ref','eqref','autoref','cref','Cref','cite','citep','citet','url','href','path',
    'textcolor','color','xspace','LaTeX','TeX','textsuperscript','textsubscript',
    'bf','it','rm','sf','tt','sc','sl','em','cal','mit','bfseries','itshape','scshape',
    'rmfamily','sffamily','ttfamily','slshape','bm','SI','si','num','ang','subref',
    'tiny','scriptsize','footnotesize','small','normalsize','large','Large','LARGE','huge','Huge',
    'big','Big','bigg','Bigg','enquote','Msun','AA','circled','makebox','linewidth','textwidth','columnwidth','includegraphics','keepaspectratio','fill','vfill','hfill'))
_INLINE = _INLINE | frozenset(('sf','bf','rm','it','sc','sl','scalefont','fontsize','selectfont',
    'normalfont','sffamily','ttfamily','rmfamily','bfseries','itshape','scshape','small','footnotesize',
    'scriptsize','tiny','large','Large','le','ge','iff','bm','boldmath','unboldmath'))
_INLINE = _INLINE | frozenset(('scalebox','resizebox','rotatebox','raisebox','parbox','fbox','footnote','noindent'))
_NESTED_MATH_ENVS = frozenset(('aligned', 'alignedat', 'gathered', 'split'))


@dataclass
class Declarations:
    arities: dict[str,int] = field(default_factory=dict)
    defaults: dict[str,str] = field(default_factory=dict)
    bodies: dict[str,str] = field(default_factory=dict)
    opaque_macros: set[str] = field(default_factory=set)
    math_aliases: dict[str,tuple[str,str]] = field(default_factory=dict)
    heading_aliases: dict[str,str] = field(default_factory=dict)
    heading_templates: dict[str,tuple[str,str]] = field(default_factory=dict)
    math_wrappers: set[str] = field(default_factory=set)
    environments: set[str] = field(default_factory=set)
    floats: set[str] = field(default_factory=set)
    environment_headers: dict = field(default_factory=dict)
    listings: dict = field(default_factory=dict)
    environment_calls: dict[str,list[int]] = field(default_factory=dict,repr=False)
    acronyms: dict[str,tuple[str,str]] = field(default_factory=dict)
    ambiguous_acronyms: set[str] = field(default_factory=set)
    acronym_plurals: dict[str,tuple[str,str]] = field(default_factory=dict)
    acronym_events: list[tuple[int,int,str,str,str]] = field(default_factory=list)
    ranges: list[tuple[int,int]] = field(default_factory=list)
    _inline_cache: dict[str,bool] = field(default_factory=dict,repr=False)
    bindings: list[tuple[int,int,str,int,str,str|None]] = field(default_factory=list,repr=False)
    call_sites: dict[str,list[int]] = field(default_factory=dict,repr=False)
    _baseline: tuple[dict,dict,dict,set] | None = field(default=None,repr=False)
    _scope_cache: dict = field(default_factory=dict,repr=False)
    plain_family: str | None = None
    plain_equation_labels: set[str] = field(default_factory=set,repr=False)

    def at(self,offset: int):
        """Resolve body bindings at a source offset, restoring closed scopes."""
        if not self.bindings:return self
        active=tuple(i for i,b in enumerate(self.bindings) if b[0]<=offset<b[1])
        if active in self._scope_cache:return self._scope_cache[active]
        bodies,arities,defaults,opaque=self._baseline
        context=replace(self,bodies=dict(bodies),arities={**self.arities,**arities},
            defaults=dict(defaults),opaque_macros=set(opaque),bindings=[],_inline_cache={},_scope_cache={})
        for i in active:
            _,_,name,arity,body,default=self.bindings[i]
            context.bodies[name]=body;context.arities[name]=arity
            context.opaque_macros.discard(name);context.defaults.pop(name,None)
            if default is not None:context.defaults[name]=default
        self._scope_cache[active]=context
        return context

    def inline(self, name: str, seen: frozenset[str] = frozenset()) -> bool:
        """Prove no structural command is introduced by a declared macro."""
        if name in self._inline_cache:
            return self._inline_cache[name]
        if name in seen or name not in self.bodies or len(seen)>=32:
            return False
        self._inline_cache[name]=False
        body=self.bodies[name]+self.defaults.get(name,'')
        from .latex_semantics import UNIT_COMMANDS, CITATION_SINGLE, CITATION_MULTI,visible_tokens
        for token,_ in visible_tokens(body,context=self):
            if token.kind in ('begin','end','block','break','declaration'):return False
            if token.kind!='command':continue
            command=token.name
            if _UNSAFE.search('\\'+command):return False
            if command in self.bodies and not self.inline(command,seen|{name}):
                return False
            if len(command)>1 and command not in self.bodies and command not in _INLINE and command not in UNIT_COMMANDS and command not in CITATION_SINGLE and command not in CITATION_MULTI:
                return False
        self._inline_cache[name]=True
        return True


def _space(text: str, offset: int) -> int:
    while offset<len(text):
        if text[offset].isspace():
            offset+=1
        elif text[offset]=='%':
            offset=line_end(text,offset)
        else:
            break
    return offset


def _group(text: str, offset: int) -> tuple[str,int]:
    offset=_space(text,offset)
    if offset>=len(text) or text[offset] not in '{[':
        raise ValueError('Expected declaration group')
    end,ok=group_end(text,offset,text[offset],'}' if text[offset]=='{' else ']')
    if not ok:
        raise ValueError('Unclosed declaration group')
    return text[offset+1:end-1],end


def declarations(text: str) -> Declarations:
    """Inspect active preamble declarations without opening any source files."""
    result=Declarations()
    if r"\newtcblisting" in text:
        from .listing_semantics import declarations as listing_declarations
        result.listings=listing_declarations(text)
    covered=0
    conditional_depth=0
    class_commands=set()
    for token in scan(text,literal_envs=result.listings):
        if token.start<covered:
            continue
        if token.kind=='begin' and token.name=='document':
            break
        if token.kind=='command' and token.name=='newif':
            target=_CONTROL.match(text,_space(text,token.end))
            if target: covered=target.end()
            continue
        if token.kind=='command' and token.name.startswith('if'):
            conditional_depth+=1
            continue
        if token.kind=='command' and token.name=='fi' and conditional_depth:
            conditional_depth-=1
            continue
        if conditional_depth:
            continue
        if token.kind=='command' and token.name=='documentclass' and token.argument:
            if text[slice(*token.argument)].strip()=='amsart':
                class_commands.update(('keywords','subjclass'))
        if token.kind=='command' and token.name=='DeclareFloatingEnvironment' and token.argument and not token.malformed:
            name=text[slice(*token.argument)].strip()
            options=text[token.start+len(r'\DeclareFloatingEnvironment'):token.argument[0]-1].strip()
            if (re.fullmatch(r'[A-Za-z][A-Za-z0-9]*',name) and
                    (not options or re.fullmatch(r'\[(?:\s*(?:fileext|placement|name|listname|within)\s*=\s*[!A-Za-z0-9 \t]+\s*,?)+\]',options))):
                result.floats.add(name)
        if token.kind not in ('command','declaration') or token.name not in _DEFINERS:
            continue
        match=_CONTROL.match(text,token.start)
        cursor=match.end()
        if cursor<len(text) and text[cursor]=='*': cursor+=1
        try:
            if token.name in ('newenvironment','renewenvironment','newtcolorbox','renewtcolorbox'):
                from .environment_semantics import definition
                environment=definition(text[token.start:token.end],result)
                if environment:
                    name,header=environment
                    result.environments.add(name);result.environment_headers[name]=header
                    result.ranges.append((token.start,token.end))
                covered=token.end;continue
            if token.name=='newtheorem':
                name,end=_group(text,cursor)
                result.environments.add(name.strip())
                continue
            if token.name in ('def','gdef','edef','xdef','let'):
                target=_CONTROL.match(text,_space(text,cursor))
                if target is None: continue
                name=target[1]; cursor=target.end()
                result.opaque_macros.add(name)
                result.math_aliases.pop(name,None)
                result.bodies.pop(name,None)
                result.arities.pop(name,None)
                result.defaults.pop(name,None)
                if token.name=='let':
                    cursor=_space(text,cursor)
                    if cursor<len(text) and text[cursor]=='=': cursor+=1
                    alias=_CONTROL.match(text,_space(text,cursor))
                    if alias:
                        if alias[1] in result.bodies:
                            result.bodies[name]=result.bodies[alias[1]]
                            result.arities[name]=result.arities.get(alias[1],0)
                            if alias[1] in result.defaults:result.defaults[name]=result.defaults[alias[1]]
                            result.opaque_macros.discard(name)
                        elif alias[1] in ('chapter','section','subsection','subsubsection','paragraph','subparagraph'):
                            result.bodies[name]='\\'+alias[1]+'{#1}'
                            result.arities[name]=1
                            result.opaque_macros.discard(name)
                        result.ranges.append((token.start,alias.end()))
                        covered=alias.end()
                    continue
                opening=text.find('{',cursor)
                if opening<0: continue
                parameters=text[cursor:opening].strip()
                body,end=_group(text,opening)
                # Common delimited display macro: \def\al#1\eal{\begin{align}#1\end{align}}.
                parameter=re.fullmatch(r'#1\s*\\([A-Za-z@]+)',parameters)
                environment=re.fullmatch(r'\s*\\begin\{([^}]+)\}\s*#1\s*\\end\{\1\}\s*',body)
                if parameter and environment and environment[1] in MATH_ENVS:
                    result.math_aliases[name]=('begin',environment[1])
                    result.math_aliases[parameter[1]]=('end',environment[1])
                    result.arities[name]=0
                    # The delimiter terminates #1; it takes no following group.
                    # Otherwise scan() can swallow grouped prose after the math.
                    result.arities[parameter[1]]=0
                elif not parameters or re.fullmatch(r'(?:#[1-9])+',parameters):
                    result.arities[name]=len(parameters)//2
                    result.bodies[name]=body
                else:
                    continue
            else:
                cursor=_space(text,cursor)
                if token.name=='DeclareSIUnit' and cursor<len(text) and text[cursor]=='[':
                    _,cursor=_group(text,cursor);cursor=_space(text,cursor)
                if cursor<len(text) and text[cursor]=='{':
                    target,cursor=_group(text,cursor)
                    command=_CONTROL.fullmatch(target.strip())
                else:
                    command=_CONTROL.match(text,cursor)
                    if command: cursor=command.end()
                if command is None: continue
                name=command[1];arity=0
                if token.name=='providecommand' and (name in class_commands or name in result.bodies
                        or name in result.math_aliases or name in result.opaque_macros):
                    continue
                result.opaque_macros.add(name)
                result.math_aliases.pop(name,None)
                result.bodies.pop(name,None)
                result.arities.pop(name,None)
                result.defaults.pop(name,None)
                cursor=_space(text,cursor)
                if cursor<len(text) and text[cursor]=='[':
                    count,cursor=_group(text,cursor)
                    if not count.isdigit() or not 0<=int(count)<=9: continue
                    arity=int(count)
                    cursor=_space(text,cursor)
                    if cursor<len(text) and text[cursor]=='[':
                        if arity<1:continue
                        default,cursor=_group(text,cursor)
                        result.defaults[name]=default;arity-=1
                body,end=_group(text,cursor)
                result.bodies[name]=body;result.arities[name]=arity
            result.opaque_macros.discard(name)
            result.ranges.append((token.start,end));covered=end
        except ValueError:
            continue
    for name,body in result.bodies.items():
        wrapper=re.fullmatch(r'\s*\\begin\{([^}]+)\}([\s\S]*)\\end\{\1\}\s*',body)
        if wrapper and wrapper[1] in MATH_ENVS and result.arities.get(name,0)>0:
            result.math_wrappers.add(name)
    nested_aliases: dict[str,tuple[str,str,str]] = {}
    for name,body in result.bodies.items():
        heading=re.search(r'\\(chapter|section|subsection|subsubsection|paragraph|subparagraph)\*?\s*\{([^{}]*)\}',body)
        if result.arities.get(name,0)+(name in result.defaults)==1 and heading and all(
                t.kind=='comment' or (t.kind=='text' and not body[t.start:t.end].strip()) or
                (t.kind=='command' and t.name in (heading[1],'addcontentsline','protect','relax','noindent','phantomsection'))
                for t in scan(body)) and heading[2].count('#1')==1 and not re.search(r'#[2-9]',heading[2]):
            result.heading_aliases[name]=heading[1]
            result.heading_templates[name]=tuple(heading[2].split('#1',1))
        alias=re.fullmatch(r'\s*\\(begin|end)\{([^}]+)\}\s*',body)
        if alias and alias[2] in MATH_ENVS:
            result.math_aliases[name]=(alias[1],alias[2])
        else:
            body_tokens=[t for t in scan(body) if t.kind!='layout']
            envs=[t for t in body_tokens if t.kind in ('begin','end')]
            if len(envs)==1 and envs[0].name in MATH_ENVS and all(
                t is envs[0] or t.kind=='comment' or
                (t.kind=='text' and not body[t.start:t.end].strip()) or
                (t.kind=='command' and t.name in ('label','nonumber','notag'))
                for t in body_tokens):
                result.math_aliases[name]=(envs[0].kind,envs[0].name)
            elif len(envs)==2 and all(t in envs or t.kind in ('comment','break') or
                    (t.kind=='text' and not body[t.start:t.end].strip()) for t in body_tokens):
                first,second=envs
                if first.kind==second.kind=='begin' and first.name in MATH_ENVS and second.name in _NESTED_MATH_ENVS:
                    nested_aliases[name]=('begin',first.name,second.name)
                elif first.kind==second.kind=='end' and first.name in _NESTED_MATH_ENVS and second.name in MATH_ENVS:
                    nested_aliases[name]=('end',second.name,first.name)
    signatures=set(nested_aliases.values())
    for name,(kind,outer,inner) in nested_aliases.items():
        opposite='end' if kind=='begin' else 'begin'
        if (opposite,outer,inner) in signatures:
            result.math_aliases[name]=(kind,outer)
    # Resolve simple alias chains, without expanding text or guessing unknown commands.
    for _ in range(16):
        changed=False
        for name,body in result.bodies.items():
            target=_CONTROL.fullmatch(body.strip())
            if name not in result.math_aliases and target and target[1] in result.math_aliases:
                result.math_aliases[name]=result.math_aliases[target[1]];changed=True
        if not changed: break
    from .latex_semantics import populate_acronyms
    populate_acronyms(text, result)
    return result


def _safe_body_declarations(text: str, context: Declarations) -> frozenset[int]:
    """Prove a narrow subset of document-level inline definitions is scope-safe.

    Only a single explicit new/provide declaration before any use, outside other
    environments, groups and conditionals qualifies. Redefinitions and structural
    or unknown macro bodies still require review. No TeX is executed or expanded.
    """
    safe = set()
    pending_math=[]
    environments = []
    scope_ends=[]
    conditional_depth = 0
    stream=list(scan(text));pairs={};pending=[]
    for t in stream:
        if t.kind=='begin':pending.append(t)
        elif t.kind=='end' and pending and pending[-1].name==t.name:
            pairs[pending.pop().start]=t.end
    definers = r'\\(?:newcommand|renewcommand|providecommand|DeclareRobustCommand|DeclareSIUnit|def|gdef|edef|xdef|let)\*?\s*\{?\s*\\'
    for token in stream:
        if token.kind == 'begin':
            environments.append(token.name)
            scope_ends.append(pairs.get(token.start,len(text)))
        elif token.kind == 'end':
            if environments and environments[-1] == token.name:
                environments.pop()
                scope_ends.pop()
            else:
                return frozenset()  # malformed scope cannot justify acceptance
        elif token.kind == 'command' and token.name.startswith('if') and token.name!='iff':
            conditional_depth += 1
        elif token.kind == 'command' and token.name == 'fi':
            conditional_depth = max(0, conditional_depth - 1)
        elif (token.kind == 'declaration' and token.name in ('newcommand','providecommand','DeclareRobustCommand','DeclareSIUnit','def','let','renewcommand')
              and environments and environments[0]=='document' and not conditional_depth):
            match = re.match(r'\\[A-Za-z]+\*?\s*\{?\s*\\([A-Za-z@]+)', text[token.start:token.end])
            if not match:
                continue
            name = match[1]
            candidate = declarations(text[token.start:token.end])
            if (0, token.end-token.start) not in candidate.ranges:
                continue
            # A document-level heading decorator may forward to an earlier let
            # snapshot. Its visible title and structural level must be unchanged.
            if token.name=='renewcommand' and name in ('section','subsection','subsubsection','paragraph','subparagraph','chapter'):
                body=candidate.bodies.get(name,'');calls=list(scan(body,arities=context.arities))
                forwards=[t for t in calls if t.kind=='command' and context.heading_aliases.get(t.name)==name and t.argument and body[slice(*t.argument)]=='#1']
                later=text[token.end:]
                ordinary_calls=not re.search(r'\\'+re.escape(name)+r'\s*(?:\*|\[)',later)
                if (environments==['document'] and candidate.arities.get(name)==1 and len(forwards)==1 and ordinary_calls and
                    all(t in forwards or t.kind=='comment' or (t.kind=='text' and not body[t.start:t.end].strip()) or
                        (t.kind=='command' and t.name in ('FloatBarrier','relax','noindent','phantomsection')) for t in calls)):
                    safe.add(token.start)
                continue
            if token.name=='renewcommand':continue
            trial = Declarations(arities={**context.arities, **candidate.arities},
                                 bodies={**context.bodies, **candidate.bodies},
                                 defaults={**context.defaults,**candidate.defaults})
            inline=trial.inline(name)
            if not inline and name not in candidate.math_aliases and name not in candidate.math_wrappers and name not in candidate.heading_aliases:
                continue
            if re.search(r'\\'+re.escape(name)+r'(?![A-Za-z@])', text[:token.start]):
                continue
            if len(re.findall(definers+re.escape(name)+r'(?![A-Za-z@])', text)) != 1:
                continue
            if re.search(r'\\'+re.escape(name)+r'(?![A-Za-z@])',text[scope_ends[-1]:]):
                continue  # A global proof may not leak a local definition.
            if name in candidate.heading_aliases:
                context.arities.update(candidate.arities);context.bodies.update(candidate.bodies)
                context.defaults.update(candidate.defaults)
                context.heading_aliases.update(candidate.heading_aliases);context.heading_templates.update(candidate.heading_templates)
                context.ranges.append((token.start,token.end));safe.add(token.start);continue
            if not inline:
                pending_math.append((name,candidate,token.start,token.end))
                continue
            context.arities[name] = candidate.arities[name]
            context.defaults.update(candidate.defaults)
            context.bodies[name] = candidate.bodies[name]
            context._inline_cache.clear()
            span = (token.start, token.end)
            if span not in context.ranges:
                context.ranges.append(span)
            safe.add(token.start)
    aliases={**context.math_aliases}
    for name,candidate,start,end in pending_math:aliases.update(candidate.math_aliases)
    signatures=set(aliases.values())
    for name,candidate,start,end in pending_math:
        paired=all((('end' if kind=='begin' else 'begin'),environment) in signatures
                   for kind,environment in candidate.math_aliases.values())
        if name not in candidate.math_wrappers and not paired:continue
        context.arities.update(candidate.arities);context.bodies.update(candidate.bodies)
        context.defaults.update(candidate.defaults)
        context.math_aliases.update(candidate.math_aliases);context.math_wrappers.update(candidate.math_wrappers)
        if (start,end) not in context.ranges:context.ranges.append((start,end))
        context._inline_cache.clear();safe.add(start)
    return frozenset(safe)


def safe_body_declarations(text: str,context: Declarations) -> frozenset[int]:
    baseline=(dict(context.bodies),dict(context.arities),dict(context.defaults),set(context.opaque_macros))
    safe=_safe_body_declarations(text,context)
    from .scoped_macros import install_bindings
    return safe | install_bindings(text,context,baseline)
