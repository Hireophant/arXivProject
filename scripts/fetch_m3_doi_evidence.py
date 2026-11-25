"""Retrieve publisher-deposited metadata for exact DOI strings in a train review queue."""
import argparse
from hashlib import sha256
import html
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from scripts.prepare_m3_train_rule_review import write_json
from scripts.reconcile_m3_v3_m1 import _doi, _id
from scripts.review_m3_v3_train import _read_jsonl


def _record(work):
    doi = _doi(work['DOI'])
    title = next(iter(work.get('title', [])), '')
    title = html.unescape(re.sub(r'<[^>]+>', '', title))
    authors = [' '.join((author.get('given', ''), author.get('family', ''))).strip()
               or author.get('name', '') for author in work.get('author', [])]
    dates = work.get('published', {}).get('date-parts', [])
    related_arxiv = set()
    for name, links in work.get('relation', {}).items():
        if name not in {'has-preprint', 'is-preprint-of', 'is-identical-to'}:
            continue
        for link in links:
            raw = link.get('id', '')
            candidate = _id(raw.removeprefix('10.48550/arxiv.'))
            if candidate:
                related_arxiv.add(candidate)
    return dict(doi=doi, title=title, authors=[name for name in authors if name],
                year=dates[0][0] if dates and dates[0] else None, arxiv_ids=sorted(related_arxiv),
                s2_id=None, source_url=f'https://api.crossref.org/works/{doi}')


def run(queue, directory):
    directory.mkdir(exist_ok=True, parents=True)
    rows = _read_jsonl(queue)
    dois = sorted({value for row in rows.values() for field in ('doi', 'url')
                   if (value := _doi(row[field])) and ',' not in value})
    records = {}
    inventory = []
    rejected = []
    # Requests are serial, with at most one request per second.
    for start in range(0, len(dois), 32):
        batch = dois[start:start + 32]
        query = urlencode({'filter': ','.join(f'doi:{doi}' for doi in batch), 'rows': len(batch),
                           'select': 'DOI,title,author,published,type,relation'})
        url = f'https://api.crossref.org/works?{query}'
        path = directory / f'{sha256(url.encode()).hexdigest()}.json'
        if path.exists():
            content = path.read_bytes()
        else:
            time.sleep(1)
            try:
                with urlopen(Request(url, headers={'User-Agent': 'arXivProject-M3-citation-audit/3'}), timeout=20) as response:
                    content = response.read()
            except HTTPError as exc:
                if exc.code in {400, 404}:
                    rejected.extend(batch)
                    continue
                raise
            path.write_bytes(content)
        digest = sha256(content).hexdigest()
        items = [_record(row) for row in json.loads(content)['message']['items']]
        if {row['doi'] for row in items} - set(batch):
            raise ValueError('Crossref returned DOIs outside the requested batch')
        for row in items:
            if row['title'] and row['authors']:
                records[row['doi']] = dict(row, api_query=url, response_sha256=digest)
        inventory.append(dict(path=path.name, url=url, sha256=digest, records=len(items)))
    write_json(directory / 'crossref_metadata.json', records)
    write_json(directory / 'manifest.json', dict(requested=len(dois), retrieved=len(records), responses=inventory,
                                                 rejected=rejected, metadata_sha256=sha256((directory / 'crossref_metadata.json').read_bytes()).hexdigest()))
    print(f'Retrieved Crossref metadata for {len(records)}/{len(dois)} registered DOI strings', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('queue', type=Path)
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    run(args.queue, args.directory)
