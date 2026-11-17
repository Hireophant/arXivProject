"""Read source-declared listing-only tcolorboxes without interpreting their code."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .environment_semantics import _group
from .khang_lex import _argument_space, group_end, listing_end, scan

_LAYOUT = {'colback','colframe','coltitle','boxrule','arc','left','right','top','bottom',
           'width','breakable','enhanced','fonttitle','title'}
_LISTING_LAYOUT = {'basicstyle','breaklines','columns','keepspaces','showstringspaces','tabsize','language'}
_FONTS = re.compile(r'\\(?:ttfamily|sffamily|rmfamily|small|footnotesize|scriptsize|bfseries)\b')


@dataclass(frozen=True)
class Listing:
    mandatory: int
    optional: bool
    title: str


def _options(text: str) -> list[str]:
    parts = []
    start = cursor = 0
    while cursor < len(text):
        if text[cursor] == '{':
            cursor, valid = group_end(text, cursor)
            if not valid:
                raise ValueError('Unclosed listing option')
        elif text[cursor] == '%':
            end = text.find('\n', cursor)
            text = text[:cursor] + (text[end+1:] if end>=0 else '')
        elif text[cursor] == ',':
            parts.append(text[start:cursor].strip())
            cursor += 1
            start = cursor
        else:
            cursor += 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def _layout_options(text: str, *, declaration: bool, optional: bool = False) -> tuple[str, bool]:
    title = ''
    literal = False
    for part in _options(text):
        key, equal, value = part.partition('=')
        key, value = key.strip(), value.strip()
        if declaration and optional and part == '#1':
            continue
        if declaration and part == 'listing only':
            literal = True
            continue
        if key == 'listing options' and equal and value.startswith('{'):
            end, valid = group_end(value, 0)
            if not valid or end != len(value):
                raise ValueError('Invalid listing options')
            for option in _options(value[1:-1]):
                setting, _, argument = option.partition('=')
                if setting.strip() not in _LISTING_LAYOUT or '#' in argument or '\\' in _FONTS.sub('',argument):
                    raise ValueError('Executable or unknown listing option')
            continue
        if key not in _LAYOUT or '\\' in _FONTS.sub('',value) or (key!='title' and '#' in value):
            raise ValueError('Executable or unknown listing option')
        if key == 'title':
            title = value[1:-1] if value.startswith('{') and value.endswith('}') else value
    return title, literal


def declarations(text: str) -> dict[str, Listing]:
    """Only unique, unconditional preamble declarations provide literal evidence."""
    found = {}
    seen = set()
    body_start = len(text)
    conditional_depth = 0
    skip_newif = False
    for token in scan(text):
        if token.kind=='begin' and token.name=='document':
            body_start = token.end
            break
        if token.kind=='command':
            if skip_newif:
                skip_newif = False
            elif token.name=='newif':
                skip_newif = True
            elif token.name.startswith('if') and token.name!='iff':
                conditional_depth += 1
            elif token.name=='fi':
                conditional_depth = max(0,conditional_depth-1)
        if token.kind!='declaration' or not token.argument or token.name not in (
                'newtcblisting','renewtcblisting','newenvironment','renewenvironment','newtcolorbox','renewtcolorbox'):
            continue
        name = text[slice(*token.argument)].strip()
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9*_-]*',name):
            continue
        if name in seen:
            found.pop(name,None)
            continue
        seen.add(name)
        if token.name!='newtcblisting' or token.malformed or conditional_depth:
            continue
        try:
            cursor = _argument_space(text,token.argument[1]+1)
            arity = 0
            optional = False
            if text[cursor:cursor+1]=='[':
                count,cursor = _group(text,cursor,'[',']')
                arity = int(count)
                cursor = _argument_space(text,cursor)
                if text[cursor:cursor+1]=='[':
                    default,cursor = _group(text,cursor,'[',']')
                    if default.strip() or not arity:
                        continue
                    optional = True
            options,_ = _group(text,cursor)
            title,literal = _layout_options(options,declaration=True,optional=optional)
            if (literal and 0<=arity<=9 and '#' not in re.sub(r'#[1-9]','',title)
                    and all(int(n)<=arity for n in re.findall(r'#([1-9])',title))):
                found[name] = Listing(arity-int(optional),optional,title)
        except (ValueError,IndexError):
            continue
    for token in scan(text[body_start:],literal_envs=found):
        if token.kind=='declaration' and token.argument and token.name in (
                'newtcblisting','renewtcblisting','newenvironment','renewenvironment','newtcolorbox','renewtcolorbox'):
            a,b = token.argument
            found.pop(text[body_start+a:body_start+b].strip(),None)
    return found


def render(text: str, opening: re.Match[str], end: int, listing: Listing) -> str:
    """Keep the complete literal payload and substitute only visible title parameters."""
    cursor = opening.end()
    values = {}
    optional_title = ''
    if listing.optional:
        position = _argument_space(text,cursor)
        if text[position:position+1]=='[':
            options,cursor = _group(text,position,'[',']')
            optional_title,_ = _layout_options(options,declaration=False)
        values['1'] = ''
    for n in range(1+listing.optional,1+listing.optional+listing.mandatory):
        values[str(n)],cursor = _group(text,cursor)
    closing = listing_end(opening[1]).search(text,cursor,end)
    if not closing:
        raise ValueError('Unclosed source-declared literal listing')
    body = text[cursor:closing.start()]
    title = optional_title or re.sub(r'#([1-9])',lambda m:values[m[1]],listing.title)
    for env in ('verbatim','lstlisting','Verbatim'):
        marker = r'\end{'+env+'}'
        if marker not in body:
            return (title+'\n' if title else '') + r'\begin{'+env+'}'+body+marker
    raise ValueError('No safe literal delimiter for source-declared listing')
