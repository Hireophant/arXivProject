# Bàn giao Khang → Khánh, 20/11/2026

**Đã khóa ngày 21/11/2026.** Khang xác nhận Khánh đã duyệt snapshot và selection hash của bản ở commit `9824edc`. Khánh dùng [bộ đã khóa](locked/) cho bước tiếp theo, gồm [manifest](locked/selection_manifest.json), [split](locked/publications.csv), [template](locked/manual_template.csv) và [context](locked/annotation_context.jsonl). Hash locked là `e77da9aade16ca05fc40af67bda10165b393e3f4a19dbbdb7b9407907c42502a`. Cả 400 dòng template đang PENDING.

## Lịch sử bản đề xuất ngày 20/11

**Duyệt ngày 20/11/2026.** Khang đồng ý cách xử lý 1.130 ngoại lệ và bản chia có hash `6a373ec476f670744fa03fed8a17a3fc041a9fd3ffccfa94e586fc1273e23885`. Chờ Khánh đối chiếu các ID dưới đây với những lần pilot nhóm đã xem điểm, rồi xác nhận cùng snapshot và hash trước khi khóa.

- valid: 2602.02122, 2602.02289, 2602.21959, 2606.18012, 2606.18645, 2609.03727, 2609.04354, 2609.05302.
- test: 2602.00521, 2602.04590, 2606.18172, 2606.18428, 2609.03840, 2609.03906, 2609.05600, 2609.05828.

- [publications.csv](publications.csv) có 2.018 bài. Train gồm 12 manual + 1.990 automatic, valid và test mỗi tập 4 manual + 4 automatic. Chia theo bài, trước khi xem điểm.
- [exceptions.csv](exceptions.csv) liệt kê 1.130 ID khác nhau (37 thiếu M1, 1.098 bị loại ở M2, trùng 5). Đề xuất giữ chúng trong phạm vi 20.000 bài tính quota, chỉ lấy bài M1 READY/READY_EMPTY và M2 EXPORT_READY có ít nhất một entry để chia tập. READY_EMPTY là pool ứng viên rỗng đã xác minh.
- 20 bài manual có ít nhất 20 entries. Lấy mẫu bằng thứ tự SHA-256 theo seed cố định, giữ đúng 20 keys mỗi bài có metadata để đối chiếu. Toàn bộ candidate của từng bài có trong [annotation_context.jsonl](annotation_context.jsonl). [manual_entries.csv](manual_entries.csv) xác định 400 cặp ID/key.
- Để tránh các bài pilot đã dùng từ nguồn Danh acc01 lọt vào valid/test, các bài được chọn từ acc này chỉ vào train. Hai bên đối chiếu thêm các pilot chạy riêng chưa xuất hiện trong repo trước khi khóa.
- [manual_template.csv](manual_template.csv) có 400 dòng PENDING. Sau khi khóa, Khánh phân bài cho người thật. Mỗi người điền bản sao template đã khóa, giữ ID/key, ghi annotator và evidence. MATCH điền ID trong danh sách ứng viên của đúng bài, NO_MATCH hoặc PENDING để ID trống. Không dùng template trống để tính quota.

Tạo lại bản đề xuất từ root repo, với thư mục đích mới:

```powershell
python -m scripts.prepare_m3_selection data-M3/workspace/khanh-20261119 data-M3/workspace/review-copy
```

Sau khi Khang và Khánh xác nhận cùng snapshot, ngoại lệ và hash, chạy lại lệnh trên với một thư mục đích mới và thêm `--accepted-draft-hash 6a373ec476f670744fa03fed8a17a3fc041a9fd3ffccfa94e586fc1273e23885`. Manifest mới ghi hash của bản đã khóa và hash bản hai bên đã duyệt. Dùng template, context và manifest từ cùng thư mục đã khóa. Khánh chuẩn bị và audit rules trên development/manual train, xác nhận rule freeze cùng Khang trước khi sinh nhãn held-out.

Sau khi nhận file nhãn, runner hỗ trợ `--selection-dir` trỏ tới thư mục đã khóa, `--manual-file` cho từng CSV/JSONL đã điền, `--automatic-file` cho nhãn tự động, và `--annotation-manifest` trỏ đến manifest đi kèm template. Bản ghép và lineage lưu vào thư mục combined_labels. Nhãn tay, rule freeze, quota và đánh giá chính thức đang chờ các mốc bàn giao kế tiếp.
