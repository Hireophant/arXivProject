"""Fetch official arXiv metadata for explicit identifiers on the pending train queue."""
import argparse
from hashlib import sha256
from pathlib import Path
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree

import pyarrow.parquet as pq

from scripts.prepare_m3_train_rule_review import write_json
from scripts.reconcile_m3_v3_m1 import _authors, _registered_metadata, _title
from scripts.review_m3_v3_train import _key, _read_jsonl
from src.matching.cleaning import _cited_ids
from src.matching.contracts import normalize_arxiv_id

NS = {'atom': 'http://www.w3.org/2005/Atom', 'arxiv': 'http://arxiv.org/schemas/atom'}


def read_feed(content, source_url):
    rows = {}
    for entry in ElementTree.fromstring(content).findall('atom:entry', NS):
        raw_id = entry.findtext('atom:id', namespaces=NS) or ''
        if '/abs/' not in raw_id:
            continue
        identifier = normalize_arxiv_id(raw_id.split('/abs/', 1)[1])
        title = ' '.join((entry.findtext('atom:title', namespaces=NS) or '').split())
        date = entry.findtext('atom:published', namespaces=NS) or ''
        authors = [row.text for row in entry.findall('atom:author/atom:name', NS) if row.text]
        if title and authors:
            rows[identifier] = dict(arxiv_ids=[identifier], title=title, authors=authors, s2_id=None,
                                    year=int(date[:4]) if date[:4].isdigit() else None,
                                    doi=entry.findtext('arxiv:doi', namespaces=NS),
                                    source_url=f'https://arxiv.org/abs/{identifier}', api_query=source_url,
                                    response_sha256=sha256(content).hexdigest())
    return rows


def _download_batch(url):
    request = Request(url, headers={'User-Agent': 'arXivProject-M3-citation-audit/3'})
    delay = 3.2
    for attempt in range(3):
        time.sleep(delay)
        try:
            with urlopen(request, timeout=25) as response:
                return response.read()
        except (HTTPError, URLError, TimeoutError) as exc:
            if attempt == 2 or (isinstance(exc, HTTPError) and exc.code not in {429, 500, 502, 503, 504}):
                raise
            retry_after = (exc.headers.get('Retry-After') or '') if isinstance(exc, HTTPError) else ''
            delay = max(delay * 2, int(retry_after) if retry_after.isdigit() else 0)


def run(package, remaining, directory, *, candidate_metadata=False, all_blocking_candidates=False,
        known_metadata=()):
    directory.mkdir(exist_ok=True, parents=True)
    queue = _read_jsonl(remaining)
    if candidate_metadata or all_blocking_candidates:
        ids = set()
        for item in queue.values():
            detail = item.get('candidate_evidence') or {}
            work = detail.get('candidate') or {}
            candidate = detail.get('ref_arxiv_id') or (detail.get('staged_candidate') or {}).get('ref_arxiv_id')
            if candidate and (all_blocking_candidates or not work or len(_title(work['title']).split()) < 3
                              or not _authors(work['authors']) or detail.get('title_token_overlap', 0) >= .85):
                ids.add(candidate)
            if all_blocking_candidates:
                ids.update((detail.get('identified_work') or {}).get('arxiv_ids', []))
                for alternative in detail.get('alternatives', []):
                    other = alternative.get('ref_arxiv_id') or (alternative.get('staged_candidate') or {}).get('ref_arxiv_id')
                    if other:
                        ids.add(other)
                cited = _cited_ids(item)
                if len(cited) == 1:
                    ids.add(cited[0])
    else:
        target_ids = sorted({pid for pid, _ in queue})
        entries = pq.read_table(package / 'data/bibtex', filters=[('arxiv_id', 'in', target_ids)]).to_pylist()
        ids = {'1306.6327', '1306.6329', '1105.3311', '1107.5454'}
        for entry in entries:
            row = queue.get(_key(entry))
            if row and row['reason'].startswith(('source_identity_', 'citation_arxiv_id_conflicts')):
                cited = _cited_ids(entry)
                if len(cited) == 1:
                    ids.add(cited[0])
    known = {identifier for path in known_metadata for identifier in _registered_metadata(path)}
    cached = len(ids & known)
    ids = sorted(ids - known)
    records = {}
    fetched = []
    for start in range(0, len(ids), 50):
        batch = ids[start:start + 50]
        query = urlencode({'id_list': ','.join(batch), 'max_results': len(batch)})
        url = f'https://export.arxiv.org/api/query?{query}'
        path = directory / f'{sha256(url.encode()).hexdigest()}.xml'
        if not path.exists():
            # arXiv legacy API allows a single connection and one request per three seconds.
            body = _download_batch(url)
            batch_records = read_feed(body, url)
            if set(batch_records) - set(batch):
                raise ValueError('API returned IDs outside the batch')
            path.write_bytes(body)
        else:
            body = path.read_bytes()
            batch_records = read_feed(body, url)
        records.update(batch_records)
        fetched.append(dict(path=path.name, url=url, sha256=sha256(body).hexdigest(), records=len(batch_records)))
    write_json(directory / 'arxiv_metadata.json', records)
    write_json(directory / 'manifest.json', dict(requested=len(ids), retrieved=len(records), responses=fetched,
                                                 already_registered=cached,
                                                 metadata_sha256=sha256((directory / 'arxiv_metadata.json').read_bytes()).hexdigest()))
    print(f'Retrieved official arXiv metadata for {len(records)}/{len(ids)} public IDs', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('package', 'remaining', 'directory'):
        parser.add_argument(name, type=Path)
    candidate_mode = parser.add_mutually_exclusive_group()
    candidate_mode.add_argument('--candidate-metadata', action='store_true')
    candidate_mode.add_argument('--all-blocking-candidates', action='store_true')
    parser.add_argument('--known-metadata', type=Path, action='append', default=[])
    args = parser.parse_args()
    run(args.package, args.remaining, args.directory, candidate_metadata=args.candidate_metadata,
        all_blocking_candidates=args.all_blocking_candidates, known_metadata=args.known_metadata)
