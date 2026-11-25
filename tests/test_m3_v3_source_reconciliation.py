"""M1 identity and M2 source evidence used to reconcile v3 train labels."""
import json

import pytest

from scripts.reconcile_m3_v3_m1 import _record, adjudicate, bibliography_signature
from scripts.recover_m3_v3_m2_bibtex import _recover
from scripts.run_m3_export_v3 import _correct_references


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
                 ref_title=TITLE, ref_authors=[AUTHOR], source_url=f'https://arxiv.org/abs/{TARGET}')
    assert _correct_references([ref], [patch]) == {
        (PID, TARGET): dict(ref, ref_title=TITLE, ref_authors=[AUTHOR]),
    }
    with pytest.raises(ValueError, match='does not match'):
        _correct_references([ref], [dict(patch, expected_ref_title='Wrong original title')])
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
