"""Reconcile pending automatic train citations with the pinned M1 reference archives."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile

import pyarrow.parquet as pq

from scripts.prepare_m3_train_rule_review import write_json
from scripts.review_m3_v3_train import _index, _key, _load_overlays, _read_jsonl
from scripts.run_m3_export_v3 import _correct_references
from src.m2.bib import latex_to_text
from src.matching.cleaning import _author_key, _cited_ids, _text
from src.matching.contracts import normalize_arxiv_id
from src.matching.features import _jaccard, _title_parts
from src.matching.inputs import _safe_file, compute_content_sha256
from src.matching.splitting import load_selection

DOI = re.compile(r'10\.\d{4,9}/\S+', re.I)
GENERIC = {'anonymous', 'unknown', 'and others', 'et al', 'collaboration'}
APS_CITATION = re.compile(
    r'\b(?P<journal>Phys\.?\s*Rev\.?\s*(?:Lett\.?|[A-E]|X)|Rev\.?\s*Mod\.?\s*Phys\.?)'
    r'\s+(?P<volume>\d{1,3})\s*'
    r'(?:,\s*(?P<page_first>\d{1,8})(?:[–-]\d+)?\s*\((?P<year_last>\d{4})\)'
    r'|(?:\(\d{1,3}\))?\s*\((?P<year_first>\d{4})\)\s*(?P<page_last>\d{1,8}))',
    re.I,
)
JOURNAL_ISSNS = {
    'physics of plasmas': '1070-664X', 'phys. plasmas': '1070-664X',
    'journal of chemical physics': '0021-9606', 'j. chem. phys.': '0021-9606',
    'journal of computational physics': '0021-9991', 'j. comput. phys.': '0021-9991',
    'nature': '0028-0836', 'science': '0036-8075',
    'astronomy & astrophysics': '0004-6361', 'astron. astrophys.': '0004-6361', 'a&a': '0004-6361',
    'monthly notices of the royal astronomical society': '0035-8711',
    'mon. not. r. astron. soc.': '0035-8711', 'mnras': '0035-8711',
}
_JOURNAL_NAMES = '|'.join(map(re.escape, sorted(JOURNAL_ISSNS, key=len, reverse=True)))
JOURNAL_CITATION = re.compile(
    rf'(?<![\w.])(?P<journal>{_JOURNAL_NAMES})\s*,?\s+(?P<volume>[1-9]\d{{0,3}})\s*'
    r'(?:,\s*(?P<page_first>[A-Z]?\d{1,8})(?:\s*[\u2013-]\s*[A-Z]?\d{1,8})?\s*\((?P<year_last>\d{4})\)'
    r'|(?:\(\d{1,3}\))?\s*\((?P<year_first>\d{4})\)\s*,?\s*(?:no\.\s*\d+[\u2013-]?\d*\s*,\s*)?'
    r'(?P<page_last>[A-Z]?\d{1,8}))(?!\w)',
    re.I,
)


def _doi(value):
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.lower().startswith(('http://', 'https://')):
        parsed = urlsplit(raw)
        if parsed.hostname not in {'doi.org', 'dx.doi.org'}:
            return None
        raw = unquote(parsed.path.removeprefix('/'))
    raw = re.sub(r'^doi:\s*', '', raw, flags=re.I)
    return raw.lower() if DOI.fullmatch(raw) else None


def _id(value):
    if value:
        try:
            return normalize_arxiv_id(value)
        except ValueError:
            pass
    return None


@lru_cache(maxsize=65536)
def _title(value):
    clean = unicodedata.normalize('NFKD', _text(value or ''))
    return ' '.join(re.findall(r'[^\W_]+', ''.join(c for c in clean if not unicodedata.combining(c)).casefold()))


def _authors(values):
    return _author_keys(tuple(values or ()))


@lru_cache(maxsize=65536)
def _author_keys(values):
    keys = set()
    for raw in values:
        name = _title(raw)
        if not name or name in GENERIC or 'collaboration' in name.split():
            continue
        try:
            keys.add(_author_key(_text(raw)).rsplit(' ', 1)[0])
        except ValueError:
            continue
    return {_title(key) for key in keys if key}


def _record(row, pid, archive_sha):
    external = row.get('external_ids') or {}
    doi = _doi(external.get('DOI'))
    identifiers = {_id(row.get('arxiv_id')), _id(external.get('ArXiv'))}
    if doi and doi.startswith('10.48550/arxiv.'):
        identifiers.add(_id(doi.removeprefix('10.48550/arxiv.')))
    identifiers.discard(None)
    return dict(source_publication=pid, archive_sha256=archive_sha, arxiv_ids=sorted(identifiers), doi=doi,
                s2_id=row.get('semantic_scholar_id'), title=row.get('title'), authors=row.get('authors') or [],
                year=row.get('year'))


@lru_cache(maxsize=65536)
def _name_initials(values):
    names = set()
    for raw in values:
        try:
            family, initials = _author_key(_text(raw)).rsplit(' ', 1)
        except ValueError:
            return frozenset()
        family, initials = _title(family), _title(initials)
        if not family or not initials or family in GENERIC:
            return frozenset()
        names.add((family, initials[0]))
    return frozenset(names)


def _different_work(work, candidate, *, extended_local=False):
    """Exclude a candidate only when its independently identified work is distinct on both fields."""
    title, other = _title(work['title']), _title(candidate['title'])
    left, right = _authors(work['authors']), _authors(candidate['authors'])
    short_work = len(title.split()) < 4
    short_candidate = len(other.split()) < 3
    if extended_local and title and other and left and right:
        tokens, grams = _title_parts(title)
        other_tokens, other_grams = _title_parts(other)
        tok_j, gram_j = _jaccard(tokens, other_tokens), _jaccard(grams, other_grams)
        if (tok_j < .50 and gram_j < .55 and title not in other and other not in title):
            if not left & right and len(title.split()) >= 2 and len(other.split()) >= 2:
                if not short_work or work.get('short_title_verified') or work.get('doi') or work.get('arxiv_ids'):
                    return True
            if (tok_j < .30 and gram_j < .35 and not short_work and len(other.split()) >= 4
                    and (not work.get('s2_id') or not candidate.get('s2_id') or work['s2_id'] != candidate['s2_id'])
                    and (not work.get('doi') or not candidate.get('doi') or work['doi'] != candidate['doi'])):
                return True
    if (not title or not other or not left or not right
            or (short_work and (not work.get('short_title_verified') or left & right))
            or (short_candidate and (not candidate.get('author_source') or left & right))):
        return False
    tokens, grams = _title_parts(title)
    other_tokens, other_grams = _title_parts(other)
    if (_jaccard(tokens, other_tokens) >= .30 or _jaccard(grams, other_grams) >= .30
            or title in other or other in title):
        return False
    if not left & right:
        return True
    work_names = _name_initials(tuple(work.get('authors') or ()))
    candidate_names = _name_initials(tuple(candidate.get('authors') or ()))
    if work_names and candidate_names and not work_names.intersection(candidate_names):
        return True
    years = work.get('year'), candidate.get('year')
    return bool(work['s2_id'] and candidate['s2_id'] and work['doi'] and candidate['doi']
                and candidate['arxiv_ids'] and work['doi'] != candidate['doi']
                and not set(work['arxiv_ids']).intersection(candidate['arxiv_ids'])
                and all(type(year) is int for year in years) and abs(years[0] - years[1]) >= 5)


def _find_work(entry, own_records, by_doi, by_title, by_arxiv):
    title = _title(entry['title'])
    author_keys = _authors(entry['authors'])
    doi_values = {_doi(entry['doi']), _doi(entry['url'])} - {None}
    if len(doi_values) > 1:
        return None, 'conflicting_citation_dois'
    cited = set(_cited_ids(entry))
    doi = next(iter(doi_values), None)
    if doi:
        possibilities = by_doi.get(doi, ())
        method = 'exact_doi'
    elif cited:
        possibilities = [r for r in own_records if cited.intersection(r['arxiv_ids'])]
        method = 'arxiv_id_with_corroboration'
        if not possibilities and len(cited) == 1:
            possibilities = by_arxiv.get(next(iter(cited)), ())
            method = 'corroborated_corpus_arxiv_id'
    else:
        possibilities = [r for r in own_records if _title(r['title']) == title]
        method = 'exact_archived_title_and_author'
        if not possibilities and title:
            possibilities = by_title.get(title, ())
            method = 'exact_corpus_title_and_author'
    # The same Semantic Scholar record can appear in multiple verified citing publications.
    records = defaultdict(list)
    for record in possibilities:
        if record['s2_id']:
            records[record['s2_id']].append(record)
    if not records:
        return None, 'source_identity_missing'
    if len(records) != 1:
        return None, 'source_identity_ambiguous'
    matching = next(iter(records.values()))
    work = min(matching, key=lambda r: (r not in own_records, r['source_publication']))
    recorded_ids = {identifier for record in matching for identifier in record['arxiv_ids']}
    if len(recorded_ids) > 1:
        return None, 'source_identity_ambiguous'
    work = dict(work, arxiv_ids=sorted(recorded_ids))
    archived_title = _title(work['title'])
    archived_authors = _authors(work['authors'])
    if not archived_title or not archived_authors or len(work['arxiv_ids']) > 1:
        return None, 'incomplete_archived_work'
    if cited and cited != set(work['arxiv_ids']):
        return None, 'citation_arxiv_id_conflicts_with_archive'
    same_title = title == archived_title and len(title.split()) >= 4
    corroborated = same_title and bool(author_keys & archived_authors)
    if method != 'exact_doi' and not corroborated:
        return None, 'citation_text_does_not_corroborate_archive'
    if method == 'exact_doi':
        tokens, grams = _title_parts(title)
        other_tokens, other_grams = _title_parts(archived_title)
        if (len(tokens) >= 4 and not same_title and _jaccard(tokens, other_tokens) < .5
                and _jaccard(grams, other_grams) < .5):
            return None, 'citation_title_conflicts_with_doi_record'
        if author_keys and not (author_keys & archived_authors):
            return None, 'citation_authors_conflict_with_doi_record'
    return work, method


def bibliography_signature(entry):
    authors = entry.get('authors') or ()
    names = _name_initials(tuple(authors))
    if not names or len(names) != len(authors):
        return None
    return json.dumps([_title(entry['title']), sorted(names)], ensure_ascii=False)


def bibliography_lead_signature(entry):
    title = _title(entry['title'])
    lead = _name_initials(tuple((entry.get('authors') or ())[:1]))
    year = entry.get('year')
    if len(title.split()) >= 5 and lead and type(year) is int:
        return json.dumps([title, sorted(lead), year], ensure_ascii=False)
    return None


def _bibliographic_deposit(entry, work, confirmation, archive_sha, registry):
    if work['doi'] or work['arxiv_ids'] or any(_citation_identifiers(entry)):
        return None
    signature = bibliography_lead_signature(entry)
    deposit = registry.get(signature)
    if not deposit or bibliography_lead_signature(work) != signature:
        return None
    pinned = _work_from_tex(entry, confirmation, archive_sha)
    if not pinned or bibliography_lead_signature(deposit) != signature:
        return None
    if any(version['year'] != entry['year'] for version in confirmation['versions']):
        return None
    authors = _name_initials(tuple(entry.get('authors') or ()))
    if not authors or not authors <= _name_initials(tuple(deposit.get('authors') or ())):
        return None
    return dict(work, doi=deposit['doi'], publisher_source_url=deposit['source_url'],
                publisher_response_sha256=deposit['response_sha256'])


def _work_from_registry(entry, official_arxiv, official_dois, tex_confirmation=None, archive_sha=None):
    cited = set(_cited_ids(entry))
    doi_values = {_doi(entry['doi']), _doi(entry['url'])} - {None}
    if len(cited) > 1 or len(doi_values) > 1:
        return None, None
    arxiv = official_arxiv.get(next(iter(cited), None))
    external = official_dois.get(next(iter(doi_values), None))
    title, names = _title(entry['title']), _authors(entry['authors'])
    if external:
        ids = set(external['arxiv_ids'])
        if len(ids) > 1 or (cited and not (cited == ids or arxiv and _doi(arxiv['doi']) in doi_values)):
            return None, None
        official_title = _title(external['title'])
        if (not official_title or not _authors(external['authors'])
                or (title and title != official_title)
                or (names and not names.intersection(_authors(external['authors'])))):
            return None, None
        if len(official_title.split()) < 4:
            if not tex_confirmation or tex_confirmation['archive_sha256'] != archive_sha:
                return None, None
            lead = _name_initials(tuple((external.get('authors') or ())[:1]))
            versions = tex_confirmation['versions']
            if not lead or not versions:
                return None, None
            try:
                for row in [entry, *versions]:
                    row_dois = {_doi(row['doi']), _doi(row['url'])} - {None}
                    if (row_dois != doi_values or _title(row['title']) != official_title
                            or _name_initials(tuple((row.get('authors') or ())[:1])) != lead):
                        return None, None
            except ValueError:
                return None, None
            work = dict(external, arxiv_ids=sorted(ids | cited), short_title_verified=True,
                        archive_sha256=archive_sha, source_publication=entry['arxiv_id'],
                        occurrences=[dict(version=row['version'], root=row['root']) for row in versions])
            return work, 'pinned_tex_and_publisher_short_title'
        return dict(external, arxiv_ids=sorted(ids | cited)), 'publisher_doi_with_verified_pool_comparison'
    if (arxiv and title == _title(arxiv['title']) and len(title.split()) >= 4
            and names.intersection(_authors(arxiv['authors']))
            and not (doi_values and _doi(arxiv['doi']) not in doi_values)):
        return arxiv, 'official_arxiv_with_citation_title_and_authors'
    return None, None


def _work_from_tex(entry, confirmation, archive_sha):
    if (not confirmation or confirmation['reason'] != 'source_confirmed'
            or confirmation['archive_sha256'] != archive_sha or entry['year'] is None):
        return None
    title, people = _title(entry['title']), _authors(entry['authors'])
    if len(title.split()) < 5 or not people:
        return None
    versions = confirmation['versions']
    if not versions or any(_title(row['title']) != title or _authors(row['authors']) != people
                           or _doi(row['doi']) != _doi(entry['doi']) for row in versions):
        return None
    return dict(title=entry['title'], authors=entry['authors'], s2_id=None,
                arxiv_ids=_cited_ids(entry), doi=_doi(entry['doi']),
                archive_sha256=archive_sha, source_publication=entry['arxiv_id'],
                year=entry['year'], occurrences=[dict(version=row['version'], root=row['root']) for row in versions])


def _arxiv_work_from_tex_link(entry, confirmation, archive_sha, official_arxiv):
    if not confirmation or confirmation['archive_sha256'] != archive_sha:
        return None
    ids = _cited_ids(entry)
    versions = confirmation['versions']
    if len(ids) != 1 or not versions:
        return None
    work = official_arxiv.get(ids[0])
    if not work or work['arxiv_ids'] != ids:
        return None
    try:
        title, names = _title(work['title']), _authors(work['authors'])
        sources = [(row, _title(row['title']), _authors(row['authors'])) for row in [entry, *versions]]
    except ValueError:
        # Keep the citation pending if either source has unparseable LaTeX.
        return None
    if not title or not names:
        return None
    short_title = len(title.split()) < 4
    lead = _name_initials(tuple((work.get('authors') or ())[:1]))
    permitted_dois = {_doi(work['doi']), f'10.48550/arxiv.{ids[0]}'}
    for row, raw_title, raw_authors in sources:
        if _cited_ids(row) != ids:
            return None
        dois = {_doi(row['doi']), _doi(row['url'])} - {None}
        identifier_in_title = _id(row['title']) == ids[0]
        if (short_title or identifier_in_title) and (not lead or _name_initials(tuple((row.get('authors') or ())[:1])) != lead):
            return None
        if ((raw_title and raw_title != title and not identifier_in_title) or (raw_authors and not raw_authors & names)
                or dois - permitted_dois):
            return None
    return dict(work, short_title_verified=short_title, archive_sha256=archive_sha, source_publication=entry['arxiv_id'],
                occurrences=[dict(version=row['version'], root=row['root']) for row in versions])


def aps_bibliography_coordinates(confirmation):
    """Build a provisional publisher lookup from coordinates agreed by the pinned source versions."""
    coordinates = set()
    for version in confirmation['versions']:
        items = version.get('bibitems') or []
        if len(items) != 1:
            return None
        matches = list(APS_CITATION.finditer(latex_to_text(items[0]['body'])))
        if len(matches) != 1:
            return None
        match = matches[0]
        journal = re.sub(r'\W+', '', match['journal']).lower()
        page = match['page_first'] or match['page_last']
        volume = match['volume']
        year = int(match['year_first'] or match['year_last'])
        lead = _name_initials(tuple((version.get('authors') or ())[:1]))
        if not lead:
            return None
        coordinates.add((f'10.1103/{journal}.{volume}.{page}', volume, page, year, lead))
    return next(iter(coordinates)) if len(coordinates) == 1 else None


def journal_bibliography_coordinates(confirmation):
    coordinates = set()
    for version in confirmation['versions']:
        items = version.get('bibitems') or []
        if len(items) != 1:
            return None
        matches = list(JOURNAL_CITATION.finditer(latex_to_text(items[0]['body'])))
        lead = _name_initials(tuple((version.get('authors') or ())[:1]))
        if len(matches) != 1 or not lead:
            return None
        match = matches[0]
        coordinates.add((
            JOURNAL_ISSNS[match['journal'].lower()], match['volume'],
            (match['page_first'] or match['page_last']).upper(),
            int(match['year_first'] or match['year_last']), lead,
        ))
    return next(iter(coordinates)) if len(coordinates) == 1 else None


def journal_coordinate_signature(issn, volume, page, year, lead):
    return json.dumps([issn, volume, page, year, sorted(lead)], ensure_ascii=False)


def journal_deposit_matches(publisher, issn, volume, page, year, lead):
    first_page = re.split(r'\s*[\u2013-]\s*', publisher['page'] or '', maxsplit=1)[0].upper()
    article_number = (publisher['article_number'] or '').upper()
    return (publisher['publication_type'] == 'journal-article' and not publisher['is_update']
            and issn in publisher['journal_issns'] and publisher['volume'] == volume
            and page in {first_page, article_number} and publisher['year'] == year
            and lead == _name_initials(tuple((publisher.get('authors') or ())[:1])))


def _work_from_bibliography_coordinates(entry, confirmation, archive_sha, publisher_articles):
    if not confirmation or confirmation['archive_sha256'] != archive_sha:
        return None
    coordinates = aps_bibliography_coordinates(confirmation)
    if not coordinates:
        return None
    doi, volume, page, year, lead = coordinates
    arxiv_ids, dois = _citation_identifiers(entry)
    publisher = publisher_articles.get(doi)
    if (arxiv_ids or dois - {doi} or not publisher or publisher['doi'] != doi
            or len(publisher['arxiv_ids']) > 1
            or publisher['is_update'] or publisher['publication_type'] != 'journal-article'
            or publisher['volume'] != volume or publisher['year'] != year
            or page not in {publisher['article_number'], (publisher['page'] or '').split('-')[0]}
            or lead != _name_initials(tuple((publisher.get('authors') or ())[:1]))):
        return None
    return dict(publisher, short_title_verified=True, archive_sha256=archive_sha, source_publication=entry['arxiv_id'],
                bibliography_coordinates=dict(volume=volume, page=page, year=year),
                occurrences=[dict(version=row['version'], root=row['root']) for row in confirmation['versions']])


def _work_from_journal_coordinates(entry, confirmation, archive_sha, journal_deposits):
    if not confirmation or confirmation['archive_sha256'] != archive_sha:
        return None
    coordinates = journal_bibliography_coordinates(confirmation)
    if not coordinates:
        return None
    publisher = journal_deposits.get(journal_coordinate_signature(*coordinates))
    arxiv_ids, dois = _citation_identifiers(entry)
    if (not publisher or not publisher['doi'] or arxiv_ids or dois - {publisher['doi']}
            or len(publisher['arxiv_ids']) > 1 or not journal_deposit_matches(publisher, *coordinates)):
        return None
    cited_title, deposited_title = _title(entry['title']), _title(publisher['title'])
    if len(cited_title.split()) >= 5 and cited_title not in deposited_title:
        return None
    issn, volume, page, year, _ = coordinates
    return dict(publisher, short_title_verified=True, archive_sha256=archive_sha, source_publication=entry['arxiv_id'],
                bibliography_coordinates=dict(issn=issn, volume=volume, page=page, year=year),
                occurrences=[dict(version=row['version'], root=row['root']) for row in confirmation['versions']])


def _fill_candidate_metadata(candidate, official, identifier, publisher=None):
    if not official or official['arxiv_ids'] != [identifier]:
        return candidate
    title, verified_title = _title(candidate['title']), _title(official['title'])
    people, verified_people = _authors(candidate['authors']), _authors(official['authors'])
    if (not people and publisher and candidate['doi']
            and candidate['doi'] == _doi(official['doi']) == publisher['doi']):
        try:
            published_title = _title(publisher['title'])
            published_people = _authors(publisher['authors'])
        except ValueError:
            return candidate
        if (title and title == published_title and published_people
                and (published_title == verified_title or published_title in verified_title)):
            return dict(candidate, title=publisher['title'], authors=publisher['authors'],
                        author_source=official['source_url'], response_sha256=official['response_sha256'],
                        author_publisher_source=publisher['source_url'],
                        author_publisher_sha256=publisher['response_sha256'])
    if not verified_people or (people and not people.intersection(verified_people)):
        return candidate
    if title != verified_title and not (len(title) >= 8 and title in verified_title and people):
        return candidate
    if people and len(title.split()) >= 3:
        return candidate
    return dict(candidate, title=official['title'], authors=official['authors'],
                author_source=official['source_url'], response_sha256=official['response_sha256'])


def _official_candidate_metadata(archived, official, publisher_articles):
    # Discard the legacy DOI on a corrected identity unless the deposit confirms this work.
    doi = _doi(official['doi'])
    deposit = publisher_articles.get(doi)
    lead = _name_initials(tuple((official.get('authors') or ())[:1]))
    if not (deposit and lead and _title(deposit['title']) == _title(official['title'])
            and lead == _name_initials(tuple((deposit.get('authors') or ())[:1]))):
        doi = None
    return dict(archived, title=official['title'], authors=official['authors'], doi=doi,
                author_source=official['source_url'], response_sha256=official['response_sha256'])


def _candidate_from_official_pool_identity(candidate, official, records, work, publisher_articles):
    identifier = candidate['ref_arxiv_id']
    if not official or official['arxiv_ids'] != [identifier]:
        return None
    title = _title(official['title'])
    lead = _name_initials(tuple((official.get('authors') or ())[:1]))
    if (not title or title != _title(candidate['ref_title']) or not lead
            or lead != _name_initials(tuple((candidate.get('ref_authors') or ())[:1]))):
        return None
    if any((work['s2_id'] and record['s2_id'] == work['s2_id'])
           or (work['doi'] and record['doi'] == work['doi']) for record in records):
        return None
    restored = dict(arxiv_ids=[identifier], s2_id=candidate['ref_s2_id'], year=official['year'],
                    source_publication=candidate.get('arxiv_id'), archive_record_count=len(records))
    return _official_candidate_metadata(restored, official, publisher_articles)


def _publisher_link(work, candidate, official):
    if (not official or not work['doi'] or _doi(official['doi']) != work['doi']
            or official['arxiv_ids'] != [candidate['ref_arxiv_id']]):
        return False
    title = _title(official['title'])
    first_author = _name_initials(tuple((official.get('authors') or ())[:1]))
    return bool(len(title.split()) >= 4 and title == _title(work['title']) == _title(candidate['ref_title'])
                and first_author
                and first_author == _name_initials(tuple((work.get('authors') or ())[:1]))
                and first_author == _name_initials(tuple((candidate.get('ref_authors') or ())[:1])))


def _separate_title_words(left, right):
    left_words, right_words = set(_title(left).split()), set(_title(right).split())
    return len(left_words - right_words) >= 3 and len(right_words - left_words) >= 3


def _citation_identifiers(entry):
    return (set(_cited_ids(entry)), {_doi(entry['doi']), _doi(entry['url'])} - {None})


def _corroborated_bib_identity(entry, work):
    arxiv, dois = _citation_identifiers(entry)
    known_ids = set(work['arxiv_ids'])
    known_dois = {work['doi']} - {None}
    if (len(arxiv) > 1 or len(dois) > 1 or arxiv - known_ids
            or dois - (known_dois | {f'10.48550/arxiv.{value}' for value in known_ids})):
        return set(), set()
    try:
        author = _name_initials(tuple((work.get('authors') or ())[:1]))
        if (len(_title(work['title']).split()) < 4 or _title(entry['title']) != _title(work['title'])
                or not author or author != _name_initials(tuple((entry.get('authors') or ())[:1]))):
            return set(), set()
    except ValueError:
        return set(), set()
    return arxiv, {doi for doi in dois if not doi.startswith('10.48550/arxiv.')}


def _separate_bibliography_entry(entry, work, rival, bibliography, official_arxiv, official_dois):
    ids, dois = _corroborated_bib_identity(entry, work)
    if not (ids or dois):
        return None
    work_ids, rival_ids = set(work['arxiv_ids']), set(rival['arxiv_ids'])
    work_deposits = {work['doi'], *(_doi(official_arxiv.get(key, {}).get('doi')) for key in work_ids)} - {None}
    rival_deposits = {rival['doi'], *(_doi(official_arxiv.get(key, {}).get('doi')) for key in rival_ids)} - {None}
    if (work_ids & rival_ids or work_deposits & rival_deposits
            or any(set(official_dois.get(doi, {}).get('arxiv_ids', [])) & rival_ids
                   for doi in work_deposits)
            or any(set(official_dois.get(doi, {}).get('arxiv_ids', [])) & work_ids
                   for doi in rival_deposits)
            or any(set(official_dois.get(doi, {}).get('related_dois', [])) & rival_deposits
                   for doi in work_deposits)
            or any(set(official_dois.get(doi, {}).get('related_dois', [])) & work_deposits
                   for doi in rival_deposits)):
        return None
    try:
        if not _separate_title_words(work['title'], rival['title']):
            return None
    except ValueError:
        return None
    different_leads = not (_name_initials(tuple((work.get('authors') or ())[:1]))
                           & _name_initials(tuple((rival.get('authors') or ())[:1])))
    candidate_rows = {row['citation_key']: row for value in rival_ids | rival_deposits
                      for row in bibliography.get(value, ()) if row['citation_key'] != entry['citation_key']}
    for key, row in sorted(candidate_rows.items()):
        other_ids, other_dois = _corroborated_bib_identity(row, rival)
        if (ids and other_ids and different_leads) or (dois and other_dois):
            proof = dict(citation_key=key, title=row['title'], authors=row['authors'],
                         arxiv_ids=sorted(other_ids), dois=sorted(other_dois))
            if archive_sha := rival.get('archive_sha256'):
                proof['archive_sha256'] = archive_sha
            else:
                proof.update(source_url=rival['author_source'], response_sha256=rival['response_sha256'])
            return proof
    return None


def _distinct_author_roles(left, right):
    left, right = left or (), right or ()
    left_surnames, right_surnames = _authors(left), _authors(right)
    if not left_surnames or not right_surnames:
        return False
    if not left_surnames & right_surnames:
        return True
    left_names, right_names = _name_initials(tuple(left)), _name_initials(tuple(right))
    left_lead, right_lead = _name_initials(tuple(left[:1])), _name_initials(tuple(right[:1]))
    return bool(left_names and right_names and left_lead and right_lead
                and not (left_lead & right_names or right_lead & left_names))


def _distinct_arxiv_records(work, rival, registry, publisher_articles=None):
    if len(work['arxiv_ids']) != 1 or len(rival['arxiv_ids']) != 1:
        return None
    left_id, right_id = work['arxiv_ids'][0], rival['arxiv_ids'][0]
    left, right = registry.get(left_id), registry.get(right_id)
    if left_id == right_id or not left or not right:
        return None
    left_dois = {_doi(left['doi']), work['doi']} - {None}
    right_dois = {_doi(right['doi']), rival['doi']} - {None}
    if left_dois & right_dois or not _separate_title_words(left['title'], right['title']):
        return None
    for dois, other_dois, other_id in ((left_dois, right_dois, right_id), (right_dois, left_dois, left_id)):
        for doi in dois:
            deposit = (publisher_articles or {}).get(doi)
            if deposit and (other_id in deposit['arxiv_ids'] or other_dois & set(deposit['related_dois'])):
                return None
    for archived, official in ((work, left), (rival, right)):
        lead = _name_initials(tuple((official.get('authors') or ())[:1]))
        if (archived['arxiv_ids'] != official['arxiv_ids']
                or _title(archived['title']) != _title(official['title'])
                or not lead or lead != _name_initials(tuple((archived.get('authors') or ())[:1]))):
            return None
    if not _distinct_author_roles(left['authors'], right['authors']):
        return None
    return [dict(arxiv_id=record['arxiv_ids'][0], url=record['source_url'],
                 response_sha256=record['response_sha256']) for record in (left, right)]


def _distinct_published_articles(work, rival, registry, official_rival, official_work=None):
    left, right = registry.get(work['doi']), registry.get(rival['doi'])
    if not left or not right or left['doi'] == right['doi']:
        return None
    for archived, deposited in ((work, left), (rival, right)):
        if (deposited['publication_type'] != 'journal-article' or deposited['is_update']
                or _title(archived['title']) != _title(deposited['title'])
                or not deposited['journal_issns'] or not deposited['volume']
                or not (deposited['article_number'] or deposited['page'])):
            return None
        lead = _name_initials(tuple((deposited.get('authors') or ())[:1]))
        if not lead or lead != _name_initials(tuple((archived.get('authors') or ())[:1])):
            return None
    if (left['doi'] in right['related_dois'] or right['doi'] in left['related_dois']
            or set(left['arxiv_ids']).intersection(right['arxiv_ids'])
            or set(left['arxiv_ids']).intersection(rival['arxiv_ids'])
            or set(right['arxiv_ids']).intersection(work['arxiv_ids'])):
        return None
    if official_rival and _doi(official_rival['doi']) not in {None, right['doi']}:
        return None
    if (set(left['journal_issns']).intersection(right['journal_issns'])
            and left['volume'] == right['volume']
            and (left['article_number'] or left['page']) == (right['article_number'] or right['page'])):
        return None
    left_lead = _authors((left.get('authors') or ())[:1])
    right_lead = _authors((right.get('authors') or ())[:1])
    if not left_lead or not right_lead or not _separate_title_words(left['title'], right['title']):
        return None
    evidence = [dict(doi=record['doi'], url=record['source_url'], response_sha256=record['response_sha256'])
                for record in (left, right)]
    if not (left_lead & _authors(right['authors']) or right_lead & _authors(left['authors'])):
        return evidence
    # Shared authors need two independently corroborated article/preprint pairs.
    if not official_work or not official_rival:
        return None
    for archived, published, official, proof in (
            (work, left, official_work, evidence[0]), (rival, right, official_rival, evidence[1])):
        ids = archived['arxiv_ids']
        if (len(ids) != 1 or ids != official['arxiv_ids']
                or _doi(official['doi']) != published['doi']
                or _title(official['title']) != _title(published['title'])
                or not _authors(official['authors']) & _authors(published['authors'])):
            return None
        proof['arxiv'] = dict(arxiv_id=ids[0], url=official['source_url'],
                              response_sha256=official['response_sha256'])
    if work['arxiv_ids'] == rival['arxiv_ids']:
        return None
    return evidence


def _distinct_publisher_and_arxiv(work, rival, publisher, official_rival):
    if not publisher or not official_rival or not work['doi']:
        return None
    if (publisher['doi'] != work['doi'] or publisher['is_update']
            or publisher['publication_type'] not in {'journal-article', 'proceedings-article', 'book', 'book-chapter'}
            or len(rival['arxiv_ids']) != 1
            or rival['arxiv_ids'] != official_rival['arxiv_ids']
            or set(rival['arxiv_ids']).intersection(work['arxiv_ids'])
            or set(rival['arxiv_ids']).intersection(publisher['arxiv_ids'])):
        return None
    rival_dois = {rival['doi'], _doi(official_rival['doi']),
                  *(f'10.48550/arxiv.{identifier}' for identifier in rival['arxiv_ids'])} - {None}
    if work['doi'] in rival_dois or rival_dois.intersection(publisher['related_dois']):
        return None
    try:
        for archived, primary in ((work, publisher), (rival, official_rival)):
            lead = _name_initials(tuple((primary.get('authors') or ())[:1]))
            if (not lead or lead != _name_initials(tuple((archived.get('authors') or ())[:1]))
                    or _title(primary['title']) != _title(archived['title'])):
                return None
        if (not _distinct_author_roles(publisher['authors'], official_rival['authors'])
                or not _separate_title_words(publisher['title'], official_rival['title'])):
            return None
    except ValueError:
        return None
    return dict(publisher=dict(doi=publisher['doi'], url=publisher['source_url'],
                               response_sha256=publisher['response_sha256']),
                arxiv=dict(arxiv_id=rival['arxiv_ids'][0], url=official_rival['source_url'],
                           response_sha256=official_rival['response_sha256']))


def _archive_doi_link(work, candidate, records):
    if (work['arxiv_ids'] or not work['doi'] or len(records) != 1
            or records[0]['s2_id'] != candidate['ref_s2_id']
            or records[0]['doi'] != work['doi']
            or _title(records[0]['title']) != _title(candidate['ref_title'])):
        return False
    wt, ct = _title(work['title']), _title(candidate['ref_title'])
    if not wt or not ct:
        return False
    same_title = wt == ct
    if not same_title:
        if len(wt.split()) < 4:
            return False
        if _jaccard(_title_parts(wt)[1], _title_parts(ct)[1]) < 0.85:
            return False
    w_ni = _name_initials(tuple(work.get('authors') or ()))
    c_ni = _name_initials(tuple(candidate.get('ref_authors') or ()))
    if w_ni and c_ni:
        return bool(w_ni & c_ni)
    w_au, c_au = _authors(work.get('authors')), _authors(candidate.get('ref_authors'))
    if w_au and c_au and not (w_au & c_au):
        return False
    return len(wt.split()) >= 4 and same_title


def _compatible_part_tokens(left, right):
    left_s, right_s = (left or '').lower(), (right or '').lower()
    for pat in (r'\bpart\s+([ivxlcdm]+|\d+)\b', r'\bvol(?:ume)?\.?\s*(\d+|[ivxlcdm]+)\b', r'\bd\s*=\s*(\d+)\b'):
        lp, rp = set(re.findall(pat, left_s)), set(re.findall(pat, right_s))
        if lp and rp and lp != rp:
            return False
    for marker in ('reply to', 'comment on', 'erratum', 'corrigendum', 'addendum', 'supplemental material'):
        if (marker in left_s) != (marker in right_s):
            return False
    return True


def _effective_bibitem_entry(entry, tex_link_confirmation):
    if not tex_link_confirmation or tex_link_confirmation.get('reason') != 'captured_bibitem':
        return entry, ''
    versions = tex_link_confirmation.get('versions') or []
    if not versions:
        return entry, ''
    ver = versions[0]
    body = latex_to_text(((ver.get('bibitems') or [{}])[0]).get('body') or '')
    et = _title(entry.get('title'))
    ea = _authors(entry.get('authors'))
    vt = _title(ver.get('title'))
    va = _authors(ver.get('authors'))
    updated = dict(entry)
    changed = False
    if (not et or len(et.split()) < 3) and len(vt.split()) >= 4:
        updated['title'] = ver['title']
        changed = True
    if not ea and va:
        updated['authors'] = ver['authors']
        changed = True
    elif va and entry.get('authors') and len(entry['authors']) > len(ver['authors']) + 1:
        if any(len(_title(tok).split()) >= 4 for tok in entry['authors']):
            updated['authors'] = ver['authors']
            changed = True
    return (updated if changed else entry), body


def _official_arxiv_conflict_decision(entry, pool_by_id, official_arxiv):
    cited = set(_cited_ids(entry))
    if len(cited) != 1 or cited & set(pool_by_id):
        return None, None
    cid = next(iter(cited))
    off = (official_arxiv or {}).get(cid)
    if not off:
        return None, None
    et, ot = _title(entry.get('title')), _title(off.get('title'))
    if not et or not ot:
        return None, None
    et_toks, et_grams = _title_parts(et)
    ot_toks, ot_grams = _title_parts(ot)
    tj, gj = _jaccard(et_toks, ot_toks), _jaccard(et_grams, ot_grams)
    e_au, o_au = _authors(entry.get('authors')), _authors(off.get('authors'))
    if tj < 0.45 and gj < 0.50 and not (e_au & o_au):
        matches, competing = [], False
        for identifier, cand in pool_by_id.items():
            ct = _title(cand.get('ref_title'))
            if not ct:
                continue
            ct_toks, ct_grams = _title_parts(ct)
            ctj = _jaccard(et_toks, ct_toks)
            c_au = _authors(cand.get('ref_authors'))
            if ((et == ct and len(et.split()) >= 4 and (not e_au or not c_au or bool(e_au & c_au)))
                    or (ctj >= 0.85 and bool(e_au & c_au))) and _compatible_part_tokens(entry.get('title'), cand.get('ref_title')):
                matches.append(identifier)
            elif ctj >= 0.50:
                competing = True
        if len(matches) == 1 and not competing:
            res = dict(
                arxiv_id=entry['arxiv_id'], citation_key=entry['citation_key'],
                status='MATCH', groundtruth_arxiv_id=matches[0],
                reviewer='OpenAI Codex (M1 archive reconciliation)',
                evidence=json.dumps(dict(
                    method='official_arxiv_conflict_typo_corrected_match',
                    cited_id=cid, official_cited_title=off['title'],
                    official_source_url=off.get('source_url'), official_response_sha256=off.get('response_sha256'),
                    matched_pool_id=matches[0],
                    criteria='Cached official arXiv record proves cited arXiv ID is an unrelated typo; unique pool candidate matches title and authors',
                ), ensure_ascii=False, sort_keys=True),
            )
            return res, 'official_arxiv_conflict_typo_corrected_match'
    if (tj >= 0.85 or (et == ot and len(et.split()) >= 4)) and _compatible_part_tokens(entry.get('title'), off.get('title')) and (not e_au or not o_au or bool(e_au & o_au)):
        for cand in pool_by_id.values():
            ct = _title(cand.get('ref_title'))
            if not ct:
                continue
            ct_toks, _ = _title_parts(ct)
            c_au = _authors(cand.get('ref_authors'))
            if _jaccard(et_toks, ct_toks) >= 0.70 and (not e_au or not c_au or bool(e_au & c_au)):
                return None, None
        res = dict(
            arxiv_id=entry['arxiv_id'], citation_key=entry['citation_key'],
            status='NO_MATCH', groundtruth_arxiv_id=None,
            reviewer='OpenAI Codex (M1 archive reconciliation)',
            evidence=json.dumps(dict(
                method='official_arxiv_confirmed_external_work',
                cited_id=cid, official_cited_title=off['title'],
                official_source_url=off.get('source_url'), official_response_sha256=off.get('response_sha256'),
                candidate_ids=sorted(pool_by_id),
                criteria='Cached official arXiv record confirms cited external arXiv ID matches citation text and no pool candidate matches',
            ), ensure_ascii=False, sort_keys=True),
        )
        return res, 'official_arxiv_confirmed_external_work'
    return None, None


def _captured_bibitem_decision(entry, pool_by_id, tex_link_confirmation, body):
    if not tex_link_confirmation or tex_link_confirmation.get('reason') != 'captured_bibitem':
        return None, None
    versions = tex_link_confirmation.get('versions') or []
    if not versions:
        return None, None
    ver = versions[0]
    vt = _title(ver.get('title'))
    va = _authors(ver.get('authors'))
    bt = _title(body)
    if len(bt) < 30 and len(vt.split()) < 4:
        return None, None
    if len(vt.split()) >= 4 and not _cited_ids(entry):
        vt_toks, _ = _title_parts(vt)
        matches, competing = [], False
        for identifier, cand in pool_by_id.items():
            ct = _title(cand.get('ref_title'))
            if not ct:
                continue
            ct_toks, _ = _title_parts(ct)
            ctj = _jaccard(vt_toks, ct_toks)
            c_au = _authors(cand.get('ref_authors'))
            if ((vt == ct and (not va or not c_au or bool(va & c_au)))
                    or (ctj >= 0.85 and bool(va & c_au))) and _compatible_part_tokens(ver.get('title'), cand.get('ref_title')):
                matches.append(identifier)
            elif ctj >= 0.50:
                competing = True
        if len(matches) == 1 and not competing:
            res = dict(
                arxiv_id=entry['arxiv_id'], citation_key=entry['citation_key'],
                status='MATCH', groundtruth_arxiv_id=matches[0],
                reviewer='OpenAI Codex (M1 archive reconciliation)',
                evidence=json.dumps(dict(
                    method='captured_bibitem_verified_match',
                    archive_sha256=tex_link_confirmation.get('archive_sha256'),
                    recovered_title=ver.get('title'), matched_pool_id=matches[0],
                    criteria='Captured TeX bibitem metadata uniquely matches pool candidate',
                ), ensure_ascii=False, sort_keys=True),
            )
            return res, 'captured_bibitem_verified_match'
    if len(bt) >= 30:
        bt_toks = set(bt.split())
        ref_t = vt if len(vt.split()) >= 4 else _title(entry.get('title'))
        ref_toks, ref_grams = _title_parts(ref_t) if ref_t else (set(), set())
        all_excluded = True
        for cand in pool_by_id.values():
            ct = _title(cand.get('ref_title'))
            if not ct or len(ct.split()) < 3:
                all_excluded = False
                break
            ct_toks, ct_grams = _title_parts(ct)
            if ct in bt:
                all_excluded = False
                break
            if len(ct_toks) > 0 and len(ct_toks & bt_toks) / len(ct_toks) >= 0.50:
                all_excluded = False
                break
            if ref_toks and (_jaccard(ref_toks, ct_toks) >= 0.35 or _jaccard(ref_grams, ct_grams) >= 0.40):
                all_excluded = False
                break
        if all_excluded:
            res = dict(
                arxiv_id=entry['arxiv_id'], citation_key=entry['citation_key'],
                status='NO_MATCH', groundtruth_arxiv_id=None,
                reviewer='OpenAI Codex (M1 archive reconciliation)',
                evidence=json.dumps(dict(
                    method='captured_bibitem_verified_pool_exclusion',
                    archive_sha256=tex_link_confirmation.get('archive_sha256'),
                    bibitem_excerpt=body[:300], candidate_ids=sorted(pool_by_id),
                    criteria='Captured TeX bibitem body has low overlap with every candidate in pool',
                ), ensure_ascii=False, sort_keys=True),
            )
            return res, 'captured_bibitem_verified_pool_exclusion'
    return None, None


def adjudicate(entry, pool, own_records, by_doi, by_title=None, *, by_arxiv=None,
               tex_confirmation=None, archive_sha=None, official_arxiv=None, official_dois=None,
               blocked_candidate=None, bibliographic_metadata=None, publisher_articles=None,
               tex_link_confirmation=None, bibliography=None, candidate_corrections=None,
               abbreviated_bibliography=None, collect_all_blockers=False, journal_deposits=None,
               extended_local=False):
    pool_by_id = {r['ref_arxiv_id']: r for r in pool}
    bibitem_body = ''
    if extended_local:
        entry, bibitem_body = _effective_bibitem_entry(entry, tex_link_confirmation)
    work, method = _find_work(entry, own_records, by_doi, by_title or {}, by_arxiv or {})
    if not work:
        certified, official_method = _work_from_registry(
            entry, official_arxiv or {}, official_dois or {}, tex_link_confirmation, archive_sha,
        )
        if certified:
            work, method = certified, official_method
    if not work and method == 'source_identity_missing' and bibliographic_metadata:
        signature = bibliography_signature(entry)
        publisher = bibliographic_metadata.get(signature) if signature else None
        if (publisher and not _cited_ids(entry) and not _doi(entry['doi']) and not _doi(entry['url'])
                and len(publisher['arxiv_ids']) <= 1
                and bibliography_signature(publisher) == signature):
            work, method = publisher, 'publisher_bibliographic_identity'
    if not work and method in {
            'source_identity_missing', 'citation_text_does_not_corroborate_archive', 'incomplete_archived_work',
    }:
        work = _arxiv_work_from_tex_link(entry, tex_link_confirmation, archive_sha, official_arxiv or {})
        if work:
            method = 'pinned_tex_and_official_arxiv_identifier'
    if not work and method in {'source_identity_missing', 'citation_text_does_not_corroborate_archive'} and publisher_articles:
        work = _work_from_bibliography_coordinates(entry, tex_link_confirmation, archive_sha, publisher_articles)
        if work:
            method = 'pinned_tex_and_publisher_coordinates'
    if not work and method in {'source_identity_missing', 'citation_text_does_not_corroborate_archive'} and journal_deposits:
        work = _work_from_journal_coordinates(entry, tex_link_confirmation, archive_sha, journal_deposits)
        if work:
            method = 'pinned_tex_and_journal_coordinates'
    if not work and (method == 'source_identity_missing' or (
            method == 'citation_text_does_not_corroborate_archive'
            and _citation_identifiers(entry) == (set(), set()))):
        work = _work_from_tex(entry, tex_confirmation, archive_sha)
        if work:
            method = 'confirmed_tex_citation_and_verified_pool_exclusion'
    if not work and extended_local:
        res, ext_route = _official_arxiv_conflict_decision(entry, pool_by_id, official_arxiv)
        if res:
            return res, ext_route
        res, bib_route = _captured_bibitem_decision(entry, pool_by_id, tex_link_confirmation, bibitem_body)
        if res:
            return res, bib_route
    if not work:
        return None, method
    if abbreviated_bibliography:
        work = _bibliographic_deposit(entry, work, tex_confirmation, archive_sha,
                                      abbreviated_bibliography) or work
    corrections = candidate_corrections or {}
    in_pool = sorted(set(work['arxiv_ids']).intersection(pool_by_id))
    archived_by_id = defaultdict(list)
    if not in_pool:
        for record in own_records:
            for identifier in record['arxiv_ids']:
                archived_by_id[identifier].append(record)
    alias_links = []
    publisher_links = {}
    doi_links = {}
    candidate_source_links = []
    if not work['arxiv_ids']:
        for identifier, candidate in pool_by_id.items():
            if identifier in corrections:
                corrected = corrections[identifier]
                candidate = dict(candidate, ref_title=corrected['title'], ref_authors=corrected['authors'])
            records = archived_by_id[identifier]
            if (work['s2_id'] and len(records) == 1
                    and records[0]['s2_id'] == work['s2_id'] == candidate['ref_s2_id']
                    and _title(records[0]['title']) == _title(candidate['ref_title']) == _title(work['title'])
                    and _authors(records[0]['authors']).intersection(_authors(work['authors']))):
                alias_links.append(identifier)
            official = (official_arxiv or {}).get(identifier)
            if _publisher_link(work, candidate, official):
                publisher_links[identifier] = dict(doi=work['doi'], url=official['source_url'],
                                                   response_sha256=official['response_sha256'])
            elif _archive_doi_link(work, candidate, records):
                doi_links[identifier] = dict(doi=work['doi'], archive_sha256=records[0]['archive_sha256'])
        in_pool = sorted(set(alias_links) | publisher_links.keys() | doi_links.keys())
    if len(in_pool) > 1:
        return None, 'multiple_registered_ids_in_pool'
    if in_pool:
        candidate = pool_by_id[in_pool[0]]
        if corrected := corrections.get(in_pool[0]):
            candidate = dict(candidate, ref_title=corrected['title'], ref_authors=corrected['authors'])
            candidate_source_links.append(dict(ref_arxiv_id=in_pool[0], url=corrected['source_url'],
                                               response_sha256=corrected['response_sha256']))
        if in_pool[0] in publisher_links or in_pool[0] in doi_links:
            candidate_identity = True
        elif work['s2_id']:
            candidate_identity = candidate['ref_s2_id'] == work['s2_id']
        else:
            candidate_identity = bool(work.get('source_url') and _authors(candidate.get('ref_authors')) & _authors(work['authors']))
        title_matches = _title(candidate['ref_title']) == _title(work['title']) or in_pool[0] in doi_links
        if not candidate_identity or not title_matches:
            return None, 'archived_identity_and_candidate_metadata_conflict'
        result = dict(status='MATCH', groundtruth_arxiv_id=in_pool[0])
    else:
        blockers = []
        for identifier, candidate in pool_by_id.items():
            records = archived_by_id[identifier]
            official_rival = (official_arxiv or {}).get(identifier)
            archived_match = (len(records) == 1 and records[0]['s2_id'] == candidate['ref_s2_id']
                              and _title(records[0]['title']) == _title(candidate['ref_title']))
            if corrected := corrections.get(identifier):
                if corrected != official_rival:
                    raise ValueError('Candidate correction differs from the pinned arXiv response')
                base = (records[0] if len(records) == 1 and records[0]['s2_id'] == candidate['ref_s2_id']
                        else dict(arxiv_ids=[identifier], s2_id=candidate['ref_s2_id'],
                                  year=corrected['year'], source_publication=candidate.get('arxiv_id'),
                                  archive_record_count=len(records)))
                rival = _official_candidate_metadata(base, official_rival, publisher_articles or {})
            elif not archived_match:
                rival = _candidate_from_official_pool_identity(candidate, official_rival, records, work,
                                                              publisher_articles or {})
                if rival is None and extended_local and len(records) > 1:
                    wt = _title(work['title'])
                    wt_toks, _ = _title_parts(wt)
                    if wt and all(_jaccard(wt_toks, _title_parts(_title(r['title']))[0]) < 0.40 for r in records):
                        rival = dict(arxiv_ids=[identifier], s2_id=candidate['ref_s2_id'],
                                     title=candidate['ref_title'], authors=candidate.get('ref_authors') or [],
                                     doi=None, year=None, archive_record_count=len(records),
                                     from_staged_pool=True)
                if rival is None:
                    blockers.append(('candidate_archive_metadata_missing_or_conflicting',
                                     dict(staged_candidate=candidate, archive_records=records)))
                    if not collect_all_blockers:
                        break
                    continue
            else:
                deposit = (publisher_articles or {}).get(records[0]['doi'])
                rival = _fill_candidate_metadata(records[0], official_rival, identifier, deposit)
            if rival.get('author_source'):
                source_link = dict(ref_arxiv_id=identifier, url=rival['author_source'],
                                   response_sha256=rival['response_sha256'])
                if rival.get('author_publisher_source'):
                    source_link['publisher'] = dict(url=rival['author_publisher_source'],
                                                    response_sha256=rival['author_publisher_sha256'])
                if 'archive_record_count' in rival:
                    source_link['archive_record_count'] = rival['archive_record_count']
                candidate_source_links.append(source_link)
            same_s2 = bool(work['s2_id'] and rival['s2_id'] == work['s2_id'])
            if (same_s2 or (work['doi'] and rival['doi'] == work['doi'])
                    or not _different_work(work, rival, extended_local=extended_local)):
                if not same_s2:
                    if official_arxiv and (arxiv_links := _distinct_arxiv_records(
                            work, rival, official_arxiv, publisher_articles)):
                        candidate_source_links.append(dict(ref_arxiv_id=identifier, independent_arxiv=arxiv_links))
                        continue
                    work_ids = work['arxiv_ids']
                    official_work = (official_arxiv or {}).get(work_ids[0]) if len(work_ids) == 1 else None
                    if publisher_articles and (articles := _distinct_published_articles(
                            work, rival, publisher_articles, official_rival, official_work)):
                        candidate_source_links.append(dict(ref_arxiv_id=identifier, independent_articles=articles))
                        continue
                    if publisher_articles and (mixed := _distinct_publisher_and_arxiv(
                            work, rival, publisher_articles.get(work['doi']), official_rival)):
                        candidate_source_links.append(dict(ref_arxiv_id=identifier, independent_primary_records=mixed))
                        continue
                    if bibliography and (sibling := _separate_bibliography_entry(
                            entry, work, rival, bibliography, official_arxiv or {}, official_dois or {})):
                        candidate_source_links.append(dict(ref_arxiv_id=identifier, separate_bibliography_entry=sibling))
                        continue
                tokens, grams = _title_parts(_title(work['title']))
                other_tokens, other_grams = _title_parts(_title(rival['title']))
                detail = dict(candidate=rival, ref_arxiv_id=identifier, title_token_overlap=_jaccard(tokens, other_tokens),
                              title_trigram_overlap=_jaccard(grams, other_grams),
                              shared_author_surnames=sorted(_authors(work['authors']) & _authors(rival['authors'])))
                blockers.append(('alternative_in_pool_not_excluded', detail))
                if not collect_all_blockers:
                    break
        if blockers:
            if extended_local:
                res, ext_route = _official_arxiv_conflict_decision(entry, pool_by_id, official_arxiv)
                if res:
                    return res, ext_route
            reason, detail = blockers[0]
            if blocked_candidate is not None:
                blocked_candidate.update(identified_work=work, **detail)
                if collect_all_blockers:
                    blocked_candidate['alternatives'] = [dict(item, reason=kind) for kind, item in blockers]
            return None, reason
        result = dict(status='NO_MATCH', groundtruth_arxiv_id=None)
    result.update(arxiv_id=entry['arxiv_id'], citation_key=entry['citation_key'],
                  reviewer='OpenAI Codex (M1 archive reconciliation)',
                  evidence=json.dumps(dict(method=method, identified_work=work, candidate_ids=sorted(pool_by_id),
                                           archive_links=alias_links, publisher_links=publisher_links,
                                           doi_links=doi_links,
                                           candidate_source_links=candidate_source_links,
                                           criteria='Match by locked arXiv and verified identity metadata, or document separate work identities for every candidate'),
                                      ensure_ascii=False, sort_keys=True))
    return result, method


def _archive_path(accounts):
    accounts = accounts.resolve()
    if os.name == 'nt':
        # Archive filenames include the full snapshot digest, exceeding MAX_PATH on Windows.
        root = str(accounts)
        if root.startswith(chr(92) * 2):
            accounts = Path('//?/UNC/' + root[2:])
        else:
            accounts = Path('//?/' + root)
    return accounts


def _expand_source_index(archives, exclude, entries, by_doi):
    wanted_dois = {_doi(row[field]) for row in entries for field in ('doi', 'url')} - {None}
    wanted_titles = {_title(row['title']) for row in entries if row['title'] and row['authors']
                     and not any(_doi(row[field]) for field in ('doi', 'url')) and not _cited_ids(row)}
    wanted_titles = {title for title in wanted_titles if len(title.split()) >= 4}
    wanted_ids = {identifier for row in entries for identifier in _cited_ids(row)}
    by_title, by_arxiv = defaultdict(list), defaultdict(list)
    scanned = 0
    for archive, digest in archives.values():
        if archive is None:
            continue
        for member in archive.namelist():
            if not member.endswith('/reference_result.json'):
                continue
            pid = _id(member.split('/', 1)[0])
            if pid is None or pid in exclude:
                continue
            raw = json.loads(archive.read(member))
            if (raw['arxiv_id'] != pid or raw['status'] != 'success' or not raw['pagination_complete']
                    or len(raw['all_references']) != raw['total_references']):
                continue
            scanned += 1
            for row in raw['all_references']:
                doi = _doi((row.get('external_ids') or {}).get('DOI'))
                title = _title(row.get('title')) if wanted_titles else ''
                external_arxiv = (row.get('external_ids') or {}).get('ArXiv')
                identifier = _id(external_arxiv or row.get('arxiv_id'))
                if doi in wanted_dois or title in wanted_titles or identifier in wanted_ids:
                    record = _record(row, pid, digest)
                    if doi in wanted_dois:
                        by_doi[doi].append(record)
                    if title in wanted_titles:
                        by_title[title].append(record)
                    if identifier in wanted_ids:
                        by_arxiv[identifier].append(record)
    return by_title, by_arxiv, scanned


def _registered_metadata(path):
    if not path:
        return {}
    manifest = json.loads((path.parent / 'manifest.json').read_bytes())
    if compute_content_sha256(path) != manifest['metadata_sha256']:
        raise ValueError(f'Metadata hash mismatch for {path}')
    records = json.loads(path.read_bytes())
    responses = {}
    for item in manifest['responses']:
        raw = _safe_file(path.parent, item['path'])
        if item['url'] in responses or compute_content_sha256(raw) != item['sha256']:
            raise ValueError(f'Source response differs from registry manifest: {raw}')
        responses[item['url']] = item['sha256']
    if len(records) != manifest['retrieved'] or any(
            responses.get(record['api_query']) != record['response_sha256'] for record in records.values()):
        raise ValueError(f'Metadata records do not match registered responses: {path}')
    return records


def _tex_source_rows(path):
    manifest = json.loads((path.parent / 'manifest.json').read_bytes())
    if compute_content_sha256(path) != manifest['files_sha256'][path.name]:
        raise ValueError(f'TeX source ledger differs from its manifest: {path}')
    return _read_jsonl(path)


def _select_reference_corrections(rows, targets, references, official_arxiv):
    corrections = defaultdict(dict)
    selected = [
        row for row in rows
        if row['arxiv_id'] in targets and (
            row.get('source_response_sha256')
            or (row.get('response_sha256')
                and (official_arxiv.get(row['ref_arxiv_id']) or {}).get('response_sha256') == row.get('response_sha256'))
        )
    ]
    validated = _correct_references(references, selected)
    for row in selected:
        pid, identifier = row['arxiv_id'], row['ref_arxiv_id']
        candidate = validated[pid, identifier]
        official = official_arxiv.get(identifier)
        expected_sha = row.get('source_response_sha256') or row.get('response_sha256')
        if (not official or official['source_url'] != row['source_url']
                or official['response_sha256'] != expected_sha
                or official['title'] != candidate['ref_title'] or official['authors'] != candidate['ref_authors']):
            raise ValueError(f'Candidate correction differs from the official record: {(pid, identifier)!r}')
        corrections[pid][identifier] = official
    return corrections


def run(package, accounts, output, *, scan_corpus=False, m2_overlays=(), manual_audit=False,
        tex_confirmations=None, arxiv_metadata=None, doi_metadata=None, arxiv_candidate_metadata=(),
        bibliographic_metadata=None, candidate_doi_metadata=(), tex_identifier_confirmations=(),
        use_linked_bibliography=False, reference_corrections=None, abbreviated_bibliographic_metadata=None,
        collect_all_blockers=False, journal_metadata=None, extended_local=False, preserve_reviews=None):
    if output.exists():
        raise FileExistsError(output)
    accounts = _archive_path(accounts)
    manifest = json.loads((package / 'staging_manifest.json').read_bytes())
    inventory_path = package / 'common_inventory.csv'
    if compute_content_sha256(inventory_path) != manifest['artifacts']['common_inventory.csv']['sha256']:
        raise ValueError('Inventory hash differs from review package')
    label_file = 'combined_labels.jsonl' if manual_audit else 'automatic_labels.jsonl'
    if compute_content_sha256(package / label_file) != manifest['artifacts'][label_file]['sha256']:
        raise ValueError(f'Review input hash differs for {label_file}')
    pubs, _ = load_selection(package / 'locked_selection')
    heldout = {row['arxiv_id'] for row in pubs if row['partition'] != 'train'}
    pool = 'manual' if manual_audit else 'automatic'
    train = {row['arxiv_id'] for row in pubs if row['partition'] == 'train' and row['pool'] == pool}
    statuses = {'MATCH', 'NO_MATCH'} if manual_audit else {'PENDING'}
    pending = {key: row for key, row in _read_jsonl(package / label_file).items()
               if key[0] in train and row['status'] in statuses}
    targets = {pid for pid, _ in pending}
    with inventory_path.open(encoding='utf-8-sig', newline='') as stream:
        inventory = {row['arxiv_id']: row for row in csv.DictReader(stream) if row['arxiv_id'] in targets}
    filters = [('arxiv_id', 'in', sorted(targets))]
    for table in ('bibtex', 'references'):
        for name, expected in manifest['tables'][table]['files'].items():
            if compute_content_sha256(package / name) != expected['sha256']:
                raise ValueError(f'Review shard hash differs for {name}')
    all_entries = _index(pq.read_table(package / 'data' / 'bibtex', filters=filters).to_pylist())
    overlays = _load_overlays(m2_overlays, all_entries)
    all_entries.update(overlays)
    bibliographies = defaultdict(lambda: defaultdict(list))
    if use_linked_bibliography:
        for row in all_entries.values():
            if row['title'] and row['authors']:
                ids, dois = _citation_identifiers(row)
                if len(ids) <= 1 and len(dois) <= 1:
                    for value in ids | dois:
                        bibliographies[row['arxiv_id']][value].append(row)
    entries = {key: row for key, row in all_entries.items() if key in pending}
    if entries.keys() != pending.keys():
        raise ValueError('Pending labels differ from citation registry')
    pools = defaultdict(list)
    references = pq.read_table(package / 'data' / 'references', filters=filters).to_pylist()
    for ref in references:
        pools[ref['arxiv_id']].append(ref)

    records_by_pub, by_doi = {}, defaultdict(list)
    archives = {}
    blocked = {}
    with ExitStack() as stack:
        for pid in sorted(targets):
            item = inventory[pid]
            owner, account, snapshot = item['owner'], item['account'], item['m1_snapshot_id']
            group = owner, account, snapshot
            if group not in archives:
                candidates = sorted((accounts / owner / account / 'archives' / snapshot).glob('*.zip'))
                verified = [p for p in candidates if compute_content_sha256(p) == item['m1_sha256']]
                archives[group] = (stack.enter_context(ZipFile(verified[0])) if len(verified) == 1 else None,
                                   item['m1_sha256'])
            archive, archive_sha = archives[group]
            if archive is None or archive_sha != item['m1_sha256']:
                blocked[pid] = 'missing_verified_m1_archive'
                continue
            member = f"{pid.replace('.', '-')}/reference_result.json"
            try:
                raw = json.loads(archive.read(member))
            except KeyError:
                blocked[pid] = 'missing_reference_result'
                continue
            if (raw['arxiv_id'] != pid or raw['status'] != 'success' or not raw['pagination_complete']
                    or len(raw['all_references']) != raw['total_references']
                    or len(pools[pid]) != int(item['arxiv_reference_candidates'])):
                blocked[pid] = 'incomplete_archived_reference_result'
                continue
            rows = [_record(record, pid, archive_sha) for record in raw['all_references']]
            records_by_pub[pid] = rows
            for row in rows:
                if row['doi']:
                    by_doi[row['doi']].append(row)

        by_title, by_arxiv, scanned = (_expand_source_index(archives, targets | heldout, entries.values(), by_doi)
                                       if scan_corpus else ({}, {}, 0))

    confirmations = _tex_source_rows(tex_confirmations) if tex_confirmations else {}
    if confirmations.keys() - pending.keys():
        raise ValueError('TeX confirmation keys are outside the selected train citations')
    official_arxiv = _registered_metadata(arxiv_metadata)
    for path in arxiv_candidate_metadata:
        official_arxiv.update(_registered_metadata(path))
    corrections = {}
    if reference_corrections:
        rows = [json.loads(line) for line in reference_corrections.read_text(encoding='utf-8').splitlines() if line.strip()]
        corrections = _select_reference_corrections(rows, targets, references, official_arxiv)
    official_dois = _registered_metadata(doi_metadata)
    official_bibliography = _registered_metadata(bibliographic_metadata)
    abbreviated_bibliography = _registered_metadata(abbreviated_bibliographic_metadata)
    journal_deposits = _registered_metadata(journal_metadata)
    publisher_articles = {}
    for path in candidate_doi_metadata:
        publisher_articles.update(_registered_metadata(path))
    for registry in (abbreviated_bibliography, journal_deposits):
        for deposit in registry.values():
            publisher_articles.setdefault(deposit['doi'], deposit)
    tex_links = {}
    for path in tex_identifier_confirmations:
        tex_links.update(_tex_source_rows(path))
    if tex_links.keys() - pending.keys():
        raise ValueError('TeX identifier confirmations are outside the selected train citations')
    preserved = _read_jsonl(preserve_reviews) if preserve_reviews else {}
    if preserved.keys() - pending.keys():
        raise ValueError('Preserved reviews contain keys outside the selected train citations')
    counts, unresolved, agreement = Counter(), Counter(), Counter()
    disagreements = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as directory:
        stage = Path(directory) / 'reconciliation'
        stage.mkdir()
        with (stage / 'm1_source_reviews.jsonl').open('w', encoding='utf-8', newline='\n') as decisions, (
            stage / 'remaining.jsonl'
        ).open('w', encoding='utf-8', newline='\n') as queue:
            for key, entry in sorted(entries.items()):
                pid = key[0]
                candidate_evidence = {}
                if key in preserved:
                    decision = preserved[key]
                    route = json.loads(decision['evidence']).get('method', 'preserved_review')
                elif pid in blocked:
                    decision, route = None, blocked[pid]
                else:
                    decision, route = adjudicate(
                        entry, pools[pid], records_by_pub[pid], by_doi, by_title,
                        by_arxiv=by_arxiv, tex_confirmation=confirmations.get(key), archive_sha=inventory[pid]['m1_sha256'],
                        official_arxiv=official_arxiv, official_dois=official_dois, blocked_candidate=candidate_evidence,
                        bibliographic_metadata=official_bibliography, publisher_articles=publisher_articles,
                        tex_link_confirmation=tex_links.get(key),
                        bibliography=bibliographies.get(pid),
                        candidate_corrections=corrections.get(pid),
                        abbreviated_bibliography=abbreviated_bibliography,
                        collect_all_blockers=collect_all_blockers,
                        journal_deposits=journal_deposits,
                        extended_local=extended_local,
                    )
                if decision:
                    counts[f"{decision['status']} / {route}"] += 1
                    decisions.write(json.dumps(decision, ensure_ascii=False) + '\n')
                    if manual_audit:
                        expected = pending[key]
                        fields = ('status', 'groundtruth_arxiv_id')
                        agrees = all(decision[field] == expected[field] for field in fields)
                        agreement['agreements' if agrees else 'disagreements'] += 1
                        if not agrees:
                            disagreements.append(dict(arxiv_id=pid, citation_key=key[1],
                                                      expected=expected, proposed=decision))
                else:
                    unresolved[route] += 1
                    queue.write(json.dumps(dict(arxiv_id=pid, citation_key=key[1], owner=inventory[pid]['owner'],
                                                account=inventory[pid]['account'], reason=route,
                                                title=entry['title'], authors=entry['authors'], doi=entry['doi'],
                                                url=entry['url'], year=entry['year'],
                                                candidate_evidence=candidate_evidence or None),
                                           ensure_ascii=False) + '\n')
        if manual_audit:
            write_json(stage / 'manual_train_disagreements.json', disagreements)
        write_json(stage / 'manifest.json', dict(scope=f'{pool} train', status='REVIEW_REQUIRED',
                   manual_agreement=agreement,
                   selection_hash=manifest['selection_hash'], source_snapshot=manifest['source_snapshot'],
                   pending_input=len(pending), decisions=counts, remaining=unresolved, archive_count=len(archives),
                   verified_archives=sum(archive is not None for archive, _ in archives.values()),
                   verified_publications=len(records_by_pub), additional_publications_indexed=scanned,
                   m2_overlay_rows=len(overlays), tex_confirmation_rows=len(confirmations),
                   official_arxiv_records=len(official_arxiv), official_doi_records=len(official_dois),
                   official_bibliographic_records=len(official_bibliography),
                   abbreviated_bibliographic_records=len(abbreviated_bibliography),
                   journal_coordinate_records=len(journal_deposits),
                   publisher_article_records=len(publisher_articles),
                   tex_identifier_confirmation_rows=len(tex_links),
                   linked_bibliographies=len(bibliographies),
                   reference_correction_rows=sum(map(len, corrections.values())),
                   extended_local=bool(extended_local),
                   preserved_review_rows=len(preserved),
                   files_sha256={path.name: compute_content_sha256(path) for path in stage.iterdir()}))
        stage.rename(output)
    print(f'Reconciled {sum(counts.values())} of {len(pending)} {pool} train keys; {sum(unresolved.values())} remain')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('package', 'accounts', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--scan-corpus', action='store_true')
    parser.add_argument('--manual-audit', action='store_true')
    parser.add_argument('--tex-confirmations', type=Path)
    parser.add_argument('--tex-identifier-confirmations', type=Path, action='append', default=[])
    parser.add_argument('--use-linked-bibliography', action='store_true')
    parser.add_argument('--collect-all-blockers', action='store_true')
    parser.add_argument('--reference-corrections', type=Path)
    parser.add_argument('--arxiv-metadata', type=Path)
    parser.add_argument('--arxiv-candidate-metadata', type=Path, action='append', default=[])
    parser.add_argument('--doi-metadata', type=Path)
    parser.add_argument('--bibliographic-metadata', type=Path)
    parser.add_argument('--abbreviated-bibliographic-metadata', type=Path)
    parser.add_argument('--journal-metadata', type=Path)
    parser.add_argument('--candidate-doi-metadata', type=Path, action='append', default=[])
    parser.add_argument('--m2-overlays', type=Path, nargs='*', default=[])
    parser.add_argument('--extended-local', action='store_true')
    parser.add_argument('--preserve-reviews', type=Path)
    args = parser.parse_args()
    run(args.package, args.accounts, args.output, scan_corpus=args.scan_corpus,
        m2_overlays=args.m2_overlays, manual_audit=args.manual_audit, tex_confirmations=args.tex_confirmations,
        arxiv_metadata=args.arxiv_metadata, doi_metadata=args.doi_metadata,
        arxiv_candidate_metadata=args.arxiv_candidate_metadata, bibliographic_metadata=args.bibliographic_metadata,
        candidate_doi_metadata=args.candidate_doi_metadata, tex_identifier_confirmations=args.tex_identifier_confirmations,
        use_linked_bibliography=args.use_linked_bibliography, reference_corrections=args.reference_corrections,
        abbreviated_bibliographic_metadata=args.abbreviated_bibliographic_metadata,
        collect_all_blockers=args.collect_all_blockers, journal_metadata=args.journal_metadata,
        extended_local=args.extended_local, preserve_reviews=args.preserve_reviews)
