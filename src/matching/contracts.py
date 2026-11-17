"""Shared M3 record contracts. No cleaning, feature or model implementation."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Any, Literal, TypedDict
from urllib.parse import urlparse

CONTRACT_VERSION = 'm3-contract-1.0'
FEATURE_COLUMNS = ('title_jaccard', 'author_jaccard', 'arxiv_id_signal',
                   'title_missing', 'authors_missing', 'title_char_3gram', 'author_coverage')
M1Status = Literal['READY', 'READY_EMPTY', 'MISSING_M1']


class EntryRow(TypedDict):
    arxiv_id: str
    citation_key: str
    entry_type: str | None
    title: str | None
    authors: list[str] | None
    year: int | None
    doi: str | None
    journal: str | None
    url: str | None


class ReferenceRow(TypedDict):
    arxiv_id: str
    ref_arxiv_id: str
    ref_title: str | None
    ref_authors: list[str] | None
    ref_submission_date: str | None
    ref_s2_id: str | None


class CleanEntry(EntryRow):
    title_clean: str
    author_keys: list[str]
    authors_incomplete: bool
    cited_arxiv_ids: list[str]
    title_missing: bool
    authors_missing: bool


class CleanReference(ReferenceRow):
    title_clean: str
    author_keys: list[str]
    authors_incomplete: bool
    title_missing: bool
    authors_missing: bool


class LabelRow(TypedDict):
    arxiv_id: str
    citation_key: str
    status: Literal['MATCH', 'NO_MATCH', 'PENDING']
    groundtruth_arxiv_id: str | None
    label_source: Literal['manual', 'automatic']
    annotator: str
    reviewer: str | None
    evidence: str
    rule_version: str | None


class FeatureRow(TypedDict):
    arxiv_id: str
    citation_key: str
    ref_arxiv_id: str
    title_jaccard: float
    author_jaccard: float
    arxiv_id_signal: float
    title_missing: int
    authors_missing: int
    title_char_3gram: float
    author_coverage: float


class TrainingRow(FeatureRow):
    label: int


class ScoreRow(TypedDict):
    arxiv_id: str
    citation_key: str
    ref_arxiv_id: str
    score: float


class PredictionRow(TypedDict):
    arxiv_id: str
    citation_key: str
    partition: Literal['train', 'valid', 'test']
    groundtruth_arxiv_id: str | None
    cand_1: str | None
    cand_2: str | None
    cand_3: str | None
    cand_4: str | None
    cand_5: str | None


class PublicationInput(TypedDict):
    arxiv_id: str
    entries: list[EntryRow]
    references: list[ReferenceRow]
    m1_status: M1Status


@dataclass(frozen=True)
class MatcherConfig:
    # Required: Q1-Q3 must be confirmed; no hidden production policy defaults.
    rule_version: str
    title_threshold: float
    year_policy: str
    no_match_policy: str


@dataclass(frozen=True)
class ModelConfig:
    kind: str = 'logistic_regression'
    feature_columns: tuple[str, ...] = FEATURE_COLUMNS
    random_state: int = 42
    class_weight: str | None = None
    parameters: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RunConfig:
    matcher: MatcherConfig
    model: ModelConfig = field(default_factory=ModelConfig)
    contract_version: str = CONTRACT_VERSION
    random_state: int = 42
    allow_pilot: bool | None = None


@dataclass
class ModelBundle:
    estimator: Any
    feature_columns: tuple[str, ...]
    config: ModelConfig
    contract_version: str = CONTRACT_VERSION


def normalize_arxiv_id(value: str) -> str:
    """Normalize an identifier, never an arbitrary DOI or citation key."""
    if not isinstance(value, str):
        raise ValueError('arxiv_id must be a string')
    identifier = value.strip()
    if identifier.startswith(('http://', 'https://')):
        url = urlparse(identifier)
        if url.hostname not in ('arxiv.org', 'www.arxiv.org', 'export.arxiv.org'):
            raise ValueError(f'Invalid arXiv host: {value!r}')
        match = re.fullmatch(r'/(?:abs|pdf)/(.+)', url.path)
        if not match:
            raise ValueError(f'Invalid arXiv path: {value!r}')
        identifier = match.group(1)
        if identifier.endswith('.pdf'):
            identifier = identifier[:-4]
    identifier = re.sub(r'^arxiv:\s*', '', identifier, flags=re.I)
    identifier = re.sub(r'v[1-9]\d*$', '', identifier)
    if re.fullmatch(r'\d{4}-\d{4,5}', identifier):
        identifier = identifier.replace('-', '.')
    if not re.fullmatch(r'(?:\d{4}\.\d{4,5}|[a-z][a-z0-9.-]*/\d{7})', identifier):
        raise ValueError(f'Invalid arxiv_id: {value!r}')
    return identifier


# kind, nullable; lists are one-level strings. Order is the storage column order.
_ENTRY = dict(arxiv_id=('str', False), citation_key=('str', False),
              entry_type=('str', True), title=('str', True), authors=('strings', True),
              year=('int64', True), doi=('str', True), journal=('str', True), url=('str', True))
_REFERENCE = dict(arxiv_id=('str', False), ref_arxiv_id=('str', False),
                  ref_title=('str', True), ref_authors=('strings', True),
                  ref_submission_date=('str', True), ref_s2_id=('str', True))
_CLEAN = dict(title_clean=('str', False), author_keys=('strings', False),
              authors_incomplete=('bool', False), title_missing=('bool', False),
              authors_missing=('bool', False))
_PAIR = dict(arxiv_id=('str', False), citation_key=('str', False), ref_arxiv_id=('str', False))
_FEATURES = {**_PAIR, **{key: ('int8' if key.endswith('_missing') else 'float64', False)
                        for key in FEATURE_COLUMNS}}
TABLE_SPECS = {
    'bibtex': _ENTRY,
    'references': _REFERENCE,
    'papers': dict(arxiv_id=('str', False), title=('str', True), authors=('strings', True),
                   submission_date=('str', True), revised_dates=('strings', True), venue=('str', True)),
    'elements': dict(element_id=('str', False), arxiv_id=('str', False),
                     kind=('str', True), content=('str', True)),
    'hierarchy': dict(arxiv_id=('str', False), version=('int64', True),
                      element_id=('str', False), parent_id=('str', False)),
    'clean_entries': {**_ENTRY, **_CLEAN, 'cited_arxiv_ids': ('strings', False)},
    'clean_references': {**_REFERENCE, **_CLEAN},
    'labels': dict(arxiv_id=('str', False), citation_key=('str', False), status=('str', False),
                   groundtruth_arxiv_id=('str', True), label_source=('str', False),
                   annotator=('str', False), reviewer=('str', True), evidence=('str', False),
                   rule_version=('str', True)),
    'features': _FEATURES,
    'training': {**_FEATURES, 'label': ('int8', False)},
    'scores': {**_PAIR, 'score': ('float64', False)},
    'predictions': dict(arxiv_id=('str', False), citation_key=('str', False),
                        partition=('str', False), groundtruth_arxiv_id=('str', True),
                        **{f'cand_{i}': ('str', True) for i in range(1, 6)}),
}
_KEYS = {
    'papers': ('arxiv_id',), 'references': ('arxiv_id', 'ref_arxiv_id'),
    'elements': ('element_id',), 'hierarchy': ('arxiv_id', 'version', 'element_id', 'parent_id'),
    'clean_references': ('arxiv_id', 'ref_arxiv_id'),
    **{table: ('arxiv_id', 'citation_key', 'ref_arxiv_id')
       for table in ('features', 'training', 'scores')},
}


def validate_records(table: str, rows: list[dict]) -> None:
    """Validate exact columns/types/ranges/keys; cross-table checks are in inputs."""
    if table not in TABLE_SPECS:
        raise ValueError(f'Unknown table: {table}')
    spec, seen = TABLE_SPECS[table], set()
    for index, row in enumerate(rows):
        where = f'{table}[{index}]'
        if not isinstance(row, dict) or row.keys() != spec.keys():
            raise ValueError(f'{where}: columns must be {list(spec)}')
        for column, (kind, nullable) in spec.items():
            value = row[column]
            if value is None and nullable:
                continue
            valid = (isinstance(value, str) if kind == 'str' else
                     isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value)
                     if kind == 'strings' else type(value) is bool if kind == 'bool' else
                     type(value) is int if kind in ('int64', 'int8') else
                     type(value) in (int, float))
            if not valid:
                raise ValueError(f'{where}.{column}: expected {kind}, nullable={nullable}')
            if kind == 'float64' and not math.isfinite(value):
                raise ValueError(f'{where}.{column}: expected finite value')
            if column in ('arxiv_id', 'ref_arxiv_id', 'groundtruth_arxiv_id') or column.startswith('cand_'):
                if normalize_arxiv_id(value) != value:
                    raise ValueError(f'{where}.{column}: expected canonical arxiv_id')
            if column in ('citation_key', 'element_id') and not value.strip():
                raise ValueError(f'{where}.{column}: empty key')
        key = tuple(row[k] for k in _KEYS.get(table, ('arxiv_id', 'citation_key')))
        if key in seen:
            raise ValueError(f'{where}: duplicate key {key}')
        seen.add(key)
        if table in ('features', 'training'):
            for column in FEATURE_COLUMNS:
                value = row[column]
                valid = value in (-1, 0, 1) if column == 'arxiv_id_signal' else (
                    value in (0, 1) if column.endswith('_missing') else 0 <= value <= 1)
                if not valid:
                    raise ValueError(f'{where}.{column}: invalid range')
        if table == 'training' and row['label'] not in (0, 1):
            raise ValueError(f'{where}: label must be 0/1')
        if table == 'labels':
            if row['status'] not in ('MATCH', 'NO_MATCH', 'PENDING') or row['label_source'] not in ('manual', 'automatic'):
                raise ValueError(f'{where}: invalid label status/source')
            if (row['status'] == 'MATCH') != (row['groundtruth_arxiv_id'] is not None):
                raise ValueError(f'{where}: groundtruth inconsistent with status')
        if table == 'predictions':
            if row['partition'] not in ('train', 'valid', 'test'):
                raise ValueError(f'{where}: invalid partition')
            candidates = [row[f'cand_{i}'] for i in range(1, 6)]
            nonnull = [c for c in candidates if c is not None]
            if len(set(nonnull)) != len(nonnull) or candidates != nonnull+[None]*(5-len(nonnull)):
                raise ValueError(f'{where}: duplicate candidates or gaps in ranking')
        if table == 'clean_entries':
            ids = row['cited_arxiv_ids']
            if ids != sorted(set(ids)) or any(normalize_arxiv_id(v) != v for v in ids):
                raise ValueError(f'{where}: cited_arxiv_ids must be canonical sorted unique')


def parquet_schema(table: str):
    """Explicit flat schemas; PyArrow is optional until Parquet I/O is requested."""
    import pyarrow as pa
    kinds = {'str': pa.string(), 'strings': pa.list_(pa.string()), 'bool': pa.bool_(),
             'int64': pa.int64(), 'int8': pa.int8(), 'float64': pa.float64()}
    return pa.schema([pa.field(name, kinds[kind], nullable=nullable)
                      for name, (kind, nullable) in TABLE_SPECS[table].items()])
