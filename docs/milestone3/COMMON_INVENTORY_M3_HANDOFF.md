# Bàn giao kiểm kê M3 cho Khang

Khánh đã đối chiếu đủ 12 tài khoản ngày 19/11/2026. Bảng nguồn ghi link thư mục Drive, đường dẫn tương đối tới archive và mã lần chạy cho từng tài khoản. [NGUON_12_ACC_M3.csv](NGUON_12_ACC_M3.csv)

## Kết quả kiểm kê

- Đủ 20.000 bài được giao, không trùng ID. Đã verify 12/12 pack nguồn.
- M1 có 17.288 bài `READY`, 2.675 bài `READY_EMPTY` và 37 bài `MISSING_M1`.
- M2 có 18.902 bài `EXPORT_READY` và 1.098 bài `EXCLUDED`, gồm 717 `unresolved_citations`, 260 `partial_version`, 110 `gate_not_passed` và 11 `failed_version`.
- Có 5 bài gặp cả hai vấn đề. Còn 18.870 bài có M1 đã xác minh và M2 `EXPORT_READY`. Trong số này, 15.117 bài có ít nhất 20 BibTeX entries, đủ để xét sơ bộ cho nhóm gán nhãn tay.

## Số liệu theo tài khoản

| Owner | Account | Assigned | M1 READY | M1 READY_EMPTY | M1 MISSING | M2 export-ready | M2 excluded | Manual-filter eligible |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Danh | acc01 | 1,667 | 1,434 | 231 | 2 | 1,596 | 71 | 1,287 |
| Danh | acc02 | 1,667 | 1,433 | 230 | 4 | 1,567 | 100 | 1,254 |
| Danh | acc03 | 1,666 | 1,425 | 239 | 2 | 1,581 | 85 | 1,267 |
| Khanh | acc01 | 1,667 | 1,433 | 231 | 3 | 1,568 | 99 | 1,294 |
| Khanh | acc02 | 1,667 | 1,457 | 207 | 3 | 1,566 | 101 | 1,284 |
| Khanh | acc03 | 1,666 | 1,438 | 223 | 5 | 1,562 | 104 | 1,208 |
| Khang | acc01 | 1,667 | 1,380 | 286 | 1 | 1,597 | 70 | 1,260 |
| Khang | acc02 | 1,667 | 1,421 | 244 | 2 | 1,602 | 65 | 1,195 |
| Khang | acc03 | 1,666 | 1,423 | 240 | 3 | 1,582 | 84 | 1,204 |
| Nguyen | acc01 | 1,667 | 1,492 | 169 | 6 | 1,560 | 107 | 1,262 |
| Nguyen | acc02 | 1,667 | 1,485 | 178 | 4 | 1,572 | 95 | 1,331 |
| Nguyen | acc03 | 1,666 | 1,467 | 197 | 2 | 1,549 | 117 | 1,271 |

## File Khang cần dùng

Hai gói dữ liệu dưới đây nằm ngoài Git theo hợp đồng dữ liệu của nhóm. [HOP_DONG_DU_LIEU_M3.md](HOP_DONG_DU_LIEU_M3.md)

| Gói | Dùng để làm gì |
|---|---|
| `m3-khanh-inventory-20261119.zip` | Đọc `common_inventory.csv` để lọc theo bài và đối chiếu số BibTeX entries, số ứng viên tham chiếu, lỗi M1 và lý do loại M2. |
| `m3-khanh-handoff-20261119.zip` | Lấy cùng CSV và thư mục `corpus/`, gồm manifest và 5 bảng Parquet chia theo tài khoản. |

CSV có 20.000 dòng dữ liệu, 17 cột và dùng ASCII. SHA-256 của CSV là `95de12e24b0957bbe000fd04bfd4a916208a0f950a159f236c52a40aab079075`.

Snapshot `30c898493f57759ce87a44686c681cda23a2866a2db699143930f68af727f3b1` gồm 60 shard Parquet. Đã đối chiếu hash, schema, khóa, quan hệ `hierarchy` → `elements` và số entry/candidate trong CSV. Manifest ghi `REVIEW_REQUIRED` để Khánh và Khang cùng chốt các ngoại lệ trước khi khóa selection chính thức.

SHA-256 của gói corpus là `4fcd41b3dbc5451f07138c1dc9f4e00b818ec2272678c04ef5f751227b858ecc`. Bản tạo trên máy Khánh nằm trong `data-M3/workspace/`.

## Bước tiếp theo của Khang

1. Lọc sơ bộ `m2_status = EXPORT_READY` và `m1_status` thuộc `READY` hoặc `READY_EMPTY`. Với nhóm gán tay, dùng thêm `manual_eligible_min20_entries = 1` để tìm bài cần xem. Riêng `READY_EMPTY` là đã kiểm và có 0 ứng viên arXiv.
2. Cùng Khánh rà các bài `MISSING_M1` và `EXCLUDED` trong CSV. Ghi quyết định xử lý và xác nhận cùng snapshot trước khi khóa danh sách bài. Giữ nguyên phạm vi kiểm kê 20.000 bài khi tính quota.
3. Khang tạo selection/split có version, hash và seed. Sau đó Khánh dùng danh sách đã khóa để phân theo 5 bài gán tay mỗi người. [TASK_KHANG_CHOT_M3_20261117.md](TASK_KHANG_CHOT_M3_20261117.md)
