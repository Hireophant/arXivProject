"""Selection, splitting, quota enforcement and anti-leakage validation for M3."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import tempfile
from typing import Any

from .contracts import CONTRACT_VERSION, EntryRow, LabelRow, normalize_arxiv_id


def _selection_hash(publications: list[dict], manual_entries: list[dict] | None = None) -> str:
    payload = {
        'publications': sorted(publications, key=lambda p: p['arxiv_id']),
        'manual_entries': sorted(manual_entries or [], key=lambda e: (e['arxiv_id'], e['citation_key'])),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def validate_selection(
    publications: list[dict],
    labels: Sequence[LabelRow],
    corpus_count: int,
    *,
    allow_pilot: bool = False,
    min_manual_pubs: int = 20,
    min_manual_entries_per_pub: int = 20,
    min_total_manual_entries: int = 400,
    entries: Sequence[EntryRow] | None = None,
    registry: Sequence[str] | dict[str, Any] | set[str] | None = None,
) -> None:
    """Validate selection quotas, partition balance, label completeness and anti-leakage.

    Enforces:
    - All selected publications exist in registry.
    - Canonical publication IDs and version anti-leakage.
    - Disjoint manual and automatic pools.
    - Locked status in production mode.
    - Quotas:
      * Manual: >= 20 publications, each >= 20 finalized unique entries, total >= 400.
      * Automatic: >= max(8, ceil(0.10 * (corpus_count - M))), 100% entries labeled, 0 PENDING.
      * Partitions: exactly 4 manual + 4 automatic in valid, 4 manual + 4 automatic in test; rest train.
      * Entry counting by unique citation keys, not raw rows (duplicate rows rejected).
      * Label source consistency: manual pool must have manual/review source; automatic must have automatic/rule/heuristic.
    """
    if not isinstance(publications, list) or not publications:
        raise ValueError('publications must be a nonempty list of dicts')
    if corpus_count <= 0:
        raise ValueError(f'corpus_count must be positive, got {corpus_count}')

    reg_set = set(registry.keys()) if isinstance(registry, dict) else set(registry) if registry is not None else None

    req_fields = {'arxiv_id', 'pool', 'partition', 'annotator', 'reviewer', 'status'}
    seen_ids = set()
    base_id_partitions = {}

    manual_pubs: list[dict] = []
    auto_pubs: list[dict] = []

    for idx, pub in enumerate(publications):
        where = f'publications[{idx}]'
        if not isinstance(pub, dict) or not req_fields.issubset(pub.keys()):
            raise ValueError(f'{where}: must contain fields {sorted(req_fields)}')

        raw_id = pub['arxiv_id']
        canon_id = normalize_arxiv_id(raw_id)
        if canon_id != raw_id:
            raise ValueError(f'{where}: arxiv_id {raw_id!r} is not canonical (expected {canon_id!r})')
        if canon_id in seen_ids:
            raise ValueError(f'{where}: duplicate publication ID {canon_id!r}')
        seen_ids.add(canon_id)

        # Check against input registry
        if reg_set is not None and canon_id not in reg_set:
            raise ValueError(f'{where}: publication {canon_id!r} is not in input registry')

        pool = pub['pool']
        if pool not in ('manual', 'automatic'):
            raise ValueError(f'{where}: pool must be manual or automatic, got {pool!r}')

        partition = pub['partition']
        if partition not in ('train', 'valid', 'test'):
            raise ValueError(f'{where}: partition must be train, valid, or test, got {partition!r}')

        status = pub['status']
        if status not in ('provisional', 'locked'):
            raise ValueError(f'{where}: status must be provisional or locked, got {status!r}')

        if not allow_pilot and status != 'locked':
            raise ValueError(
                f'{where}: production mode requires locked status, got {status!r} for {canon_id!r}'
            )

        # Version leakage prevention: strip version if any (e.g. 2101.00027v2 or hep-th/9901001v1)
        base_id = canon_id.split('v')[0]
        if base_id in base_id_partitions and base_id_partitions[base_id] != partition:
            raise ValueError(
                f'{where}: publication version leakage: base paper {base_id} '
                f'has versions in both {base_id_partitions[base_id]} and {partition}'
            )
        base_id_partitions[base_id] = partition

        if pool == 'manual':
            manual_pubs.append(pub)
        else:
            auto_pubs.append(pub)

    # Disjoint check: intersection between manual and automatic
    manual_id_set = {p['arxiv_id'] for p in manual_pubs}
    auto_id_set = {p['arxiv_id'] for p in auto_pubs}
    overlap = manual_id_set & auto_id_set
    if overlap:
        raise ValueError(f'Manual and automatic pools intersect: {overlap}')

    m_count = len(manual_pubs)
    a_count = len(auto_pubs)

    if not allow_pilot:
        if m_count < min_manual_pubs:
            raise ValueError(
                f'Manual publications count {m_count} is less than required {min_manual_pubs}'
            )
        required_auto = max(8, math.ceil(0.10 * (corpus_count - m_count)))
        if a_count < required_auto:
            raise ValueError(
                f'Automatic publications count {a_count} is less than required {required_auto} '
                f'for corpus_count={corpus_count} and manual={m_count}'
            )

        valid_manual = [p for p in manual_pubs if p['partition'] == 'valid']
        valid_auto = [p for p in auto_pubs if p['partition'] == 'valid']
        test_manual = [p for p in manual_pubs if p['partition'] == 'test']
        test_auto = [p for p in auto_pubs if p['partition'] == 'test']
        train_manual = [p for p in manual_pubs if p['partition'] == 'train']
        train_auto = [p for p in auto_pubs if p['partition'] == 'train']

        if len(valid_manual) != 4 or len(valid_auto) != 4:
            raise ValueError(
                f'Validation set must have exactly 4 manual and 4 automatic publications; '
                f'got {len(valid_manual)} manual, {len(valid_auto)} automatic'
            )
        if len(test_manual) != 4 or len(test_auto) != 4:
            raise ValueError(
                f'Test set must have exactly 4 manual and 4 automatic publications; '
                f'got {len(test_manual)} manual, {len(test_auto)} automatic'
            )
        if not train_manual or not train_auto:
            raise ValueError('Training set must have both manual and automatic publications')
    else:
        # Pilot mode: ensure basic partitions have representations
        for name in ('train', 'valid', 'test'):
            part_pubs = [p for p in publications if p['partition'] == name]
            if not part_pubs:
                raise ValueError(f'Pilot selection missing partition {name}')

    # Labels checking
    labels_by_pub = defaultdict(list)
    seen_label_keys = set()
    for l_idx, label in enumerate(labels):
        pid = label.get('arxiv_id')
        ckey = label.get('citation_key')
        if pid not in seen_ids:
            raise ValueError(f'labels[{l_idx}]: label publication {pid!r} is outside selection')

        # Check for duplicate label rows for the exact same entry
        pair_key = (pid, ckey)
        if pair_key in seen_label_keys:
            raise ValueError(f'labels[{l_idx}]: duplicate label entry for key {pair_key}')
        seen_label_keys.add(pair_key)

        # Check label_source matches pool
        lsource = label.get('label_source')
        if pid in manual_id_set:
            if lsource not in ('manual', 'review'):
                raise ValueError(
                    f'labels[{l_idx}]: manual publication {pid} has non-manual label_source {lsource!r}'
                )
        elif pid in auto_id_set:
            if lsource not in ('automatic', 'rule', 'heuristic'):
                raise ValueError(
                    f'labels[{l_idx}]: automatic publication {pid} has non-automatic label_source {lsource!r}'
                )

        labels_by_pub[pid].append(label)

    # Check manual publications labels (counted by unique finalized citation keys)
    total_manual_finalized = 0
    for pub in manual_pubs:
        pid = pub['arxiv_id']
        pub_labels = labels_by_pub[pid]
        finalized_keys = {r['citation_key'] for r in pub_labels if r['status'] in ('MATCH', 'NO_MATCH')}
        finalized_count = len(finalized_keys)
        total_manual_finalized += finalized_count
        if not allow_pilot and finalized_count < min_manual_entries_per_pub:
            raise ValueError(
                f'Manual publication {pid} has only {finalized_count} unique finalized labeled entries; '
                f'minimum required is {min_manual_entries_per_pub}'
            )

    if not allow_pilot and total_manual_finalized < min_total_manual_entries:
        raise ValueError(
            f'Total manual finalized entries {total_manual_finalized} is less than required {min_total_manual_entries}'
        )

    # Check automatic publications labels: 100% completed, NO PENDING in production
    for pub in auto_pubs:
        pid = pub['arxiv_id']
        pub_labels = labels_by_pub[pid]
        if not pub_labels and not allow_pilot:
            raise ValueError(f'Automatic publication {pid} has no labels')
        for label in pub_labels:
            if label['status'] == 'PENDING' and not allow_pilot:
                raise ValueError(
                    f'Automatic publication {pid} contains PENDING entry {label["citation_key"]!r}; '
                    f'automatic publications must have complete finalized labels'
                )

    if entries is not None:
        entries_by_pub = defaultdict(list)
        for e in entries:
            entries_by_pub[e['arxiv_id']].append(e)
        for pub in auto_pubs:
            pid = pub['arxiv_id']
            expected_keys = {e['citation_key'] for e in entries_by_pub[pid]}
            labeled_keys = {l['citation_key'] for l in labels_by_pub[pid]}
            missing_keys = expected_keys - labeled_keys
            if missing_keys:
                raise ValueError(
                    f'Automatic publication {pid} has {len(missing_keys)} unlabeled BibTeX entries: {sorted(missing_keys)[:5]}'
                )


def create_selection(
    manual_pubs: Sequence[str],
    auto_pubs: Sequence[str],
    partitions: dict[str, str],
    *,
    annotators: dict[str, str] | None = None,
    reviewers: dict[str, str] | None = None,
    status: str = 'locked',
) -> list[dict]:
    """Create a structured publications selection table from IDs and partition mappings."""
    annotators = annotators or {}
    reviewers = reviewers or {}
    selection = []

    for pid in manual_pubs:
        canon = normalize_arxiv_id(pid)
        selection.append({
            'arxiv_id': canon,
            'pool': 'manual',
            'partition': partitions.get(canon, 'train'),
            'annotator': annotators.get(canon, 'manual_annotator'),
            'reviewer': reviewers.get(canon, 'reviewer'),
            'status': status,
        })

    for pid in auto_pubs:
        canon = normalize_arxiv_id(pid)
        selection.append({
            'arxiv_id': canon,
            'pool': 'automatic',
            'partition': partitions.get(canon, 'train'),
            'annotator': annotators.get(canon, 'automatic_matcher'),
            'reviewer': reviewers.get(canon, None),
            'status': status,
        })

    return sorted(selection, key=lambda row: row['arxiv_id'])


def save_selection(
    selection_dir: Path,
    publications: list[dict],
    manual_entries: list[dict] | None = None,
    *,
    metadata: dict | None = None,
) -> Path:
    """Save publications.csv, manual_entries.csv and selection_manifest.json atomically."""
    selection_dir = Path(selection_dir)
    selection_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix='.m3-selection-', dir=selection_dir.parent) as tmp:
        staging = Path(tmp) / 'selection'
        staging.mkdir(parents=True)

        pub_path = staging / 'publications.csv'
        with pub_path.open('w', encoding='utf-8', newline='') as f:
            fieldnames = ['arxiv_id', 'pool', 'partition', 'annotator', 'reviewer', 'status']
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in sorted(publications, key=lambda r: r['arxiv_id']):
                writer.writerow({k: row.get(k, '') if row.get(k) is not None else '' for k in fieldnames})

        entries_path = staging / 'manual_entries.csv'
        with entries_path.open('w', encoding='utf-8', newline='') as f:
            fieldnames = ['arxiv_id', 'citation_key']
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in sorted(manual_entries or [], key=lambda r: (r['arxiv_id'], r['citation_key'])):
                writer.writerow({'arxiv_id': row['arxiv_id'], 'citation_key': row['citation_key']})

        manifest = {
            'contract_version': CONTRACT_VERSION,
            'selection_hash': _selection_hash(publications, manual_entries),
            'created_at': datetime.now(timezone.utc).isoformat(),
            'publication_count': len(publications),
            'manual_count': sum(1 for p in publications if p['pool'] == 'manual'),
            'automatic_count': sum(1 for p in publications if p['pool'] == 'automatic'),
            'partitions': dict(Counter(p['partition'] for p in publications)),
            'metadata': metadata or {},
        }
        (staging / 'selection_manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
        )

        for name in ('publications.csv', 'manual_entries.csv', 'selection_manifest.json'):
            target = selection_dir / name
            if target.exists():
                target.unlink()
            (staging / name).replace(target)

    return selection_dir


def load_selection(selection_dir: Path) -> tuple[list[dict], list[dict]]:
    """Load publications.csv and manual_entries.csv from selection directory with integrity verification."""
    selection_dir = Path(selection_dir)
    pub_path = selection_dir / 'publications.csv'
    if not pub_path.is_file():
        raise FileNotFoundError(f'Missing publications.csv in {selection_dir}')

    publications = []
    with pub_path.open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        for row in reader:
            for k in ('reviewer',):
                if row.get(k) == '':
                    row[k] = None
            row['arxiv_id'] = normalize_arxiv_id(row['arxiv_id'])
            publications.append(row)

    manual_entries = []
    entries_path = selection_dir / 'manual_entries.csv'
    if entries_path.is_file():
        with entries_path.open('r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                row['arxiv_id'] = normalize_arxiv_id(row['arxiv_id'])
                manual_entries.append(row)

    manifest_path = selection_dir / 'selection_manifest.json'
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text('utf-8'))
        except Exception as exc:
            raise ValueError(f'Corrupted selection manifest in {selection_dir}: {exc}') from exc

        expected_hash = manifest.get('selection_hash')
        actual_hash = _selection_hash(publications, manual_entries)
        if expected_hash and expected_hash != actual_hash:
            raise ValueError(
                f'Selection hash mismatch in {selection_dir}: '
                f'manifest recorded {expected_hash}, but CSV content computed {actual_hash}. '
                'publications.csv or manual_entries.csv has been modified!'
            )
        expected_count = manifest.get('publication_count')
        if expected_count is not None and expected_count != len(publications):
            raise ValueError(
                f'Selection publication count mismatch in {selection_dir}: '
                f'manifest recorded {expected_count}, but publications.csv has {len(publications)}'
            )

    return publications, manual_entries


def load_label_file(path: Path) -> list[LabelRow]:
    """Load labels from either .csv or .jsonl, validating schema and canonical IDs."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f'Label file not found: {path}')
    if path.suffix == '.csv':
        from .inputs import read_annotation_csv
        return read_annotation_csv(path)
    rows = [json.loads(line) for line in path.read_text('utf-8').splitlines() if line.strip()]
    from .contracts import validate_records
    validate_records('labels', rows)
    return rows


def create_manual_annotation_template(
    selection: Sequence[dict],
    entries: Sequence[EntryRow],
    template_path: Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Export blind PENDING manual annotation template for publications assigned to manual pool.

    Preserves existing template if overwrite=False.
    """
    template_path = Path(template_path)
    if template_path.exists() and not overwrite:
        return template_path

    manual_pubs = {normalize_arxiv_id(p['arxiv_id']) for p in selection if p.get('pool') == 'manual'}
    template_rows = []
    seen_keys = set()
    for e in entries:
        pid = normalize_arxiv_id(e['arxiv_id'])
        if pid in manual_pubs:
            key = (pid, e['citation_key'])
            if key in seen_keys:
                continue
            seen_keys.add(key)
            template_rows.append({
                'arxiv_id': pid,
                'citation_key': e['citation_key'],
                'status': 'PENDING',
                'groundtruth_arxiv_id': None,
                'label_source': 'manual',
                'annotator': 'PENDING_HUMAN_REVIEWER',
                'reviewer': None,
                'evidence': 'PENDING: awaiting manual human annotation and review',
                'rule_version': None,
            })

    template_path.parent.mkdir(parents=True, exist_ok=True)
    if template_path.suffix == '.csv':
        from .contracts import TABLE_SPECS
        with template_path.open('w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=TABLE_SPECS['labels'])
            writer.writeheader()
            for r in template_rows:
                writer.writerow({k: '' if r[k] is None else r[k] for k in TABLE_SPECS['labels']})
    else:
        template_path.write_text(
            ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in template_rows),
            encoding='utf-8'
        )
    return template_path


def compose_labels(
    selection: Sequence[dict],
    auto_labels: Sequence[LabelRow],
    manual_labels: Sequence[LabelRow] | None = None,
    *,
    entries: Sequence[EntryRow] | None = None,
) -> list[LabelRow]:
    """Compose labels respecting strict publication pool boundaries:

    - Manual publications use manual_labels (label_source in 'manual', 'review').
    - Automatic publications use auto_labels (label_source in 'automatic', 'rule', 'heuristic').
    - Disallows cross-pool label leakage or silent overwrites.
    """
    from .contracts import validate_records
    manual_pubs = {normalize_arxiv_id(p['arxiv_id']) for p in selection if p.get('pool') == 'manual'}
    auto_pubs = {normalize_arxiv_id(p['arxiv_id']) for p in selection if p.get('pool') == 'automatic'}

    combined = []
    seen_keys = set()

    # 1. Process automatic labels
    for row in auto_labels:
        pid = normalize_arxiv_id(row['arxiv_id'])
        if pid in manual_pubs:
            raise ValueError(f'Cross-pool conflict: automatic label provided for manual pool publication {pid}')
        if pid not in auto_pubs:
            continue
        if row.get('label_source') not in ('automatic', 'rule', 'heuristic'):
            raise ValueError(f"Invalid label_source {row.get('label_source')!r} for automatic publication {pid}")
        key = (pid, row['citation_key'])
        if key in seen_keys:
            raise ValueError(f'Duplicate label key in automatic labels: {key}')
        seen_keys.add(key)
        combined.append(row)

    # 2. Process manual labels if provided
    if manual_labels:
        for row in manual_labels:
            pid = normalize_arxiv_id(row['arxiv_id'])
            if pid in auto_pubs:
                raise ValueError(f'Cross-pool conflict: manual label provided for automatic pool publication {pid}')
            if pid not in manual_pubs:
                continue
            if row.get('label_source') not in ('manual', 'review'):
                raise ValueError(f"Invalid label_source {row.get('label_source')!r} for manual publication {pid}")
            key = (pid, row['citation_key'])
            if key in seen_keys:
                raise ValueError(f'Duplicate label key in manual labels: {key}')
            seen_keys.add(key)
            combined.append(row)
    elif manual_pubs and entries is not None:
        # Generate PENDING placeholders for unannotated manual publications
        for e in entries:
            pid = normalize_arxiv_id(e['arxiv_id'])
            if pid in manual_pubs:
                key = (pid, e['citation_key'])
                if key not in seen_keys:
                    seen_keys.add(key)
                    combined.append({
                        'arxiv_id': pid,
                        'citation_key': e['citation_key'],
                        'status': 'PENDING',
                        'groundtruth_arxiv_id': None,
                        'label_source': 'manual',
                        'annotator': 'PENDING_HUMAN_REVIEWER',
                        'reviewer': None,
                        'evidence': 'PENDING: awaiting manual human annotation and review',
                        'rule_version': None,
                    })

    validate_records('labels', combined)
    return sorted(combined, key=lambda r: (r['arxiv_id'], r['citation_key']))
