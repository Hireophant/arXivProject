# Bàn giao gán nhãn M3 ngày 21/11/2026

> Handoff lịch sử của bộ 400 mục. Bản đang dùng nằm trong [handoff M3 cuối](../m3-submission-20261130/README.md).

Mỗi thành viên tải ZIP mang tên mình bằng nút **Download raw file** trên GitHub. Giải nén, đọc `HUONG_DAN.md` và điền bản sao CSV. Mỗi gói có 5 bài, 100 citation keys và toàn bộ ứng viên của từng bài. Giữ các ID ở dạng văn bản để bảo toàn các số 0 cuối.

| Người gán | Người review chéo | Gói cần tải |
|---|---|---|
| Danh | Khang | [Danh.zip](manual/Danh.zip) |
| Khang | Khánh | [Khang.zip](manual/Khang.zip) |
| Khánh | Nguyên | [Khanh.zip](manual/Khanh.zip) |
| Nguyên | Danh | [Nguyen.zip](manual/Nguyen.zip) |

Người gán chuyển CSV cho người review. Sau khi kiểm và ghi tên, người review gửi lại Khánh. Khánh gom bốn CSV giữ nguyên tên tệp, kiểm đủ 400 key rồi bàn giao Khang. [Bảng phân công](manual/assignments.csv) · [Manifest split đã khóa](https://github.com/Hireophant/arXivProject/blob/d746ccd5db7d6008c5555219a777064deb5125db/data-M3/handoff/khang-20261120/locked/selection_manifest.json)

```powershell
python -m scripts.m3_manual_packets check data-M3/handoff/khang-20261120/locked path/to/returned
```

## Rule v1 đã freeze và nhãn automatic

**Khánh và Khang đã đồng ý freeze `khanh-cascade-m3-v1`.** Runner đã tái tạo đúng 104/104 đầu ra v1 trên mẫu train trước khi sinh nhãn cho 4 bài validation và 4 bài test. [Biên bản freeze](rule_freeze_v1.json) · [Kết quả audit và phân xử](audit-104/README.md)

Tải [nhãn automatic v1](frozen-v1/automatic-v1.zip) và giải nén để lấy `automatic_labels.jsonl` cùng diagnostics của held-out. Tệp nhãn lưu đầu ra trực tiếp của rule cho đủ 1.998 bài. [Manifest phát hành](frozen-v1/manifest.json) ghi SHA-256, số entries và số bài đã có quyết định cho mọi entry. Các kết luận sau review trên train nằm trong [phiếu audit](audit-104/reviews.jsonl). [Gói review ban đầu](Khang-rule-review.zip) chứa config và bằng chứng development.

| Tập automatic | Bài | Entries | MATCH | NO_MATCH | PENDING |
|---|---:|---:|---:|---:|---:|
| Train | 1.990 | 89.597 | 19.497 | 30.471 | 39.629 |
| Validation | 4 | 235 | 44 | 116 | 75 |
| Test | 4 | 168 | 28 | 17 | 123 |
| **Tổng** | **1.998** | **90.000** | **19.569** | **30.604** | **39.827** |

**Tiến độ quota:** 504/1.998 bài có quyết định cho toàn bộ entries từ rule. Bước tiếp theo là ghép các quyết định review có căn cứ và kiểm lại quota, song song với thu 4 CSV manual đã review chéo.

| Mục | Giá trị |
|---|---|
| Phiên bản hai bên đã freeze | `khanh-cascade-m3-v1` |
| SHA-256 của rule_config.json | `fd501e97aade941b76b9776ca34de54cd868e06123b20f258c007bb73f6b9b1d` |
| Hash của split đã khóa | `e77da9aade16ca05fc40af67bda10165b393e3f4a19dbbdb7b9407907c42502a` |
| Automatic train | 1.990 bài, 89.597 entries, 39.629 PENDING |

Để xử lý hàng đợi hoặc tính kết quả audit khi có phiếu đã điền, tải thêm [kết quả automatic train](automatic-train.zip). Giải nén hai ZIP vào cùng một thư mục để các tệp cùng nằm trong `train-rule-review/`. Chạy từ gốc repo với đường dẫn đến thư mục đã giải nén, một tệp kết quả mới và phiếu đã điền.

```powershell
python -m scripts.audit_m3_train_sample path/to/train-rule-review path/to/audit-result.json --reviews path/to/filled-reviews.jsonl
```
