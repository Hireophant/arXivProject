import csv
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from src.matching.cleaning import clean_entry, clean_reference
from src.matching.inputs import _read_table
from src.matching.labelling import _title_jaccard
from src.parsing.bibliography import parse_bibitems, parse_bibtex
from src.parsing.contracts import SourceSpan


workspace = Path('data-M3/workspace')
output = workspace / 'pending-v2.2-trace'
shared = workspace / 'khanh-20261119'
corpus = shared / 'corpus'
handoff = Path('data-M3/handoff/khanh-20261121')
manifest = json.loads((corpus / 'manifest.json').read_bytes())
release = json.loads((handoff / 'automatic-v2.2-final-manifest.json').read_bytes())
assert manifest['snapshot_id'] == release['snapshot_id']
zpath = handoff / 'automatic-v2.2-final.zip'
assert hashlib.file_digest(zpath.open('rb'), 'sha256').hexdigest() == release['files_sha256'][zpath.name]
with ZipFile(zpath) as z:
    label_bytes = z.read('automatic_labels.jsonl')
assert hashlib.sha256(label_bytes).hexdigest() == release['files_sha256']['automatic_labels.jsonl']
pending = {}
for line in label_bytes.splitlines():
    row = json.loads(line)
    if row['status'] == 'PENDING':
        key = row['arxiv_id'], row['citation_key']
        assert key not in pending
        pending[key] = json.loads(row['evidence'])
assert len(pending) == 1507
pids = {p for p, _ in pending}
keys = defaultdict(set)
for p, k in pending:
    keys[p].add(k)
with (shared / 'common_inventory.csv').open(encoding='utf-8-sig', newline='') as file:
    inventory = {r['arxiv_id']: r for r in csv.DictReader(file) if r['arxiv_id'] in pids}
references = defaultdict(list)
clean_references = defaultdict(list)
for raw in _read_table(corpus, manifest, 'references', filter_pids=pids):
    p = raw['arxiv_id']
    references[p].append(raw)
    clean_references[p].append(clean_reference(raw, version='v2'))
entries = {
    (r['arxiv_id'], r['citation_key']): r
    for r in _read_table(corpus, manifest, 'bibtex', filter_pids=pids)
    if (r['arxiv_id'], r['citation_key']) in pending
}
assert entries.keys() == pending.keys()
sources = defaultdict(list)
seen_sources = set()
receipts = {}
m1_all_refs = {}
source_errors = []
account_sources = []


def capture_occurrence(pid, key, raw, entry, file, version, verification, spans=(), diagnostics=()):
    fingerprint = hashlib.sha256(raw.encode()).hexdigest()
    identity = (pid, key, file, fingerprint)
    if identity in seen_sources:
        return
    seen_sources.add(identity)
    sources[pid, key].append(dict(
        location=file, verification=verification, version=version, source_spans=spans,
        syntax='bibtex' if raw.lstrip().startswith('@') else 'bibitem',
        parsed_title=entry.get('title') if entry else None, parsed_authors=entry.get('authors') if entry else None,
        raw=raw, raw_sha256=fingerprint, parse_diagnostics=diagnostics,
    ))


def scan_text(data, path, pid, verification):
    try:
        value = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        value = data.decode('latin-1')
    version = re.search(r'[/\\]v(\d+)[/\\]', path)
    version = int(version[1]) if version else 1
    parser = None
    if path.lower().endswith('.bib'):
        parser = parse_bibtex
    elif r'\bibitem' in value or r'\begin{biblist}' in value:
        parser = parse_bibitems
    if parser is None or not any(key in value for key in keys[pid]):
        return
    common = dict(arxiv_id=pid, version=version, source_fingerprint=hashlib.sha256(data).hexdigest())
    try:
        result = (parser(value, path=path, **common) if parser is parse_bibtex else
                  parser(value, source_spans=[SourceSpan(path=path, start=0, end=len(value), flat_start=0, flat_end=len(value))], **common))
    except (ValueError, TypeError, IndexError, KeyError) as exc:
        source_errors.append(dict(path=path, error=str(exc)))
        return
    for occ in result.occurrences:
        if occ.original_key in keys[pid]:
            entry = vars(occ.entry) if occ.entry else {}
            spans = [dict(path=s.path, start=s.start, end=s.end) for s in occ.source_spans]
            capture_occurrence(pid, occ.original_key, occ.raw, entry, path, version, verification, spans,
                               [d.code for d in occ.diagnostics])


drive = Path('G:/My Drive/arXivProject/preparationM2/transport')
for archive in drive.glob('*.zip'):
    digest = hashlib.file_digest(archive.open('rb'), 'sha256').hexdigest()
    covered = {p for p, row in inventory.items() if row['m1_sha256'] == digest}
    account_sources.append(dict(archive=str(archive), sha256=digest, papers=len(covered)))
    if not covered:
        continue
    with ZipFile(archive) as z:
        for info in z.infolist():
            prefix, _, rel = info.filename.partition('/')
            pid = prefix.replace('-', '.')
            if pid not in covered or info.is_dir():
                continue
            if rel == 'reference_result.json':
                receipt = json.loads(z.read(info))
                receipts[pid] = {k: receipt.get(k) for k in ('status', 'error', 'pagination_complete', 'kept_references', 'total_references')}
            elif rel == 'references_all.json':
                m1_all_refs[pid] = json.loads(z.read(info))
            elif rel.startswith('sources/') and Path(rel).suffix.lower() in ('.bib', '.bbl', '.tex', '.ltx'):
                scan_text(z.read(info), f'{archive}!{info.filename}', pid, 'm1_archive_sha_matches_inventory')

file_list = subprocess.run(
    ['rg', '--files', '--no-ignore', '-g', '*.bib', '-g', '*.bbl', '-g', '*.tex', '-g', '*.ltx',
     '-g', 'bib_occurrences.jsonl', 'data', 'data-M3'],
    check=True, capture_output=True, text=True, encoding='utf-8',
).stdout.splitlines()
ids_in_path = re.compile(r'(?<!\d)(\d{4})[.-](\d{4,5})(?!\d)')
for filename in file_list:
    ids = {f'{a}.{b}' for a, b in ids_in_path.findall(filename)}
    for pid in ids & pids:
        path = Path(filename)
        if path.name == 'bib_occurrences.jsonl':
            for line in path.read_bytes().splitlines():
                occ = json.loads(line)
                key = occ.get('original_key')
                if occ.get('arxiv_id') != pid or key not in keys[pid] or not occ.get('raw'):
                    continue
                capture_occurrence(pid, key, occ['raw'], occ.get('entry') or {}, filename,
                                   occ.get('version'), 'local_M2_occurrence_not_pinned_to_release',
                                   occ.get('source_spans', []),
                                   [d.get('code') for d in occ.get('diagnostics', [])])
        else:
            scan_text(path.read_bytes(), filename, pid, 'local_source_not_pinned_to_release')


def missing_fields(entry):
    return [key for key in ('title', 'authors') if not entry[key]]


def inspect_field(field, occurrences):
    official = [o for o in occurrences if o['verification'] == 'm1_archive_sha_matches_inventory']
    field_name = 'author' if field == 'authors' else field
    explicit = re.compile(r'(?:,|^|\n)\s*' + field_name + r'\s*=', re.I)
    structured = [o for o in official if o['syntax'] == 'bibtex']
    parsed = 'parsed_' + field
    explicit_present = [o for o in structured if explicit.search(o['raw'])]
    observed = [o for o in official if o[parsed]]
    if explicit_present and any(o[parsed] for o in explicit_present):
        return 'explicit_field_present_in_verified_source_missing_from_M2_export'
    if explicit_present:
        return 'explicit_field_present_but_empty_or_unresolved_in_verified_source'
    if observed:
        return 'current_parser_recovers_field_from_verified_source_review_occurrence'
    if structured:
        return 'field_absent_from_observed_verified_bib_entries'
    if official:
        return 'verified_unstructured_bibliography_needs_reading'
    if any(o[parsed] for o in occurrences):
        return 'local_unpinned_occurrence_has_field_missing_from_M2_export'
    if occurrences:
        return 'local_unpinned_occurrence_available'
    return 'original_bibliography_not_available_for_exact_key'


traces = []
for (pid, key), evidence in sorted(pending.items()):
    raw = entries[pid, key]
    diagnostics = []
    clean = clean_entry(raw, diagnostics=diagnostics, version='v2')
    inv = inventory[pid]
    assert inv['m1_status'] == 'READY' and inv['m2_status'] == 'EXPORT_READY'
    assert len(references[pid]) == int(inv['arxiv_reference_candidates'])
    missing_m2 = missing_fields(raw)
    if raw['title'] and not raw['title'].strip():
        missing_m2.insert(0, 'title')
    missing_clean = [k for k in ('title', 'authors') if clean[k + '_missing']]
    lost = [k for k in missing_clean if k not in missing_m2]
    occurrences = sorted(sources[pid, key], key=lambda o: (o['verification'] != 'm1_archive_sha_matches_inventory', o['location'], o['version']))
    ref_ids = {r['ref_arxiv_id'] for r in references[pid]}
    cited = clean['cited_arxiv_ids']
    reason = evidence['rule']
    conflicting = reason in ('cited_id_disagrees_with_text', 'audit_pending')
    candidate_details = []
    if conflicting:
        for r in clean_references[pid]:
            overlap = sorted(set(r['author_keys']) & set(clean['author_keys']))
            score = _title_jaccard(clean['title_clean'], r['title_clean']) if clean['title_clean'] and r['title_clean'] else None
            candidate_details.append(dict(arxiv_id=r['ref_arxiv_id'], title=r['ref_title'], authors=r['ref_authors'],
                                          title_jaccard=score, common_author_keys=overlap, cited=r['ref_arxiv_id'] in cited))
        candidate_details.sort(key=lambda r: (not r['cited'], -(r['title_jaccard'] or 0), -len(r['common_author_keys']), r['arxiv_id']))
    if reason == 'entry_missing_metadata':
        first_gap = 'M2_export_and_M3_cleaning' if missing_m2 and lost else ('M2_export' if missing_m2 else 'M3_cleaning')
    elif reason == 'audit_pending':
        first_gap = 'audit_unresolved_citation_evidence'
    else:
        first_gap = 'in_pool_ID_text_conflict' if set(cited) & ref_ids else 'out_of_pool_ID_text_conflict'
    traces.append(dict(
        arxiv_id=pid, citation_key=key, owner=inv['owner'], account=inv['account'], reason=reason,
        first_observed_problem=first_gap, m1_status=inv['m1_status'], m2_status=inv['m2_status'],
        m1_snapshot=inv['m1_snapshot_id'], m2_run=inv['m2_run_id'], pool_size=len(ref_ids),
        source_m1_receipt=receipts.get(pid),
        cited_id_in_pool=sorted(set(cited) & ref_ids), cited_id_outside_pool=sorted(set(cited) - ref_ids),
        cited_id_in_original_m1_all_references=None if pid not in m1_all_refs else sorted(
            set(cited) & {r.get('arxiv_id') for r in m1_all_refs[pid]}),
        m2_export=raw, m2_missing_fields=missing_m2, cleaned_title=clean['title_clean'],
        cleaned_author_keys=clean['author_keys'], cleaning_lost_fields=lost, cleaning_diagnostics=diagnostics,
        field_source_assessment={field: inspect_field(field, occurrences) for field in missing_m2},
        source_occurrences=occurrences, candidate_evidence=candidate_details, label_evidence=evidence,
    ))

assert len(traces) == 1507 and {(r['arxiv_id'], r['citation_key']) for r in traces} == pending.keys()
trace_file = output / 'citation-trace.jsonl'
with trace_file.open('x', encoding='utf-8', newline='\n') as file:
    for row in traces:
        file.write(json.dumps(row, ensure_ascii=False) + '\n')
summary = dict(
    corpus_snapshot=manifest['snapshot_id'], automatic_labels_sha256=hashlib.sha256(label_bytes).hexdigest(),
    citation_trace_sha256=hashlib.file_digest(trace_file.open('rb'), 'sha256').hexdigest(),
    citations=len(traces), publications=len(pids), by_reason=Counter(r['reason'] for r in traces),
    first_observed_problem=Counter(r['first_observed_problem'] for r in traces),
    by_owner=Counter(r['owner'] for r in traces),
    by_m2_missing_fields=Counter('+'.join(r['m2_missing_fields']) or 'none' for r in traces if r['reason'] == 'entry_missing_metadata'),
    missing_fields_source_assessment=Counter(k for r in traces for k in r['field_source_assessment'].values()),
    exact_key_in_verified_source=sum(any(o['verification'] == 'm1_archive_sha_matches_inventory' for o in r['source_occurrences']) for r in traces),
    exact_key_in_any_source=sum(bool(r['source_occurrences']) for r in traces),
    verified_m1_receipts=len(receipts), verified_archive_sources=account_sources, source_scan_errors=source_errors,
)
with (output / 'summary.json').open('x', encoding='utf-8', newline='\n') as file:
    json.dump(summary, file, ensure_ascii=False, indent=2)
    file.write('\n')
print(json.dumps(summary, ensure_ascii=True, indent=2))
