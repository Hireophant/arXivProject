"""M1 identity and M2 source evidence used to reconcile v3 train labels."""
import json

import pytest

from scripts.fetch_m3_doi_evidence import _record as crossref_record
from scripts.reconcile_m3_v3_m1 import (
    _candidate_from_official_pool_identity, _publisher_link, _record, _registered_metadata,
    _select_reference_corrections, adjudicate, bibliography_lead_signature, bibliography_signature,
    journal_bibliography_coordinates, journal_coordinate_signature,
)
from scripts.recover_m3_v3_m2_bibtex import _recover
from scripts.run_m3_export_v3 import _correct_references
from src.matching.inputs import compute_content_sha256


PID = '2606.16216'
TARGET = '2001.00200'
ALT = '2001.00201'
DOI = '10.1234/example'
TITLE = 'Observational effects of dense molecular clouds'
AUTHOR = 'Ada Lovelace'


def _entry(**changes):
    return dict(arxiv_id=PID, citation_key='work', title=TITLE, authors=[AUTHOR],
                doi=DOI, url=None, journal=None) | changes


def _m1(identifier, s2, title, author, doi):
    return _record(dict(arxiv_id=identifier, semantic_scholar_id=s2, title=title, authors=[author],
                        external_ids={'DOI': doi, 'ArXiv': identifier}), PID, 'a' * 64)


def _pool(record):
    return dict(ref_arxiv_id=record['arxiv_ids'][0], ref_s2_id=record['s2_id'], ref_title=record['title'])


def test_doi_corroborates_in_pool_identity_with_missing_bibtex_fields():
    work = _m1(TARGET, 'shared', TITLE, AUTHOR, DOI)
    result, route = adjudicate(_entry(title=None, authors=[]), [_pool(work)], [work], {DOI: [work]})
    assert route == 'exact_doi'
    assert (result['status'], result['groundtruth_arxiv_id']) == ('MATCH', TARGET)
    assert json.loads(result['evidence'])['identified_work']['archive_sha256'] == 'a' * 64


def test_outside_pool_id_cannot_exclude_competing_version():
    work = _m1(TARGET, 'journal', TITLE, AUTHOR, DOI)
    rival = _m1(ALT, 'related', TITLE, AUTHOR, '10.1234/second-version')
    result, route = adjudicate(_entry(), [_pool(rival)], [work, rival], {DOI: [work]})
    assert result is None
    assert route == 'alternative_in_pool_not_excluded'


def test_negative_requires_verified_independent_distinction_for_every_candidate():
    work = _m1(None, 'journal', TITLE, AUTHOR, DOI)
    rival = _m1(ALT, 'unrelated', 'An Efficient Algorithm for Convex Optimization', 'Grace Hopper', '10.1234/unrelated')
    result, route = adjudicate(_entry(), [_pool(rival)], [work, rival], {DOI: [work]})
    assert route == 'exact_doi'
    assert result['status'] == 'NO_MATCH'
    assert json.loads(result['evidence'])['candidate_ids'] == [ALT]
    result, route = adjudicate(_entry(), [_pool(rival)], [work], {DOI: [work]})
    assert result is None
    assert route == 'candidate_archive_metadata_missing_or_conflicting'


def test_doi_and_url_conflict_cannot_create_label():
    work = _m1(TARGET, 'journal', TITLE, AUTHOR, DOI)
    result, route = adjudicate(_entry(url='https://arxiv.org/abs/2001.00201'), [_pool(work)], [work], {DOI: [work]})
    assert result is None
    assert route == 'citation_arxiv_id_conflicts_with_archive'


def test_recovery_fills_missing_fields_and_preserves_fields_already_locked():
    existing = _entry(title=None, authors=[AUTHOR], doi=None)
    recovered, reason = _recover(existing, [_entry()])
    assert reason == 'recovered'
    assert recovered == {'title': TITLE, 'doi': DOI}


def test_recovery_rejects_conflicting_versions_under_same_key():
    existing = _entry(title=None)
    recovered, reason = _recover(existing, [_entry(), _entry(title='Different work on unrelated subject')])
    assert recovered == {}
    assert reason == 'conflicting_versions'


def test_reference_correction_preserves_locked_identity_and_checks_original():
    ref = dict(arxiv_id=PID, ref_arxiv_id=TARGET, ref_title='Old conflated title',
               ref_authors=['Old Author'], ref_s2_id='archived', ref_submission_date='2020-01-01')
    patch = dict(arxiv_id=PID, ref_arxiv_id=TARGET, expected_ref_title=ref['ref_title'],
                 expected_ref_authors=ref['ref_authors'],
                 ref_title=TITLE, ref_authors=[AUTHOR], source_url=f'https://arxiv.org/abs/{TARGET}')
    assert _correct_references([ref], [patch]) == {
        (PID, TARGET): dict(ref, ref_title=TITLE, ref_authors=[AUTHOR]),
    }
    with pytest.raises(ValueError, match='does not match'):
        _correct_references([ref], [dict(patch, expected_ref_title='Wrong original title')])
    with pytest.raises(ValueError, match='does not match'):
        _correct_references([ref], [dict(patch, expected_ref_authors=['Wrong original author'])])
    with pytest.raises(ValueError, match='does not match'):
        _correct_references([ref], [dict(patch, source_url=f'https://arxiv.org/abs/{ALT}')])


def test_publisher_doi_cannot_override_inconsistent_arxiv_identifier():
    rival = _m1(ALT, 'unrelated', 'An Efficient Algorithm for Convex Optimization', 'Grace Hopper', None)
    official = dict(doi=DOI, arxiv_ids=[TARGET], s2_id=None, year=2020, title=TITLE,
                    authors=[AUTHOR], source_url='https://api.crossref.org/works/10.1234/example')
    result, _ = adjudicate(_entry(url=f'https://arxiv.org/abs/{ALT}'), [_pool(rival)], [rival], {},
                           official_dois={DOI: official})
    assert result is None


def test_missing_arxiv_id_on_one_archive_copy_keeps_corroborated_identity():
    work = _m1(None, 'same-work', TITLE, AUTHOR, DOI)
    version = _m1(TARGET, 'same-work', TITLE, AUTHOR, DOI)
    result, _ = adjudicate(_entry(), [_pool(version)], [work, version], {DOI: [work, version]})
    assert (result['status'], result['groundtruth_arxiv_id']) == ('MATCH', TARGET)


def test_source_record_and_candidate_share_verified_semantic_scholar_identity():
    work = _m1(None, 'same-work', TITLE, AUTHOR, DOI)
    candidate = _m1(TARGET, 'same-work', TITLE, AUTHOR, None)
    result, _ = adjudicate(_entry(), [_pool(candidate)], [work, candidate], {DOI: [work]})
    assert (result['status'], result['groundtruth_arxiv_id']) == ('MATCH', TARGET)
    assert json.loads(result['evidence'])['archive_links'] == [TARGET]


def test_publisher_bibliography_requires_author_initials_and_does_not_override_ids():
    entry = _entry(doi=None, authors=['A. Lovelace'])
    work = dict(entry, authors=[AUTHOR], doi=DOI, arxiv_ids=[], s2_id=None,
                source_url=f'https://api.crossref.org/works/{DOI}')
    rival = _m1(ALT, 'unrelated', 'An Efficient Algorithm for Convex Optimization',
                'Grace Hopper', '10.1234/unrelated')
    signature = bibliography_signature(entry)
    for metadata, expected in [(work, 'NO_MATCH'), (dict(work, authors=['Bea Lovelace']), None)]:
        result, _ = adjudicate(entry, [_pool(rival)], [rival], {},
                               bibliographic_metadata={signature: metadata})
        assert (result and result['status']) == expected
    result, _ = adjudicate(dict(entry, url=f'https://arxiv.org/abs/{ALT}'), [_pool(rival)], [], {},
                           bibliographic_metadata={signature: work})
    assert result is None


def test_official_arxiv_publisher_doi_links_distinct_archive_records():
    work = _m1(None, 'publisher', TITLE, AUTHOR, DOI)
    candidate = _m1(TARGET, 'preprint', TITLE, AUTHOR, '10.48550/arxiv.2001.00200')
    ref = dict(_pool(candidate), ref_authors=['A. Lovelace'])
    registered = dict(candidate, doi=DOI, source_url=f'https://arxiv.org/abs/{TARGET}',
                      response_sha256='b' * 64)
    result, _ = adjudicate(_entry(), [ref], [work, candidate], {DOI: [work]},
                           official_arxiv={TARGET: registered})
    assert (result['status'], result['groundtruth_arxiv_id']) == ('MATCH', TARGET)
    assert json.loads(result['evidence'])['publisher_links'][TARGET]['doi'] == DOI
    result, _ = adjudicate(_entry(), [dict(ref, ref_authors=['Bea Lovelace'])], [work, candidate], {DOI: [work]},
                           official_arxiv={TARGET: registered})
    assert result is None


def test_deposited_articles_can_exclude_topically_similar_candidate():
    title = 'Experimental investigation of dense molecular clouds with long-baseline infrared interferometry'
    rival_title = 'Experimental investigation of dense molecular clouds with numerical fluid models'
    work = _m1(None, 'primary-journal', title, AUTHOR, DOI)
    candidate_doi = '10.1234/unrelated'
    rival = _m1(ALT, 'second-journal', rival_title, 'Grace Hopper', candidate_doi)
    meta = dict(publication_type='journal-article', is_update=False, journal_issns=['0000-0001'],
                volume='1', article_number=None, related_dois=[], source_url='https://api.crossref.org/works',
                response_sha256='b' * 64)
    confirmed = {DOI: dict(work, page='10', **meta), candidate_doi: dict(rival, page='40', **meta)}
    args = (_entry(title=title), [_pool(rival)], [work, rival], {DOI: [work]})
    result, _ = adjudicate(*args)
    assert result is None
    result, _ = adjudicate(*args, publisher_articles=confirmed)
    assert result['status'] == 'NO_MATCH'
    links = json.loads(result['evidence'])['candidate_source_links'][0]['independent_articles']
    assert [link['doi'] for link in links] == [DOI, candidate_doi]

    for updates in ({'page': '10'}, {'related_dois': [DOI]}, {'is_update': True},
                    {'authors': ['Grace Hopper', AUTHOR]}, {'publication_type': 'posted-content'}):
        registry = confirmed | {candidate_doi: confirmed[candidate_doi] | updates}
        result, _ = adjudicate(*args, publisher_articles=registry)
        assert result is None


def test_outside_id_with_two_official_titles_and_disjoint_authors():
    title = 'Experimental investigation of dense molecular clouds with long-baseline infrared interferometry'
    rival_title = 'Experimental investigation of dense molecular clouds with numerical fluid models'
    work = _m1(TARGET, 'observation', title, AUTHOR, None)
    rival = _m1(ALT, 'simulation', rival_title, 'Grace Hopper', None)
    registry = {identifier: dict(row, source_url=f'https://arxiv.org/abs/{identifier}', response_sha256='b' * 64)
                for identifier, row in ((TARGET, work), (ALT, rival))}
    args = (_entry(title=title, doi=None, url=f'https://arxiv.org/abs/{TARGET}'),
            [_pool(rival)], [work, rival], {})
    result, _ = adjudicate(*args, official_arxiv={TARGET: registry[TARGET]})
    assert result is None
    result, _ = adjudicate(*args, official_arxiv=registry)
    assert result['status'] == 'NO_MATCH'
    links = json.loads(result['evidence'])['candidate_source_links'][0]['independent_arxiv']
    assert [link['arxiv_id'] for link in links] == [TARGET, ALT]

    changed = registry | {ALT: dict(registry[ALT], authors=['Grace Hopper', AUTHOR])}
    result, _ = adjudicate(*args, official_arxiv=changed)
    assert result is None

    changed = {identifier: dict(row, doi=DOI) for identifier, row in registry.items()}
    result, _ = adjudicate(*args, official_arxiv=changed)
    assert result is None


def test_registered_metadata_requires_original_response_bytes(tmp_path):
    raw = tmp_path / 'source.xml'
    raw.write_bytes(b'<feed/>')
    digest = compute_content_sha256(raw)
    source = 'https://export.arxiv.org/api/query'
    registry = {TARGET: dict(api_query=source, response_sha256=digest)}
    metadata = tmp_path / 'registry.json'
    metadata.write_text(json.dumps(registry), encoding='utf-8')
    manifest = dict(metadata_sha256=compute_content_sha256(metadata), retrieved=1,
                    responses=[dict(path=raw.name, url=source, sha256=digest)])
    (tmp_path / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
    assert _registered_metadata(metadata) == registry
    raw.write_bytes(b'<changed/>')
    with pytest.raises(ValueError, match='Source response differs'):
        _registered_metadata(metadata)


def test_crossref_accepts_case_insensitive_arxiv_doi_relation():
    record = crossref_record(dict(DOI=DOI, title=[TITLE], author=[dict(given='Ada', family='Lovelace')],
                                 relation={'has-preprint': [dict(id=f'10.48550/arXiv.{TARGET}')],
                                           'references': [dict(id=f'10.48550/arXiv.{ALT}')]}))
    assert record['arxiv_ids'] == [TARGET]
    assert record['related_dois'] == [f'10.48550/arxiv.{TARGET}', f'10.48550/arxiv.{ALT}']


def test_pinned_tex_arxiv_link_can_identify_a_citation_with_missing_fields():
    entry = _entry(title=None, authors=[], doi=None, url=f'https://arxiv.org/abs/{TARGET}')
    source = dict(entry, version='v1', root='references.bbl')
    confirmation = dict(archive_sha256='a' * 64, versions=[source])
    work = dict(_m1(TARGET, None, TITLE, AUTHOR, None),
                source_url=f'https://arxiv.org/abs/{TARGET}')
    ref = dict(_pool(work), ref_authors=[AUTHOR], ref_s2_id='locked-candidate')
    rivals = [_m1(ALT, 'related', TITLE, AUTHOR, None)]
    opts = dict(official_arxiv={TARGET: work}, archive_sha='a' * 64)
    result, route = adjudicate(entry, [ref], [], {}, **opts, tex_link_confirmation=confirmation)
    assert route == 'pinned_tex_and_official_arxiv_identifier'
    assert (result['status'], result['groundtruth_arxiv_id']) == ('MATCH', TARGET)

    result, _ = adjudicate(entry, [_pool(rivals[0])], rivals, {}, **opts, tex_link_confirmation=confirmation)
    assert result is None
    stale = dict(confirmation, versions=[source, dict(source, url=f'https://arxiv.org/abs/{ALT}')])
    result, _ = adjudicate(entry, [ref], [], {}, **opts, tex_link_confirmation=stale)
    assert result is None

    malformed = dict(work, authors=[r"Ada \'{abc} Lovelace"])
    bad_opts = opts | {'official_arxiv': {TARGET: malformed}}
    result, _ = adjudicate(entry, [ref], [], {}, **bad_opts, tex_link_confirmation=confirmation)
    assert result is None


def test_two_corroborated_dois_in_locked_bibliography_can_exclude_related_title():
    title = 'Experimental investigation of dense molecular clouds with long-baseline infrared interferometry'
    rival_title = 'Experimental investigation of dense molecular clouds with numerical fluid models'
    rival_doi = '10.1234/molecular-fluids'
    work = _m1(None, 'verified-journal', title, AUTHOR, DOI)
    rival = _m1(ALT, 'modeling-journal', rival_title, AUTHOR, rival_doi)
    entry = _entry(title=title)
    sibling = _entry(citation_key='fluid-models', title=rival_title, doi=rival_doi)
    args = (entry, [_pool(rival)], [work, rival], {DOI: [work]})
    result, _ = adjudicate(*args)
    assert result is None
    bibliography = {rival_doi: [sibling]}
    result, _ = adjudicate(*args, bibliography=bibliography)
    assert result['status'] == 'NO_MATCH'
    proof = json.loads(result['evidence'])['candidate_source_links'][0]['separate_bibliography_entry']
    assert proof['citation_key'] == 'fluid-models' and proof['archive_sha256'] == 'a' * 64
    official = dict(rival, source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64)
    publisher = dict(rival, source_url=f'https://api.crossref.org/works/{rival_doi}', response_sha256='c' * 64)
    ref = dict(_pool(rival), ref_authors=[AUTHOR])
    duplicate = dict(rival, s2_id='duplicate')
    result, _ = adjudicate(entry, [ref], [work, rival, duplicate], {DOI: [work]}, bibliography=bibliography,
                           official_arxiv={ALT: official}, publisher_articles={rival_doi: publisher})
    assert result['status'] == 'NO_MATCH'
    proof = json.loads(result['evidence'])['candidate_source_links'][1]['separate_bibliography_entry']
    assert proof['source_url'] == official['source_url'] and proof['response_sha256'] == 'b' * 64
    result, _ = adjudicate(*args, bibliography=bibliography, official_dois={
        DOI: dict(work, arxiv_ids=[ALT]),
    })
    assert result is None
    result, _ = adjudicate(*args, bibliography={rival_doi: [dict(sibling, title=title)]})
    assert result is None


def test_short_candidate_title_needs_an_official_record_for_exclusion():
    work = _m1(None, 'work', TITLE, AUTHOR, DOI)
    rival = _m1(ALT, 'rival', 'Matrix Computation', 'Grace Hopper', None)
    official = dict(rival, source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64)
    args = (_entry(), [_pool(rival)], [work, rival], {DOI: [work]})
    result, _ = adjudicate(*args)
    assert result is None
    result, _ = adjudicate(*args, official_arxiv={ALT: official})
    assert result['status'] == 'NO_MATCH'
    assert json.loads(result['evidence'])['candidate_source_links'][0]['response_sha256'] == 'b' * 64

    unresolved = dict(rival, title='Dense Molecular')
    result, _ = adjudicate(_entry(), [_pool(unresolved)], [work, unresolved], {DOI: [work]},
                           official_arxiv={ALT: dict(official, title=unresolved['title'])})
    assert result is None


def test_distinct_publisher_article_and_arxiv_metadata_exclude_one_candidate():
    title = 'Experimental investigation of dense molecular clouds with long-baseline infrared interferometry'
    rival_title = 'Experimental investigation of dense molecular clouds with numerical fluid models'
    work = _m1(None, 'published-journal', title, AUTHOR, DOI)
    rival = _m1(ALT, 'arxiv-modeling', rival_title, 'Grace Hopper', None)
    official = dict(rival, source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64)
    published = dict(work, publication_type='proceedings-article', is_update=False,
                     related_dois=[], source_url=f'https://api.crossref.org/works/{DOI}', response_sha256='c' * 64)
    args = (_entry(title=title), [_pool(rival)], [work, rival], {DOI: [work]})
    options = dict(official_arxiv={ALT: official}, publisher_articles={DOI: published})
    result, _ = adjudicate(*args, **options)
    assert result['status'] == 'NO_MATCH'
    proof = json.loads(result['evidence'])['candidate_source_links'][0]['independent_primary_records']
    assert proof['publisher']['doi'] == DOI and proof['arxiv']['arxiv_id'] == ALT
    options['publisher_articles'][DOI] = dict(published, related_dois=[f'10.48550/arxiv.{ALT}'])
    result, _ = adjudicate(*args, **options)
    assert result is None


def test_short_citation_title_requires_pinned_doi_title_and_author():
    entry = _entry(title='Matrix Computation')
    corroborated = dict(archive_sha256='a' * 64, versions=[dict(entry, version='v1', root='references.bib')])
    publisher = dict(doi=DOI, arxiv_ids=[], s2_id=None, title=entry['title'],
                     authors=[AUTHOR], source_url=f'https://api.crossref.org/works/{DOI}')
    rival = _m1(ALT, 'unrelated', 'An optical approach to gravitational lensing', 'Grace Hopper', None)
    args = (entry, [_pool(rival)], [rival], {})
    options = dict(official_dois={DOI: publisher}, archive_sha='a' * 64)
    result, _ = adjudicate(*args, **options)
    assert result is None
    result, route = adjudicate(*args, **options, tex_link_confirmation=corroborated)
    assert route == 'pinned_tex_and_publisher_short_title'
    assert result['status'] == 'NO_MATCH'
    stale = dict(corroborated, versions=[dict(corroborated['versions'][0], doi='10.1234/different')])
    result, _ = adjudicate(*args, **options, tex_link_confirmation=stale)
    assert result is None


def test_publisher_coordinates_must_confirm_pinned_aps_citation():
    arxiv_id = PID
    entry = _entry(title='Phys', doi=None)
    item = dict(entry, version='v1', root='main.tex',
                bibitems=[{'body': 'A. Lovelace, Phys. Rev. D 44, 1825 (1991).'}])
    confirmation = dict(archive_sha256='a' * 64, versions=[item])
    doi = '10.1103/physrevd.44.1825'
    publisher = dict(doi=doi, arxiv_ids=[], s2_id=None, title=TITLE, authors=[AUTHOR],
                     source_url=f'https://api.crossref.org/works/{doi}', publication_type='journal-article',
                     is_update=False, volume='44', page='1825-1835', article_number=None, year=1991)
    rival = _m1(ALT, 'another-work', 'Convergence Methods for Differentiable Optimization', 'Grace Hopper', None)
    args = (entry, [_pool(rival)], [rival], {})
    options = dict(tex_link_confirmation=confirmation, archive_sha='a' * 64)
    result, route = adjudicate(*args, **options, publisher_articles={doi: publisher})
    assert result['status'] == 'NO_MATCH' and route == 'pinned_tex_and_publisher_coordinates'
    proof = json.loads(result['evidence'])['identified_work']
    assert proof['source_publication'] == arxiv_id and proof['bibliography_coordinates']['page'] == '1825'
    result, _ = adjudicate(*args, **options, publisher_articles={doi: dict(publisher, volume='45')})
    assert result is None


def test_shared_authors_need_both_journal_preprint_pairs():
    first_title = 'Finite element solutions of nonlinear diffusion with adaptive mesh interpolation'
    second_title = 'Topology preserving numerical integration of partial differential equations'
    second_doi = '10.1234/topology'
    work = _m1(TARGET, 'source', first_title, AUTHOR, DOI)
    rival = _m1(ALT, 'rival', second_title, AUTHOR, second_doi)
    entry = _entry(title=first_title)
    verified = dict(publication_type='journal-article', is_update=False, journal_issns=['0000-1234'],
                    volume='10', article_number=None, related_dois=[], response_sha256='c' * 64)
    published = {item['doi']: dict(item, **verified, page=page,
                                   source_url=f'https://api.crossref.org/works/{item["doi"]}')
                 for item, page in ((work, '10'), (rival, '40'))}
    arxiv = {identifier: dict(item, source_url=f'https://arxiv.org/abs/{identifier}', response_sha256='b' * 64)
             for identifier, item in ((TARGET, work), (ALT, rival))}
    args = (entry, [_pool(rival)], [work, rival], {DOI: [work]})
    result, _ = adjudicate(*args, official_arxiv={ALT: arxiv[ALT]}, publisher_articles=published)
    assert result is None
    result, _ = adjudicate(*args, official_arxiv=arxiv, publisher_articles=published)
    assert result['status'] == 'NO_MATCH'
    proof = json.loads(result['evidence'])['candidate_source_links'][0]['independent_articles']
    assert [row['arxiv']['arxiv_id'] for row in proof] == [TARGET, ALT]
    published[DOI]['related_dois'] = [second_doi]
    result, _ = adjudicate(*args, official_arxiv=arxiv, publisher_articles=published)
    assert result is None


def test_pinned_bibliography_identifies_citation_after_archived_title_collision():
    entry = _entry(title='Nonlinear study of dust near a rotating star', doi=None, year=2024)
    collision = _m1(None, 'title-collision', entry['title'], 'Grace Hopper', None)
    rival = _m1(ALT, 'another-work', 'Discrete spectral graph theory', 'Alan Turing', None)
    confirmation = dict(reason='source_confirmed', archive_sha256='a' * 64,
                        versions=[dict(entry, version='v1', root='references.bib')])
    args = (entry, [_pool(rival)], [collision, rival], {})
    result, _ = adjudicate(*args)
    assert result is None
    result, route = adjudicate(*args, tex_confirmation=confirmation, archive_sha='a' * 64)
    assert result['status'] == 'NO_MATCH' and route == 'confirmed_tex_citation_and_verified_pool_exclusion'
    actual_rival = _m1(ALT, 'potential-match', entry['title'], AUTHOR, None)
    result, _ = adjudicate(entry, [_pool(actual_rival)], [collision, actual_rival], {},
                           tex_confirmation=confirmation, archive_sha='a' * 64)
    assert result is None


def test_scoped_candidate_correction_keeps_pool_id_and_drops_wrong_doi():
    work = _m1(None, 'work', TITLE, AUTHOR, DOI)
    legacy = _m1(ALT, 'rival', 'Matrix Computation', AUTHOR, DOI)
    official = dict(legacy, authors=['Grace Hopper'], doi=None,
                    source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64)
    args = (_entry(), [_pool(legacy)], [work, legacy], {DOI: [work]})
    result, _ = adjudicate(*args, official_arxiv={ALT: official})
    assert result is None
    result, _ = adjudicate(*args, official_arxiv={ALT: official}, candidate_corrections={ALT: official})
    assert result['status'] == 'NO_MATCH'
    proof = json.loads(result['evidence'])
    assert proof['candidate_ids'] == [ALT]
    assert proof['candidate_source_links'][0]['response_sha256'] == 'b' * 64


def test_primary_arxiv_records_can_distinguish_works_with_a_shared_coauthor():
    title = 'Experimental investigation of dense molecular clouds with long-baseline infrared interferometry'
    rival_title = 'Experimental investigation of dense molecular clouds with numerical fluid models'
    work = dict(_m1(TARGET, 'observations', title, AUTHOR, None), authors=[AUTHOR, 'Alan Turing'])
    rival = dict(_m1(ALT, 'simulations', rival_title, 'Grace Hopper', None),
                 authors=['Grace Hopper', 'Alan Turing'])
    arxiv = {identifier: dict(row, source_url=f'https://arxiv.org/abs/{identifier}', response_sha256='b' * 64)
             for identifier, row in ((TARGET, work), (ALT, rival))}
    args = (_entry(title=title, doi=None, url=f'https://arxiv.org/abs/{TARGET}'),
            [_pool(rival)], [work, rival], {})
    result, _ = adjudicate(*args)
    assert result is None
    result, _ = adjudicate(*args, official_arxiv=arxiv)
    assert result['status'] == 'NO_MATCH'
    assert json.loads(result['evidence'])['candidate_source_links'][0]['independent_arxiv'][0]['arxiv_id'] == TARGET
    arxiv[ALT]['authors'] = ['Grace Hopper', AUTHOR]
    result, _ = adjudicate(*args, official_arxiv=arxiv)
    assert result is None


def test_publisher_deposit_requires_pinned_year_and_all_named_authors():
    title = 'Experimental investigation of dense molecular clouds with long-baseline infrared interferometry'
    rival_title = 'Experimental investigation of dense molecular clouds with numerical fluid models'
    entry = _entry(title=title, doi=None, authors=[AUTHOR, 'Alan Turing'], year=2024)
    tex = dict(reason='source_confirmed', archive_sha256='a' * 64,
               versions=[dict(entry, version='v1', root='main.tex')])
    published = dict(_m1(None, None, title, AUTHOR, DOI), year=2024,
                     authors=[AUTHOR, 'Alan Turing', 'Katherine Johnson'],
                     publication_type='journal-article', is_update=False, related_dois=[],
                     source_url=f'https://api.crossref.org/works/{DOI}', response_sha256='c' * 64)
    rival = dict(_m1(ALT, 'simulations', rival_title, 'Grace Hopper', None), authors=['Grace Hopper', 'Alan Turing'])
    arxiv = dict(rival, source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64)
    opts = dict(tex_confirmation=tex, archive_sha='a' * 64, official_arxiv={ALT: arxiv},
                publisher_articles={DOI: published})
    cases = {bibliography_lead_signature(entry): published}
    result, _ = adjudicate(entry, [_pool(rival)], [rival], {}, **opts, abbreviated_bibliography=cases)
    assert result['status'] == 'NO_MATCH'
    proof = json.loads(result['evidence'])['identified_work']
    assert proof['publisher_response_sha256'] == 'c' * 64
    for changes in (dict(year=2023), dict(authors=[AUTHOR, 'Katherine Johnson'])):
        invalid = {bibliography_lead_signature(entry): dict(published, **changes)}
        result, _ = adjudicate(entry, [_pool(rival)], [rival], {}, **opts, abbreviated_bibliography=invalid)
        assert result is None


def test_collecting_all_blockers_preserves_pending_decision_and_candidate_ids():
    work = _m1(None, 'work', TITLE, AUTHOR, DOI)
    rival = _m1(ALT, 'related-version', TITLE, AUTHOR, None)
    additional = _m1(TARGET, 'extra-reference', 'Unresolved title alone', AUTHOR, None)
    args = (_entry(), [_pool(rival), _pool(additional)], [work, rival], {DOI: [work]})
    details = {}
    assert adjudicate(*args, blocked_candidate=details) == (None, 'alternative_in_pool_not_excluded')
    assert 'alternatives' not in details
    complete = {}
    assert adjudicate(*args, blocked_candidate=complete, collect_all_blockers=True) == (
        None, 'alternative_in_pool_not_excluded')
    blockers = complete['alternatives']
    assert blockers[0]['ref_arxiv_id'] == ALT
    assert blockers[1]['staged_candidate']['ref_arxiv_id'] == TARGET


@pytest.mark.parametrize('citation_title', ['Matrix Computation', f'https://arxiv.org/abs/{TARGET}'])
def test_short_arxiv_title_needs_pinned_identifier_and_lead_author(citation_title):
    work = _m1(TARGET, 'old-record', 'Matrix Computation', AUTHOR, None)
    arxiv = dict(work, s2_id=None, source_url=f'https://arxiv.org/abs/{TARGET}')
    entry = _entry(title=citation_title, doi=None, url=f'https://arxiv.org/abs/{TARGET}')
    ref = dict(_pool(work), ref_authors=[AUTHOR])
    tex = dict(archive_sha256='a' * 64, versions=[dict(entry, version='v1', root='main.tex')])
    options = dict(archive_sha='a' * 64, official_arxiv={TARGET: arxiv}, tex_link_confirmation=tex)
    result, route = adjudicate(entry, [ref], [work], {}, **options)
    assert (result['status'], result['groundtruth_arxiv_id']) == ('MATCH', TARGET)
    assert route == 'pinned_tex_and_official_arxiv_identifier'
    tex['versions'][0]['authors'] = ['Grace Hopper']
    result, _ = adjudicate(entry, [ref], [work], {}, **options)
    assert result is None


def test_journal_coordinates_require_same_serial_year_page_and_author():
    doi = '10.1234/citation'
    entry = _entry(title='J. Comput. Phys.', doi=None)
    item = dict(entry, version='v1', root='main.tex',
                bibitems=[{'body': 'A. Lovelace, J. Comput. Phys. 531 (2025) 113922.'}])
    confirmation = dict(archive_sha256='a' * 64, versions=[item])
    coordinates = journal_bibliography_coordinates(confirmation)
    assert coordinates[:4] == ('0021-9991', '531', '113922', 2025)
    publisher = dict(doi=doi, arxiv_ids=[], s2_id=None, title=TITLE, authors=[AUTHOR],
                     source_url=f'https://api.crossref.org/works/{doi}', publication_type='journal-article',
                     journal_issns=['0021-9991'], volume='531', page=None, article_number='113922',
                     year=2025, is_update=False)
    rival = _m1(ALT, 'another-work', 'Convergence Methods for Differentiable Optimization', 'Grace Hopper', None)
    args = (entry, [_pool(rival)], [rival], {})
    signature = journal_coordinate_signature(*coordinates)
    options = dict(tex_link_confirmation=confirmation, archive_sha='a' * 64)
    result, route = adjudicate(*args, **options, journal_deposits={signature: publisher})
    assert result['status'] == 'NO_MATCH' and route == 'pinned_tex_and_journal_coordinates'
    assert json.loads(result['evidence'])['identified_work']['bibliography_coordinates']['issn'] == '0021-9991'
    for mismatch in (dict(journal_issns=['0021-9606']), dict(year=2024), dict(authors=['Grace Hopper']),
                     dict(article_number='113923')):
        result, _ = adjudicate(*args, **options, journal_deposits={signature: dict(publisher, **mismatch)})
        assert result is None
    confirmation['versions'].append(dict(item, version='v2', bibitems=[
        {'body': 'A. Lovelace, J. Comput. Phys. 531 (2025) 113923.'},
    ]))
    assert journal_bibliography_coordinates(confirmation) is None


def test_primary_record_can_restore_duplicate_candidate_archive_rows():
    work = _m1(None, 'cited-work', TITLE, AUTHOR, DOI)
    rival = _m1(ALT, 'record-a', 'Convergence Methods for Differentiable Optimization', 'Grace Hopper', None)
    duplicate = dict(rival, s2_id='record-b')
    ref = dict(_pool(rival), ref_authors=['Grace Hopper'])
    official = dict(rival, source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64)
    args = (_entry(), [ref], [work, rival, duplicate], {DOI: [work]})
    assert adjudicate(*args) == (None, 'candidate_archive_metadata_missing_or_conflicting')
    result, _ = adjudicate(*args, official_arxiv={ALT: official})
    assert result['status'] == 'NO_MATCH'
    proof = json.loads(result['evidence'])['candidate_source_links']
    assert proof[0]['archive_record_count'] == 2 and proof[0]['response_sha256'] == 'b' * 64
    conflict = dict(duplicate, doi=DOI)
    result, _ = adjudicate(_entry(), [ref], [work, rival, conflict], {DOI: [work]},
                           official_arxiv={ALT: official})
    assert result is None


def test_null_s2_id_on_work_and_rival_does_not_block_independent_records():
    rival = _m1(ALT, None, 'Quantum Phase Transitions in Ultracold Atomic Gases', 'Grace Hopper', None)
    work = dict(_m1(None, None, TITLE, AUTHOR, DOI), source_url=f'https://api.crossref.org/works/{DOI}',
                response_sha256='e' * 64)
    result, _ = adjudicate(_entry(), [_pool(rival)], [rival], {}, official_dois={DOI: work})
    assert result['status'] == 'NO_MATCH'

    work_title = 'Neural Scaling Laws for Quantum Phase Matter'
    rival_title = 'Quantum Neural Scaling Methods for Spin Systems'
    work_arxiv = _m1('2001.00300', None, work_title, AUTHOR, None)
    rival_arxiv = _m1(ALT, None, rival_title, 'Grace Hopper', None)
    official = {
        '2001.00300': dict(work_arxiv, source_url='https://arxiv.org/abs/2001.00300',
                            response_sha256='c' * 64),
        ALT: dict(rival_arxiv, source_url=f'https://arxiv.org/abs/{ALT}',
                  response_sha256='d' * 64),
    }
    entry = _entry(title=work_title, doi=None, url='https://arxiv.org/abs/2001.00300')
    tx = dict(archive_sha256='a' * 64, versions=[dict(entry, version='v1', root='main.tex')])
    result, route = adjudicate(entry, [_pool(rival_arxiv)], [rival_arxiv], {}, archive_sha='a' * 64,
                               official_arxiv=official, tex_link_confirmation=tx)
    assert result['status'] == 'NO_MATCH' and route == 'official_arxiv_with_citation_title_and_authors'
    links = json.loads(result['evidence'])['candidate_source_links']
    assert 'independent_arxiv' in links[0]

    shared_rival = dict(rival_arxiv, s2_id='shared')
    official_shared = {k: dict(v, s2_id='shared') for k, v in official.items()}
    assert adjudicate(entry, [_pool(shared_rival)], [shared_rival], {}, archive_sha='a' * 64,
                      official_arxiv=official_shared, tex_link_confirmation=tx) == (
        None, 'alternative_in_pool_not_excluded')


def test_nullable_ref_authors_and_authors_none_safe():
    work = _m1(None, 'cited-work', TITLE, AUTHOR, DOI)
    rival = _m1(ALT, 'record-a', 'Executive Summary Only', 'Grace Hopper', None)
    official = dict(rival, title='Convergence Methods for Differentiable Optimization',
                    source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64)
    ref = dict(_pool(rival), ref_authors=None)
    assert _candidate_from_official_pool_identity(ref, official, [rival], work, {}) is None
    assert _publisher_link(dict(work, arxiv_ids=[], authors=None), ref, official) is False
    confirmation = dict(archive_sha256='a' * 64, versions=[
        dict(_entry(), authors=None, bibitems=[{'body': 'A. Lovelace, J. Comput. Phys. 531 (2025) 113922.'}]),
    ])
    assert journal_bibliography_coordinates(confirmation) is None
    assert bibliography_signature(dict(title=TITLE, authors=None)) is None
    assert bibliography_lead_signature(dict(title=TITLE, authors=None, year=2025)) is None
    assert adjudicate(_entry(), [ref], [work, rival, dict(rival, s2_id='record-b')], {DOI: [work]},
                      official_arxiv={ALT: official}) == (
        None, 'candidate_archive_metadata_missing_or_conflicting')


def test_candidate_correction_handles_patched_pool_duplicate_records_and_sha_selection():
    work = _m1(None, 'cited-work', TITLE, AUTHOR, DOI)
    conflated = _m1(ALT, 'conflated-s2', 'Executive Summary Only', AUTHOR, None)
    official = dict(_m1(ALT, None, 'Quantum Phase Transitions in Ultracold Atomic Gases', 'Grace Hopper', None),
                    source_url=f'https://arxiv.org/abs/{ALT}', response_sha256='b' * 64, year=2021)
    patched_pool = dict(_pool(conflated), ref_title=official['title'], ref_authors=official['authors'])
    result, _ = adjudicate(_entry(), [patched_pool], [work, conflated], {DOI: [work]},
                           official_arxiv={ALT: official}, candidate_corrections={ALT: official})
    assert result['status'] == 'NO_MATCH'

    result_dup, _ = adjudicate(_entry(), [_pool(conflated)],
                               [work, conflated, dict(conflated, s2_id='dup')], {DOI: [work]},
                               official_arxiv={ALT: official}, candidate_corrections={ALT: official})
    assert result_dup['status'] == 'NO_MATCH'
    links = json.loads(result_dup['evidence'])['candidate_source_links']
    assert links[0]['archive_record_count'] == 2

    refs = [dict(_pool(conflated), arxiv_id=PID, ref_authors=[AUTHOR], ref_submission_date='2025-01-01')]
    base_row = dict(arxiv_id=PID, ref_arxiv_id=ALT, expected_ref_title=conflated['title'],
                    expected_ref_authors=[AUTHOR], ref_title=official['title'], ref_authors=official['authors'],
                    source_url=official['source_url'])
    selected = _select_reference_corrections([dict(base_row, response_sha256='b' * 64)], {PID}, refs, {ALT: official})
    assert selected[PID][ALT] == official
    assert _select_reference_corrections([dict(base_row, response_sha256='f' * 64)], {PID}, refs, {ALT: official}) == {}
    with pytest.raises(ValueError, match='Candidate correction differs'):
        _select_reference_corrections([dict(base_row, source_response_sha256='f' * 64)], {PID}, refs, {ALT: official})


def test_archive_doi_links_candidate_with_matching_doi_and_author():
    work = _m1(None, 'publisher-s2', TITLE, AUTHOR, DOI)
    candidate = _m1(TARGET, 'preprint-s2', TITLE, 'A. Lovelace', DOI)
    ref = dict(_pool(candidate), ref_authors=['A. Lovelace'])
    result, _ = adjudicate(_entry(), [ref], [work, candidate], {DOI: [work]})
    assert (result['status'], result['groundtruth_arxiv_id']) == ('MATCH', TARGET)
    assert TARGET in json.loads(result['evidence'])['doi_links']
