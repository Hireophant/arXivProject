# Bộ đầu vào M3 dùng chung — đã chuẩn bị ngày 14/11/2026

## 1. Lấy gì để bắt đầu?

Code chung đã có trong `src/matching/contracts.py`, `inputs.py`, `samples.py`. Bộ dữ liệu cục bộ nằm ở **`data/milestone3/team-inputs-v2/`**; file ZIP bàn giao là **`data/milestone3/M3_TEAM_INPUTS_v2.zip`**. Dữ liệu nằm ngoài Git; khi gửi cho đồng đội, gửi ZIP cùng revision code hiện có, không yêu cầu họ tự dựng định dạng.

```text
team-inputs-v2/
  README.md
  F0_raw/                 # Khánh: EntryRow/ReferenceRow/LabelRow tổng hợp
    manifest.json
    tables/{bibtex,references,labels}.jsonl
  F1_clean/               # Nguyên: raw registry + CleanEntry/CleanReference mẫu
    manifest.json
    tables/*.jsonl
  F2_model/               # Khang: raw registry + features/training/scores/labels mẫu
    manifest.json
    tables/*.jsonl
  real_m2/                # Dữ liệu BibTeX thật từ ZIP, chưa có M1
    manifest.json
    tables/{bibtex,references,labels}.jsonl
  annotations/
    danh.csv              # 100 entries PENDING
    khanh.csv             # 100 entries PENDING
    nguyen.csv            # 100 entries PENDING
    khang.csv             # 100 entries PENDING
  selections/
    publications.csv      # 185 bài sơ bộ, chưa khóa
    manual_entries.csv    # 400 entry keys, 20/bài
```

F0/F1/F2 là **synthetic**, không phải nhãn/kết quả thật. Các publication giả `2606.10001` đến `2606.10005` chỉ dùng kiểm interface. F2 là ma trận feature viết sẵn riêng cho Khang test việc nhận dữ liệu; **không lấy F2 làm expected output của thuật toán Nguyên trên F1**. Ba gói đều có manifest/hash riêng và không cần cleaner/feature/model của người khác. Bản v2 bổ sung split tổng hợp và các kiểm tra chéo sau review; bản v1 cục bộ được giữ nguyên, không còn là bản bàn giao khuyến nghị.

`real_m2` có 54.969 entries thuộc 1.305 bài BibTeX không rỗng; không đại diện toàn bộ 1.667 bài hay toàn corpus nhóm. Chỉ đổi publication ID dash → dot trên bản làm việc, giữ citation key/metadata và 9 year đáng nghi nguyên giá trị. Mapping nguồn và quality issues nằm trong `manifest.metadata`. Có 400 labels PENDING tương ứng manual selection; các entries khác chưa có nhãn. Bảng references hiện rỗng **vì M1 chưa được cung cấp**, không phải đã kiểm không có candidates. Mọi bài thật mang `MISSING_M1`.

## 2. Chuẩn nào được dùng?

- Records là Python dict theo các `TypedDict` trong `contracts.py`; null dùng `None`, authors là `list[str]`, key entry là `(arxiv_id,citation_key)`, key pair thêm `ref_arxiv_id`.
- Schema/runtime validation dùng một nguồn `TABLE_SPECS`; `parquet_schema(table)` sinh schema PyArrow tương ứng, tránh mỗi owner tự chọn kiểu khác.
- Gói bàn giao dùng **UTF-8 JSONL + manifest SHA-256**, version `m3-jsonl-pack-1.0`, contract `m3-contract-1.0`. Có thể đọc bằng Python chuẩn, không cần pandas/PyArrow để code unit tests.
- Config dùng dataclass (`MatcherConfig`, `ModelConfig`, `RunConfig`, `ModelBundle`); Row dùng TypedDict. Import từ code chung, không tự tạo bản sao types.
- CSV nhãn dùng UTF-8 BOM để mở được trong bảng tính; ô nullable trống sẽ đọc thành None. Không điền chuỗi `None`/`null` vào ô ID. Status giữ rõ MATCH/NO_MATCH/PENDING.
- Parquet vẫn là định dạng nguồn M2 và định dạng **nộp cuối**; JSONL ở đây là gói phát triển portable. D2 còn việc nối M1 và hoàn thiện adapter production/snapshot 5 bảng; không tự gọi gói hiện tại là input train đã đầy đủ.

## 3. Cách đọc cho từng người

Chạy từ repo root; giải nén ZIP để có `data/milestone3/team-inputs-v2/`. Ví dụ không chạy nghiệp vụ của module chưa triển khai.

### Khánh — raw records và dữ liệu thật cho cleaning

```python
from pathlib import Path
from src.matching.inputs import iter_publications, read_pack_table

ROOT = Path('data/milestone3/team-inputs-v2')
examples = read_pack_table(ROOT / 'F0_raw', 'bibtex')
candidate_examples = read_pack_table(ROOT / 'F0_raw', 'references')

# Chỉ cho phát triển cleaning. Không gọi matcher với các bài MISSING_M1.
for publication in iter_publications(ROOT / 'real_m2', allow_missing_m1=True):
    entries = publication['entries']
    # clean_entry(entry) do Khánh triển khai, giữ đúng CleanEntry.
```

`iter_publications(ROOT/'real_m2')` mặc định báo lỗi `MISSING_M1`: đây là chặn nhầm dữ liệu thiếu thành no-match. Trong F0 có một ca `READY_EMPTY` thật sự được fixture xác minh để test sự khác nhau này.

### Nguyên — clean records mẫu, không chờ Khánh

```python
from pathlib import Path
from src.matching.inputs import read_pack_table
from src.matching.contracts import FEATURE_COLUMNS, validate_records

ROOT = Path('data/milestone3/team-inputs-v2/F1_clean')
entries = read_pack_table(ROOT, 'clean_entries')
references = read_pack_table(ROOT, 'clean_references')
validate_records('clean_entries', entries)
# build_features(entries, references) do Nguyên triển khai.
# Nhớ chỉ ghép cùng publication; output có đúng FEATURE_COLUMNS.
```

### Khang — feature/nhãn mẫu, không chờ hai bạn

```python
from pathlib import Path
from src.matching.inputs import read_pack_table, load_input_manifest
from src.matching.contracts import FEATURE_COLUMNS, ModelConfig

ROOT = Path('data/milestone3/team-inputs-v2/F2_model')
features = read_pack_table(ROOT, 'features')
training = read_pack_table(ROOT, 'training')  # có 0/1; không chứa PENDING
labels = read_pack_table(ROOT, 'labels')      # phân biệt NO_MATCH với PENDING
entries = read_pack_table(ROOT, 'bibtex')     # registry giữ cả entry 0 candidates
scores = read_pack_table(ROOT, 'scores')     # điểm minh họa để test ranking
partitions = load_input_manifest(ROOT)['metadata']['partition_by_id']
selected_entries = [r for r in entries if r['arxiv_id'] in partitions]
valid_features = [r for r in features if partitions[r['arxiv_id']] == 'valid']
test_features = [r for r in features if partitions[r['arxiv_id']] == 'test']
config = ModelConfig()
X = [[r[name] for name in FEATURE_COLUMNS] for r in training]
y = [r['label'] for r in training]
# fit_model/rank_candidates/evaluate_mrr do Khang triển khai.
```

F2 có train ở `2606.10001`, valid ở `2606.10004`, test ở `2606.10005` và bài empty `2606.10002`; bài missing M1 `2606.10003` không thuộc split, dùng làm negative test của input adapter. Training rows chỉ từ train, còn features có đủ ba tập. Đây là mẫu nhỏ kiểm interface/luồng học, không đo khả năng tổng quát hóa, không thay split thật. ModelConfig mặc định LR không có nghĩa model đã train hay cấu hình được tối ưu.

### Cả bốn — gán tay phần mình

CSV trong `annotations/` dùng **đúng cột LabelRow**, có annotator được điền theo phân công. Giữ key; chỉ cập nhật status/groundtruth/evidence/reviewer sau khi có candidates và kiểm bằng chứng. Vì thiếu M1, hiện chưa thể gán đáp án đáng tin chỉ từ các CSV này.

```python
from pathlib import Path
from src.matching.inputs import read_annotation_csv

labels = read_annotation_csv(Path('data/milestone3/team-inputs-v2/annotations/khanh.csv'))
# Reader kiểm cột, kiểu, status/null và duplicate keys.
# Sau khi có M1, KH2 validator còn phải kiểm candidate membership/evidence.
```

## 4. Tránh conflict khi tích hợp

1. Ba bạn chỉ import `contracts.py`/`inputs.py`; không sửa schema/helper chung. Danh quản lý `samples.py` và pack format.
2. Owner triển khai các API trong hợp đồng; nhận/trả records thuần, không hardcode đường dẫn ZIP/Drive hay đọc nhãn trong features.
3. Không edit `manifest.json` hoặc JSONL trong pack. Muốn đổi dữ liệu/schema thì hỏi lead, tạo pack version mới; checksum mismatch phải báo, không bỏ validator cho chạy.
4. Mẫu synthetic chỉ đi trong tests/dev, không fallback khi thiếu dữ liệu thật. Metadata `synthetic` được lưu trong manifest từng gói.
5. Mỗi người giữ file CSV của mình; Khánh/Danh merge bằng entry keys, không dùng vị trí hàng Excel. Không sửa key hay điền PENDING thành NO_MATCH để đủ quota.
6. Quyết định chưa rõ Q1–Q4 vẫn hỏi owner. Bộ input chuẩn không chốt thay fuzzy threshold, missing-year policy hay đáp án.

## 5. Kiểm và tạo lại

Unit tests không cần corpus/dependencies ngoài Python:

```powershell
python -m unittest discover -s tests -p test_m3_inputs.py -v
```

Sinh chỉ F0/F1/F2 ở một thư mục **mới**:

```powershell
python -m src.matching.samples --output data/milestone3/team-inputs-dev
```

Sinh kèm BibTeX thật (cần PyArrow trong môi trường theo requirements), dùng output mới nếu v2 đã tồn tại:

```powershell
python -m src.matching.samples --output data/milestone3/team-inputs-v3 --m2-tables data/milestone3/input_sample/full/tables --manual-template data/milestone3/manual_annotation_template.csv --publications data/milestone3/provisional_publications.csv
```

Kiểm pack sau copy/giải nén:

```python
from pathlib import Path
from src.matching.inputs import load_input_manifest
root = Path('data/milestone3/team-inputs-v2')
for name in ('F0_raw', 'F1_clean', 'F2_model', 'real_m2'):
    manifest = load_input_manifest(root/name)
    print(name, manifest['snapshot_id'], manifest['synthetic'])
```

Validator kiểm columns/types, finite/ranges, keys, hashes/inventory, cross-publication pairs, readiness và trạng thái nhãn. Nó không chứng minh title/year/ground truth đúng về nội dung; audit M2 và KH2/KH4 vẫn phải làm. CSV selections/annotations là biểu mẫu làm việc ngoài các pack bất biến; lead kiểm lại khi nhập nhãn/khóa split.
