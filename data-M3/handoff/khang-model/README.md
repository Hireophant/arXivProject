# Khang · M3.3 · chạy thử trên corpus thật

Chạy từ nhánh Nguyên tại `a1dc757`, trên 2.018 bài trong selection đã khóa của inventory 20.000 bài. Đọc trực tiếp shard BibTeX và references trong snapshot corpus 19/11, dùng bốn CSV manual đã điền và automatic v3 phát hành cùng commit. SHA-256 của 90.400 nhãn sau khi ghép trùng với staging manifest của Nguyên. Các CSV nguồn giữ nguyên. `labels.jsonl.gz` chứa bản ghép riêng, giữ annotator, reviewer, evidence và rule version theo từng dòng.

Lần này dùng metadata đang có trong snapshot đã hash. Luồng model không áp dụng lại overlay M2 cục bộ của ba bài được đề cập trong script export của Nguyên. Nhóm có thể chạy lại trên một đợt bàn giao đồng bộ sau khi ổn định corpus. Split test này đã được chấm trong lần chạy thử. Nếu nhóm tiếp tục đổi model sau khi biết điểm, cần ghi nhận việc dùng lại split hoặc thống nhất một test mới trước khi báo điểm chính thức.

## Kết quả

| Tập / nguồn | Bài | Entries có nhãn | MATCH ở hạng 1 | Tổng reciprocal rank | MRR@5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Valid · manual | 4 | 80 | 43 | 43 | 0,537500 |
| Valid · automatic | 4 | 235 | 97 | 97 | 0,412766 |
| Valid · tổng | 8 | 315 | 140 | 140 | 0,444444 |
| Test · manual | 4 | 80 | 43 | 43 | 0,537500 |
| Test · automatic | 4 | 168 | 102 | 102 | 0,607143 |
| Test · tổng | 8 | 248 | 145 | 145 | 0,584677 |

Baseline theo hợp đồng và 10 cấu hình học máy đạt cùng điểm validation. Các cấu hình gồm ba Logistic Regression, hai XGBoost classifier, hai LambdaMART, hai Extra Trees và một Histogram Gradient Boosting. Toàn bộ ứng viên của từng entry được xếp hạng khi chấm. Với bảy đặc trưng của nhóm và seed 42, train giữ mọi positive, tối đa bốn negative có điểm baseline cao nhất và tối đa bốn negative ngẫu nhiên còn lại cho mỗi entry có nhãn. Train thực dùng 586.256 cặp, gồm 35.071 positive.

Một lượt chọn ban đầu xếp baseline đầu tiên khi hòa. Sau khi thấy tất cả cùng chạm trần validation, nhóm chạy lại bước chọn với quy tắc ưu tiên estimator đã fit khi hòa baseline, rồi lấy cấu hình học đầu tiên trong thứ tự đã định. Cả hai lượt đều chỉ chấm validation. **Logistic Regression, C=1, không dùng class weight** được khóa trước lần chấm test. Baseline và model đã khóa đạt cùng điểm trên test. Mỗi NO_MATCH đóng góp 0 theo hợp đồng. Validation đạt trần 140/315. Trên test có 146 MATCH và 102 NO_MATCH, nên trần là 146/248 (0,588710). Cả model và baseline đều đưa 145 MATCH lên hạng 1. Trường hợp manual còn lại, bài `2606.18172`, key `Büyükçolaka`, có đáp án `2512.12231` đứng thứ 11 trong 11 ứng viên. Cả 11 cặp có cùng vector bảy đặc trưng, thiếu tiêu đề và có các điểm tương đồng bằng 0, nên thứ tự do quy tắc phá hòa theo ID quyết định. Kết quả phản ánh khả năng xếp hạng trên tám bài mỗi split, chưa chứng minh lợi thế của model học so với baseline hay khả năng phân loại NO_MATCH.

## Artifacts bàn giao

- [Bảng so cấu hình và điểm validation](validation.json) ghi tham số từng mô hình, số entries, tử số và mẫu số theo nguồn.
- [Manifest khóa](frozen.json) chứa tên model, mốc khóa, seed, thứ tự feature, phiên bản dependency, hash đầu vào, code và model.
- [Các model](models/) gồm toàn bộ 10 estimator đã fit và bundle mô tả baseline. Mỗi file joblib là một dict gồm `estimator`, `columns`, `config`, `name` và `seed`. Baseline tính từ công thức cố định trong runner. Model được chọn nằm ở [lr-1-plain.joblib](models/lr-1-plain.joblib).
- [Manifest lần chạy](run_manifest.json) ghi điểm test của model và baseline cùng hash Parquet tương thích với `verify_prediction_handoff` của Nguyên.
- [Predictions](predictions/predictions.parquet) có 90.171 dòng train, 542 valid và 360 test. Tổng số dòng bao gồm cả BibTeX entry chưa gán nhãn. Các danh sách xếp hạng được tạo trước khi join ground truth.

## Chạy lại từ thư mục gốc repo

Dùng Python 3.13.9. Tại lần chạy này NumPy 2.2.1, scikit-learn 1.7.2, xgboost-cpu 3.1.3, joblib 1.5.2 và PyArrow 21.0.0. Có thể cài với:

```powershell
python -m pip install numpy==2.2.1 scikit-learn==1.7.2 xgboost-cpu==3.1.3 joblib==1.5.2 pyarrow==21.0.0
```

Giải nén [gói corpus](../khanh-20261119/README.md) và giữ `common_inventory.csv` cạnh thư mục `corpus`. Chạy lần lượt, dừng nếu một lệnh báo lỗi.

```powershell
$corpusPath = 'data-M3/workspace/khanh-20261119/corpus'
python -m scripts.run_m3_khang prepare --corpus $corpusPath
python -m scripts.run_m3_khang select --corpus $corpusPath
python -m scripts.run_m3_khang final --corpus $corpusPath
```

`prepare` kiểm hash, quota, nguồn nhãn và reviewer, tạo cache feature cục bộ và bản ghép nhãn. `select` chỉ fit train, chấm valid rồi ghi manifest khóa. `final` đối chiếu lại đầu vào, code, dependency, cache và model, load bundle đã chọn, chấm test và xuất predictions. Các lần chạy dùng cùng đường dẫn đầu ra để thay kết quả cũ. Có thể đổi bằng `--output` và `--cache`. Khi nhóm có bản bàn giao mới, truyền thêm `--locked`, `--release` và `--manual` tương ứng trong cả ba lệnh. Demo F2 chạy riêng qua `python -m tests.m3_khang_demo`.

Nếu công cụ export cần JSONL chưa nén, chạy từ gốc repo:

```powershell
python -c "import gzip,pathlib; p=pathlib.Path('data-M3/handoff/khang-model/labels.jsonl.gz'); p.with_suffix('').write_bytes(gzip.decompress(p.read_bytes()))"
```
