# Dữ liệu mẫu M3 cố định theo người

## 1. Bắt đầu bằng folder đã có trong repo

Các folder mẫu nhỏ dưới đây đã được chuẩn bị sẵn, được phép đưa lên Git cùng code. Đồng đội lấy revision có các folder này rồi mở repo trong AI coding tool và copy prompt đúng tên ở mục 13 bản phân công. **Không cần nhận ZIP, không yêu cầu AI tự sinh lại input.** AI phải đọc README trong folder của owner, kiểm manifest rồi dùng trực tiếp dữ liệu ở đó.

| Người | Folder | Mẫu để code ngay | Dữ liệu thật kèm theo |
|---|---|---|---|
| Khánh | `data-M3/khanh/` | `F0_raw`: 11 entries, 5 reference rows, 11 labels synthetic | `real_train`: 33 entries, 15 references, 20 PENDING |
| Nguyên | `data-M3/nguyen/` | `F1_clean`: 11 clean entries, 5 clean references và raw registry tương ứng | Cùng mẫu `real_train` |
| Khang | `data-M3/khang/` | `F2_model`: 23 feature rows, 6 training rows đủ nhãn 0/1, 23 scores minh họa, labels/registry/split | Cùng mẫu `real_train` |
| Danh | `data-M3/danh/` | F0_raw + F1_clean + F2_model để kiểm interface/tích hợp | Cùng mẫu `real_train` |

Mỗi pack có `manifest.json` và `tables/*.jsonl`; schema, hashes, nguồn và readiness được lưu ngay trong manifest. README riêng nêu nhiệm vụ/cách đọc cho từng người. Output demo/run mới lưu dưới `data-M3/runs/<tên>/`, **không ghi vào folder mẫu**. Corpus, ZIP nguồn và outputs lớn vẫn ngoài Git.

Folder mẫu được chia theo owner để ai cũng có input cố định ngay từ đầu. Tất cả dùng chung `m3-contract-1.0`, không phải bốn schema khác nhau. Nếu clone/pull chưa có folder, AI nhắc owner lấy đúng revision/nhờ Danh bổ sung file; không tự dựng một bộ input khác hoặc yêu cầu các ZIP tham khảo của lead.

## 2. Phân biệt dữ liệu thật và dữ liệu kiểm interface

**`real_train`** là cùng một mẫu raw thật cho bốn người: bài train `2606.16845`. Giữ **toàn bộ 33 entries và 15 candidates của đúng bài**; không lấy cả acc/corpus, không cắt candidate pool để làm matching dễ hơn. 20 dòng manual labels đều PENDING, chưa có đáp án được xác nhận; không tính vào quota hoàn tất, không dùng làm negative/NO_MATCH hay train model thật.

Đã đối chiếu rows với dữ liệu trong `preparationM2-20261108T012701Z-1-001.zip` và `Milestone2-20261112T120014Z-1-001.zip`: M1 fetch success/pagination complete; M2 có marker export-ready; chỉ chuẩn hóa publication/candidate ID trên bản mẫu, không sửa title/authors/year. Sources/hashes/giới hạn nằm trong manifest. Mẫu dùng working JSONL M2; kiểm tương đương từng giá trị với Parquet production vẫn thuộc D2.

**F0/F1/F2 là synthetic cố định** để mỗi người code/test độc lập, đã được chuẩn bị sẵn. F1 không phải output của cleaner thật; F2 không phải feature expected khi chạy F1 và không phải kết quả model thật. Vì chưa có các implementation và ground truth thật, không thể lấy raw ZIP rồi giả danh dữ liệu đã clean/feature/gán nhãn. Thông tin synthetic được lưu trong từng manifest.

- Khánh dùng F0 để kiểm các ca ID/missing/label; dùng real_train để xem cleaning trên raw thật.
- Nguyên dùng F1 để tính 7 features ngay, không cần đợi cleaner. Khi Khánh giao cleaner thật mới dùng real_train để pilot luồng raw → clean → feature; không tự viết cleaner thay.
- Khang dùng F2 train/score/rank/evaluate bằng code mình viết. Training có đủ hai lớp, chỉ từ train. Scores có sẵn là minh họa để kiểm ranking, không phải output bắt buộc của model. Dữ liệu thật chưa có ground truth/features thì chưa gọi là train/đánh giá thật.
- Samples đủ bắt đầu phát triển module và demo, không bao phủ mọi test mà task yêu cầu. Owner bổ sung tests/ca biên trên bản copy records trong test của mình, không sửa hay sinh lại pack dùng chung.

## 3. Schema và cách đọc

Import types/config từ `src.matching.contracts`, reader từ `src.matching.inputs`. Records là dict, authors là list[str], null là None; entry key `(arxiv_id,citation_key)`, pair key thêm `ref_arxiv_id`. Một nguồn schema duy nhất `TABLE_SPECS`, schema Parquet qua `parquet_schema(table)`. Pack `m3-jsonl-pack-1.0` là UTF-8 JSONL + manifest SHA-256; định dạng nộp cuối vẫn Parquet.

Chạy từ repo root, Python 3.11+; đọc samples/kiểm input chỉ cần stdlib:

```python
from pathlib import Path
from src.matching.inputs import load_input_manifest, read_pack_table, iter_publications
from src.matching.contracts import FEATURE_COLUMNS, validate_records

# Khánh
root = Path('data-M3/khanh')
load_input_manifest(root/'F0_raw')
entries = read_pack_table(root/'F0_raw', 'bibtex')
references = read_pack_table(root/'F0_raw', 'references')
labels = read_pack_table(root/'F0_raw', 'labels')

# Nguyên
root = Path('data-M3/nguyen')
entries = read_pack_table(root/'F1_clean', 'clean_entries')
references = read_pack_table(root/'F1_clean', 'clean_references')
validate_records('clean_entries', entries)

# Khang
root = Path('data-M3/khang')
training = read_pack_table(root/'F2_model', 'training')
features = read_pack_table(root/'F2_model', 'features')
labels = read_pack_table(root/'F2_model', 'labels')
registry = read_pack_table(root/'F2_model', 'bibtex')
scores = read_pack_table(root/'F2_model', 'scores')
partitions = load_input_manifest(root/'F2_model')['metadata']['partition_by_id']
selected_registry = [r for r in registry if r['arxiv_id'] in partitions]
# Chỉ training vào fit_model; features có cả train/valid/test, phải lọc khi dùng.

# Mẫu raw thật: đổi root sang folder của người đang làm
publication = list(iter_publications(root/'real_train'))[0]
print(len(publication['entries']), len(publication['references']))  # 33, 15
```

F0/F1/F2 có cả missing-M1 case để test adapter; `iter_publications` sẽ từ chối nếu đọc cả pack synthetic đó theo mặc định. Dùng `read_pack_table` để lấy records test như ví dụ. Riêng real_train là READY, đọc bình thường. F2 split: train `2606.10001`, valid `2606.10004`, test `2606.10005` và verified-empty `2606.10002`; missing `2606.10003` nằm ngoài split.

Không sửa pack/schema/manifest. Khi test case lỗi, copy records trong bộ nhớ rồi thay trường để thử; output đi vào thư mục run riêng. Kiểm lại mọi folder mẫu bằng:

```bash
python -m unittest discover -s tests -p test_m3_inputs.py -v
```

## 4. AI phải hướng dẫn người phụ trách kiểm lại

Copy nguyên prompt đúng tên ở mục 13 bản phân công. AI đọc plan → hợp đồng/schema/API → tài liệu này → README folder mẫu của owner → câu trả lời checklist; chỉ sửa file được giao. Không tự quyết fuzzy/NO_MATCH/year policy đang chờ Q1–Q3.

Sau mỗi task, AI làm mục 11.1 bản phân công: chạy tests và demo implementation thật, đưa lệnh copy chạy được, input/expected/actual, nơi xem output và một ca biên. Nhắc owner tự chạy lại, đổi một input trên bản copy và báo kết quả. Chưa có kiểm tay thì ghi “code/tests xong, chờ owner kiểm tay”, không tự tick nghiệm thu. Test mẫu pass không thay integration D4 hoặc nghiệm thu nhãn/corpus thật.

## 5. Dữ liệu chạy cuối vẫn theo task D2/D3

Nhóm có 4 người × 5.000 = **20.000 bài**, mỗi người 3 acc. Với manual=20, automatic tối thiểu **1.998 bài**, gán mọi entry; valid/test mỗi tập 4 manual+4 automatic. Một bài train mẫu không thay quota này.

Nguồn preparationM2 của acc Danh có 1.667 paper metadata, 28.330 reference rows; 1.434 READY, 231 READY_EMPTY, hai S2 not_found (`2606.15982`, `2606.16908`) bị chặn. Lead còn kiểm/gộp đủ 12 acc, adapter Parquet và khóa selections/nhãn production. Các ZIP nguồn chỉ dùng đọc/kiểm cục bộ và vẫn được ignore.
