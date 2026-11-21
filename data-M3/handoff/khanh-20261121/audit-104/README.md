# Kết quả audit 104 citation keys trên train

**Khánh đã duyệt giữ `khanh-cascade-m3-v1` ngày 21/11/2026 (3A).** Cả 50 quyết định dứt khoát trong mẫu đều khớp với audit. Theo quyết định 1A và 2A, Khánh chấp nhận hai ID bản nộp trùng có bằng chứng cùng công trình và giữ `astranavworld` ở PENDING. Đang chờ Khang đồng xác nhận freeze trước khi sinh nhãn validation/test.

| Đầu ra v1 | Audit MATCH | Audit NO_MATCH | Audit còn mở | Tổng |
|---|---:|---:|---:|---:|
| MATCH | 30 | 0 | 0 | 30 |
| NO_MATCH | 0 | 20 | 0 | 20 |
| PENDING | 32 | 21 | 1 | 54 |
| **Tổng** | **62** | **41** | **1** | **104** |

Mẫu gồm 104 keys thuộc 91 bài automatic train, seed 42, lấy tối đa 10 keys cho mỗi nhánh rule. Ba nhánh quyết định MATCH (ID, exact, fuzzy) có 10/10 đúng ID ở từng nhánh. Hai nhánh quyết định NO_MATCH (pool rỗng, không ứng viên nào qua ngưỡng) đều đạt 10/10 trên mẫu. Tổng 50/50 chỉ áp dụng cho các quyết định dứt khoát được lấy mẫu; tỷ lệ này không ước lượng độ chính xác của 1.998 bài.

### Quyết định của Khánh về ba citation

| Bài / citation key | Quyết định sau audit |
|---|---|
| `2602.22142 / wangOmniDriveHolisticLLMAgent2024` | **MATCH → `2504.04348`.** Citation dẫn đến bản gốc `2405.01533`. arXiv xác nhận ứng viên trong pool là bản nộp trùng đã rút. [Hồ sơ bản rút](https://arxiv.org/abs/2504.04348) |
| `2609.05703 / He:2015hfa` | **MATCH → `1601.00878`.** Citation dẫn đến bản gốc `1502.05572`. Hai bản cùng nhan đề, tác giả, DOI và có xác nhận nộp trùng. [Hồ sơ bản rút](https://arxiv.org/abs/1601.00878) |
| `2606.18112 / astranavworld` | **PENDING.** Nhan đề chỉ tới `2512.21714`, danh sách tác giả khác và URL `2603.23745` dẫn sang *Space Fabric*. Khánh chọn kiểm văn cảnh trích dẫn trước khi gán nhãn. [AstraNav-World](https://arxiv.org/abs/2512.21714) · [Space Fabric](https://arxiv.org/abs/2603.23745) |

Khánh áp dụng tiêu chí cùng công trình ở bước review khi có bằng chứng nộp trùng, lưu ID trong pool làm đích MATCH và ID bản gốc trong evidence. [Phiếu AI trước khi Khánh quyết định](https://github.com/Hireophant/arXivProject/blob/1e1a499af4e9f9fc26011eb8c68757192c930b38/data-M3/handoff/khanh-20261121/audit-104/reviews.jsonl) ghi lại trạng thái ban đầu.

### Phạm vi và cách kiểm

Codex thực hiện audit thư mục này dưới tên `OpenAI Codex (AI)`. Danh sách citation và toàn bộ ứng viên lấy từ context đã khóa của mẫu. Trình tra cứu rà ứng viên theo ID, nhan đề và tác giả; mỗi quyết định có lý do riêng. Các trường hợp URL sai, DOI thay cho nhan đề hoặc bản nộp trùng được đối chiếu thêm với hồ sơ arXiv khi có thể. Cả 12 ca pool rỗng đều được đối chiếu lại với inventory có trạng thái READY_EMPTY. Phiếu quyết định được ghi trước bước so sánh với đầu ra v1; kết quả kiểm cơ học ở lần bàn giao trước đã được công bố. Đây là audit AI có thể kiểm lại từng dòng. Việc xác nhận của Khánh và Khang, nhãn tay của nhóm và số liệu chất lượng toàn corpus là các mốc riêng.

Nhánh `candidate_cleaning_error` có 6 MATCH và 4 NO_MATCH sau khi đọc dữ liệu gốc. Nhánh `entry_cleaning_error` cũng có 6 MATCH và 4 NO_MATCH. Sau phân xử, 10 ca `cited_id_disagrees_with_text` gồm 8 MATCH, 1 NO_MATCH và 1 PENDING.

[Phiếu audit 104 dòng kèm bằng chứng](reviews.jsonl) · [Bảng đếm theo từng nhánh và hash đầu vào](scorecard.json)

Để tái tạo bảng đếm từ hai ZIP đã bàn giao và phiếu audit, chạy từ gốc repo. Lệnh kiểm hash dữ liệu, tập khóa, phạm vi train, ID ứng viên và đối chiếu cả ID đích của mỗi MATCH.

```powershell
python data-M3/handoff/khanh-20261121/audit-104/verify.py
```

Rule được Khánh duyệt là `khanh-cascade-m3-v1`, config SHA-256 `fd501e97aade941b76b9776ca34de54cd868e06123b20f258c007bb73f6b9b1d`. Khang đã báo tái tạo được kết quả trên train. Bước tiếp theo là Khang đồng xác nhận freeze đúng phiên bản và hash này.
