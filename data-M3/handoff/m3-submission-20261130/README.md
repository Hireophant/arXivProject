# M3 · Split cuối và phân công kiểm nhãn tay

## Bộ đã khóa

Đây là đầu vào cho lượt chạy `LOCKED_DATASET="ready"` trong [notebook M3](../../../src/notebooks/milestone3.ipynb). [Manifest đầu vào](ready_inputs.json) ghi hash của snapshot, inventory, split và hai nguồn nhãn. [README gốc](../../../README.md#milestone-3--reference-matching) hướng dẫn chạy lại và mô tả sáu bảng cần công bố.

[`locked_selection/`](locked_selection/) là split `c19e67b2…` trên snapshot `07b71953…`. [`labels/manual_labels.jsonl`](labels/manual_labels.jsonl) là đúng 1.299 nhãn manual v2 đã dùng trong gói READY, gồm 858 `MATCH` và 441 `NO_MATCH` trên 20 bài. SHA-256 của file nhãn là `52b0474788abc16b5c48753aed3c41928112a334e00172f0542ce54a646073b1`.

File JSONL giữ provenance tại thời điểm chấm READY, gồm sáu mục ghi Nguyên review trực tiếp. Trong bốn CSV dưới đây, `annotator=AI-assisted` ghi nguồn tạo nhãn và `reviewer` ghi thành viên kiểm phần được giao, theo xác nhận của Nguyên ngày 02/12/2026.

## Nhãn manual v2 theo thành viên

[Bảng phân công](manual_review/assignments.csv) ghi mỗi người **5 bài** gồm **3 train, 1 validation và 1 test**. Các mục được giữ nguyên theo split đã khóa.

| Người | Số mục | Phiếu |
|---|---:|---|
| Danh | 325 | [Danh.csv](../../workspace/khanh-20261121/manual/Danh/Danh.csv) |
| Khang | 327 | [Khang.csv](../../workspace/khanh-20261121/manual/Khang/Khang.csv) |
| Khánh | 325 | [Khanh.csv](../../workspace/khanh-20261121/manual/Khanh/Khanh.csv) |
| Nguyên | 322 | [Nguyen.csv](../../workspace/khanh-20261121/manual/Nguyen/Nguyen.csv) |

Bốn CSV đã duyệt giữ nguyên trạng thái `MATCH` hoặc `NO_MATCH`, ID đích và bằng chứng từ bộ READY. Tên reviewer được ghi cho đủ 1.299 mục theo bảng phân công.

Nếu kết quả đối chiếu khác bản READY, ghi lý do vào CSV và chốt thành một phiên bản nhãn riêng trước khi chấm lại. File JSONL đã khóa dùng để tái lập lượt chạy đã công bố.

[Xem handoff lịch sử](../khang-20261120/README.md).
