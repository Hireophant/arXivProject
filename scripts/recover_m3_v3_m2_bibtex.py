"""Recover missing citation fields from the hash-pinned M1 TeX sources."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
import json
from pathlib import Path, PurePosixPath
import re
import shutil
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pyarrow.parquet as pq

from scripts.prepare_m3_train_rule_review import write_json
from scripts.reconcile_m3_v3_m1 import _archive_path, _authors, _doi, _title
from scripts.review_m3_v3_train import _read_jsonl
from src.m2 import bib, gather, normalize
from src.m2.run_m2 import _entry_to_dict
from src.matching.cleaning import _cited_ids
from src.matching.inputs import compute_content_sha256


def _recover(entry, versions):
    fields = ('title', 'authors', 'doi')
    normalizers = {'title': _title, 'authors': lambda a: tuple(sorted(_authors(a))), 'doi': _doi}
    recovered = {}
    for name in fields:
        normalize_value = normalizers[name]
        seen = {normalize_value(row[name]) for row in versions if normalize_value(row[name])}
        if len(seen) > 1:
            return {}, 'conflicting_versions'
        known = normalize_value(entry[name])
        if seen and known and known not in seen:
            if name != 'authors' or not set(known).intersection(next(iter(seen))):
                return {}, 'source_conflicts_with_locked_entry'
        if not entry[name] and seen:
            recovered[name] = next(row[name] for row in versions if normalize_value(row[name]))
    return recovered, 'recovered' if recovered else 'no_new_field'


def _source_entries(zip_file, member_names, pid, keys, target, *, capture_bibitems=False):
    prefix = f"{pid.replace('.', '-')}/sources/"
    versions = {}
    for member in member_names:
        if not member.startswith(prefix):
            continue
        parts = PurePosixPath(member.removeprefix(prefix)).parts
        if len(parts) < 2 or not re.fullmatch(r'v[1-9]\d*', parts[0]) or '\\' in member or '..' in parts:
            continue
        destination = target.joinpath(*parts)
        if not destination.resolve().is_relative_to(target.resolve()):
            raise ValueError(f'Unsafe source path {member!r}')
        destination.parent.mkdir(parents=True, exist_ok=True)
        with zip_file.open(member) as source, destination.open('wb') as output:
            shutil.copyfileobj(source, output)
        versions[parts[0]] = target / parts[0]

    flattened = {}
    for version, folder in sorted(versions.items()):
        result = gather.flatten(folder)
        if result.root is not None and result.text.strip():
            flattened[version] = (folder, result)
    if not flattened:
        return None
    cited = keys | {key for _, result in flattened.values() for key in normalize.cite_keys(result.text)}
    by_key = defaultdict(list)
    for version, (path, result) in flattened.items():
        items = defaultdict(list)
        if capture_bibitems:
            for key, label, body in bib.iter_bibitems(result.text):
                if key in keys:
                    items[key].append(dict(label=label, body=body))
        for extracted in bib.extract(path, result.text, extra_citation_keys=cited):
            if extracted.citation_key in keys:
                row = _entry_to_dict(extracted, pid)
                if capture_bibitems:
                    row['bibitems'] = items[extracted.citation_key]
                by_key[extracted.citation_key].append(dict(row, version=version, root=str(result.root)))
    return by_key


def _confirm(entry, versions):
    title = _title(entry['title'])
    authors = _authors(entry['authors'])
    if len(title.split()) < 4 or not authors:
        return False
    return bool(versions) and all(_title(row['title']) == title
                                   and authors == _authors(row['authors'])
                                   and (_doi(row['doi']) == _doi(entry['doi']) or not entry['doi'])
                                   for row in versions)


def run(package, accounts, queue, output, *, confirm_existing=False, capture_identifiers=False,
        capture_bibitems=False):
    if output.exists():
        raise FileExistsError(output)
    accounts = _archive_path(accounts)
    pending = _read_jsonl(queue)
    keys_by_pub = defaultdict(set)
    for key, row in pending.items():
        incomplete = not row['title'] or not row['authors']
        if capture_bibitems:
            include = True
        elif capture_identifiers:
            include = len(_cited_ids(row)) == 1
        else:
            include = (confirm_existing and not incomplete) or (not confirm_existing and incomplete)
        if include:
            keys_by_pub[key[0]].add(key[1])
    inventory_path = package / 'common_inventory.csv'
    with inventory_path.open(encoding='utf-8-sig', newline='') as stream:
        inventory = {row['arxiv_id']: row for row in csv.DictReader(stream) if row['arxiv_id'] in keys_by_pub}
    by_pub = defaultdict(list)
    for row in pq.read_table(package / 'data/bibtex', filters=[('arxiv_id', 'in', sorted(keys_by_pub))]).to_pylist():
        by_pub[row['arxiv_id']].append(row)

    counts = Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as directory, ExitStack() as stack:
        stage = Path(directory) / 'recovery'
        (stage / 'overlays').mkdir(parents=True)
        archives = {}
        with (stage / 'source_recovery.jsonl').open('w', encoding='utf-8', newline='\n') as evidence:
            for pid, keys in sorted(keys_by_pub.items()):
                item = inventory[pid]
                group = item['owner'], item['account'], item['m1_snapshot_id']
                if group not in archives:
                    root = accounts / group[0] / group[1] / 'archives' / group[2]
                    verified = [path for path in root.glob('*.zip')
                                if compute_content_sha256(path) == item['m1_sha256']]
                    if len(verified) != 1:
                        raise ValueError(f'Cannot uniquely verify TeX archive for {group!r}')
                    archive = stack.enter_context(ZipFile(verified[0]))
                    archive_members = defaultdict(list)
                    for member in archive.namelist():
                        if '/sources/' in member and not member.endswith('/'):
                            archive_members[member.split('/', 1)[0]].append(member)
                    archives[group] = archive, archive_members
                archive, members = archives[group]
                rows = by_pub[pid]
                if {row['citation_key'] for row in rows}.intersection(keys) != keys:
                    raise ValueError(f'Missing locked citation in {pid}')
                with TemporaryDirectory() as tex:
                    source = _source_entries(archive, members[pid.replace('.', '-')], pid, keys, Path(tex),
                                             capture_bibitems=capture_bibitems)
                recovered_rows = 0
                updated = []
                for row in rows:
                    key = row['citation_key']
                    if key in keys:
                        versions = source.get(key, []) if source is not None else []
                        if capture_bibitems:
                            fields = {}
                            has_bibitem = any(version['bibitems'] for version in versions)
                            reason = 'captured_bibitem' if has_bibitem else 'bibitem_unavailable'
                        elif capture_identifiers:
                            fields = {}
                            ids = _cited_ids(pending[(pid, key)])
                            confirmed = versions and all(_cited_ids(version) == ids for version in versions)
                            reason = 'identifier_confirmed' if confirmed else 'identifier_unconfirmed'
                        elif confirm_existing:
                            fields = {}
                            reason = 'source_confirmed' if _confirm(row, versions) else 'confirmation_unavailable'
                        else:
                            fields, reason = _recover(row, versions) if versions else ({}, 'source_key_unavailable')
                        counts[reason] += 1
                        evidence.write(json.dumps(dict(arxiv_id=pid, citation_key=key, reason=reason,
                                                       archive_sha256=item['m1_sha256'], versions=versions,
                                                       fields=fields), ensure_ascii=False) + '\n')
                        if fields:
                            row = dict(row, **fields)
                            recovered_rows += 1
                    updated.append(row)
                if recovered_rows:
                    target = stage / 'overlays' / pid
                    target.mkdir()
                    with (target / 'bibtex.jsonl').open('w', encoding='utf-8', newline='\n') as stream:
                        stream.writelines(json.dumps(row, ensure_ascii=False) + '\n' for row in updated)
        write_json(stage / 'manifest.json', dict(status='REVIEW_REQUIRED', scope='automatic train', counts=counts,
                   source_queue_sha256=compute_content_sha256(queue),
                   files_sha256={p.relative_to(stage).as_posix(): compute_content_sha256(p)
                                 for p in stage.rglob('*') if p.is_file()}))
        stage.rename(output)
    print(dict(counts), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('package', 'accounts', 'queue', 'output'):
        parser.add_argument(name, type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--confirm-existing', action='store_true')
    modes.add_argument('--capture-identifiers', action='store_true')
    modes.add_argument('--capture-bibitems', action='store_true')
    args = parser.parse_args()
    run(args.package, args.accounts, args.queue, args.output, confirm_existing=args.confirm_existing,
        capture_identifiers=args.capture_identifiers, capture_bibitems=args.capture_bibitems)
