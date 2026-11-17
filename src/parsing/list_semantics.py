"""Static enumeration counter actions, owned by the list rather than item prose."""
import re
from .khang_lex import scan
from .latex_semantics import arguments

_ENUMS=frozenset(('enumerate','compactenum','enumerate*','inparaenum'))

def counter_actions(text):
    actions=[];stack=[];items=0
    for t in scan(text):
        if t.kind=='begin':stack.append(t.name)
        elif t.kind=='end' and stack and stack[-1]==t.name:stack.pop()
        elif len(stack)==1 and stack[0] in _ENUMS and t.kind=='command':
            if t.name=='item':items+=1
            if t.name!='setcounter':continue
            try:spans,end=arguments(text,t.start,t.name,arity=2)
            except ValueError:continue
            name,value=[text[a:b].strip() for a,b in spans]
            if re.fullmatch(r'enum(?:i|ii|iii|iv)',name) and re.fullmatch(r'[+-]?\d+',value):
                actions.append((items,name,int(value),t.start,end))
    return actions
