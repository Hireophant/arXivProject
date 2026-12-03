# Dữ liệu mẫu cố định cho Danh

Dùng F0_raw/F1_clean/F2_model để kiểm contract và tích hợp từng phần; dùng real_train làm dữ liệu kiểm tra đầu vào thật. Synthetic không thay full-corpus acceptance.

Các thư mục F0_raw, F1_clean, F2_model là **synthetic**; real_train là **dữ liệu thật** của bài train 2606.16845: 33 BibTeX entries, 15 references, 20 nhãn PENDING. Giữ đủ entries và candidate pool của đúng bài; các bản real_train ở bốn folder giống nhau. Nhãn thật chưa được xác nhận, không dùng PENDING làm negative/NO_MATCH.

Mỗi pack có manifest và hash. Dùng `src.matching.inputs` để đọc và kiểm tra dữ liệu.

Từ repo root:

```python
from pathlib import Path
from src.matching.inputs import load_input_manifest, read_pack_table, iter_publications
root = Path('data-M3/danh')
for name in ['F0_raw', 'F1_clean', 'F2_model', 'real_train']:
    print(name, load_input_manifest(root/name)['snapshot_id'])
publication = list(iter_publications(root/'real_train'))[0]
print(len(publication['entries']), len(publication['references']))  # 33, 15
```

Ghi kết quả chạy thử vào `data-M3/runs/danh/`. Xem [hướng dẫn bộ đầu vào](../../docs/milestone3/HUONG_DAN_BO_DAU_VAO_M3.md) và [handoff M3 đã khóa](../handoff/m3-submission-20261130/README.md).
