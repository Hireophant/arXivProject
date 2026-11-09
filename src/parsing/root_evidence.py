"""Root evidence from explicit branch declarations and validated M1 metadata.

No filename preference chooses between two manuscripts. A title match must be
unique across all candidates; ties and unavailable evidence remain unresolved.
"""
from __future__ import annotations
import hashlib,json,re,unicodedata
from pathlib import Path
from .khang_lex import scan,group_end,_argument_space


def class_in_all_file_branches(text,depth=0):
    if depth>=8:return False
    for token in scan(text):
        if token.kind=='command' and token.name=='documentclass' and token.argument:return True
        if token.kind!='command' or token.name!='IfFileExists':continue
        pos=token.start+len('\\IfFileExists');groups=[]
        for _ in range(3):
            pos=_argument_space(text,pos)
            if pos>=len(text) or text[pos]!='{':break
            end,ok=group_end(text,pos)
            if not ok:break
            groups.append(text[pos+1:end-1]);pos=end
        if len(groups)==3 and all(class_in_all_file_branches(branch,depth+1) for branch in groups[1:]):return True
    return False


def _title(value):
    value=re.sub(r'(?m)(?<!\\)%[^\n]*','',value)
    value=re.sub(r'\\(?:thanks|footnote)\s*\{[^{}]*\}','',value)
    value=re.sub(r'\\(?:textbf|textit|emph|textrm|textnormal|textsf)\b','',value)
    value=value.replace(r'\&','&').replace(r'\_','_').replace('~',' ')
    value=unicodedata.normalize('NFKC',value).casefold()
    return tuple(re.findall(r'[^\W_]+',value))


def metadata_root(source_dir,texts,candidates):
    path=Path(source_dir).parent.parent/'metadata.json'
    try:
        data=path.read_bytes();metadata=json.loads(data)
    except (ValueError,OSError):return None
    if not isinstance(metadata,dict):return None
    identifier=metadata.get('arxiv_id')
    if (not isinstance(identifier,str) or identifier.replace('/','-').replace('.','-')!=Path(source_dir).parent.parent.name
            or not isinstance(metadata.get('title'),str)):return None
    # M1 metadata describes the latest submission. Its current title must not
    # select a draft/template in an older version whose real title may differ.
    revisions=metadata.get('revised_dates')
    if isinstance(revisions,list):latest=len(revisions)+1
    else:
        available=[int(p.name[1:]) for p in Path(source_dir).parent.iterdir()
            if p.is_dir() and re.fullmatch(r'v[1-9]\d*',p.name)]
        latest=max(available,default=0)
    if Path(source_dir).name!='v'+str(latest):return None
    expected=_title(metadata['title']);matches=[]
    if not expected:return None
    for candidate in candidates:
        for token in scan(texts[candidate]):
            if token.kind=='command' and token.name in ('title','icmltitle','arxivtitle') and token.argument:
                if _title(texts[candidate][slice(*token.argument)])==expected:matches.append(candidate);break
    if len(matches)!=1:return None
    return matches[0],hashlib.sha256(data).hexdigest()
