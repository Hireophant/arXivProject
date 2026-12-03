# Dữ liệu mẫu cố định cho Nguyên

Đọc F1_clean/clean_entries và clean_references để tính 7 features ngay. Đây là clean records tổng hợp đã chuẩn bị sẵn, không phải output cleaner thật. Chạy bước cleaning trước khi dùng dữ liệu raw trong real_train để tạo đặc trưng.

Các thư mục F1_clean là **synthetic**; real_train là **dữ liệu thật** của bài train 2606.16845: 33 BibTeX entries, 15 references, 20 nhãn PENDING. Giữ đủ entries và candidate pool của đúng bài; các bản real_train ở bốn folder giống nhau. Nhãn thật chưa được xác nhận, không dùng PENDING làm negative/NO_MATCH.

Mỗi pack có manifest và hash. Dùng `src.matching.inputs` để đọc và kiểm tra dữ liệu.

Từ repo root:

```python
from pathlib import Path
from src.matching.inputs import load_input_manifest, read_pack_table, iter_publications
root = Path('data-M3/nguyen')
for name in ['F1_clean', 'real_train']:
    print(name, load_input_manifest(root/name)['snapshot_id'])
publication = list(iter_publications(root/'real_train'))[0]
print(len(publication['entries']), len(publication['references']))  # 33, 15
```

Ghi kết quả chạy thử vào `data-M3/runs/nguyen/`. Xem [hướng dẫn bộ đầu vào](../../docs/milestone3/HUONG_DAN_BO_DAU_VAO_M3.md) và [handoff M3 đã khóa](../handoff/m3-submission-20261130/README.md).
