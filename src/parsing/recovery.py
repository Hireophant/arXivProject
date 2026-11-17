"""Offline, verified bibliography/root supplements from the original version archive.

Recovery is an explicit preparation step. The parser never downloads anything.
The original prepared corpus and M1 receipts remain unchanged. Every supplement
is tied to the same manuscript bytes and to an immutable manifest digest.
"""
from __future__ import annotations
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path,PurePosixPath
import hashlib,io,json,tarfile,shutil
try:
 from ..source_paths import validate_paths
except ImportError:
 from source_paths import validate_paths

_KIND='m2-bibliography-recovery-1.0'
_CURRENT=ContextVar('m2_bibliography_recovery',default=None)
_DEPENDENCY_SUFFIXES=frozenset(('.inc','.sty','.cls','.fd','.def','.clo'))


def _sha(data):return hashlib.sha256(data).hexdigest()
def _canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def _file(root,relative):
 p=PurePosixPath(relative)
 if p.is_absolute() or '..' in p.parts or '\\' in relative or ':' in relative:raise ValueError('Invalid recovery artifact path')
 target=root/relative
 if not target.resolve().is_relative_to(root.resolve()) or target.is_symlink():raise ValueError('Recovery artifact escapes root')
 return target


def archive_members(data:bytes) -> dict[str,bytes]:
 """Read selected text members without ever extracting untrusted archive paths."""
 members={};total=0
 with tarfile.open(fileobj=io.BytesIO(data),mode='r:*') as archive:
  for i,member in enumerate(archive):
   if i>50000 or member.issym() or member.islnk():raise ValueError('Invalid source archive member')
   name=PurePosixPath(member.name)
   if name.is_absolute() or '..' in name.parts or '\\' in member.name:raise ValueError('Unsafe source archive path')
   if not member.isfile():continue
   total+=member.size
   if total>512*1024**2:raise ValueError('Source expansion exceeds recovery limit')
   if name.suffix.lower() not in {'.tex','.bib','.bbl'} | _DEPENDENCY_SUFFIXES and name.name!='00README.json':continue
   if member.size>32*1024**2:raise ValueError('Source text exceeds recovery limit')
   key=name.as_posix()
   if key in members:raise ValueError('Duplicate source archive member')
   members[key]=archive.extractfile(member).read()
 return members


def verify_manuscript(members,source_hashes,fingerprint,source_paths=None):
 mapping=validate_paths(source_paths,source_hashes)
 expected=_sha(json.dumps(dict(status='success',files=source_hashes),ensure_ascii=False,sort_keys=True,allow_nan=False).encode('utf-8'))
 if expected!=fingerprint:raise ValueError('Recovery source fingerprint does not match prepared input')
 if not source_hashes or any(mapping.get(name,name) not in members or _sha(members[mapping.get(name,name)])!=digest for name,digest in source_hashes.items()):
  raise ValueError('Original archive differs from the prepared manuscript')


@dataclass
class RecoveryStore:
 path:Path
 digest:str
 entries:dict
 verified:set

 def assert_current(self):
  if _sha(self.path.read_bytes())!=self.digest:raise ValueError('Recovery manifest changed during parsing')

 def entry_for(self,version):
  self.assert_current();entry=self.entries.get(f'{version.arxiv_id}v{version.version}')
  if entry is None:return None
  if entry['source_url']!=f'https://export.arxiv.org/src/{version.arxiv_id}v{version.version}':raise ValueError('Recovery source URL/version mismatch')
  if entry['source_fingerprint']!=version.source_fingerprint:raise ValueError('Recovery fingerprint mismatch')
  data=_file(self.path.parent,entry['archive']).read_bytes()
  if _sha(data)!=entry['archive_sha256']:raise ValueError('Recovery archive checksum mismatch')
  for artifact in entry['artifacts']:
   if _sha(_file(self.path.parent,artifact['path']).read_bytes())!=artifact['sha256']:
    raise ValueError('Recovery bibliography checksum mismatch')
  key=(version.arxiv_id,version.version)
  if key not in self.verified:
   members=archive_members(data);verify_manuscript(members,entry['source_hashes'],version.source_fingerprint,entry.get('source_paths'))
   if 'known_files' in entry and set(entry['known_files'])!=set(members):
    raise ValueError('Recovery file-existence evidence disagrees with archive')
   for artifact in entry['artifacts']:
    if artifact['member'] not in members or _sha(members[artifact['member']])!=artifact['sha256']:
     raise ValueError('Recovered bibliography disagrees with original archive')
    if artifact.get('role')=='source' and PurePosixPath(artifact['member']).suffix.lower() not in _DEPENDENCY_SUFFIXES:
     raise ValueError('Invalid recovered source dependency kind')
    if artifact.get('role','bibliography')=='bibliography' and PurePosixPath(artifact['member']).suffix.lower()!='.bbl':
     raise ValueError('Invalid recovered bibliography kind')
   # Only arXiv's explicit top-level source metadata is an override.
   if entry.get('root_override'):
    readme=json.loads(members.get('00README.json',b'{}'))
    roots=[s['filename'] for s in readme.get('sources',[]) if s.get('usage')=='toplevel']
    if roots!=[entry['root_override']] or entry['root_override'] not in {entry.get('source_paths',{}).get(n,n) for n in entry['source_hashes']}:
     raise ValueError('Recovery root is not supported by source archive metadata')
   self.verified.add(key)
  return entry

 def bibliographies(self,version,root,*,paths=(),allow_root=True):
  entry=self.entry_for(version)
  if not entry:return []
  expected=set(paths)
  if root and allow_root:expected.add(PurePosixPath(root).with_suffix('.bbl').as_posix())
  def decode(path):
   data=path.read_bytes()
   try:return data.decode('utf-8-sig')
   except UnicodeDecodeError:return data.decode('latin-1')
  return [(artifact['member'],decode(_file(self.path.parent,artifact['path'])),artifact['sha256'])
          for artifact in entry['artifacts'] if artifact.get('role','bibliography')=='bibliography' and artifact['member'] in expected]

 def sources(self,version):
  entry=self.entry_for(version)
  if not entry:return {},set()
  sources={}
  for artifact in entry['artifacts']:
   if artifact.get('role')!='source':continue
   data=_file(self.path.parent,artifact['path']).read_bytes()
   try:text=data.decode('utf-8-sig');encoding='utf-8-sig'
   except UnicodeDecodeError:text=data.decode('latin-1');encoding='latin-1'
   sources[artifact['member']]=(text,encoding,artifact['sha256'])
  return sources,set(entry.get('known_files',()))


def load_recovery(path:Path|None) -> RecoveryStore|None:
 if path is None:return None
 path=Path(path).resolve();cached=_CURRENT.get()
 if cached is not None and cached.path==path:cached.assert_current();return cached
 data=path.read_bytes();record=json.loads(data)
 if record.get('kind')!=_KIND or not isinstance(record.get('entries'),dict):raise ValueError('Invalid recovery manifest')
 return RecoveryStore(path,_sha(data),record['entries'],set())


def build_recovery_manifest(raw_root:Path,archives:Path,destination:Path) -> Path:
 """Build an offline supplement from already downloaded, version-named archives.

 No generated reference metadata or guessed citation keys are used. A changed
 manuscript fails verification. Consumption is limited to declared paths and the root bibliography.
 """
 from .inputs import load_publications
 from .gather import find_root
 raw_root,archives,destination=map(lambda p:Path(p).resolve(),(raw_root,archives,destination))
 if destination.exists():raise FileExistsError('Use a new recovery destination')
 if destination.is_relative_to(raw_root) or raw_root.is_relative_to(destination):raise ValueError('Recovery must be separate from prepared raw')
 destination.mkdir(parents=True);entries={};failures=[]
 for publication in load_publications(raw_root):
  for version in publication.versions:
   key=f'{version.arxiv_id}v{version.version}';archive=archives/(key+'.source')
   if version.source_status!='tex' or not archive.is_file():continue
   try:
    data=archive.read_bytes();members=archive_members(data)
    receipt=json.loads((version.source_dir.parent/f'.v{version.version}.receipt.json').read_text())
    hashes=receipt['files_sha256'];mapping=receipt['result'].get('source_paths')
    verify_manuscript(members,hashes,version.source_fingerprint,mapping)
    logical_hashes={mapping.get(n,n) if mapping else n:h for n,h in hashes.items()}
    readme=json.loads(members.get('00README.json',b'{}'))
    roots=[s['filename'] for s in readme.get('sources',[]) if s.get('usage')=='toplevel']
    override=roots[0] if len(roots)==1 and roots[0] in logical_hashes else None
    try:root=override or find_root(version.source_dir,known_files=members)
    except ValueError:root=None
    selected=PurePosixPath(root).with_suffix('.bbl').as_posix() if root else None
    relative=f'archives/{key}.source';_file(destination,relative).parent.mkdir(exist_ok=True)
    _file(destination,relative).write_bytes(data);artifacts=[]
    for member,blob in sorted(members.items()):
     suffix=PurePosixPath(member).suffix.lower()
     if suffix=='.bbl':
      relative_bbl=(f'bibliographies/{key}.bbl' if member==selected else
                    f'bibliographies/{key}/{_sha(member.encode())}.bbl')
      target=_file(destination,relative_bbl);target.parent.mkdir(parents=True,exist_ok=True)
      target.write_bytes(blob)
      artifacts.append(dict(path=relative_bbl,member=member,sha256=_sha(blob)))
      continue
     if suffix not in _DEPENDENCY_SUFFIXES:continue
     relative_source=f'dependencies/{key}/{_sha(member.encode())}{PurePosixPath(member).suffix.lower()}'
     _file(destination,relative_source).parent.mkdir(parents=True,exist_ok=True)
     _file(destination,relative_source).write_bytes(blob)
     artifacts.append(dict(path=relative_source,member=member,sha256=_sha(blob),role='source'))
    entries[key]=dict(source_fingerprint=version.source_fingerprint,source_hashes=hashes,known_files=sorted(members),
       source_url=f'https://export.arxiv.org/src/{key}',archive=relative,archive_sha256=_sha(data),
       root_override=override,artifacts=artifacts)
    if mapping:entries[key]['source_paths']=mapping
   except (ValueError,OSError,KeyError,tarfile.TarError) as exc:
    failures.append(dict(arxiv_id=version.arxiv_id,version=version.version,error=str(exc)))
 manifest=destination/'manifest.json';manifest.write_bytes(_canonical(dict(kind=_KIND,entries=entries)))
 (destination/'report.json').write_bytes(_canonical(dict(entries=len(entries),
    bibliographies=sum(a.get('role','bibliography')=='bibliography' for e in entries.values() for a in e['artifacts']),
    dependencies=sum(a.get('role')=='source' for e in entries.values() for a in e['artifacts']),failures=failures)))
 return manifest
