"""Retrieve publisher-deposited metadata for exact DOI strings in a train review queue."""
import argparse
from collections import Counter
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
from scripts.reconcile_m3_v3_m1 import (
    _doi, _id, _registered_metadata, _title, bibliography_lead_signature, bibliography_signature,
    journal_bibliography_coordinates, journal_coordinate_signature, journal_deposit_matches,
)
from src.matching.cleaning import _cited_ids
from scripts.review_m3_v3_train import _read_jsonl

PUBLISHER_FIELDS = 'DOI,title,author,published,type,relation'
ARTICLE_FIELDS = PUBLISHER_FIELDS + ',ISSN,volume,page,article-number,update-to'


def _response(directory, url):
    path = directory / f'{sha256(url.encode()).hexdigest()}.json'
    if path.exists():
        return path, path.read_bytes()
    time.sleep(1)
    with urlopen(Request(url, headers={'User-Agent': 'arXivProject-M3-citation-audit/3'}), timeout=20) as response:
        content = response.read()
    path.write_bytes(content)
    return path, content


def _record(work):
    doi = _doi(work['DOI'])
    title = next(iter(work.get('title', [])), '')
    title = html.unescape(re.sub(r'<[^>]+>', '', title))
    authors = [' '.join((author.get('given', ''), author.get('family', ''))).strip()
               or author.get('name', '') for author in work.get('author', [])]
    dates = work.get('published', {}).get('date-parts', [])
    related_arxiv = set()
    related_dois = set()
    for name, links in work.get('relation', {}).items():
        for link in links:
            raw = link.get('id', '')
            if related_doi := _doi(raw):
                related_dois.add(related_doi)
            if name not in {'has-preprint', 'is-preprint-of', 'is-identical-to'}:
                continue
            identifier = related_doi.removeprefix('10.48550/arxiv.') if related_doi else raw
            candidate = _id(identifier)
            if candidate:
                related_arxiv.add(candidate)
    return dict(doi=doi, title=title, authors=[name for name in authors if name],
                year=dates[0][0] if dates and dates[0] else None, arxiv_ids=sorted(related_arxiv),
                s2_id=None, source_url=f'https://api.crossref.org/works/{doi}',
                related_dois=sorted(related_dois), is_update=bool(work.get('update-to')),
                publication_type=work.get('type'), journal_issns=sorted(work.get('ISSN') or []),
                volume=work.get('volume'), page=work.get('page'), article_number=work.get('article-number'))


def run(queue, directory, *, candidate_dois=False, known_metadata=()):
    directory.mkdir(exist_ok=True, parents=True)
    rows = _read_jsonl(queue)
    if candidate_dois:
        details = (row.get('candidate_evidence') or {} for row in rows.values())
        works = (work for detail in details for item in [detail, *detail.get('alternatives', [])]
                 for field in ('identified_work', 'candidate') if (work := item.get(field)))
        dois = {value for work in works if (value := _doi(work.get('doi'))) and ',' not in value
                and not value.startswith('10.48550/arxiv.')}
    else:
        dois = {value for row in rows.values() for field in ('doi', 'url')
                if (value := _doi(row[field])) and ',' not in value}
    known = {doi for path in known_metadata for doi in _registered_metadata(path)}
    cached = len(dois & known)
    dois = sorted(dois - known)
    records = {}
    inventory = []
    rejected = []
    # Requests are serial, with at most one request per second.
    for start in range(0, len(dois), 32):
        batch = dois[start:start + 32]
        query = urlencode({'filter': ','.join(f'doi:{doi}' for doi in batch), 'rows': len(batch),
                           'select': ARTICLE_FIELDS if candidate_dois else PUBLISHER_FIELDS})
        url = f'https://api.crossref.org/works?{query}'
        try:
            path, content = _response(directory, url)
        except HTTPError as exc:
            if candidate_dois and exc.code == 400:
                raise ValueError(f'Could not read article fields from Crossref: {exc.read()!r}') from exc
            if exc.code in {400, 404}:
                rejected.extend(batch)
                continue
            raise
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
                                                 already_registered=cached,
                                                 rejected=rejected, metadata_sha256=sha256((directory / 'crossref_metadata.json').read_bytes()).hexdigest()))
    print(f'Retrieved Crossref metadata for {len(records)}/{len(dois)} registered DOI strings', flush=True)


def run_bibliographic_search(queue, directory, limit, *, abbreviated_authors=False):
    directory.mkdir(exist_ok=True, parents=True)
    rows = _read_jsonl(queue)
    candidates = {}
    occurrences = Counter()
    reason = 'alternative_in_pool_not_excluded' if abbreviated_authors else 'source_identity_missing'
    signature = bibliography_lead_signature if abbreviated_authors else bibliography_signature
    for row in rows.values():
        if (row['reason'] != reason or _doi(row['doi']) or _doi(row['url'])
                or _cited_ids(row) or len(_title(row['title']).split()) < 4):
            continue
        key = signature(row)
        if key is None:
            continue
        candidates[key] = row
        occurrences[key] += 1
    ordered = sorted(candidates, key=lambda key: (-occurrences[key], key))[:limit]
    records, inventory = {}, []
    for key in ordered:
        row = candidates[key]
        terms = [row['title'], *row['authors'][:3]]
        if abbreviated_authors:
            terms = [row['title'], row['authors'][0], str(row['year'])]
        query = urlencode({'query.bibliographic': ' '.join(terms),
                           'rows': 10 if abbreviated_authors else 5,
                           'select': ARTICLE_FIELDS if abbreviated_authors else PUBLISHER_FIELDS})
        url = f'https://api.crossref.org/works?{query}'
        path, content = _response(directory, url)
        digest = sha256(content).hexdigest()
        matching = {}
        for result in json.loads(content)['message']['items']:
            work = _record(result)
            if work['doi'] and signature(work) == key:
                matching[work['doi']] = work
        if len(matching) == 1:
            records[key] = dict(next(iter(matching.values())), api_query=url, response_sha256=digest)
        inventory.append(dict(path=path.name, url=url, sha256=digest))
    output = directory / 'bibliographic_metadata.json'
    write_json(output, records)
    write_json(directory / 'manifest.json', dict(requested=len(ordered), retrieved=len(records), responses=inventory,
                                                 metadata_sha256=sha256(output.read_bytes()).hexdigest()))
    print(f'Found unique publisher records for {len(records)}/{len(ordered)} bibliographic searches', flush=True)


def run_journal_search(queue, directory):
    directory.mkdir(exist_ok=True, parents=True)
    targets = {}
    for row in _read_jsonl(queue).values():
        coordinates = journal_bibliography_coordinates(row)
        if coordinates:
            targets.setdefault(journal_coordinate_signature(*coordinates), (coordinates, row['versions'][0]['authors'][0]))
    records, inventory = {}, []
    for key, (coordinates, author) in sorted(targets.items()):
        issn, volume, page, year, _ = coordinates
        query = urlencode({'query.bibliographic': f'{author} {volume} {page} {year}',
                           'filter': f'from-pub-date:{year}-01-01,until-pub-date:{year}-12-31',
                           'rows': 20, 'select': ARTICLE_FIELDS})
        url = f'https://api.crossref.org/journals/{issn}/works?{query}'
        path, content = _response(directory, url)
        digest = sha256(content).hexdigest()
        matching = {}
        for result in json.loads(content)['message']['items']:
            work = _record(result)
            if work['doi'] and work['title'] and journal_deposit_matches(work, *coordinates):
                matching[work['doi']] = work
        if len(matching) == 1:
            records[key] = dict(next(iter(matching.values())), api_query=url, response_sha256=digest)
        inventory.append(dict(path=path.name, url=url, sha256=digest))
    output = directory / 'journal_metadata.json'
    write_json(output, records)
    write_json(directory / 'manifest.json', dict(requested=len(targets), retrieved=len(records), responses=inventory,
                                                 metadata_sha256=sha256(output.read_bytes()).hexdigest()))
    print(f'Verified {len(records)}/{len(targets)} publisher records by pinned journal coordinates', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('queue', type=Path)
    parser.add_argument('directory', type=Path)
    lookup = parser.add_mutually_exclusive_group()
    lookup.add_argument('--bibliographic-limit', type=int)
    lookup.add_argument('--candidate-dois', action='store_true')
    lookup.add_argument('--journal-coordinates', action='store_true')
    parser.add_argument('--abbreviated-authors', action='store_true')
    parser.add_argument('--known-metadata', type=Path, action='append', default=[])
    args = parser.parse_args()
    if args.journal_coordinates:
        if args.known_metadata or args.abbreviated_authors:
            parser.error('--journal-coordinates expects the original bibliography ledger')
        run_journal_search(args.queue, args.directory)
    elif args.bibliographic_limit:
        if args.known_metadata:
            parser.error('--known-metadata expects exact DOI lookup')
        run_bibliographic_search(args.queue, args.directory, args.bibliographic_limit,
                                 abbreviated_authors=args.abbreviated_authors)
    else:
        if args.abbreviated_authors:
            parser.error('--abbreviated-authors requires --bibliographic-limit')
        run(args.queue, args.directory, candidate_dois=args.candidate_dois, known_metadata=args.known_metadata)
