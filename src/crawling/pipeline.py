"""Sequential orchestration; file owners validate receipts on every resume.

Contracts, validators and checkpoints are project logic using Python's typing,
threading and filesystem APIs. Their attribution map and full citations are in
sections 7 and 10 of docs/milestone1/KE_HOACH_MILESTONE_1.md.
"""

import json
import math
import os
import platform
import queue
import sys
import re
import shutil
import subprocess
import tempfile
import time
import types
import uuid
from concurrent.futures import Future, wait
from copy import deepcopy
from datetime import date, datetime, timezone
from pathlib import Path
from threading import Event, Thread
from typing import get_args, get_origin, get_type_hints, is_typeddict, Literal, Union

import requests

from . import (
    DownloadCallable, HttpPolicy, Manifest,
    PaperRecord, ReferencesCallable, RunResult, Scope, DownloadResult, ReferenceResult,
    DiscoveryResult,
)
from . import references as _refs_mod
from .discover import METADATA_SOURCE, OaiClient
from .download import RETRY_STATUSES, download_version
from .references import BATCH_ROW_LIMIT, collect_references
from .dates import ReferenceDates, prepare_index
from .failures import classify_failure, permanent_tasks
from .metrics import (
    JsonlLog,
    append_jsonl,
    collect_resource_samples,
    summarize_corpus,
    summarize_benchmark,
    _disk_bytes,
    disk_bytes_with_extras,
)

_ID = re.compile(r'(?:\d{4}\.\d{4,5}|[a-zA-Z][a-zA-Z0-9.-]*/\d{7})\Z')


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _typed(value, annotation):
    """Validate JSON primitives against the shared TypedDict schemas."""
    origin, args = get_origin(annotation), get_args(annotation)
    if is_typeddict(annotation):
        fields = get_type_hints(annotation)
        return (isinstance(value, dict) and annotation.__required_keys__ <= value.keys() <= fields.keys()
                and all(_typed(value[k], fields[k]) for k in value))
    if origin in (Union, types.UnionType):
        return any(_typed(value, t) for t in args)
    if origin is Literal:
        return any(type(value) is type(v) and value == v for v in args)
    if origin is list:
        return isinstance(value, list) and all(_typed(v, args[0]) for v in value)
    if origin is dict:
        return isinstance(value, dict) and all(_typed(k, args[0]) and _typed(v, args[1]) for k, v in value.items())
    if annotation is float:
        return type(value) in (float, int) and math.isfinite(value) and value >= 0
    if annotation is int:
        return type(value) is int and value >= 0
    return type(value) is annotation


def _require(value, schema):
    if not _typed(value, schema):
        raise ValueError(f'Invalid {schema.__name__} schema')


def _scope(scope):
    _require(scope, Scope)
    if scope['mode'] == 'ids':
        if not scope['ids'] or scope['start_id'] is not None or scope['end_id'] is not None:
            raise ValueError('Invalid IDs scope')
        for identifier in scope['ids']:
            paper_directory(identifier, Path('.'))
    else:
        a, b = scope['start_id'], scope['end_id']
        if (scope['ids'] or not a or not b or not re.fullmatch(r'\d{4}\.\d{4,5}', a)
                or not re.fullmatch(r'\d{4}\.\d{4,5}', b) or a[:4] != b[:4]
                or len(a) != len(b) or a > b):
            raise ValueError('Invalid range scope')
        paper_directory(a, Path('.'))
        paper_directory(b, Path('.'))


def _assignment_scope(assignment, month_end_ids=None):
    """Convert a teacher row to the existing Scope; never guess month boundaries."""
    month_end_ids = {} if month_end_ids is None else month_end_ids

    def parse_month(value):
        if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}', value):
            raise ValueError('Months must use YYYY-MM.')
        try:
            parsed = date.fromisoformat(value + '-01')
        except ValueError as exc:
            raise ValueError('Invalid assignment month.') from exc
        if parsed.year < 2007 or (parsed.year == 2007 and parsed.month < 4):
            raise ValueError('Monthly numeric IDs require April 2007 or later.')
        return parsed.year * 12 + parsed.month - 1

    def sequence(value, month_index):
        year, offset = divmod(month_index, 12)
        width = 4 if (year, offset + 1) < (2015, 1) else 5
        if type(value) is int:
            number = value
        elif isinstance(value, str) and re.fullmatch(r'\d+', value):
            number = int(value)
        else:
            raise ValueError('ID suffixes must be positive integers.')
        if not 1 <= number < 10 ** width:
            raise ValueError('ID suffix is outside the supported monthly format.')
        return number

    def identifier(month_index, number):
        year, offset = divmod(month_index, 12)
        width = 4 if (year, offset + 1) < (2015, 1) else 5
        return f'{year % 100:02d}{offset + 1:02d}.{number:0{width}d}'

    start_month = parse_month(assignment['start_month'])
    end_month = parse_month(assignment['end_month'])
    start = sequence(assignment['start_id'], start_month)
    end = sequence(assignment['end_id'], end_month)
    if start_month > end_month or (start_month == end_month and start > end):
        raise ValueError('Assignment start must not exceed its end.')
    if start_month == end_month:
        scope = dict(mode='range', ids=[], start_id=identifier(start_month, start),
                     end_id=identifier(end_month, end))
    else:
        ids = []
        for month_index in range(start_month, end_month + 1):
            year, offset = divmod(month_index, 12)
            month_key = f'{year:04d}-{offset + 1:02d}'
            lower = start if month_index == start_month else 1
            if month_index == end_month:
                upper = end
            else:
                if month_key not in month_end_ids:
                    raise ValueError(f'Provide the verified last ID for {month_key} in MONTH_END_IDS; it cannot be guessed.')
                upper = sequence(month_end_ids[month_key], month_index)
            if lower > upper:
                raise ValueError(f'Invalid lower/upper ID for {month_key}.')
            ids.extend(identifier(month_index, number) for number in range(lower, upper + 1))
        scope = dict(mode='ids', ids=ids, start_id=None, end_id=None)
    _scope(scope)
    return scope



def paper_directory(arxiv_id: str, data_root: Path) -> Path:
    if not isinstance(arxiv_id, str) or not _ID.fullmatch(arxiv_id):
        raise ValueError('Invalid base arXiv ID')
    digits = arxiv_id.split('/')[-1] if '/' in arxiv_id else arxiv_id.split('.')[0]
    if not 1 <= int(digits[2:4]) <= 12:
        raise ValueError('Invalid arXiv month')
    root = data_root.resolve()
    target = (root / arxiv_id.replace('.', '-').replace('/', '-')).resolve()
    if not target.is_relative_to(root) or target == root:
        raise ValueError('Paper directory escapes data root')
    return target


def _record(record):
    _require(record, PaperRecord)
    paper_directory(record['arxiv_id'], Path('.'))
    versions, metadata = record['versions'], record['metadata']
    if (not versions or versions != list(range(1, max(versions) + 1))
            or metadata['arxiv_id'] != record['arxiv_id'] or not metadata['title'].strip()
            or not metadata['authors'] or any(not a.strip() for a in metadata['authors'])
            or len(metadata['revised_dates']) != len(versions) - 1):
        raise ValueError('Invalid paper metadata/version history')
    dates = [metadata['submission_date'], *metadata['revised_dates']]
    try:
        if any(date.fromisoformat(d).isoformat() != d for d in dates) or dates != sorted(dates):
            raise ValueError('Invalid dates')
    except (TypeError, ValueError) as exc:
        raise ValueError('Invalid metadata dates') from exc


def initialize_manifest(scope: Scope, *, run_id: str) -> Manifest:
    _scope(scope)
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError('run_id must be nonempty')
    return dict(schema_version='3.0', metadata_source=METADATA_SOURCE, run_id=run_id, scope=deepcopy(scope),
                discovery=None, papers={}, updated_at=_utc())


def _manifest(manifest):
    _require(manifest, Manifest)
    _scope(manifest['scope'])
    if not manifest['run_id'].strip():
        raise ValueError('Empty run_id')
    try:
        if datetime.fromisoformat(manifest['updated_at'].replace('Z', '+00:00')).utcoffset() is None:
            raise ValueError('Naive timestamp')
    except ValueError as exc:
        raise ValueError('Invalid manifest timestamp') from exc
    if manifest['discovery'] is not None:
        _discovery(manifest['discovery'], manifest['scope'])
    for identifier, state in manifest['papers'].items():
        _record(state['record'])
        expected_path = paper_directory(identifier, Path('/')).name + '/metadata.json'
        if (identifier != state['record']['arxiv_id'] or state['metadata_path'] != expected_path
                or set(state['downloads']) != {str(v) for v in state['record']['versions']}):
            raise ValueError('Inconsistent paper state')
        for version, result in state['downloads'].items():
            if result is not None:
                _download(result, identifier, int(version))
        if state['references'] is not None:
            _references(state['references'], identifier)


def _discovery(result, scope):
    _require(result, DiscoveryResult)
    identifiers = [p['arxiv_id'] for p in result['papers']] + [i['arxiv_id'] for i in result['issues']]
    if (result['scope'] != scope or len(set(identifiers)) != len(identifiers)
            or result['requested_count'] != len(identifiers)):
        raise ValueError('Inconsistent discovery scope/count/IDs')
    if scope['mode'] == 'ids':
        expected = set(scope['ids'])
        if set(identifiers) != expected:
            raise ValueError('Discovery omitted requested IDs')
    else:
        a, b = scope['start_id'], scope['end_id']
        expected_count = int(b[5:]) - int(a[5:]) + 1
        if len(identifiers) != expected_count or any(len(i) != len(a) or not a <= i <= b for i in identifiers):
            raise ValueError('Discovery omitted range IDs')
    for record in result['papers']:
        _record(record)
    for issue in result['issues']:
        paper_directory(issue['arxiv_id'], Path('.'))
    if result['status'] == 'success' and (not result['scope_complete'] or result['issues']):
        raise ValueError('Inconsistent discovery success')


def _download(result, identifier, version):
    _require(result, DownloadResult)
    if result['arxiv_id'] != identifier or result['version'] != version:
        raise ValueError('Download identity mismatch')
    before, after = result['source_bytes_before'], result['source_bytes_after']
    if before is not None and after is not None and after > before:
        raise ValueError('Inconsistent source sizes')
    if result['status'] == 'success' and (result['error'] is not None or result['file_count'] == 0):
        raise ValueError('Inconsistent successful source result')
    if result['status'] == 'no_tex' and (result['file_count'] != 0 or result['source_bytes_after'] != 0):
        raise ValueError('Inconsistent verified no_tex result')
    if result['used_cache'] and (result['attempts'] or result['status'] == 'failed'):
        raise ValueError('Invalid download cache result')


def _references(result, identifier):
    _require(result, ReferenceResult)
    if (result['arxiv_id'] != identifier or result['kept_references'] != len(result['references'])
            or not 0 <= result['missing_submission_dates'] <= result['incomplete_references'] <= result['kept_references']):
        raise ValueError('Inconsistent reference counts/identity')
    if result['total_references'] is not None and result['total_references'] < result['kept_references']:
        raise ValueError('Reference total smaller than kept count')
    if (result['pagination_complete'] and result['total_references'] != len(result['all_references'])):
        raise ValueError('Complete reference count differs from stored rows')
    arxiv_keys = {item['arxiv_id'] if '/' in item['arxiv_id'] else item['arxiv_id'].replace('.', '-')
                  for item in result['all_references'] if item['arxiv_id'] is not None}
    if arxiv_keys != set(result['references']):
        raise ValueError('Local references and arXiv matching pool disagree')
    non_arxiv = sum(item['arxiv_id'] is None for item in result['all_references'])
    if result['incomplete_non_arxiv_references'] > non_arxiv:
        raise ValueError('Inconsistent non-arXiv reference completeness')
    if result['used_cache'] and (result['attempts'] or result['status'] != 'success'):
        raise ValueError('Invalid reference cache result')
    if result['status'] == 'success' and (not result['pagination_complete'] or result['incomplete_references']
            or result['error'] is not None):
        raise ValueError('Inconsistent reference success')


def load_manifest(path: Path) -> Manifest:
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        _manifest(value)
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise ValueError('Invalid manifest JSON/schema/invariants') from exc
    return value


def _atomic_json(path, value):
    data = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, prefix='.danh-', delete=False) as stream:
            name = stream.name
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if name and os.path.exists(name):
            os.unlink(name)


def save_manifest(manifest: Manifest, path: Path) -> None:
    _manifest(manifest)
    updated = dict(manifest, updated_at=_utc())
    _atomic_json(path, updated)
    manifest['updated_at'] = updated['updated_at']


def save_paper_metadata(record: PaperRecord, paper_dir: Path) -> None:
    _record(record)
    _atomic_json(paper_dir / 'metadata.json', record['metadata'])


def _cpu_only_environment():
    if os.environ.get('COLAB_TPU_ADDR') or os.environ.get('TPU_NAME'):
        return False
    executable = shutil.which('nvidia-smi')
    if executable:
        try:
            result = subprocess.run([executable, '-L'], capture_output=True, text=True, timeout=5, check=False)
            # Conservatively avoid claiming CPU-only when accelerator detection fails.
            return result.returncode == 0 and not result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            return False
    return True


def run_pipeline(
    scope: Scope, data_root: Path, *, policy: HttpPolicy, resume: bool = True,
    download_fn: DownloadCallable = download_version,
    reference_fn: ReferencesCallable = collect_references,
    checkpoint=None,
    reference_dates_config=None,
    retry_permanent: bool = False,
    s2_batch_size: int = 100,
    references_wait: float = 10.0,
    references_patience: float = 1800.0,
    min_free_bytes: int = 5 * 1024**3,
) -> RunResult:
    """Collect one scope, checkpoint each task and measure the whole run.

    Discovery uses OAI; optional evidenced date cache/Kaggle reduces OAI calls. Sources and S2
    references retain their separate endpoints. Resource sampling starts before
    discovery, so benchmark wall time includes metadata requests and cooldowns.
    See docs/milestone1/KE_HOACH_MILESTONE_1.md for design and citations.
    """
    _scope(scope)
    _require(policy, HttpPolicy)
    if (type(resume) is not bool or type(retry_permanent) is not bool or policy['timeout_seconds'] <= 0 or policy['max_attempts'] < 1
            or not policy['user_agent'].strip()
            or type(s2_batch_size) is not int or not 1 <= s2_batch_size <= 500
            or type(references_wait) not in (int, float) or not math.isfinite(references_wait) or references_wait < 0
            or type(references_patience) not in (int, float) or not math.isfinite(references_patience) or references_patience < 0
            or type(min_free_bytes) is not int or min_free_bytes < 0):
        raise ValueError('Invalid pipeline configuration')
    root = data_root.resolve()
    path = root / 'manifest.json'
    if not resume and root.exists() and any(root.iterdir()):
        raise ValueError('Cold run requires a new empty root')
    manifest = load_manifest(path) if path.exists() else initialize_manifest(scope, run_id=str(uuid.uuid4()))
    if manifest['scope'] != scope:
        raise ValueError('Resume scope differs from manifest')
    if not path.exists() and root.exists() and any(root.iterdir()):
        raise ValueError('Nonempty root has no manifest; choose a new root')
    had_manifest = path.exists()
    saved_tasks = permanent_tasks(manifest) if resume and not retry_permanent else {}
    restored_path = root / 'permanent_tasks.json'
    if resume and not retry_permanent and restored_path.is_file():
        restored = json.loads(restored_path.read_text(encoding='utf-8'))
        if not isinstance(restored, dict):
            raise ValueError('Invalid restored permanent tasks')
        for identifier, tasks in restored.items():
            paper_directory(identifier, root)
            if not isinstance(tasks, dict) or set(tasks) != {'downloads', 'references'} or not isinstance(tasks['downloads'], dict):
                raise ValueError('Invalid restored permanent task schema')
            for version, value in tasks['downloads'].items():
                _download(value, identifier, int(version))
                if value['status'] != 'failed' or classify_failure('source', value['status'], value['error'])[0] != 'permanent':
                    raise ValueError('Restored source task is not permanent')
            if tasks['references'] is not None:
                value = tasks['references']
                _references(value, identifier)
                if value['status'] == 'success' or classify_failure('references', value['status'], value['error'])[0] != 'permanent':
                    raise ValueError('Restored reference task is not permanent')
            current = saved_tasks.setdefault(identifier, deepcopy(tasks))
            current['downloads'] = {**tasks['downloads'], **current['downloads']}
            current['references'] = current['references'] or tasks['references']
    saved_missing = [deepcopy(i) for i in (manifest.get('discovery') or {}).get('issues', [])
                     if resume and not retry_permanent and classify_failure('discovery', i['status'], i['error'])[0] == 'permanent']
    manifest['run_id'] = str(uuid.uuid4())
    for state in manifest['papers'].values():
        state['elapsed_seconds'] = None
        # Old outputs remain on disk, but are not successes of this run until verified.
        state['downloads'] = {str(v): None for v in state['record']['versions']}
        state['references'] = None
    if not (root / 'metrics').resolve().is_relative_to(root):
        raise ValueError('Metrics directory escapes root')
    root.mkdir(parents=True, exist_ok=True)
    request_log = JsonlLog(root / 'manifests' / 'requests.jsonl')
    event_log = JsonlLog(root / 'manifests' / 'http-events.jsonl')
    timings_path = root / 'manifests' / 'timings.jsonl'
    date_config = dict(reference_dates_config or {})
    date_work = Path(date_config['local_dir']) if date_config.get('local_dir') else None
    extra_roots = tuple(Path(p) for p in (date_work, date_config.get('cache_dir'), date_config.get('snapshot')) if p)
    if any(p.resolve() == root or p.resolve().is_relative_to(root) for p in extra_roots):
        raise ValueError('Shared reference-date work/cache must live outside corpus backups.')
    def disk_size():
        return disk_bytes_with_extras(root, extra_roots)
    started = time.perf_counter()
    samples, errors = [], []
    interval = 0.25
    stop = Event()
    worker = Thread(target=collect_resource_samples, args=(os.getpid(), root, stop),
                    kwargs=dict(interval_seconds=interval, samples=samples, errors=errors, extra_roots=extra_roots),
                    name='arxiv-resource-sampler', daemon=True)
    worker.start()
    date_resolver = None
    s2_stop_event = Event()
    s2_queue: queue.SimpleQueue | None = None
    s2_thread: Thread | None = None
    try:
        # Preserve prior terminal decisions even if this resume is interrupted
        # after resetting the per-run manifest but before revisiting those tasks.
        _atomic_json(restored_path, saved_tasks)
        save_manifest(manifest, path)
        # Repeated references across assigned papers reuse this client's cache.
        metadata_client = OaiClient(policy=policy, cache_dir=root / 'metadata_cache', use_cache=resume, telemetry_cb=request_log)
        date_preparation = dict(enabled=bool(date_config), kaggle_enabled=bool(date_config.get('use_kaggle')),
                                measured_extra_roots=[str(p.resolve()) for p in extra_roots])
        if date_config:
            index = snapshot_receipt = None
            if date_config.get('use_kaggle'):
                index, snapshot_receipt, preparation = prepare_index(
                    Path(date_config['index_store']), date_work, policy=policy,
                    snapshot=date_config.get('snapshot'), auto_download=date_config.get('auto_download', False),
                    refresh=date_config.get('refresh', False))
                date_preparation.update(preparation)
            date_resolver = ReferenceDates(metadata_client, index=index, snapshot=snapshot_receipt,
                cache_dir=date_work/'v1-cache' if date_work else date_config.get('cache_dir'),
                cache_store=date_config.get('cache_dir') if date_work else None,
                max_age_days=date_config.get('max_age_days', 365))
        if saved_missing:
            from .sessions import scope_ids
            missing_ids = {i['arxiv_id'] for i in saved_missing}
            remaining = [i for i in scope_ids(scope) if i not in missing_ids]
            discovery = (metadata_client.discover(dict(mode='ids', ids=remaining, start_id=None, end_id=None))
                         if remaining else dict(papers=[], issues=[], elapsed_seconds=0.0, metadata_source=METADATA_SOURCE))
            discovery.update(scope=deepcopy(scope), requested_count=len(scope_ids(scope)),
                             issues=discovery['issues'] + saved_missing)
            discovery['scope_complete'] = not any(i['status'] == 'failed' for i in discovery['issues'])
            discovery['status'] = 'partial' if discovery['papers'] or discovery['scope_complete'] else 'failed'
        else:
            discovery = metadata_client.discover(deepcopy(scope))
        _discovery(discovery, scope)
        manifest['discovery'] = deepcopy(discovery)
        discovered_ids = {record['arxiv_id'] for record in discovery['papers']}
        # A failed fresh discovery must not leave an old paper in this run's
        # discovered denominator. Prior artifacts remain on disk for recovery.
        manifest['papers'] = {i: s for i, s in manifest['papers'].items() if i in discovered_ids}
        save_manifest(manifest, path)
        for issue in discovery['issues']:
            if checkpoint is not None:
                checkpoint.paper_done(manifest,issue['arxiv_id'],samples=samples,errors=errors,
                                      elapsed_seconds=time.perf_counter()-started)

        use_s2_overlap = (reference_fn is collect_references)
        s2_batched: set[str] = set()
        s2_futures: dict[str, Future] = {}
        deferred_refs: dict[str, tuple[Future, dict, Path, float, float]] = {}
        settled_count = 0

        def _s2_batch_worker(jobs: queue.SimpleQueue) -> None:
            while True:
                futures = jobs.get()
                if futures is None:
                    break
                chunk = list(futures)
                if s2_stop_event.is_set():
                    for future in futures.values():
                        if not future.done():
                            future.set_result(([], 0, False, 'Run stopped before S2 fetch.', False))
                    continue
                get_patched = requests.get is not _refs_mod._ORIG_REQUESTS_GET
                post_patched = requests.post is not _refs_mod._ORIG_REQUESTS_POST
                can_batch = (len(chunk) >= 2 or post_patched) and not (get_patched and not post_patched)
                if not can_batch:
                    for identifier, future in futures.items():
                        if s2_stop_event.is_set():
                            future.set_result(([], 0, False, 'Run stopped before S2 fetch.', False))
                            continue
                        try:
                            future.set_result(
                                _refs_mod._fetch_s2_paginated(identifier, policy=policy, telemetry_cb=request_log)
                            )
                        except Exception as exc:
                            future.set_result(([], 0, False, f'Semantic Scholar request failed ({type(exc).__name__}).', False))
                    continue

                batch_started = time.monotonic()
                waited_throttle = 0.0
                throttle_pause = 60.0
                total_batch_attempts = 0
                while True:
                    if s2_stop_event.is_set():
                        for future in futures.values():
                            if not future.done():
                                future.set_result(([], total_batch_attempts, False, 'Run stopped before S2 fetch.', False))
                        break
                    try:
                        ready, batch_attempts = _refs_mod._request_s2_batch(
                            chunk, policy=policy, telemetry_cb=request_log,
                        )
                        total_batch_attempts += batch_attempts
                    except Exception as exc:
                        total_batch_attempts += getattr(exc, '_attempts', 1)
                        status_code = (
                            exc.response.status_code
                            if isinstance(exc, requests.HTTPError) and exc.response is not None
                            else None
                        )
                        throttled = status_code in RETRY_STATUSES
                        too_long = 'Retry-After >' in str(exc)
                        if (throttled and not too_long and policy['max_attempts'] > 1
                                and max(time.monotonic() - batch_started, waited_throttle) + throttle_pause <= references_patience
                                and not s2_stop_event.is_set()):
                            waited_throttle += throttle_pause
                            end_wait = time.monotonic() + throttle_pause
                            remaining_sleep = throttle_pause
                            while remaining_sleep > 0 and not s2_stop_event.is_set():
                                step = min(1.0, remaining_sleep)
                                time.sleep(step)
                                remaining_sleep -= step
                                if time.monotonic() >= end_wait:
                                    break
                            continue
                        if throttled:
                            err_msg = f"Semantic Scholar HTTP {status_code}."
                            for future in futures.values():
                                future.set_result(([], total_batch_attempts, False, err_msg, False))
                        else:
                            for identifier, future in futures.items():
                                if s2_stop_event.is_set():
                                    future.set_result(([], total_batch_attempts, False, 'Run stopped before S2 fetch.', False))
                                    continue
                                try:
                                    future.set_result(
                                        _refs_mod._fetch_s2_paginated(identifier, policy=policy, telemetry_cb=request_log)
                                    )
                                except Exception as sub_exc:
                                    future.set_result(([], total_batch_attempts, False, f'Semantic Scholar request failed ({type(sub_exc).__name__}).', False))
                        break

                    for identifier, future in futures.items():
                        rows = ready.get(identifier)
                        if rows is None:
                            future.set_result(([], total_batch_attempts, False, 'Semantic Scholar HTTP 404.', True))
                        elif len(rows) >= BATCH_ROW_LIMIT:
                            try:
                                pages, sub_attempts, comp, sub_err, sub_nf = _refs_mod._fetch_s2_paginated(
                                    identifier, policy=policy, telemetry_cb=request_log,
                                )
                                future.set_result((pages, total_batch_attempts + sub_attempts, comp, sub_err, sub_nf))
                            except Exception as sub_exc:
                                future.set_result(([], total_batch_attempts, False, f'Semantic Scholar request failed ({type(sub_exc).__name__}).', False))
                        else:
                            future.set_result((rows, total_batch_attempts, True, None, False))
                    break

        def _needs_s2_fetch(identifier: str) -> bool:
            if identifier in s2_batched:
                return False
            if saved_tasks.get(identifier, {}).get('references'):
                return False
            if resume and _refs_mod._cached_result(identifier, paper_directory(identifier, root)) is not None:
                return False
            return True

        def _prefetch_references(ids: list[str], upcoming: list[str]) -> None:
            nonlocal s2_queue, s2_thread
            if not use_s2_overlap:
                return
            ahead = upcoming[:max(1, s2_batch_size // 2)]
            if not any(_needs_s2_fetch(i) for i in ids) and not any(_needs_s2_fetch(i) for i in ahead):
                return
            limit = max(s2_batch_size, len(ids))
            window: list[str] = []
            for identifier in [*ids, *[i for i in upcoming[:4 * limit] if i not in ids]]:
                if _needs_s2_fetch(identifier):
                    window.append(identifier)
                    if len(window) >= limit:
                        break
            for start_idx in range(0, len(window), s2_batch_size):
                chunk = window[start_idx:start_idx + s2_batch_size]
                futures = {i: Future() for i in chunk}
                if s2_queue is None:
                    s2_queue = queue.SimpleQueue()
                    s2_thread = Thread(target=_s2_batch_worker, args=(s2_queue,), name='s2-batch', daemon=True)
                    s2_thread.start()
                s2_queue.put(futures)
                s2_futures.update(futures)
                s2_batched.update(chunk)

        def _commit_s2_result(
            identifier: str, state: dict, directory: Path,
            paper_started: float, task_started: float, fetched: tuple,
        ) -> None:
            nonlocal settled_count
            pages, attempts, pagination_complete, error, not_found = fetched
            date_lookup = date_resolver if date_resolver is not None else metadata_client.submission_dates
            refs = _refs_mod._build_and_commit_references(
                identifier, directory, date_lookup,
                pages=pages, attempts=attempts, pagination_complete=pagination_complete,
                error=error, not_found=not_found, started=task_started,
            )
            _references(refs, identifier)
            state['references'] = deepcopy(refs)
            state['elapsed_seconds'] = time.perf_counter() - paper_started
            save_manifest(manifest, path)
            settled_count += 1
            if date_resolver and settled_count % getattr(checkpoint, 'every', 40) == 0:
                date_resolver.flush()
            if checkpoint is not None:
                checkpoint.paper_done(manifest, identifier, samples=samples, errors=errors,
                                      elapsed_seconds=time.perf_counter() - started)

        def _settle_references(timeout: float = 0.0, *, check_stop_range: bool = False) -> bool:
            if not deferred_refs:
                return bool(check_stop_range and (root / 'STOP_RANGE').exists())
            deadline = time.monotonic() + max(0.0, timeout)
            for def_id, (fut, def_state, def_dir, def_paper_started, def_task_started) in list(deferred_refs.items()):
                while not fut.done():
                    if check_stop_range and (root / 'STOP_RANGE').exists():
                        return True
                    remaining_wait = deadline - time.monotonic()
                    if remaining_wait <= 0:
                        break
                    step = min(1.0, remaining_wait) if check_stop_range else remaining_wait
                    wait([fut], timeout=step)
                if not fut.done():
                    continue
                del deferred_refs[def_id]
                _commit_s2_result(def_id, def_state, def_dir, def_paper_started, def_task_started, fut.result())
            return bool(check_stop_range and (root / 'STOP_RANGE').exists())

        discovered_papers = discovery['papers']
        stopped = False
        stop_reason: str | None = None
        for paper_position, record in enumerate(discovered_papers):
            if (root / 'STOP_RANGE').exists():
                stopped, stop_reason = True, 'stop_range'
                break
            if min_free_bytes > 0 and shutil.disk_usage(root).free < min_free_bytes:
                stopped, stop_reason = True, 'disk_space'
                break
            _settle_references(0.0)
            identifier = record['arxiv_id']
            upcoming_ids = [r['arxiv_id'] for r in discovered_papers[paper_position + 1:]]
            _prefetch_references([identifier], upcoming_ids)
            directory = paper_directory(identifier, root)
            state = dict(record=deepcopy(record), metadata_path=(directory / 'metadata.json').relative_to(root).as_posix(),
                         downloads={str(v): None for v in record['versions']}, references=None, elapsed_seconds=None)
            manifest['papers'][identifier] = state
            paper_started = time.perf_counter()
            paper_started_iso = _utc()
            save_paper_metadata(record, directory)
            save_manifest(manifest, path)
            for version in record['versions']:
                version_dir = directory / 'sources' / f'v{version}'
                if not version_dir.resolve().is_relative_to(root):
                    raise ValueError('Source directory escapes root')
                task_started = time.perf_counter()
                try:
                    previous = saved_tasks.get(identifier, {}).get('downloads', {}).get(str(version))
                    if previous:
                        result = dict(deepcopy(previous), attempts=0, elapsed_seconds=0.0, used_cache=False)
                    elif download_fn is download_version:
                        result = download_fn(
                            identifier, version, version_dir, policy=policy, use_cache=resume,
                            telemetry_cb=request_log, event_cb=event_log,
                        )
                    else:
                        result = download_fn(identifier, version, version_dir, policy=policy, use_cache=resume)
                except (ValueError, NotImplementedError):
                    raise
                except Exception as exc:
                    result = dict(arxiv_id=identifier, version=version, status='failed', source_bytes_before=None,
                                  source_bytes_after=None, archive_bytes=None, file_count=None, elapsed_seconds=time.perf_counter() - task_started,
                                  attempts=0, used_cache=False, error=f'Download dependency raised {type(exc).__name__}')
                _download(result, identifier, version)
                state['downloads'][str(version)] = deepcopy(result)
                state['elapsed_seconds'] = time.perf_counter() - paper_started
                save_manifest(manifest, path)
            task_started = time.perf_counter()
            task_started_mono = time.monotonic()
            ref_wait_seconds = 0.0
            previous = saved_tasks.get(identifier, {}).get('references')
            if previous:
                refs = dict(deepcopy(previous), attempts=0, elapsed_seconds=0.0, used_cache=False)
                _references(refs, identifier)
                state['references'] = deepcopy(refs)
                state['elapsed_seconds'] = time.perf_counter() - paper_started
                save_manifest(manifest, path)
                settled_count += 1
                if date_resolver and settled_count % getattr(checkpoint, 'every', 40) == 0:
                    date_resolver.flush()
                if checkpoint is not None:
                    checkpoint.paper_done(manifest, identifier, samples=samples, errors=errors,
                                          elapsed_seconds=time.perf_counter() - started)
            elif use_s2_overlap and resume and (cached_refs := _refs_mod._cached_result(identifier, directory)) is not None:
                cached_refs['elapsed_seconds'] = time.perf_counter() - task_started
                _references(cached_refs, identifier)
                state['references'] = deepcopy(cached_refs)
                state['elapsed_seconds'] = time.perf_counter() - paper_started
                save_manifest(manifest, path)
                settled_count += 1
                if date_resolver and settled_count % getattr(checkpoint, 'every', 40) == 0:
                    date_resolver.flush()
                if checkpoint is not None:
                    checkpoint.paper_done(manifest, identifier, samples=samples, errors=errors,
                                          elapsed_seconds=time.perf_counter() - started)
            elif not use_s2_overlap:
                try:
                    date_lookup = date_resolver if date_resolver is not None else metadata_client.submission_dates
                    refs = reference_fn(identifier, directory, date_lookup, policy=policy, use_cache=resume)
                except (ValueError, NotImplementedError):
                    raise
                except Exception as exc:
                    refs = dict(arxiv_id=identifier, metadata_source=METADATA_SOURCE, status='failed', references={}, all_references=[], total_references=None, kept_references=0,
                                missing_submission_dates=0, incomplete_references=0, incomplete_non_arxiv_references=0, pagination_complete=False,
                                retrieved_at=_utc(), elapsed_seconds=time.perf_counter() - task_started, attempts=0, used_cache=False,
                                error=f'Reference dependency raised {type(exc).__name__}')
                _references(refs, identifier)
                state['references'] = deepcopy(refs)
                state['elapsed_seconds'] = time.perf_counter() - paper_started
                save_manifest(manifest, path)
                settled_count += 1
                if date_resolver and settled_count % getattr(checkpoint, 'every', 40) == 0:
                    date_resolver.flush()
                if checkpoint is not None:
                    checkpoint.paper_done(manifest, identifier, samples=samples, errors=errors,
                                          elapsed_seconds=time.perf_counter() - started)
            else:
                future = s2_futures.pop(identifier, None)
                if future is None:
                    fetched = _refs_mod._fetch_s2_paginated(identifier, policy=policy, telemetry_cb=request_log)
                    _commit_s2_result(identifier, state, directory, paper_started, task_started_mono, fetched)
                else:
                    if not future.done() and not deferred_refs:
                        wait_start = time.perf_counter()
                        wait([future], timeout=references_wait)
                        ref_wait_seconds = time.perf_counter() - wait_start
                    if future.done():
                        _commit_s2_result(identifier, state, directory, paper_started, task_started_mono, future.result())
                    else:
                        deferred_refs[identifier] = (future, state, directory, paper_started, task_started_mono)
            append_jsonl(timings_path, {
                "arxiv_id": identifier,
                "started_at": paper_started_iso,
                "discovery_seconds": round(discovery['elapsed_seconds'], 3) if paper_position == 0 else 0.0,
                "references_wait_seconds": round(ref_wait_seconds, 3),
                "seconds": round(time.perf_counter() - paper_started, 3),
            })

        if stopped:
            s2_stop_event.set()
            _settle_references(0.0)
        else:
            if _settle_references(references_patience, check_stop_range=True):
                stopped, stop_reason = True, 'stop_range'
                s2_stop_event.set()

        for def_id, (fut, def_state, def_dir, def_paper_started, def_task_started) in list(deferred_refs.items()):
            del deferred_refs[def_id]
            if fut.done():
                _commit_s2_result(def_id, def_state, def_dir, def_paper_started, def_task_started, fut.result())
            elif checkpoint is not None:
                checkpoint.paper_done(manifest, def_id, samples=samples, errors=errors,
                                      elapsed_seconds=time.perf_counter() - started)

        unvisited_added = False
        for record in discovered_papers:
            identifier = record['arxiv_id']
            if identifier not in manifest['papers']:
                directory = paper_directory(identifier, root)
                manifest['papers'][identifier] = dict(
                    record=deepcopy(record),
                    metadata_path=(directory / 'metadata.json').relative_to(root).as_posix(),
                    downloads={str(v): None for v in record['versions']},
                    references=None,
                    elapsed_seconds=None,
                )
                unvisited_added = True
        if unvisited_added:
            save_manifest(manifest, path)

        if date_resolver:
            date_resolver.flush()
        summary = summarize_corpus(manifest)
        complete = (not stopped and discovery['status'] == 'success' and discovery['scope_complete'] and not discovery['issues']
                    and not any(summary[k] for k in ('versions_failed', 'versions_pending', 'reference_jobs_partial',
                                                     'reference_jobs_failed', 'reference_jobs_not_found', 'reference_jobs_pending')))
        progressed = summary['versions_success'] + summary['versions_no_tex'] + summary['reference_jobs_success']
        operational_failure = summary['versions_failed'] + summary['reference_jobs_failed']
        status = 'success' if complete else ('failed' if not progressed and (operational_failure or discovery['status'] == 'failed' or stop_reason == 'disk_space') else 'partial')
        cache_results = [d for s in manifest['papers'].values() for d in [*s['downloads'].values(), s['references']] if d]
        cache_mode = 'mixed' if any(d['used_cache'] for d in cache_results) and any(not d['used_cache'] for d in cache_results) else ('resume' if had_manifest or any(d['used_cache'] for d in cache_results) else 'cold')
        if date_preparation.get('reused_index') or (date_resolver and date_resolver.counts['persistent_hits']):
            cache_mode = 'mixed'
        cpu_only = _cpu_only_environment()
        benchmark = summarize_benchmark(samples, wall_seconds=time.perf_counter() - started, final_disk_bytes=disk_size(),
                                        environment=f'{platform.system()} {platform.machine()}; Python {platform.python_version()}; ' + ('Colab' if 'COLAB_RELEASE_TAG' in os.environ or 'google.colab' in sys.modules else 'local development'),
                                        cpu_only=cpu_only, cache_mode=cache_mode, sampling_interval_seconds=interval)
        output = dict(status=status, run_id=manifest['run_id'], manifest_path='manifest.json', metrics_path='metrics/run_summary.json',
                      summary=summary, benchmark=benchmark, metadata_stats=metadata_client.stats(),
                      stopped=stopped, stop_reason=stop_reason)
        _atomic_json(root / 'metrics' / 'run_summary.json', output)
        _atomic_json(root / 'metrics' / 'reference_date_stats.json', dict(date_preparation,
                     lookups=date_resolver.counts if date_resolver else {},
                     discovery_source=METADATA_SOURCE, preparation_included_in_benchmark=True))
    finally:
        try:
            s2_stop_event.set()
            if s2_queue is not None:
                s2_queue.put(None)
            if s2_thread is not None:
                s2_thread.join(timeout=2.0)
            if checkpoint is not None:
                checkpoint.close()  # Flush last group and measure upload wait/RSS.
        finally:
            request_log.close()
            event_log.close()
            if date_resolver is not None:
                date_resolver.close()
            stop.set()
            worker.join()
            _atomic_json(root / 'metrics' / 'resource_errors.json', errors)
            _atomic_json(root / 'metrics' / 'resource_samples.json', samples)
    # Fold the final sample into the result after the worker has joined. The
    # initial summary was persisted with the sampler still running. Wall time
    # includes that write and worker shutdown; final rewrite is bookkeeping.
    benchmark.update(summarize_benchmark(samples, wall_seconds=time.perf_counter() - started,
        final_disk_bytes=disk_size(), environment=benchmark['environment'], cpu_only=cpu_only,
        cache_mode=cache_mode, sampling_interval_seconds=interval))
    for _ in range(8):
        _atomic_json(root / 'metrics' / 'run_summary.json', output)
        size = disk_size()
        if size == benchmark['final_disk_bytes']:
            break
        benchmark['final_disk_bytes'] = size
    else:
        raise OSError('Run summary disk footprint did not stabilize')
    if checkpoint is not None:
        checkpoint.finalize(output,manifest)
    return output
