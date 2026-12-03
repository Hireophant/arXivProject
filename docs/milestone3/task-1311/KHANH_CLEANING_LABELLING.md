# Khánh — Cleaning và Labelling M3

> **Cập nhật 01/12/2026.** Các trạng thái KH1–KH4 bên dưới ghi lại giai đoạn triển khai. Gói cuối có 1.299 nhãn manual v2, gồm 858 MATCH, và 90.000 nhãn automatic. [Nhãn và split gói READY](../KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

Ngày thực hiện: 15/11/2026. Contract: `m3-contract-1.0`. Nhánh: `codex/m3-khanh`.

## 1. Trạng thái và phạm vi bàn giao

- **KH1:** đã triển khai `clean_entry`/`clean_reference`, gồm các quy tắc tên Khánh xác nhận ngày 15/11/2026 tại mục 5. Chạy đủ 33 entries + 15 references thật; tên khó khác/hỏng encoding vẫn báo `ValueError` có key. Code/tests đã chạy; owner chưa gửi kết quả tự kiểm tay.
- **KH2:** code validator, tests và hướng dẫn CSV → JSONL đã có; chờ owner kiểm tay, calibration và review của nhóm. Validator không tự gán nhãn.
- **KH3:** đã triển khai `suggest_label` theo lựa chọn Q1–Q3 của Khánh; thử Jaccard ≥0,90 trên đủ pool của mẫu train. Kết quả gợi ý: 15 MATCH (4 ID, 10 exact, 1 fuzzy), 18 NO_MATCH, 0 PENDING. Audit 30 entries do Khánh xác nhận cho precision 14/14, accuracy 29/30, 0 false positives và 1 false negative. Đây là số liệu pilot; chưa khóa rule production, chưa chứng minh ngưỡng tối ưu và còn chờ review tích hợp của Danh/Khang.
- **KH4:** đã có CLI tạo bộ audit, template kiểm độc lập, kiểm kết quả review, tính metric với numerator/denominator, giữ provenance khi sửa nhãn và xuất danh sách còn chờ. Khánh xác nhận đã tự kiểm đủ **30 entries** ngày 15/11/2026; report hiện hành ở `data-M3/runs/khanh/audit-completed-v1/`, ghi 30 completed / 0 remaining. Chưa hoàn tất quota toàn nhóm. Xem mục 8 để đối chiếu kết quả.
- **C1/dữ liệu chính thức:** repo hiện chưa có folder `data/milestone3` chứa selection/CSV phân công chính thức. 20 nhãn manual của mẫu `real_train` vẫn PENDING, không dùng làm negative hoặc tính precision. Gợi ý automatic là artifact riêng để kiểm, không thay nhãn manual hay selection/pool của bài. Cần nhận selections/snapshot hợp lệ từ Danh trước khi chạy KH4 toàn bộ tập automatic và C1 đúng 5 bài của Khánh.
- Chỉ sửa hai module, hai file tests và tài liệu của Khánh. Không thay schema, pack đầu vào, features/model hay checkbox nghiệm thu trong plan chung.

Đã kiểm bằng Python **3.11.9**, pytest **9.2.0** trong `.venv` có sẵn. Hai module nghiệp vụ chỉ dùng thư viện chuẩn. Python mặc định ngoài `.venv` của máy là 3.14.9; các lệnh dưới đây chỉ rõ interpreter đã dùng. Pytest được cài cục bộ trong `.venv`, không sửa requirements chung của Danh.

## 2. KH1 — hành vi và giới hạn

`src.matching.cleaning.clean_entry(row)` trả `CleanEntry`; `clean_reference(row)` trả `CleanReference`. Đầu vào là raw records theo contract, không phải raw chuỗi BibTeX. Hàm trả dict/list mới, không sửa input.

- Title: bóc wrapper LaTeX lồng nhau, grouping braces và dấu math mode; giữ nội dung, số, dấu câu, Part I/II. Giải mã các ký tự escaped, một số dấu thanh và ký hiệu toán phổ biến; NFC Unicode, lowercase, gộp whitespace. Macro chưa hỗ trợ được giữ nguyên tên/đối số để tránh làm mất thông tin. LaTeX không cân bằng báo lỗi có key.
- Authors: nhận list sẵn; hỗ trợ tên đơn giản `Given Surname`, `Surname, Given`, tên viết tắt và given name có gạch nối. Ví dụ `Ashish Vaswani`/`A. Vaswani` → `vaswani a`; `M.-W. Chang` → `chang mw`. Các trường hợp đã chốt: `OpenAI` → `openai`, `Anthropic` → `anthropic`, `Cynthia Van Hee` → `van hee c`, `Lalindra De Silva` → `de silva l`, `Artur d'Avila Garcez` → `d'avila garcez a`, `A. S. d'Avila Garcez` → `d'avila garcez as`, `Le Yu` → `yu l`. Keys bỏ trùng, sắp tăng dần; list raw giữ nguyên thứ tự. Bỏ `others`/`et al.` và bật `authors_incomplete`.
- Không tự phân tích lại cả author field bằng `and`. Tổ chức/tên đơn chưa được chốt, họ ghép có particle ngoài danh sách, suffix chưa rõ, ký tự thay thế `�` hoặc tên không đủ quy tắc báo lỗi cần review. Bộ nhận diện này bảo thủ, **không phải bộ phân tích tên toàn diện**; các họ ghép không có dấu hiệu rõ vẫn cần owner kiểm raw/clean.
- Thiếu title → `""` và `title_missing=True`; thiếu author keys → `[]` và `authors_missing=True`. `year`/`doi` thiếu giữ `None`; giá trị năm đáng nghi như `2049` vẫn giữ raw. Caller ghi diagnostic/review năm; cleaner không tự suy năm từ arXiv ID.
- Chuẩn hóa publication/candidate IDs qua helper chung. Rút cited IDs từ URL arXiv, `arXiv:` trong journal và DOI `10.48550/arXiv.<id>`; bỏ version, giữ ID cũ, dedup/sort. DOI tạp chí thường không sinh arXiv ID. ID có marker arXiv nhưng sai định dạng báo lỗi kèm field/key.
- Nhiều cited IDs khác nhau được giữ đủ trong `cited_arxiv_ids`; caller dùng đó để ghi conflict, không chọn ID đầu. Reference không được thêm year/DOI giả.

Mẫu thật hiện clean được **33/33 entries** và **15/15 references**, không bỏ record hoặc sửa dữ liệu nguồn. Đã validate toàn bộ clean records theo contract. Điều này kiểm schema và khả năng chạy; owner vẫn cần xem raw/clean để kiểm ngữ nghĩa.

## 3. KH2 — hướng dẫn gán nhãn và kiểm chéo

1. Kiểm publication, citation key và M1 readiness. Phải dùng đầy đủ candidate pool của **đúng publication**; thiếu M1 thì chưa được kết luận. Pool rỗng đã xác minh khác dữ liệu chưa fetch.
2. Tự kiểm ID arXiv, rồi title/authors. Reference hiện không có DOI hay năm xuất bản; DOI arXiv chỉ giúp rút ID. Không dùng submission date thay năm xuất bản. Có đọc nguồn bổ sung thì ghi đúng nguồn đã đọc vào evidence, không thêm candidate ngoài pool.
3. Ghi **MATCH** khi xác định một candidate đúng, điền ID chuẩn trong `groundtruth_arxiv_id`. Ghi **NO_MATCH** khi đã rà hết pool và đủ căn cứ không có candidate đúng trong pool; điều này không chứng minh bài không tồn tại trên arXiv. Ca chưa chắc, xung đột ID hoặc có nhiều lựa chọn hợp lý giữ **PENDING**, groundtruth để trống và ghi lý do.
4. CSV có đúng các cột LabelRow: `arxiv_id,citation_key,status,groundtruth_arxiv_id,label_source,annotator,reviewer,evidence,rule_version`. Ô nullable dùng ô trống, không gõ chữ `None`/`null`. Evidence và annotator phải có nội dung. Nhãn automatic phải có rule version; review tay nhãn automatic vẫn giữ nguồn automatic và ghi reviewer thật.
5. Sau calibration train, mỗi người gán 5 bài × ít nhất 20 entries. Khánh review Danh; Nguyên review Khánh. Ca khó/bất đồng chờ reviewer thống nhất; không dùng output matcher làm đáp án manual khi chưa tự kiểm. Calibration và 100 entries cá nhân chưa thực hiện trong bàn giao code này.
6. Đọc bằng `read_annotation_csv`, gọi `validate_labels` với registry/raw candidates đã kiểm readiness, rồi ghi JSONL. Đọc lại JSONL và validate lần nữa trước bàn giao. Danh khóa version/split và giữ test labels riêng.

`validate_labels(labels, entries, references) -> None` kiểm schema/kiểu/ID, key trùng, entry tồn tại, status/source, quan hệ status–groundtruth, candidate đúng bài và provenance. Lỗi báo `ValueError` có table/key/reason. Hàm không sửa records, không sinh nhãn cặp, không biến PENDING thành negative; nhãn partial của manual selection được phép. Coverage/quota do bước selection/pipeline kiểm riêng. Caller phải kiểm readiness vì API này không nhận trạng thái M1.

CSV → JSONL sau khi **đã tự gán và kiểm evidence**, không tự tạo ground truth:

```python
import json
from pathlib import Path
from src.matching.inputs import iter_publications, read_annotation_csv
from src.matching.labelling import validate_labels

# Ví dụ input là pack train READY; CSV phải thuộc đúng snapshot này.
publications = list(iter_publications(Path('data-M3/khanh/real_train')))
entries = [row for p in publications for row in p['entries']]
references = [row for p in publications for row in p['references']]
labels = read_annotation_csv(Path('data-M3/runs/khanh/annotations-reviewed.csv'))
validate_labels(labels, entries, references)
destination = Path('data-M3/runs/khanh/labels-reviewed.jsonl')
with destination.open('x', encoding='utf-8', newline='\n') as stream:
    for row in labels:
        stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')
restored = [json.loads(line) for line in destination.read_text('utf-8').splitlines()]
validate_labels(restored, entries, references)
```

`annotations-reviewed.csv` là file do người gán chuẩn bị, chưa có trong bàn giao này. Test roundtrip dùng CSV synthetic trong thư mục tạm đã được chạy; không ghi nhận CSV thật đã được gán/duyệt.

## 4. Tự chạy tests và demo KH1/KH2

Chạy PowerShell tại repo root `C:\Users\maida\Code\jupyter_book\arXiv`:

```powershell
.venv/Scripts/python.exe -m pytest tests/test_m3_cleaning.py tests/test_m3_labelling.py -q
```

Kết quả tự động sau cập nhật: **63 tests pass**, 69 subtests pass (gồm KH3 và công cụ audit KH4). Kiểm thêm input adapter và consumer features:

```powershell
.venv/Scripts/python.exe -m pytest tests/test_m3_cleaning.py tests/test_m3_labelling.py tests/test_m3_inputs.py tests/test_m3_features.py -q
```

Kết quả: **85 tests pass**, 77 subtests pass. Đây là unit/pack checks và dry-run train, không thay integration pipeline toàn nhóm. Tests không cần corpus đầy đủ hay model; kỳ vọng nhãn ở unit tests là synthetic, không phải kết quả chất lượng trên dữ liệu thật.

Demo dưới đây gọi implementation thật, ghi vào **thư mục run mới**, giữ nguyên pack. Hai ví dụ title/label là synthetic trên bản copy của F0. File real chứa raw/clean và lỗi cần review, không chứa đáp án do AI tự gán.

```powershell
@'
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import validate_records
from src.matching.inputs import iter_publications, load_input_manifest, read_pack_table
from src.matching.labelling import validate_labels

root = Path('data-M3/khanh')
out = Path('data-M3/runs/khanh') / ('kh1-kh2-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
out.mkdir(parents=True, exist_ok=False)
manifests = {name: load_input_manifest(root/name) for name in ('F0_raw', 'real_train')}
entries = read_pack_table(root/'F0_raw', 'bibtex')
refs = read_pack_table(root/'F0_raw', 'references')
labels = read_pack_table(root/'F0_raw', 'labels')
raw = deepcopy(entries[0])
raw.update(title=r'\textbf{Alpha Beta}: Part II $x^2$ \& More',
           authors=['Ashish Vaswani', 'A. Vaswani', 'others'],
           url='https://arxiv.org/pdf/hep-th/9901001v2.pdf')
clean = clean_entry(raw)
expected = dict(title_clean='alpha beta: part ii x^2 & more',
                author_keys=['vaswani a'], authors_incomplete=True,
                cited_arxiv_ids=['hep-th/9901001'])
assert {k: clean[k] for k in expected} == expected
changed = deepcopy(raw)
changed.update(title=r'\textbf{Alpha Beta}: Part I $x^2$ \& More',
               url='https://arxiv.org/abs/2101.00027v3')
changed_clean = clean_entry(changed)
assert changed_clean['title_clean'] == 'alpha beta: part i x^2 & more'
assert changed_clean['cited_arxiv_ids'] == ['2101.00027']
edge = clean_entry({**raw, 'title': None, 'authors': ['others'], 'year': None, 'doi': None})
assert edge['title_missing'] and edge['authors_missing'] and edge['authors_incomplete']
assert edge['year'] is None and edge['doi'] is None
validate_records('clean_entries', [clean])

# This publication in F0 is READY; do not pass missing-M1 rows to matching.
pid = raw['arxiv_id']
assert manifests['F0_raw']['m1_readiness'][pid] == 'READY'
selected_entries = [r for r in entries if r['arxiv_id'] == pid]
selected_refs = [r for r in refs if r['arxiv_id'] == pid]
selected_labels = [r for r in labels if r['arxiv_id'] == pid]
before = deepcopy(selected_labels)
validate_labels(selected_labels, selected_entries, selected_refs)
assert selected_labels == before
errors = []
for updates in [dict(groundtruth_arxiv_id='9999.00001'), dict(status='NO_MATCH')]:
    invalid = {**selected_labels[0], **updates}
    try:
        validate_labels([invalid], selected_entries, selected_refs)
    except ValueError as exc:
        errors.append(str(exc))
    else:
        raise AssertionError('Invalid label was accepted')

real, = iter_publications(root/'real_train')
comparisons, issues = [], []
for table, rows, cleaner in [('bibtex', real['entries'], clean_entry),
                             ('references', real['references'], clean_reference)]:
    for row in rows:
        try:
            cleaned = cleaner(row)
        except ValueError as exc:
            issues.append(dict(table=table, raw=row, reason=str(exc)))
        else:
            comparisons.append(dict(table=table, raw=row, clean=cleaned))
real_labels = read_pack_table(root/'real_train', 'labels')
validate_labels(real_labels, real['entries'], real['references'])
assert len(real_labels) == 20 and all(r['status'] == 'PENDING' for r in real_labels)
summary = dict(contract_version='m3-contract-1.0',
               snapshots={k: v['snapshot_id'] for k, v in manifests.items()},
               clean_counts=dict(Counter(r['table'] for r in comparisons)),
               issue_counts=dict(Counter(r['table'] for r in issues)),
               real_labels_pending=len(real_labels), production_matching_run=False)
artifacts = {
    'synthetic-demo.json': dict(raw=raw, clean=clean, expected=expected, changed=changed_clean,
                                missing=edge, expected_label_errors=errors),
    'real-clean-comparison.json': comparisons,
    'real-clean-issues.json': issues,
    'summary.json': summary,
}
hashes = {}
for name, value in artifacts.items():
    data = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    (out/name).write_bytes(data)
    hashes[name] = hashlib.sha256(data).hexdigest()
(out/'hashes.json').write_text(json.dumps(hashes, indent=2) + '\n', encoding='utf-8')
for name, manifest in manifests.items():
    assert load_input_manifest(root/name)['snapshot_id'] == manifest['snapshot_id']
print(json.dumps(summary, ensure_ascii=True, indent=2))
print('EXPECTED INVALID LABEL ERRORS:', *errors, sep='\n')
print('OUTPUT:', out.resolve())
print('SHA256:', json.dumps(hashes, indent=2))
'@ | .venv/Scripts/python.exe -
```

Owner kiểm các file JSON ở đường dẫn `OUTPUT` vừa in, bằng VS Code hoặc editor:

| Ca kiểm | Expected | Actual tự động |
|---|---|---|
| Title wrapper/math/Part II | `alpha beta: part ii x^2 & more` | Khớp assertion trong demo |
| Authors rút gọn và trùng | `['vaswani a']`, incomplete=true | Khớp |
| URL ID cũ có version/pdf | `['hep-th/9901001']` | Khớp |
| Đổi title Part II → I, URL sang ID mới | Title khác, ID=`2101.00027` | Khớp |
| Thiếu title/authors; year/DOI null | Missing flags=true; null giữ nguyên | Khớp |
| MATCH hợp lệ | Validator nhận | Khớp |
| MATCH ngoài pool hoặc NO_MATCH còn groundtruth | ValueError có publication/citation key | Khớp |
| PENDING thật | Vẫn 20 PENDING; không tạo negative | Khớp |
| Raw thật | 33 entries + 15 references clean; 0 issues trong mẫu này | Đã validate, chưa owner nghiệm thu |

Bạn thử thay title/URL trên biến `changed` và sửa expected tương ứng; không sửa file trong folder mẫu. Thử `arXiv:banana` thì phải báo lỗi có field/key. Thử tên chưa được chốt như `Jane Van Dijk` thì phải báo cần review; các tên đã chốt ở mục 2 phải clean được.

Các run mới đặt ngoài Git dưới `data-M3/runs/khanh/`; `hashes.json` lưu SHA-256 từng artifact. Các run cũ giữ nguyên như bản lịch sử, không ghi đè. Kết quả hiện hành phải lấy từ run tạo bằng code sau khi chốt quy tắc tại mục 5.

## 5. Quyết định KH1/KH3 được Khánh xác nhận ngày 15/11/2026

Khánh đã trả lời bốn câu trắc nghiệm trong phiên làm việc này; các lựa chọn dưới đây là xác nhận của **Khánh**, không ghi thành xác nhận của cả nhóm hay nghiệm thu bằng kiểm tay:

| Phần | Lựa chọn đã xác nhận | Tác động triển khai |
|---|---|---|
| KH1 tên khó | Áp dụng tên tổ chức/họ ghép và Le Yu ở mục 2; tên khó khác review | Không đổi cột/API. `author_keys` có thêm ngoại lệ tổ chức không có initials; compound surname có khoảng trắng. Nguyên dùng nguyên set keys. |
| KH3/Q1 | Không qua ba cửa → NO_MATCH automatic, có rule/evidence và audit; xung đột/mơ hồ → PENDING | `no_match_policy='automatic'`; NO_MATCH này là gợi ý heuristic, không phải xác nhận tay. |
| KH3/Q2 | Bỏ điều kiện năm ở exact/fuzzy, giữ title/tác giả | `year_policy='ignore'`; không so DOI candidate không tồn tại, không dùng năm submission. |
| KH3/Q3 | Thử title token Jaccard ≥0,90 trên manual train | `title_threshold=0.90`; ngưỡng chưa tối ưu, chưa đo precision và không công bố đạt 98%. |

Danh cần đồng bộ các quyết định KH1/KH3 này vào contract/plan chung khi tích hợp; hiện chỉ sửa file thuộc Khánh. Chữ ký API và cấu trúc records giữ nguyên. Không thêm field first-author; cửa exact dùng helper chung trong cleaning để lấy họ tác giả đầu theo **thứ tự raw**, không lấy phần tử đầu của author_keys đã sort. Test có tình huống thứ tự này khác nhau.

## 6. KH3 — cascade và demo bằng implementation thật

```python
from src.matching.contracts import MatcherConfig
from src.matching.labelling import suggest_label

config = MatcherConfig(rule_version='khanh-cascade-trial-v1', title_threshold=0.90,
                       year_policy='ignore', no_match_policy='automatic')
label = suggest_label(clean_entry_record, all_clean_candidates_of_same_publication, config)
```

- Cửa ID: đúng một cited ID và có trong pool → MATCH. Nhiều cited IDs → PENDING. Nếu ID không có trong pool nhưng metadata chỉ sang candidate khác → PENDING do xung đột.
- Cửa exact: title_clean bằng nhau và họ tác giả đầu bằng nhau, không xét năm. Cửa fuzzy: Jaccard tập từ Unicode chữ/số (không bỏ stop words) ≥ ngưỡng và có ít nhất một author key chung.
- Trước khi nhận match từ text, kiểm mơ hồ trên toàn pool: nếu có từ hai candidates đạt exact hoặc fuzzy → PENDING; không chọn candidate đầu/điểm cao nhất. Không tự thêm ngưỡng chênh lệch điểm. Candidate đứng sát dưới ngưỡng chưa thuộc quy tắc này, cần audit để đánh giá giới hạn.
- Part I/II hoặc số phần khác nhau trong title gần giống được giữ PENDING để review. Thiếu metadata entry/candidate khiến không đủ bằng chứng xét text cũng giữ PENDING; không bỏ candidate khỏi pool. Đây là các ca khó thuộc nhánh review; chúng không bị ép NO_MATCH chỉ để đủ coverage.
- Pool rỗng **đã được caller xác minh** → NO_MATCH. M1 missing phải bị adapter chặn trước khi gọi. Với pool đủ metadata mà không candidate nào qua cửa → NO_MATCH automatic có evidence.
- Evidence là chuỗi JSON chứa rule/version, metric/ngưỡng, chính sách, candidate count, lý do/ứng viên cần review và `audit_required=true`. Giữ label_source=automatic, reviewer=null cho gợi ý chưa audit. Caller thu các dòng status=PENDING thành queue.
- Thứ tự candidates không đổi kết quả; candidate trùng hoặc khác publication, config sai và clean flags sai đều báo lỗi.

Demo sau tạo các ca synthetic có expected rõ rồi chạy đúng toàn bộ sample train. Audit dùng mẫu ngẫu nhiên **30/33 entries, seed=42**, lưu danh sách và count theo status/rule; đây là mẫu pilot, chưa có đáp án người kiểm, không đủ để công bố precision ≥98%. Mẫu chọn từ gợi ý đã sort theo entry key; không chọn dựa trên việc biết đáp án.

```powershell
@'
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
from src.matching.cleaning import clean_entry, clean_reference
from src.matching.contracts import MatcherConfig, validate_records
from src.matching.inputs import iter_publications, load_input_manifest, read_pack_table
from src.matching.labelling import suggest_label, validate_labels

root = Path('data-M3/khanh')
config = MatcherConfig('khanh-cascade-trial-v1', 0.90, 'ignore', 'automatic')
raw = read_pack_table(root/'F0_raw', 'bibtex')[0]
ref = read_pack_table(root/'F0_raw', 'references')[0]
synthetic = []
def check(name, entry, candidates, expected_status, expected_rule):
    result = suggest_label(clean_entry(entry), [clean_reference(r) for r in candidates], config)
    actual_rule = json.loads(result['evidence'])['rule']
    assert (result['status'], actual_rule) == (expected_status, expected_rule), result
    synthetic.append(dict(case=name, expected=[expected_status, expected_rule], actual=result))
check('ID', {**raw, 'url': 'https://arxiv.org/abs/2101.00027v2'}, [ref], 'MATCH', 'arxiv_id')
check('exact_no_year', {**raw, 'year': None}, [ref], 'MATCH', 'exact')
words = 'alpha beta gamma delta epsilon zeta eta theta iota'
check('fuzzy_9_over_10', {**raw, 'title': words}, [{**ref, 'ref_title': words+' kappa'}], 'MATCH', 'fuzzy')
check('below_threshold_9_over_11', {**raw, 'title': words}, [{**ref, 'ref_title': words+' kappa lambda'}], 'NO_MATCH', 'no_candidate_passed')
check('ambiguous', raw, [ref, {**ref, 'ref_arxiv_id': '2201.00001'}], 'PENDING', 'ambiguous_candidates')
check('ID_conflict', {**raw, 'url': 'https://arxiv.org/abs/2101.00027', 'journal': 'arXiv:2201.00001'}, [ref], 'PENDING', 'conflicting_cited_ids')

manifest = load_input_manifest(root/'real_train')
publication, = iter_publications(root/'real_train')
manual = read_pack_table(root/'real_train', 'labels')
assert len(manual) == 20 and all(r['status'] == 'PENDING' for r in manual)
entries = [clean_entry(r) for r in publication['entries']]
references = [clean_reference(r) for r in publication['references']]
validate_records('clean_entries', entries)
validate_records('clean_references', references)
suggestions = sorted([suggest_label(e, references, config) for e in entries],
                     key=lambda r: (r['arxiv_id'], r['citation_key']))
validate_labels(suggestions, publication['entries'], publication['references'])
assert len(entries) == 33 and len(references) == 15 and len(suggestions) == 33
pending = [r for r in suggestions if r['status'] == 'PENDING']
audit_sample = random.Random(42).sample(suggestions, min(30, len(suggestions)))
audit_sample.sort(key=lambda r: (r['arxiv_id'], r['citation_key']))
raw_by_key = {(r['arxiv_id'], r['citation_key']): r for r in publication['entries']}
audit_requests = [dict(suggestion=r, raw_entry=raw_by_key[(r['arxiv_id'], r['citation_key'])],
                       review_status='PENDING', reviewer=None, verified_label=None)
                  for r in audit_sample]
report = dict(contract_version='m3-contract-1.0', input_snapshot=manifest['snapshot_id'],
              config=asdict(config), purpose='TRAIN_DRY_RUN_NOT_VERIFIED_LABELS',
              entry_count=len(entries), candidate_count=len(references),
              status_counts=dict(Counter(r['status'] for r in suggestions)),
              rule_counts=dict(Counter(json.loads(r['evidence'])['rule'] for r in suggestions)),
              pending_count=len(pending), manual_labels_pending=len(manual),
              audit=dict(seed=42, method='uniform_random_without_replacement_from_sorted_keys',
                         selected=len(audit_requests), reviewed=0,
                         status_counts=dict(Counter(r['status'] for r in audit_sample)),
                         rule_counts=dict(Counter(json.loads(r['evidence'])['rule'] for r in audit_sample))),
              precision=None, false_positives=None, false_negatives=None,
              production_rule_frozen=False, quota_verified=False,
              code_sha256={name: hashlib.sha256(Path(name).read_bytes()).hexdigest()
                           for name in ['src/matching/cleaning.py', 'src/matching/labelling.py']})
out = Path('data-M3/runs/khanh') / ('kh3-trial-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
out.mkdir(parents=True, exist_ok=False)
hashes = {}
def write(name, data):
    (out/name).write_bytes(data)
    hashes[name] = hashlib.sha256(data).hexdigest()
for name, rows in {'clean_entries.jsonl': entries, 'clean_references.jsonl': references,
                   'suggestions.jsonl': suggestions, 'review_pending.jsonl': pending,
                   'audit_requests.jsonl': audit_requests}.items():
    data = ''.join(json.dumps(row, ensure_ascii=False, sort_keys=True, allow_nan=False)+'\n' for row in rows).encode('utf-8')
    write(name, data)
    restored = [json.loads(line) for line in (out/name).read_text('utf-8').splitlines()]
    assert restored == rows
for name, value in {'synthetic-cascade-demo.json': synthetic, 'audit-report.json': report}.items():
    write(name, (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)+'\n').encode('utf-8'))
(out/'hashes.json').write_text(json.dumps(hashes, indent=2)+'\n', encoding='utf-8')
assert load_input_manifest(root/'real_train')['snapshot_id'] == manifest['snapshot_id']
assert read_pack_table(root/'real_train', 'labels') == manual
print(json.dumps(report, ensure_ascii=True, indent=2))
print('OUTPUT:', out.resolve())
print('SHA256:', json.dumps(hashes, indent=2))
'@ | .venv/Scripts/python.exe -
```

Expected/actual: synthetic ID và exact → MATCH; title 9/10 từ chung → fuzzy MATCH; thêm từ thành 9/11 → NO_MATCH; hai candidates phù hợp hoặc hai cited IDs → PENDING. Đổi URL sang một ID khác có trong pool và chạy lại phải đổi cửa ID tương ứng. Không sửa pack cố định.

Mẫu thật hiện cho 33 gợi ý (15 MATCH, 18 NO_MATCH), giữ đủ 15 references. Mở `synthetic-cascade-demo.json` để đối chiếu các ca nhỏ; `suggestions.jsonl` chứa evidence từng gợi ý, `audit_requests.jsonl` là danh sách cần người kiểm, `audit-report.json` ghi counts/config và các metric chưa đo bằng null. `review_pending.jsonl` rỗng ở mẫu thật này không có nghĩa các gợi ý đều đúng hoặc audit hoàn tất.

Run đã kiểm sau quyết định của Khánh:

- KH1/KH2: `data-M3/runs/khanh/kh1-kh2-20261115T124028368785Z/`; raw/clean đầy đủ trong `real-clean-comparison.json`. SHA-256 file này: `9408a0daa9cb876cafc890e5a19515905ff85d70ccbcd08708e96df88a3e32cd`.
- KH3/audit pilot: `data-M3/runs/khanh/kh3-trial-20261115T124028441891Z/`. SHA-256 `suggestions.jsonl`: `32d8d1e61f50fc8f988ae32c85d4e92bfd5df2d39740737b78fdbf2050184b52`; `audit-report.json`: `f2e4ecb0fcafacac03dbf14e977d26a6d61c5321a90aa1c023b88b7f80439aaa`.
- Mẫu audit 30 gồm 14 MATCH và 16 NO_MATCH; theo cửa gồm 4 ID, 9 exact, 1 fuzzy, 16 không qua cửa nào. **0 entries đã được người kiểm xác nhận** trong artifacts này. Mọi artifact còn lại có hash trong `hashes.json`; report lưu cả hash code đã chạy vì code hiện chưa commit.

Để audit: người kiểm đọc raw entry và **toàn bộ** candidate pool, tự xác định đáp án/evidence, rồi mới so với suggestion. Chưa có verified_label/reviewer thật thì `reviewed` vẫn 0. Không nhập 33 suggestions vào CSV manual, không coi review automatic là hoàn tất quota manual, không dùng test để điều chỉnh ngưỡng. KH4 còn cần selection từ Danh và nhãn manual train đã được review; KH3 còn cần đo lỗi/coverage thực nghiệm trước khi khóa production rule.

**Bạn chạy lại các bước trên và xem output có khớp expected không. Nếu lỗi, gửi lệnh, traceback/output và môi trường (bỏ secrets); mình sẽ sửa rồi hướng dẫn kiểm lại.** Code/tests và run thử đã thực hiện; Khánh đã xác nhận kiểm tay đủ 30 entry audit tại mục 8. Việc kiểm module/liên module và nghiệm thu full Milestone 3 vẫn theo tiêu chí từng task.

## 7. KH4 — bộ audit dùng ngay bằng CLI

Không cần copy đoạn Python dài để chuẩn bị audit. CLI thuộc `labelling.py`, chỉ dành cho **train trial**; không thay I/O/pipeline production của Danh. Real pack phải ghi rõ mọi publication thuộc train; missing M1 hoặc tên chưa đủ quy tắc làm bước chuẩn bị báo lỗi, không bỏ record để tạo run thiếu coverage. API chung `suggest_label`/`validate_labels` giữ nguyên.

Bộ đã tạo: `data-M3/runs/khanh/audit-train-v1/`.

| File | Cách dùng |
|---|---|
| `audit-context.jsonl` | Đọc raw entry và toàn bộ candidates để tự xác định đáp án, chưa nhìn dự đoán. Mỗi dòng ứng với một entry trong mẫu cần kiểm. |
| `reviews.jsonl` | **File Khánh đã kiểm**. Hiện đủ 30 dòng MATCH/NO_MATCH, reviewer=Khánh. Bộ mới tạo bằng CLI vẫn khởi tạo toàn bộ PENDING. |
| `suggestions.jsonl` | 33 gợi ý gốc của cascade, chỉ đối chiếu sau khi tự kiểm; không sửa. |
| `audit-manifest.json` | Snapshot, config, seed, keys của mẫu ngẫu nhiên/queue bắt buộc, hash inputs và code. |
| `bibtex.jsonl`, `references.jsonl` | Toàn bộ 33 entries và 15 candidates raw của mẫu train, chỉ đọc. |
| `REVIEW.md` | Hướng dẫn ngắn ngay cạnh file nhập nhãn. |

**Cách điền `reviews.jsonl`:** giữ nguyên `arxiv_id,citation_key,label_source,annotator,rule_version`. Sau khi tự kiểm, sửa status thành MATCH hoặc NO_MATCH, điền groundtruth ID thuộc đúng pool cho MATCH (NO_MATCH để null), `reviewer` là tên người thật đã kiểm, và `evidence` mô tả bằng chứng đã xem. Ca chưa chắc vẫn PENDING và ghi điểm chưa rõ. Không thay source sang manual để cộng vào quota 400 entries. Nếu đang làm bài manual, dùng CSV manual do Danh giao riêng.

Khác với JSON, JSONL có mỗi object trên một dòng; không thêm dấu phẩy giữa các dòng hoặc bọc toàn file bằng `[]`. Lỗi cú pháp sẽ có đường dẫn và số dòng. Chỉ sửa `reviews.jsonl`; `hashes.json` của bundle ghi hash ban đầu, còn report sau review ghi hash nội dung reviews thực tế đã dùng.

Để tạo lại một bộ mới từ repo root (đường dẫn output phải chưa tồn tại):

```powershell
.venv/Scripts/python.exe -m src.matching.labelling prepare-audit --pack data-M3/khanh/real_train --output data-M3/runs/khanh/audit-train-v2 --sample-size 30 --seed 42
```

Config mặc định của CLI là lựa chọn Khánh đã chốt: `khanh-cascade-trial-v1`, title Jaccard ≥0,90, bỏ điều kiện năm, NO_MATCH automatic có audit. Có thể truyền `--title-threshold`/`--rule-version` khi làm thí nghiệm train đã thống nhất; không coi tham số khác là quyết định mới đã được owner duyệt.

Sampling: lấy ngẫu nhiên không hoàn lại từ danh sách entry keys đã sort, dùng seed đã ghi; **thêm tất cả gợi ý PENDING** vào queue bắt buộc dù không nằm trong mẫu ngẫu nhiên. Vì vậy số dòng reviews có thể lớn hơn sample-size. Report tách metrics của mẫu random và toàn bộ review đã hoàn tất; không gộp việc kiểm thêm ca khó thành mẫu đại diện vô điều kiện. Mẫu hiện tại không có suggestion PENDING nên queue là 30 dòng.

Sau khi điền một phần hoặc toàn bộ bộ v1, chạy:

```powershell
.venv/Scripts/python.exe -m src.matching.labelling finish-audit --audit data-M3/runs/khanh/audit-train-v1 --output data-M3/runs/khanh/audit-after-your-review-v1
```

Không cần đợi điền hết mới kiểm file. Lệnh từ chối completed review thiếu reviewer/evidence độc lập, MATCH ngoài pool, duplicate/thiếu dòng hoặc đổi provenance; file raw/suggestions bị sửa thì lỗi checksum. File PENDING vẫn được giữ là chưa review. Output luôn là thư mục mới, không ghi đè input hay run trước.

Output gồm:

- `audit-report.json`: reviewed/remaining counts, reviewers, metrics của dự đoán **trước khi sửa theo review**, breakdown theo cửa, coverage và giới hạn.
- `labels-after-review.jsonl`: bản sao 33 gợi ý với những review đã hoàn tất được áp dụng; giữ source automatic, annotator/rule version ban đầu và cả evidence gốc + evidence reviewer. Đây vẫn là artifact train thử nghiệm, không phải nhãn production đã duyệt.
- `remaining-review.jsonl`: các yêu cầu còn PENDING. Report hiện hành có 0 dòng còn chờ.
- `disagreements.jsonl`: dự đoán gốc và kết quả người kiểm khi khác nhau.
- `reviews-used.jsonl` và `hashes.json`: bản nhập đã dùng và hash artifacts để đối chiếu.

Metric được định nghĩa rõ:

- Precision = số MATCH dự đoán đúng ID / số MATCH dự đoán đã được người kiểm kết luận. Không có mẫu ở mẫu số → null.
- MATCH sai ID hoặc người kiểm kết luận NO_MATCH → false positive. MATCH sai ID đồng thời là false negative; NO_MATCH trong khi người kiểm tìm được MATCH cũng là false negative. `false_negatives_on_decided` chỉ xét những dự đoán đã quyết định, không gộp PENDING.
- PENDING của cascade là abstention, đếm riêng; PENDING ở reviews chưa có đáp án nên không tham gia metric.
- Accuracy và metric chỉ mô tả tập **đã kiểm xong**, không suy ra chất lượng toàn corpus khi sample còn thiếu hoặc chỉ là pilot. Report luôn ghi `production_ready=false`, `acceptance=NOT_ASSESSED`; việc khóa rule/quota cần quy trình thực nghiệm của nhóm.

**Expected/actual đã chạy bằng CLI:** `finish-audit` trên template chưa điền tạo `data-M3/runs/khanh/audit-initial-report-v1/`, có 0 reviewed / 30 remaining, precision=null, false positives/false negatives=null; 33 gợi ý ban đầu không đổi. Không báo accuracy 0 hoặc 100% giả.

Test bình thường có đáp án synthetic kiểm bằng tay: 3 MATCH dự đoán đã được review, chỉ 1 đúng ID → precision=1/3; có 2 false positives, 2 false negatives trên dự đoán đã quyết định; 1 abstention đếm riêng. Test còn xác nhận review sửa MATCH→NO_MATCH giữ source/rule/evidence, không sửa suggestions gốc. Các completed labels này chỉ có trong thư mục test tạm, **không ghi vào audit thật**.

```powershell
.venv/Scripts/python.exe -m pytest tests/test_m3_labelling.py -k AuditTests -q
```

Bạn tự kiểm bằng cách mở `audit-initial-report-v1/audit-report.json` trước, rồi điền **một entry đã thực sự đối chiếu** trong `audit-train-v1/reviews.jsonl` và chạy lệnh finish với output mới. Expected: completed_reviews tăng lên 1, remaining_reviews giảm còn 29; metric tính theo câu trả lời thật bạn vừa nhập. Nếu status đã hoàn tất nhưng reviewer/evidence còn trống/placeholder, phải báo lỗi có key. Các ca khó không chắc tiếp tục PENDING.

Phần code/tooling KH4 đã chạy pilot; Khánh xác nhận đã kiểm xong 30 entry trong mẫu train. KH4 toàn nhóm/C1 còn cần selection, dữ liệu và quota tương ứng từ Danh; việc xác nhận mẫu này chưa nghiệm thu toàn bộ các task đó.

## 8. Kết quả Khánh kiểm thủ công đủ 30 entries

Ngày 15/11/2026, Khánh xác nhận trong phiên làm việc đã tự kiểm thủ công toàn bộ 30 entries của mẫu audit. Đã cập nhật reviewer=Khánh cho đủ 30 dòng, bỏ các ghi chú chờ xác nhận đã hết hiệu lực, giữ nguyên status/groundtruth đã điền và tính lại report. Các gói nháp hỗ trợ cũ đã được dọn theo yêu cầu của Khánh.

| Kết quả | Giá trị |
|---|---|
| Người kiểm | Khánh |
| Required/completed/remaining | 30 / 30 / 0 |
| Kết luận trong mẫu đã kiểm | 15 MATCH, 15 NO_MATCH |
| Precision của cascade trên MATCH được kiểm | 14/14 = 1,0 |
| Accuracy trên 30 quyết định được kiểm | 29/30 ≈ 96,67% |
| False positives / false negatives trên quyết định đã kiểm | 0 / 1 |
| Entry khác dự đoán ban đầu | `abaskohi2022utnlp_2`: NO_MATCH → MATCH `2204.08198` |

Files hiện hành:

- `data-M3/runs/khanh/audit-train-v1/reviews.jsonl`: 30 kết luận do Khánh xác nhận.
- `data-M3/runs/khanh/audit-train-v1/KET_QUA_KIEM_TAY.md`: danh sách kết luận từng entry và evidence để đọc lại.
- `data-M3/runs/khanh/audit-completed-v1/audit-report.json`: số liệu tính từ 30 reviews hiện hành.
- `data-M3/runs/khanh/audit-completed-v1/labels-after-review.jsonl`: đủ 33 labels của mẫu sau khi áp dụng 30 reviews, gồm 16 MATCH và 17 NO_MATCH; 3 dòng ngoài mẫu audit giữ kết quả automatic chưa được reviewer kiểm.
- `data-M3/runs/khanh/audit-completed-v1/disagreements.jsonl`: lưu dự đoán gốc và kết luận người kiểm khác nhau.
- `data-M3/runs/khanh/audit-completed-v1/hashes.json`: hashes artifacts sau cập nhật. Các report initial/kiểm một entry trước đó vẫn là lịch sử tại thời điểm tạo, không phải kết quả hiện hành.

`label_source=automatic` và rule version được giữ theo nguồn pool ban đầu; reviewer ghi người đã kiểm. Cách này không đổi quota manual hay schema chung. Precision 14/14 mô tả mẫu được kiểm, chưa chứng minh đạt 98% trên toàn corpus; rule vẫn là trial và chưa tự tick nghiệm thu KH4/C1 toàn nhóm.
