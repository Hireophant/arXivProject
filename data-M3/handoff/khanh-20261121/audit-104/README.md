# Kết quả audit 104 citation keys trên train

**Đề xuất để Khánh và Khang chốt.** Có thể giữ v1 làm bộ quy tắc cho các trường hợp xác định được và tiếp tục chuyển ca mơ hồ sang review. Trong mẫu này, cả 30 quyết định MATCH đúng ID ứng viên và cả 20 quyết định NO_MATCH đều phù hợp với lượt kiểm của Codex. Hai bên còn cần thống nhất cách xử lý ID của bản nộp trùng đã rút và cách xử lý citation có metadata mâu thuẫn trước khi dùng kết quả audit để đóng các ca đó.

| Đầu ra v1 | Audit MATCH | Audit NO_MATCH | Audit còn mở | Tổng |
|---|---:|---:|---:|---:|
| MATCH | 30 | 0 | 0 | 30 |
| NO_MATCH | 0 | 20 | 0 | 20 |
| PENDING | 30 | 21 | 3 | 54 |
| **Tổng** | **60** | **41** | **3** | **104** |

Mẫu gồm 104 keys thuộc 91 bài automatic train, seed 42, lấy tối đa 10 keys cho mỗi nhánh rule. Ba nhánh quyết định MATCH (ID, exact, fuzzy) có 10/10 đúng ID ở từng nhánh. Hai nhánh quyết định NO_MATCH (pool rỗng, không ứng viên nào qua ngưỡng) đều đạt 10/10 trên mẫu. Tổng 50/50 chỉ áp dụng cho các quyết định dứt khoát được lấy mẫu; tỷ lệ này không ước lượng độ chính xác của 1.998 bài.

### Ba citation cần hai bên thống nhất

| Bài / citation key | Bằng chứng và quyết định cần chốt |
|---|---|
| `2602.22142 / wangOmniDriveHolisticLLMAgent2024` | Citation dẫn tới bản gốc `2405.01533`. Ứng viên cùng công trình trong pool là `2504.04348`; tác giả xác nhận đã rút do nộp trùng. [Hồ sơ bản rút](https://arxiv.org/abs/2504.04348) |
| `2609.05703 / He:2015hfa` | Citation dẫn tới bản gốc `1502.05572`. Ứng viên `1601.00878` có cùng nhan đề, tác giả và DOI. Tác giả xác nhận đã rút vì trùng bản gốc. [Hồ sơ bản rút](https://arxiv.org/abs/1601.00878) |
| `2606.18112 / astranavworld` | Nhan đề chỉ tới `2512.21714` nhưng danh sách tên tác giả khác, còn URL `2603.23745` dẫn sang *Space Fabric*. Đề xuất giữ PENDING cho đến khi người review xác định được công trình tác giả thực sự trích từ văn cảnh. [AstraNav-World](https://arxiv.org/abs/2512.21714) · [Space Fabric](https://arxiv.org/abs/2603.23745) |

Với hai ca đầu, nếu nhóm chấp nhận ứng viên cùng công trình đã có xác nhận trùng từ arXiv, có thể ghi MATCH với ID **trong pool** và lưu cả ID gốc trong evidence. Nếu nhóm yêu cầu đúng ID gốc, ghi NO_MATCH vì ID gốc nằm ngoài pool. Chờ hai bên chọn cùng một cách cho cả hai ca.

### Phạm vi và cách kiểm

Codex thực hiện audit thư mục này dưới tên `OpenAI Codex (AI)`. Danh sách citation và toàn bộ ứng viên lấy từ context đã khóa của mẫu. Trình tra cứu rà ứng viên theo ID, nhan đề và tác giả; mỗi quyết định có lý do riêng. Các trường hợp URL sai, DOI thay cho nhan đề hoặc bản nộp trùng được đối chiếu thêm với hồ sơ arXiv khi có thể. Cả 12 ca pool rỗng đều được đối chiếu lại với inventory có trạng thái READY_EMPTY. Phiếu quyết định được ghi trước bước so sánh với đầu ra v1; kết quả kiểm cơ học ở lần bàn giao trước đã được công bố. Đây là audit AI có thể kiểm lại từng dòng. Việc xác nhận của Khánh và Khang, nhãn tay của nhóm và số liệu chất lượng toàn corpus là các mốc riêng.

Nhánh `candidate_cleaning_error` có 6 MATCH và 4 NO_MATCH sau khi đọc dữ liệu gốc. Nhánh `entry_cleaning_error` cũng có 6 MATCH và 4 NO_MATCH. Trong 10 ca `cited_id_disagrees_with_text`, audit xác định được 6 MATCH, 1 NO_MATCH và 3 ca còn mở ở bảng trên. Các quyết định của lượt audit được lưu riêng để hai bên rà trước khi áp dụng vào nhãn.

[Phiếu audit 104 dòng kèm bằng chứng](reviews.jsonl) · [Bảng đếm theo từng nhánh và hash đầu vào](scorecard.json)

Để tái tạo bảng đếm từ hai ZIP đã bàn giao và phiếu audit, chạy từ gốc repo. Lệnh kiểm hash dữ liệu, tập khóa, phạm vi train, ID ứng viên và đối chiếu cả ID đích của mỗi MATCH.

```powershell
python data-M3/handoff/khanh-20261121/audit-104/verify.py
```

Rule được audit là `khanh-cascade-m3-v1`, config SHA-256 `fd501e97aade941b76b9776ca34de54cd868e06123b20f258c007bb73f6b9b1d`. Snapshot và selection hash có trong scorecard. Khang đã báo tái tạo được kết quả train; trạng thái freeze chờ Khánh và Khang xác nhận.
