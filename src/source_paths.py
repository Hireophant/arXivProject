"""Portable physical storage with immutable, exact original archive path identities.

Only versions with reserved/case-colliding retained names are encoded. TeX bytes
are never edited; receipts bind every encoded filename to the original name.
"""
from __future__ import annotations
import hashlib,json,re
from pathlib import Path,PurePosixPath

_RESERVED=re.compile(r'(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?$')


def logical_name(name: str) -> str:
    if not isinstance(name,str) or not name or name.startswith('/') or '\\' in name:
        raise ValueError('Unsafe logical source path')
    parts=[p for p in name.split('/') if p not in ('','.')]
    if not parts or any(p=='..' or ':' in p or any(ord(c)<32 for c in p) for p in parts):
        raise ValueError('Unsafe logical source path')
    return '/'.join(parts)


def encoded_name(name: str) -> str:
    name=logical_name(name);suffix=PurePosixPath(name).suffix.lower()
    if suffix not in ('.tex','.bib'):raise ValueError('Source mapping must keep only TeX/BibTeX')
    return '_m1src/'+hashlib.sha256(name.encode('utf-8')).hexdigest()+suffix


def plan_paths(names: list[str]) -> dict[str,str]:
    """Return physical->logical; an empty map means unchanged native paths."""
    names=[logical_name(n) for n in names]
    if len(names)!=len(set(names)):raise ValueError('Duplicate logical source file')
    seen={};encode=False
    for name in names:
        parts=name.split('/')
        encode|=any(_RESERVED.fullmatch(p) is not None for p in parts)
        for i in range(1,len(parts)+1):
            prefix='/'.join(parts[:i]);old=seen.setdefault(prefix.casefold(),prefix)
            encode|=old!=prefix
    return {encoded_name(n):n for n in names} if encode else {}


def validate_paths(mapping,physical_names) -> dict[str,str]:
    if mapping is None:return {}
    if not isinstance(mapping,dict) or not mapping or set(mapping)!=set(physical_names):
        raise ValueError('Source path map differs from file inventory')
    logical=[]
    for physical,original in mapping.items():
        if logical_name(original)!=original or encoded_name(original)!=physical:
            raise ValueError('Source path map identity/hash mismatch')
        logical.append(original)
    if len(set(logical))!=len(logical):raise ValueError('Duplicate logical source path')
    return dict(mapping)


def source_inventory(root:Path) -> dict[str,str]:
    """Read a validated version receipt, returning logical->physical names."""
    root=Path(root);files={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and not p.is_symlink()}
    receipt=root.parent/('.'+root.name+'.receipt.json')
    if receipt.is_file():
        record=json.loads(receipt.read_text('utf-8'));mapping=record.get('result',{}).get('source_paths')
        if mapping is not None:
            validate_paths(mapping,record['files_sha256'])
            if set(mapping)!=files:raise ValueError('Mapped source files differ from current directory')
            return {logical:physical for physical,logical in mapping.items()}
    return {name:name for name in files}


def source_path(root:Path,logical:str,inventory:dict[str,str]|None=None) -> Path:
    root=Path(root).resolve();logical=logical_name(logical)
    if inventory is None:
        receipt=root.parent/('.'+root.name+'.receipt.json');mapping=None
        if receipt.is_file():
            record=json.loads(receipt.read_text('utf-8'));mapping=record.get('result',{}).get('source_paths')
            if mapping is not None:validate_paths(mapping,record['files_sha256'])
        inventory={name:physical for physical,name in mapping.items()} if mapping else {}
    physical=inventory.get(logical,logical);target=root/physical
    if target.is_symlink() or not target.resolve().is_relative_to(root):raise ValueError('Source path escapes root')
    return target
