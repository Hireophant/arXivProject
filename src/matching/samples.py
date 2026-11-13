"""Build portable team inputs, with synthetic and actual M2 data kept apart.

Usage: python -m src.matching.samples --output data/milestone3/team-inputs-v1
Add --m2-tables PATH and --manual-template PATH to include actual BibTeX records.
No matcher/cleaner/feature implementation is substituted by these fixtures.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
from pathlib import Path

from .contracts import FEATURE_COLUMNS, normalize_arxiv_id
from .inputs import write_exchange_pack


def make_development_cases() -> dict:
    """Independent stage examples, not predictions or labels of real publications."""
    def entry(publication, key, title='Alpha Beta', authors=None):
        return dict(arxiv_id=publication, citation_key=key, entry_type='article',
                    title=title, authors=['A. Nguyen'] if authors is None else authors,
                    year=2020, doi=None, journal=None, url=None)

    entries = [
        entry('2606.10001', 'shared'),
        entry('2606.10001', 'no_match', 'Textbook Example'),
        entry('2606.10001', 'pending', 'Unresolved Example'),
        entry('2606.10001', 'missing_title', None),
        entry('2606.10001', 'missing_authors', 'Alpha Beta', []),
        entry('2606.10001', 'part_ii', 'Alpha Beta Part II'),
        entry('2606.10001', 'id_conflict'),
        entry('2606.10002', 'shared'),
        entry('2606.10003', 'shared'),
        entry('2606.10004', 'shared'),
        entry('2606.10005', 'shared'),
    ]
    entries[3]['year'] = 2049  # Deliberately suspicious, must never be guessed away.
    entries[6]['url'] = 'https://arxiv.org/abs/2101.00027v2'
    entries[6]['journal'] = 'arXiv:2201.00001'
    references = [dict(arxiv_id='2606.10001', ref_arxiv_id=identifier,
                       ref_title=title, ref_authors=authors,
                       ref_submission_date=None, ref_s2_id=None)
                  for identifier, title, authors in (
                      ('2101.00027', 'Alpha Beta', ['An Nguyen']),
                      ('2201.00001', 'Alpha Beta Part I', ['B. Le']),
                      ('hep-th/9901001', None, None))]
    for publication in ('2606.10004', '2606.10005'):
        references.append(dict(references[0], arxiv_id=publication))
    # These fields are written by hand to exercise interfaces; no actual cleaner runs.
    clean_entries = []
    for row in entries:
        cleaned = dict(row, title_clean=(row['title'] or '').lower(),
                       author_keys=['nguyen a'] if row['authors'] else [],
                       authors_incomplete=False, cited_arxiv_ids=[],
                       title_missing=not bool(row['title']), authors_missing=not bool(row['authors']))
        if row['citation_key'] == 'id_conflict':
            cleaned['cited_arxiv_ids'] = ['2101.00027', '2201.00001']
        clean_entries.append(cleaned)
    clean_references = [dict(row, title_clean=(row['ref_title'] or '').lower(),
                             author_keys=keys, authors_incomplete=False,
                             title_missing=not bool(row['ref_title']),
                             authors_missing=not bool(row['ref_authors']))
                        for row, keys in zip(references, (['nguyen a'], ['le b'], [], ['nguyen a'], ['nguyen a']))]
    labels = []
    for row in entries:
        key, publication = row['citation_key'], row['arxiv_id']
        status = ('MATCH' if key == 'shared' and publication in ('2606.10001', '2606.10004', '2606.10005') else
                  'NO_MATCH' if publication == '2606.10002' or key == 'no_match' else 'PENDING')
        labels.append(dict(arxiv_id=publication, citation_key=key, status=status,
                           groundtruth_arxiv_id='2101.00027' if status == 'MATCH' else None,
                           label_source='manual', annotator='SYNTHETIC_FIXTURE',
                           reviewer=None, evidence='Synthetic interface example; not real ground truth.',
                           rule_version=None))
    # F2 is a standalone synthetic feature matrix, not golden output of F1.
    vectors = [(1., 1., 0., 0, 0, 1., 1.), (0.5, 0., 0., 0, 0, 0.2, 0.),
               (0., 0., 0., 1, 1, 0., 0.)]
    features, scores, training = [], [], []
    for row in entries:
        candidates = [r for r in references if r['arxiv_id'] == row['arxiv_id']]
        for index, reference in enumerate(candidates):
            pair = dict(arxiv_id=row['arxiv_id'], citation_key=row['citation_key'],
                        ref_arxiv_id=reference['ref_arxiv_id'])
            feature = {**pair, **dict(zip(FEATURE_COLUMNS, vectors[index]))}
            features.append(feature)
            scores.append({**pair, 'score': [0.8, 0.9, 0.1][index]})
            if row['arxiv_id'] == '2606.10001' and row['citation_key'] in ('shared', 'no_match'):
                training.append({**feature, 'label': int(row['citation_key'] == 'shared' and index == 0)})
    tables = dict(bibtex=entries, references=references, clean_entries=clean_entries,
                  clean_references=clean_references, labels=labels, features=features,
                  training=training, scores=scores)
    return copy.deepcopy(dict(tables=tables,
                              partition_by_id={'2606.10001': 'train', '2606.10002': 'test',
                                               '2606.10004': 'valid', '2606.10005': 'test'},
                              readiness={'2606.10001': 'READY', '2606.10002': 'READY_EMPTY',
                                         '2606.10003': 'MISSING_M1', '2606.10004': 'READY',
                                         '2606.10005': 'READY'}))


def prepare_team_inputs(destination: Path, *, real_entries: list[dict] | None = None,
                        provenance: dict | None = None,
                        manual_keys: set[tuple[str, str]] | None = None,
                        manual_owners: dict[tuple[str, str], str] | None = None,
                        publications: list[dict] | None = None) -> Path:
    """Build once; records for real data are normalized, never cleaned/labeled."""
    import tempfile
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.m3-team-', dir=destination.parent) as tmp:
        staging = Path(tmp)/'team'
        staging.mkdir()
        cases = make_development_cases()
        common = ('bibtex', 'references', 'labels')
        stages = {'F0_raw': common,
                  'F1_clean': common+('clean_entries', 'clean_references'),
                  'F2_model': common+('features', 'training', 'scores')}
        for stage, tables in stages.items():
            metadata = {'stage': stage, 'warning': 'NOT real training data or model results',
                        'feature_values': 'F2 is standalone; not expected output from F1'}
            if stage == 'F2_model':
                metadata['partition_by_id'] = cases['partition_by_id']
            write_exchange_pack(staging/stage, {name: cases['tables'][name] for name in tables},
                                readiness=cases['readiness'], synthetic=True,
                                provenance={'kind': 'synthetic-interface-examples'},
                                metadata=metadata)
        if real_entries is not None:
            rows, mapping = [], {}
            for original in real_entries:
                row = copy.deepcopy(original)
                identifier = normalize_arxiv_id(row['arxiv_id'])
                mapping.setdefault(identifier, set()).add(row['arxiv_id'])
                row['arxiv_id'] = identifier
                rows.append(row)
            available = {(r['arxiv_id'], r['citation_key']) for r in rows}
            if manual_keys is not None and not manual_keys <= available:
                raise ValueError('Manual selection contains entries outside actual M2 registry')
            if manual_owners is not None and not manual_owners.keys() <= available:
                raise ValueError('Manual owners contain entries outside actual M2 registry')
            labels = [dict(arxiv_id=r['arxiv_id'], citation_key=r['citation_key'], status='PENDING',
                           groundtruth_arxiv_id=None, label_source='manual',
                           annotator=(manual_owners or {}).get((r['arxiv_id'], r['citation_key']), 'UNASSIGNED'),
                           reviewer=None, evidence='MISSING_M1; not yet reviewed', rule_version=None)
                      for r in rows if manual_keys is None or (r['arxiv_id'], r['citation_key']) in manual_keys]
            issues = [dict(arxiv_id=r['arxiv_id'], citation_key=r['citation_key'], field='year',
                           raw_value=r['year'], issue_code='SUSPICIOUS_YEAR_REVIEW_REQUIRED')
                      for r in rows if r['year'] is not None and not 1500 <= r['year'] <= 2027]
            write_exchange_pack(staging/'real_m2', dict(bibtex=rows, references=[], labels=labels),
                                readiness={identifier: 'MISSING_M1' for identifier in sorted(mapping)},
                                synthetic=False, provenance=provenance or {},
                                metadata={'usage': 'cleaning_only_until_M1_added',
                                          'source_id_mapping': {k: sorted(v) for k, v in mapping.items()},
                                          'quality_issues': issues,
                                          'scope': 'publications with at least one exported BibTeX row; not whole corpus',
                                          'screening_year_bounds': [1500, 2027]})
            annotations = staging/'annotations'
            annotations.mkdir()
            names = {'Danh': 'danh', 'Khánh': 'khanh', 'Nguyên': 'nguyen', 'Khang': 'khang',
                     'UNASSIGNED': 'unassigned'}
            for owner in sorted({r['annotator'] for r in labels}):
                if owner not in names:
                    raise ValueError(f'Unknown manual owner: {owner!r}')
                with (annotations/f'{names[owner]}.csv').open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(labels[0]))
                    writer.writeheader()
                    writer.writerows(r for r in labels if r['annotator'] == owner)
            if publications is not None:
                selections = staging/'selections'
                selections.mkdir()
                fields = ['arxiv_id', 'pool', 'partition', 'annotator', 'reviewer', 'status']
                review = {'Danh': 'Khánh', 'Khánh': 'Nguyên', 'Nguyên': 'Khang', 'Khang': 'Danh'}
                selected_ids = set()
                with (selections/'publications.csv').open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=fields)
                    writer.writeheader()
                    for source in publications:
                        identifier = normalize_arxiv_id(source['arxiv_id'])
                        if identifier not in mapping or identifier in selected_ids:
                            raise ValueError('Selection publication missing or duplicate')
                        if source['pool'] not in ('manual', 'automatic') or source['partition'] not in ('train', 'valid', 'test'):
                            raise ValueError('Invalid selection pool/partition')
                        selected_ids.add(identifier)
                        owner = source.get('owner', 'UNASSIGNED')
                        writer.writerow(dict(arxiv_id=identifier, pool=source['pool'],
                                             partition=source['partition'], annotator=owner,
                                             reviewer=review.get(owner, ''), status='provisional'))
                with (selections/'manual_entries.csv').open('w', encoding='utf-8-sig', newline='') as stream:
                    writer = csv.DictWriter(stream, fieldnames=['arxiv_id', 'citation_key'])
                    writer.writeheader()
                    writer.writerows({k: r[k] for k in ('arxiv_id', 'citation_key')} for r in labels)
        (staging/'README.md').write_text(
            '# M3 team inputs\n\n'
            'F0_raw: Khanh / raw records and label-status examples.\n\n'
            'F1_clean: Nguyen / hand-written clean records; no cleaner dependency.\n\n'
            'F2_model: Khang / standalone synthetic feature matrix, labels and example scores.\n'
            'F2 values are NOT expected feature outputs from F1. No actual model has run.\n\n'
            'real_m2 (if present): actual BibTeX, canonical publication IDs, PENDING labels.\n'
            'All real M1 statuses are MISSING_M1; matching/train readiness is not claimed.\n'
            'Use iter_publications(..., allow_missing_m1=True) for cleaning ONLY.\n\n'
            'Read/validate packs with src.matching.inputs. Do not edit immutable packs; rebuild a new version.\n',
            encoding='utf-8')
        staging.rename(destination)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--m2-tables', type=Path)
    parser.add_argument('--manual-template', type=Path)
    parser.add_argument('--publications', type=Path)
    args = parser.parse_args()
    entries, provenance, manual_keys, manual_owners, publications = None, None, None, None, None
    if args.m2_tables:
        import pyarrow.parquet as pq
        entries, files = [], []
        for path in sorted((args.m2_tables/'bibtex').glob('*.parquet')):
            entries.extend(pq.read_table(path).to_pylist())
            files.append(dict(path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        if not files:
            parser.error('No BibTeX Parquet shards found')
        provenance = {'kind': 'actual-m2-export', 'bibtex_shards': files}
    if args.manual_template:
        if entries is None:
            parser.error('--manual-template requires --m2-tables')
        with args.manual_template.open(encoding='utf-8-sig', newline='') as stream:
            manual_owners = {(normalize_arxiv_id(r['arxiv_id']), r['citation_key']): r['owner']
                             for r in csv.DictReader(stream)}
            manual_keys = set(manual_owners)
    if args.publications:
        if entries is None:
            parser.error('--publications requires --m2-tables')
        with args.publications.open(encoding='utf-8-sig', newline='') as stream:
            publications = list(csv.DictReader(stream))
    output = prepare_team_inputs(args.output, real_entries=entries, provenance=provenance,
                                 manual_keys=manual_keys, manual_owners=manual_owners,
                                 publications=publications)
    print(output.resolve())


if __name__ == '__main__':
    main()
