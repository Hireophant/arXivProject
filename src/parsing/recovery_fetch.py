"""Explicit, resumable source download for M2 recovery; never called by parsing.

One connection, >=3.1 seconds between requests. HTTP 403/429 stops the visit.
Completed archives are accepted only when all prepared manuscript bytes match.
"""
from __future__ import annotations
import argparse,json,time,re,hashlib,tarfile
from pathlib import Path
import requests
from .inputs import load_publications
from .gather import gather_version
from .khang_lex import scan
from .recovery import archive_members,verify_manuscript,build_recovery_manifest


def fetch_sources(raw_root:Path,cache_root:Path,*,limit:int|None=None,
                  max_archive_bytes:int=128*1024**2,progress=None,dependencies:bool=False,
                  versions: tuple[str, ...] = ()) -> dict:
    """Fetch a bounded visit, saving partial bytes and a machine-readable report.

    Existing complete/partial files are checksum-verified before resume. A rate
    limit leaves the remaining queue pending, without retrying other papers.
    """
    if limit is not None and limit<1:raise ValueError('Recovery limit must be positive')
    if max_archive_bytes<1:raise ValueError('Recovery byte limit must be positive')
    cache_root=Path(cache_root).resolve();cache_root.mkdir(parents=True,exist_ok=True)
    selected=set(versions)
    available=set()
    jobs=[]
    for publication in load_publications(raw_root):
        for version in publication.versions:
            if version.source_status!='tex':continue
            key=f'{version.arxiv_id}v{version.version}'
            if selected:
                if key not in selected:continue
                available.add(key)
            else:
                gathered=gather_version(version)
                if dependencies:
                    if gathered.root_path is not None and not any(d.code=='INCLUDE_MISSING' for d in gathered.diagnostics):continue
                if gathered.root_path is not None:
                    if not dependencies and not any(not b.exists for b in gathered.bib_paths):continue
                    if not dependencies and any(t.kind=='command' and t.name=='bibitem' for t in scan(gathered.latex)):continue
            receipt=json.loads((version.source_dir.parent/f'.v{version.version}.receipt.json').read_text())
            jobs.append((receipt['result']['archive_bytes'],version,receipt['files_sha256'],receipt['result'].get('source_paths')))
    if selected-available:
        raise ValueError('Selected versions are absent or have no verified TeX input: '+', '.join(sorted(selected-available)))
    jobs.sort(key=lambda row:(row[0],row[1].arxiv_id,row[1].version))
    report={'attempted':0,'completed':0,'events':[],'stopped':None};last_request=0.0
    with requests.Session() as session:
        for size,version,source_hashes,source_paths in jobs:
            key=f'{version.arxiv_id}v{version.version}';target=cache_root/(key+'.source')
            def verify(data):verify_manuscript(archive_members(data),source_hashes,version.source_fingerprint,source_paths)
            if target.is_file():
                verify(target.read_bytes());continue
            if limit is not None and report['attempted']>=limit:break
            if size>max_archive_bytes:
                report['events'].append({'key':key,'status':'archive_too_large','bytes':size});continue
            report['attempted']+=1
            partial=cache_root/(key+'.part');state_path=cache_root/(key+'.part.json')
            data=partial.read_bytes() if partial.exists() else b''
            if data:
                saved=json.loads(state_path.read_text())
                if (saved['source_fingerprint']!=version.source_fingerprint or
                    saved['sha256']!=hashlib.sha256(data).hexdigest()):
                    raise ValueError('Recovery partial download checksum/fingerprint mismatch')
            total=saved['total'] if data else size;url=f'https://export.arxiv.org/src/{key}';error=None
            while len(data)<total:
                time.sleep(max(0,3.2-(time.monotonic()-last_request)))
                start=len(data);end=min(total-1,start+524287)
                try:
                    response=session.get(url,headers={'User-Agent':'arXivProject-bibliography-recovery/1.0',
                        'Accept-Encoding':'identity','Range':f'bytes={start}-{end}'},timeout=(15,45),stream=True)
                    last_request=time.monotonic()
                    if response.status_code in (403,429):
                        report['stopped']={'status':response.status_code,'key':key,'retry_after':response.headers.get('Retry-After')}
                        response.close();break
                    response.raise_for_status()
                    if response.status_code==206:
                        match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',response.headers.get('Content-Range',''))
                        if (not match or int(match[1])!=start or int(match[2])>end or int(match[2])<start or int(match[3])<=int(match[2])):raise ValueError('Unexpected recovery Content-Range')
                        total=int(match[3]);expected=int(match[2])-start+1
                    elif response.status_code==200 and start==0:
                        total=int(response.headers.get('Content-Length',size));expected=total
                    else:raise ValueError('Server did not honor recovery resume request')
                    if total>max_archive_bytes:raise ValueError('Recovery archive exceeds configured limit')
                    chunks=[];count=0
                    try:
                        for chunk in response.iter_content(65536):
                            count+=len(chunk)
                            if count>expected or start+count>max_archive_bytes:raise ValueError('Recovery response exceeds advertised size')
                            chunks.append(chunk)
                    except requests.RequestException:
                        if not chunks:raise
                    finally:response.close()
                    data+=b''.join(chunks)
                    if len(data)==start:raise ValueError('Recovery transfer made no progress')
                    partial.write_bytes(data)
                    state_path.write_text(json.dumps({'source_fingerprint':version.source_fingerprint,
                        'sha256':hashlib.sha256(data).hexdigest(),'url':url,'total':total}))
                except (requests.RequestException,ValueError,OSError) as exc:
                    error=str(exc);break
            if report['stopped']:
                report['events'].append({'key':key,'status':'pending_rate_limit','partial_bytes':len(data)})
                break
            if error is None and len(data)==total:
                try:
                    verify(data);partial.rename(target);state_path.unlink(missing_ok=True)
                    report['completed']+=1
                    report['events'].append({'key':key,'status':'verified','bytes':len(data)})
                    if progress:progress(f'Verified original source: {key} ({len(data)} bytes)')
                except (ValueError,tarfile.TarError) as exc:error=str(exc)
            if error:report['events'].append({'key':key,'status':'not_verified','error':error})
            (cache_root/'download_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (cache_root/'download_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report


def main() -> None:
    """CLI: download originals, then build an offline bundle in a new directory."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw',type=Path,required=True);parser.add_argument('--cache',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--limit',type=int)
    parser.add_argument('--offline',action='store_true')
    parser.add_argument('--dependencies',action='store_true',help='Fetch original archives for unresolved roots/includes instead of bibliography-only failures')
    parser.add_argument('--version', action='append', default=[], metavar='ARXIV_IDvN',
                        help='Select one exact prepared TeX version. Repeat to select more than one.')
    args=parser.parse_args()
    if not args.offline:print(json.dumps(fetch_sources(args.raw,args.cache,limit=args.limit,progress=print,
        dependencies=args.dependencies,versions=tuple(args.version)),ensure_ascii=False))
    print(build_recovery_manifest(args.raw,args.cache,args.output))


if __name__=='__main__':main()
