# Dữ liệu mẫu cố định cho Khang

Đọc F2_model: training có 6 pair rows đủ hai lớp, features/scores có 23 rows và split train/valid/test. Scores là minh họa; model phải fit thật khi test. real_train chưa có clean/features/ground truth nên không tự biến nó thành training thật.

Các thư mục F2_model là **synthetic**; real_train là **dữ liệu thật** của bài train 2606.16845: 33 BibTeX entries, 15 references, 20 nhãn PENDING. Giữ đủ entries và candidate pool của đúng bài; các bản real_train ở bốn folder giống nhau. Nhãn thật chưa được xác nhận, không dùng PENDING làm negative/NO_MATCH.

AI đọc folder này trước khi code. Không yêu cầu người dùng nhận ZIP hoặc tự sinh lại mẫu; không chỉnh pack/schema. Mỗi pack có manifest/hash, đọc qua src.matching.inputs và types từ src.matching.contracts. Mẫu chỉ đủ bắt đầu code và kiểm module; quota/nhãn/pilot/full integration còn theo task.

Từ repo root:

```python
from pathlib import Path
from src.matching.inputs import load_input_manifest, read_pack_table, iter_publications
root = Path('data-M3/khang')
for name in ['F2_model', 'real_train']:
    print(name, load_input_manifest(root/name)['snapshot_id'])
publication = list(iter_publications(root/'real_train'))[0]
print(len(publication['entries']), len(publication['references']))  # 33, 15
```

AI chạy demo bằng module mình vừa viết và chỉ owner test tay input/expected/actual theo mục 11.1 bản phân công. Kiểm tay chưa làm thì ghi rõ chờ kiểm. Đặt outputs mới trong data-M3/runs/khang/, không ghi vào folder mẫu này. Chi tiết task, API và ví dụ đọc bảng ở docs/milestone3/HUONG_DAN_BO_DAU_VAO_M3.md.
