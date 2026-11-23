"""Prepare four blind M3 manual packets, or validate their four returned CSVs."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import shutil
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

from src.matching.inputs import read_annotation_csv
from src.matching.labelling import validate_labels
from src.matching.splitting import load_selection


MEMBERS = [('Danh', 'Danh'), ('Khang', 'Khang'), ('Khanh', 'Khánh'), ('Nguyen', 'Nguyên')]


def load_inputs(locked):
    pubs, keys = load_selection(locked)
    manifest = json.loads((locked / 'selection_manifest.json').read_bytes())
    if manifest['metadata']['status'] != 'locked' or any(p['status'] != 'locked' for p in pubs):
        raise ValueError('Expected a locked selection')
    manual = [p for p in pubs if p['pool'] == 'manual']
    groups = {part: sorted(p['arxiv_id'] for p in manual if p['partition'] == part)
              for part in ('train', 'valid', 'test')}
    if {p:len(ids) for p, ids in groups.items()} != {'train':12, 'valid':4, 'test':4}:
        raise ValueError('Unexpected manual split')
    assignments = {}
    for partition, ids in groups.items():
        for i, pid in enumerate(ids):
            owner = i % len(MEMBERS)
            assignments[pid] = dict(arxiv_id=pid, partition=partition, packet=MEMBERS[owner][0],
                                    annotator=MEMBERS[owner][1], reviewer=MEMBERS[(owner+1)%4][1])
    with (locked / 'annotation_context.jsonl').open(encoding='utf-8') as f:
        contexts = [json.loads(line) for line in f]
    context = {row['arxiv_id']: row for row in contexts}
    if len(context) != len(contexts) or context.keys() != assignments.keys():
        raise ValueError('Manual context differs from assignment')
    for pid, ctx in context.items():
        if (ctx['snapshot_id'] != manifest['metadata']['snapshot_id']
                or ctx['selection_hash'] != manifest['selection_hash']
                or any(r['arxiv_id'] != pid for r in ctx['entries'] + ctx['candidates'])):
            raise ValueError(f'Context mismatch for {pid}')
    keyset = {(r['arxiv_id'],r['citation_key']) for r in keys}
    context_keys = [(pid, e['citation_key']) for pid,c in context.items() for e in c['entries']]
    if (keyset != set(context_keys) or len(keys) != len(keyset) or len(context_keys) != len(keyset)
            or Counter(p for p,k in context_keys) != dict.fromkeys(assignments,20)):
        raise ValueError('Incomplete locked manual registry')
    return assignments, context, keyset


def csv_file(path, rows):
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def prepare(locked, output):
    assignments, contexts, keys = load_inputs(locked)
    if output.exists():
        raise FileExistsError(output)
    with (locked / 'manual_template.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if (len(rows) != len(keys) or {(r['arxiv_id'], r['citation_key']) for r in rows} != keys
            or any(r['status'] != 'PENDING' or r['label_source'] != 'manual' for r in rows)):
        raise ValueError('Expected a complete blind template')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / 'manual'
        stage.mkdir()
        csv_file(stage/'assignments.csv', list(assignments.values()))
        for slug, name in MEMBERS:
            work = stage / slug
            work.mkdir()
            ids = sorted(p for p,a in assignments.items() if a['packet'] == slug)
            reviewer = assignments[ids[0]]['reviewer']
            csv_file(work / f'{slug}.csv', [r for r in rows if r['arxiv_id'] in ids])
            shutil.copyfile(locked/'selection_manifest.json', work/'selection_manifest.json')
            with (work/'context.jsonl').open('w', encoding='utf-8') as f:
                for pid in ids:
                    f.write(json.dumps(contexts[pid], ensure_ascii=False) + '\n')
            guide = [
                f'# Phiếu gán nhãn của {name}', '',
                f'Bạn phụ trách 5 bài, tổng cộng 100 citation keys. {reviewer} review chéo sau khi bạn điền.',
                f'Mở {slug}.csv, nhập arxiv_id và groundtruth_arxiv_id dưới dạng văn bản để giữ số 0 cuối. '
                'Giữ nguyên arxiv_id, citation_key, label_source và rule_version.',
                'Với mỗi key, so tiêu đề, tác giả, DOI hoặc arXiv ID với các ứng viên của cùng bài bên dưới. '
                'Chọn MATCH và điền ref_arxiv_id nếu nhận diện được một ứng viên. '
                'Chọn NO_MATCH và để trống groundtruth_arxiv_id khi đã kiểm hết pool và không có ứng viên khớp. '
                'Ca chưa đủ căn cứ giữ PENDING để cùng người review giải quyết.',
                'Ghi tên thật ở annotator và căn cứ cụ thể ở evidence. Người review tự đối chiếu, '
                f'điền tên ở reviewer sau khi kiểm rồi trả {slug}.csv cho Khánh. '
                'context.jsonl chứa toàn bộ metadata gốc của gói.','']
            for pid in ids:
                ctx = contexts[pid]
                guide.extend([f'## Bài {pid}', '', '### Citation keys', ''])
                for e in ctx['entries']:
                    guide.append(f"- **{e['citation_key']}** — {e.get('title') or '(thiếu tiêu đề)'}"
                                 f" · {', '.join(e.get('authors') or [])} · {e.get('year') or ''}"
                                 f" · {e.get('doi') or e.get('url') or ''}")
                guide.extend(['', f"### Ứng viên của bài {pid} ({len(ctx['candidates'])})", ''])
                for r in ctx['candidates']:
                    guide.append(f"- **{r['ref_arxiv_id']}** — {r.get('ref_title') or '(thiếu tiêu đề)'}"
                                 f" · {', '.join(r.get('ref_authors') or [])} · {r.get('ref_year') or ''}")
                guide.append('')
            (work/'HUONG_DAN.md').write_text('\n'.join(guide), encoding='utf-8')
            with ZipFile(stage / f'{slug}.zip','w', ZIP_DEFLATED) as z:
                for path in sorted(work.iterdir()):
                    z.write(path, path.name)
        stage.rename(output)


def check(locked, returned):
    assignments, context, keys = load_inputs(locked)
    remaining = Counter()
    for slug, name in MEMBERS:
        rows = read_annotation_csv(returned / f'{slug}.csv')
        ids = {pid for pid,a in assignments.items() if a['packet'] == slug}
        if {(r['arxiv_id'],r['citation_key']) for r in rows} != {k for k in keys if k[0] in ids}:
            raise ValueError(f'{slug}: submitted keys differ from assignment')
        validate_labels(rows, [e for pid in ids for e in context[pid]['entries']],
                        [r for pid in ids for r in context[pid]['candidates']])
        for row in rows:
            if row['label_source'] != 'manual' or row['rule_version'] is not None:
                raise ValueError(f"{slug}: incorrect provenance for {row['citation_key']}")
            if row['status'] == 'PENDING':
                remaining[slug] += 1
            elif (row['annotator'] != name or row['reviewer'] != assignments[row['arxiv_id']]['reviewer']
                  or row['evidence'].strip().upper().startswith('PENDING')):
                raise ValueError(f"{slug}: check annotator, reviewer or evidence for {row['citation_key']}")
    print('PENDING:', dict(remaining), 'total', sum(remaining.values()))
    if remaining:
        raise SystemExit(1)
    print('Validated 400 finalized and cross-reviewed keys.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'check'])
    parser.add_argument('locked', type=Path)
    parser.add_argument('directory', type=Path, help='New output folder, or folder with four returned CSVs')
    args = parser.parse_args()
    (prepare if args.action == 'prepare' else check)(args.locked, args.directory)
