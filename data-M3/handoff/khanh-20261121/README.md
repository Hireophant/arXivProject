# Bàn giao gán nhãn M3 ngày 21/11/2026

Mỗi thành viên tải ZIP mang tên mình bằng nút **Download raw file** trên GitHub. Giải nén, đọc `HUONG_DAN.md` và điền bản sao CSV. Mỗi gói có 5 bài, 100 citation keys và toàn bộ ứng viên của từng bài. Giữ các ID ở dạng văn bản để bảo toàn các số 0 cuối.

| Người gán | Người review chéo | Gói cần tải |
|---|---|---|
| Danh | Khang | [Danh.zip](manual/Danh.zip) |
| Khang | Khánh | [Khang.zip](manual/Khang.zip) |
| Khánh | Nguyên | [Khanh.zip](manual/Khanh.zip) |
| Nguyên | Danh | [Nguyen.zip](manual/Nguyen.zip) |

Người gán chuyển CSV cho người review. Sau khi kiểm và ghi tên, người review gửi lại Khánh. Khánh gom bốn CSV giữ nguyên tên tệp, kiểm đủ 400 key rồi bàn giao Khang. [Bảng phân công](manual/assignments.csv) · [Manifest split đã khóa](../khang-20261120/locked/selection_manifest.json)

```powershell
python -m scripts.m3_manual_packets check data-M3/handoff/khang-20261120/locked path/to/returned
```

## Khang kiểm tra rule

**Khánh đã duyệt giữ rule v1.** Trong 104 mục audit train, kết quả sau phân xử là 62 MATCH, 41 NO_MATCH và 1 PENDING (`astranavworld`). Chờ Khang đồng xác nhận freeze trước khi sinh nhãn cho 8 bài automatic validation/test. [Quyết định và bằng chứng](audit-104/README.md)

Tải [gói rule cho Khang](Khang-rule-review.zip), giải nén và mở `MOC_2_KHANG.md`. Gói lưu cấu hình, manifest, bằng chứng development và phiếu trống tại thời điểm bàn giao ban đầu. Khang đã báo tái tạo được kết quả train. Khánh và Khang dùng [phiếu audit đã điền](audit-104/reviews.jsonl) để xác nhận phiên bản trước khi sinh nhãn cho 8 bài automatic validation/test.

| Mục | Giá trị |
|---|---|
| Phiên bản Khánh đã duyệt | `khanh-cascade-m3-v1` |
| SHA-256 của rule_config.json | `fd501e97aade941b76b9776ca34de54cd868e06123b20f258c007bb73f6b9b1d` |
| Hash của split đã khóa | `e77da9aade16ca05fc40af67bda10165b393e3f4a19dbbdb7b9407907c42502a` |
| Automatic train | 1.990 bài, 89.597 entries, 39.629 PENDING |

Để xử lý hàng đợi hoặc tính kết quả audit khi có phiếu đã điền, tải thêm [kết quả automatic train](automatic-train.zip). Giải nén hai ZIP vào cùng một thư mục để các tệp cùng nằm trong `train-rule-review/`. Chạy từ gốc repo với đường dẫn đến thư mục đã giải nén, một tệp kết quả mới và phiếu đã điền.

```powershell
python -m scripts.audit_m3_train_sample path/to/train-rule-review path/to/audit-result.json --reviews path/to/filled-reviews.jsonl
```
