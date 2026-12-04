# Benchmark M1 và M2 trên 12 account

- **Nguồn danh sách 12 account (`20.000` bài):** NGUON_12_ACC_M3.csv (`docs/milestone3/NGUON_12_ACC_M3.csv` trong thư mục lưu ngoài repo) · `m1_12_accounts_summary.json` · `common_inventory_summary.md`
- **Nguồn bằng chứng đã đọc trực tiếp từ Drive (không crawl/parse lại corpus):**
  - **M1:** Toàn bộ `94` gói `Milestone1/<run_id>/<ts>/{report.zip, backup_receipt.json}` ở cấp thư mục chính + `13` gói `Milestone1/checkpoints/<run_id>/<latest_ts>/{report.zip, backup_receipt.json}` cho `13` phiên bị ngắt Colab + `Milestone1/retry-state/**/*.json` trên cả `12/12` account (kiểm chéo không sót `run_id` nào so với `retry-state`; đã loại bản sao trùng của `337cc0d3` và `48165af8` trong `session-reports/` ở `Danh/acc01` và `4` file `danh-acc01-session0..3` đã lưu cache trước đó).
  - **M2:** Toàn bộ `12/12` cặp `Milestone2/<Alias>/<preparation_snapshot_id>/full/{m2_stats.json, <Alias>_m2_report.txt}` khớp đúng `m2_run_id` trong NGUON_12_ACC_M3.csv (`docs/milestone3/NGUON_12_ACC_M3.csv` trong thư mục lưu ngoài repo).

---

## 1. Tóm Tắt Điều Hành (Team mình · 12 Account · 20.000 Bài)

| Giai đoạn | Chỉ số cốt lõi | Giá trị quan sát | Ghi chú tách biệt cách đo & phạm vi |
|---|---|---|---|
| **M1 (Colab CPU, 12 account)** | Tổng số run duy nhất | **`107` runs** (`94` top-level + `13` checkpoint-only) | Đối chiếu đủ `100%` `run_id` trong `retry-state`; `0` run bị bỏ sót, không cộng trùng `retry` |
| | Tổng thời gian cộng dồn (`sum_wall`) | **`947.677,2 s` (`263,24 h`)** (`47,38 s/bài`) | `217,24 h` (`94` top-level) + `46,00 h` (`13` checkpoint-only); gồm discovery, OAI/Kaggle date prep, tải tuần tự, S2 + date lookup, và checkpoint zip/Drive upload |
| | Thời gian thực song song (`union` theo UTC) | **`296.459,7 s` (`82,35 h`)** (`14,82 s/bài`) | Hợp nhất `24` cửa sổ hoạt động từ `2026-10-18 11:39 UTC` đến `2026-10-25 03:18 UTC` (`3` acc/người chạy song song theo từng đợt) |
| | RAM & Môi trường | Max Peak **`581,1 MiB`**, Weighted Mean **`283,7 MiB`** | `Linux x86_64; Python 3.13.16; Colab CPU-only (2 logical CPUs)`, 1 luồng tuần tự/account; gói `preparationM2/transport/*.zip`: **`2,144 GB`** (`2.143.525.190 B`) |
| **M2 (Colab CPU, 12 account, `workers = 4`)** | Phủ bài & versions | **`20.000` bài**, **`18.902` `EXPORT_READY` (`94,51%`)**, **`27.608` versions** | Versions: `25.037` parsed + `1.183` partial (`94,97%`) / `14` failed / `1.243` `empty_no_tex` / `131` `blocked_input` |
| | Thời gian cộng dồn `Parse + Export` | **`5.371,75 s` (`89,53 phút` = `1,49 h`)** (`0,269 s/bài`) | Gồm Parse **`5.023,32 s` (`83,72 phút`)** + Parquet Export **`348,43 s` (`5,81 phút`)**; *không* gồm thời gian tải/giải nén từ Drive (không được ghi log) |
| | Thời gian theo đợt song song thực tế | Hợp nhất `6` cửa sổ: **`3.852,3 s` (`64,21 phút`)**; chậm nhất 1 acc: **`549,26 s` (`9,15 phút`)** | `Khang`, `Khanh`, `Nguyen` mỗi người chạy `3` acc trùng giờ nhau (`12,5–18,4 phút`/người); `Danh` chạy `acc01` ngày 17/11 và `acc03`, `acc02` ngày 18/11 |
| | RAM & Output M2 | Max Peak **`2.292,2 MiB`**, Mean Avg **`1.922,7 MiB`** | Tổng output trên disk M2: **`18,83 GB`** (`18.827.677.972 B`), riêng Parquet bàn giao: **`819,80 MB`** (`819.797.266 B`) |

---

## 2. Benchmark Chi Tiết M1 Theo Từng Account (12 Account)

Mỗi lượt chạy M1 trong `src/crawling/pipeline.py` đo `benchmark.wall_seconds` từ trước bước OAI-PMH discovery đến hết lượt backup cuối (bao gồm: preparation Kaggle index / cache ngày `v1-cache`, `discovery.elapsed_seconds`, tải tuần tự `.tex`/`.bib` từng version, gọi Semantic Scholar `/references` + tra cứu ngày nộp từng arXiv reference còn thiếu, lưu `manifest.json` liên tục và đóng gói/upload checkpoint `corpus.zip` + `report.zip` mỗi `40` bài lên Drive).

- **Đánh dấu `*` ở cột Tải source / Lấy S2:** Các account có `>= 1` run bị ngắt Colab chỉ còn gói `Milestone1/checkpoints/<run_id>/<latest_ts>/report.zip` (`13` runs). Tệp `benchmark.json` trong checkpoint cuối vẫn giữ `wall_seconds` và RAM cộng dồn từ đầu `run_id`, `manifest.json` giữ `discovery.elapsed_seconds` toàn run, nhưng chỉ giữ chi tiết bài của slice `<= 40` bài cuối; vì vậy tổng `DL (top-level)` và `S2 (top-level)` dưới đây chỉ cộng trên `94` run hoàn tất top-level để tránh bịa hoặc ước lượng phần bị thiếu.

| Account | Runs (`top`/`cp`) | Dải `run_id` | Khoảng thời gian (UTC) | Bài (`READY`+`EMPTY` (`MISS`)) | Tổng run (`sum_wall`) | Song song nội acc (`union`) | Discovery (`all` runs) | Tải source (`top-level` fresh) | Lấy S2 + date (`top-level` fresh) | Peak / Weighted Mean RAM | Cache & Retry |
|---|---:|---|---|---|---:|---:|---:|---:|---:|---:|---|
| `Danh/acc01` | 14 (14/0) | `0a49a8b7`..`48165af8` | 10-18 11:39 → 10-25 03:12 | 1.667 (`1434+231 (2)`) | **93.422,7 s** (`25,95 h`) | 26,06 h | 5.855 s | 17.123 s | 42.727 s | 523,9 / 266,3 MiB | 2 cold, 12 mixed/resume |
| `Danh/acc02` | 11 (9/2) | `da305008`..`37c25b42` | 10-19 14:21 → 10-25 03:18 | 1.667 (`1433+230 (4)`) | **89.486,5 s** (`24,86 h`) | 26,31 h | 7.385 s | 19.310\* s | 24.421\* s | 505,2 / 269,4 MiB | 4 cold, 7 mixed/resume |
| `Danh/acc03` | 10 (9/1) | `77b8205a`..`e390576e` | 10-21 10:44 → 10-25 03:16 | 1.666 (`1425+239 (2)`) | **60.450,6 s** (`16,79 h`) | 16,82 h | 6.057 s | 7.670\* s | 3.085\* s | 533,7 / 270,6 MiB | 1 cold, 9 mixed/resume |
| `Khanh/acc01` | 8 (8/0) | `c0078c50`..`ea39dbc2` | 10-22 05:32 → 10-23 12:10 | 1.667 (`1433+231 (3)`) | **63.932,2 s** (`17,76 h`) | 17,81 h | 5.595 s | 17.548 s | 9.314 s | 519,2 / 282,5 MiB | 1 cold, 7 mixed/resume |
| `Khanh/acc02` | 7 (7/0) | `ea56a5cf`..`8eea00dc` | 10-21 18:06 → 10-22 18:07 | 1.667 (`1457+207 (3)`) | **56.752,9 s** (`15,76 h`) | 15,81 h | 5.466 s | 13.516 s | 6.549 s | 476,5 / 273,0 MiB | 1 cold, 6 mixed/resume |
| `Khanh/acc03` | 8 (7/1) | `d05bfdf5`..`78174595` | 10-21 18:07 → 10-22 18:08 | 1.666 (`1438+223 (5)`) | **58.663,5 s** (`16,30 h`) | 16,34 h | 5.465 s | 14.826\* s | 6.697\* s | 513,9 / 300,5 MiB | 1 cold, 7 mixed/resume |
| `Khang/acc01` | 11 (9/2) | `1d6a93e7`..`f4a7c1c0` | 10-19 14:41 → 10-21 12:11 | 1.667 (`1380+286 (1)`) | **84.516,5 s** (`23,48 h`) | 23,52 h | 5.876 s | 11.034\* s | 32.546\* s | 561,9 / 306,0 MiB | 2 cold, 9 mixed/resume |
| `Khang/acc02` | 9 (8/1) | `a503fdc5`..`9cc2bfc3` | 10-19 14:42 → 10-21 12:12 | 1.667 (`1421+244 (2)`) | **82.113,5 s** (`22,81 h`) | 22,89 h | 5.632 s | 11.659\* s | 36.148\* s | 515,4 / 298,1 MiB | 1 cold, 8 mixed/resume |
| `Khang/acc03` | 9 (7/2) | `4caf5d0c`..`ed034e55` | 10-19 14:43 → 10-21 12:46 | 1.666 (`1423+240 (3)`) | **82.655,5 s** (`22,96 h`) | 23,01 h | 5.923 s | 10.561\* s | 31.559\* s | 520,2 / 300,1 MiB | 2 cold, 7 mixed/resume |
| `Nguyen/acc01` | 7 (5/2) | `551a5289`..`55a25ac4` | 10-19 15:24 → 10-21 11:23 | 1.667 (`1492+169 (6)`) | **92.727,5 s** (`25,76 h`) | 25,59 h | 7.651 s | 7.860\* s | 17.701\* s | 569,4 / 285,7 MiB | 4 cold, 3 mixed/resume |
| `Nguyen/acc02` | 8 (7/1) | `dc0d8f5b`..`6d696276` | 10-19 15:23 → 10-21 10:19 | 1.667 (`1485+178 (4)`) | **84.499,6 s** (`23,47 h`) | 23,53 h | 6.927 s | 7.615\* s | 17.515\* s | 540,3 / 277,5 MiB | 2 cold, 6 mixed/resume |
| `Nguyen/acc03` | 5 (4/1) | `92ec84a3`..`d5daae35` | 10-19 16:31 → 10-21 11:25 | 1.666 (`1467+197 (2)`) | **98.456,3 s** (`27,35 h`) | 27,39 h | 7.542 s | 8.183\* s | 16.785\* s | 581,1 / 276,8 MiB | 2 cold, 3 mixed/resume |
| **Tổng / Hợp nhất 12 acc** | **107 (94/13)** | — | **10-18 11:39 → 10-25 03:18** | **20.000 (`17288+2675 (37)`)** | **947.677,2 s (`263,24 h`)** | **82,35 h** *(toàn đội)* | **75.374 s (`20,94 h`)** | **146.906\* s (`40,81 h`)** | **245.047\* s (`68,07 h`)** | **Max 581,1 / Mean 283,7 MiB** | **22 cold, 85 mixed/resume** |

### 2.1. Tổng hợp thời gian song song M1 theo thành viên (mỗi người chạy 3 account)

| Thành viên | Số account | Số runs | `sum_wall` cộng gộp | Thời gian thực song song (`union` 3 acc) | Peak RAM cao nhất | Khoảng chạy chính |
|---|---:|---:|---:|---:|---:|---|
| `Danh` | 3 (`acc01..03`) | 35 | `67,60 h` | **`41,49 h`** | `533,7 MiB` | `10-18` (acc01 đơn lẻ), `10-19..25` (song song 2–3 acc) |
| `Khang` | 3 (`acc01..03`) | 29 | `69,25 h` | **`24,98 h`** | `561,9 MiB` | `10-19 14:41` → `10-21 12:46 UTC` (song song cả 3 acc) |
| `Khanh` | 3 (`acc01..03`) | 23 | `49,82 h` | **`25,86 h`** | `519,2 MiB` | `10-21 18:06` → `10-23 12:10 UTC` (`acc02/03` xong trước, `acc01` từ `10-22`) |
| `Nguyen` | 3 (`acc01..03`) | 20 | `76,58 h` | **`28,96 h`** | `581,1 MiB` | `10-19 15:23` → `10-21 11:25 UTC` (song song cả 3 acc) |

> **Giải thích chênh lệch giữa `sum(disc + dl + ref)` và `wall_seconds`:** Trong `src/crawling/pipeline.py`, ngoài thời gian hàm `discovery`, `download_version` và `collect_references`, đồng hồ `wall_seconds` còn tính thời gian chuẩn bị chỉ mục/cache ngày (`prepare_index`), ghi `metadata.json` & `save_manifest()` sau mỗi version/bài lên đĩa/Drive, và đóng gói + upload checkpoint `corpus.zip`/`report.zip` mỗi `40` bài. Ví dụ kiểm tra trực tiếp trên `Khanh/acc01` (`c0078c50`): `wall = 19.443,6 s`, trong đó `discovery = 2.069,2 s`, `dl = 6.027,2 s`, `ref = 2.720,7 s`, phần `sum(paper.elapsed) - (dl + ref) = 5.980,8 s` (JSON/manifest + date I/O nội vòng lặp) và `wall - (disc + sum(paper.elapsed)) = 2.645,7 s` (khởi tạo + 15 lần backup checkpoint).

---

## 3. Benchmark Chi Tiết M2 Theo Từng Account & Local Baseline

### 3.1. Chạy chính thức trên Colab CPU (`workers = 4`, 12 account từ `m2_stats.json` & `*_m2_report.txt`)

| Account (`Alias`) | `m2_run_id` | Workers | Bài xử lý | `EXPORT_READY` | Versions (`parsed+partial / failed / empty`) | Parse Wall | Parquet Export | **Tổng Parse+Export** | Wall/bài \| Worker mean | Peak / Avg RAM | Output tổng |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| `Danh/acc01` (`Danh`) | `m2-20261117070054-8f46173e` | 4 | 1.667 | 1.596 (`95,74%`) | 2.226 (`2.047+75 / 1 / 103`) | 441,81 s | 31,40 s | **473,22 s** (`7,89 m`) | 0,265 s \| 1,055 s | 2.067,8 / 1.930,3 MiB | 1.331,4 MiB |
| `Danh/acc02` (`Danh1`) | `m2-20261118074735-5d054d66` | 4 | 1.667 | 1.567 (`94,00%`) | 2.189 (`1.971+108 / 0 / 110`) | 454,16 s | 29,90 s | **484,06 s** (`8,07 m`) | 0,272 s \| 1,086 s | 2.139,1 / 1.945,8 MiB | 1.465,9 MiB |
| `Danh/acc03` (`Danh2`) | `m2-20261118074155-0b943b85` | 4 | 1.666 | 1.581 (`94,90%`) | 2.189 (`2.011+88 / 1 / 89`) | 236,82 s | 17,16 s | **253,98 s** (`4,23 m`) | 0,142 s \| 0,566 s | 1.979,4 / 1.750,7 MiB | 1.923,4 MiB |
| `Khanh/acc01` (`Khanh`) | `m2-20261118045642-39291e7d` | 4 | 1.667 | 1.568 (`94,06%`) | 2.481 (`2.237+116 / 0 / 128`) | 457,93 s | 27,49 s | **485,43 s** (`8,09 m`) | 0,275 s \| 1,095 s | 2.156,1 / 1.978,3 MiB | 1.904,5 MiB |
| `Khanh/acc02` (`Khanh1`) | `m2-20261118050058-9c34e7f9` | 4 | 1.667 | 1.566 (`93,94%`) | 2.454 (`2.222+114 / 1 / 117`) | 460,71 s | 30,51 s | **491,21 s** (`8,19 m`) | 0,276 s \| 1,102 s | 2.079,9 / 1.850,6 MiB | 1.693,3 MiB |
| `Khanh/acc03` (`Khanh2`) | `m2-20261118045716-a5ab6b74` | 4 | 1.666 | 1.562 (`93,76%`) | 2.440 (`2.150+112 / 0 / 178`) | 433,11 s | 28,00 s | **461,11 s** (`7,69 m`) | 0,260 s \| 1,036 s | 2.030,2 / 1.915,5 MiB | 1.456,4 MiB |
| `Khang/acc01` (`Khang`) | `m2-20261118034654-6d4b8989` | 4 | 1.667 | 1.597 (`95,80%`) | 1.988 (`1.819+78 / 4 / 87`) | 286,73 s | 29,70 s | **316,42 s** (`5,27 m`) | 0,172 s \| 0,682 s | 1.993,9 / 1.894,3 MiB | 1.538,6 MiB |
| `Khang/acc02` (`Khang1`) | `m2-20261118034346-b3b03565` | 4 | 1.667 | 1.602 (`96,10%`) | 1.958 (`1.798+64 / 1 / 95`) | 362,51 s | 26,84 s | **389,36 s** (`6,49 m`) | 0,217 s \| 0,866 s | 1.896,1 / 1.831,1 MiB | 1.380,6 MiB |
| `Khang/acc03` (`Khang2`) | `m2-20261118035005-b29f6809` | 4 | 1.666 | 1.582 (`94,96%`) | 1.975 (`1.786+95 / 1 / 93`) | 382,89 s | 28,73 s | **411,62 s** (`6,86 m`) | 0,230 s \| 0,915 s | 2.158,8 / 1.951,0 MiB | 1.208,6 MiB |
| `Nguyen/acc01` (`Nguyen`) | `m2-20261117180640-b8316714` | 4 | 1.667 | 1.560 (`93,58%`) | 2.565 (`2.306+101 / 4 / 154`) | 484,10 s | 35,71 s | **519,81 s** (`8,66 m`) | 0,290 s \| 1,158 s | 2.233,3 / 2.033,9 MiB | 1.233,0 MiB |
| `Nguyen/acc02` (`Nguyen1`) | `m2-20261117175642-3dadd2b0` | 4 | 1.667 | 1.572 (`94,30%`) | 2.585 (`2.382+104 / 0 / 99`) | 505,17 s | 31,10 s | **536,27 s** (`8,94 m`) | 0,303 s \| 1,209 s | 2.095,6 / 1.914,6 MiB | 1.365,6 MiB |
| `Nguyen/acc03` (`Nguyen2`) | `m2-20261117180417-ca80ac91` | 4 | 1.666 | 1.549 (`92,98%`) | 2.558 (`2.308+128 / 1 / 121`) | 517,38 s | 31,89 s | **549,26 s** (`9,15 m`) | 0,311 s \| 1,236 s | 2.292,2 / 2.075,9 MiB | 1.454,1 MiB |
| **Tổng 12 acc (Colab)** | — | **4**/acc | **20.000** | **18.902 (`94,51%`)** | **27.608 (`25.037+1.183 / 14 / 1.374`)** | **5.023,32 s (`83,72 m`)** | **348,43 s (`5,81 m`)** | **5.371,75 s (`89,53 m` = `1,49 h`)** | **0,251 s (parse) / 0,269 s (tot)** | **Max 2.292,2 / Mean 1.922,7 MiB** | **18.827,7 MB** (`819,8 MB` PQ) |

- **Thực thi song song M2 theo `Export Timestamp` (UTC):**
  - `Nguyen` (`acc01..03` trùng giờ): `17:59:32 → 18:17:58` ngày `2026-11-17` = **`18,42 phút`** (`1.105,3 s`).
  - `Khang` (`acc01..03` trùng giờ): `03:46:14 → 03:59:21` ngày `2026-11-18` = **`13,11 phút`** (`786,4 s`).
  - `Khanh` (`acc01..03` trùng giờ): `04:59:49 → 05:12:19` ngày `2026-11-18` = **`12,49 phút`** (`749,4 s`).
  - `Danh`: chạy `acc01` ngày `2026-11-17` (`7,89 phút`), rồi chạy `acc03` (`4,23 phút`) & `acc02` (`8,07 phút`) nối tiếp ngày `2026-11-18`.
  - Hợp nhất cả `6` cửa sổ chạy M2: **`3.852,3 s` (`64,21 phút`)**; nếu khởi chạy 12 Colab cùng lúc, mốc chặn lâu nhất là **`549,26 s` (`9,15 phút`)**.
- **Lưu ý phân biệt số liệu bảng `EXPORT_READY` vs toàn bộ processed:** Trên `20.000` bài đã parse trong `m2_stats.json`, tổng trước→sau dedup là `12.478.610 → 9.571.852` elements (`-23,29%`) và `1.188.635 → 851.925` bibtex (`-28,33%`), với `25.170` unresolved citation keys. Khi xuất gói bàn giao M3 chỉ giữ `18.902` bài `EXPORT_READY` (`1.098` bài bị loại theo gate), các bảng Parquet đạt **`8.900.012`** elements, **`11.531.959`** hierarchy, **`812.721`** bibtex, **`366.253`** references và **`20.000`** rows papers (NGUON_12_ACC_M3.csv (`docs/milestone3/NGUON_12_ACC_M3.csv` trong thư mục lưu ngoài repo)).

## 4. Bằng Chứng Còn Thiếu Hoặc Bị Phân Mảnh (Kiểm Kê Minh Bạch)

| Hạng mục | Account ảnh hưởng | Loại bằng chứng còn thiếu & tác động |
|---|---|---|
| **M1 — `13` phiên chỉ còn checkpoint** | `Danh/acc02` (2), `Danh/acc03` (1), `Khang/acc01` (2), `Khang/acc02` (1), `Khang/acc03` (2), `Khanh/acc03` (1), `Nguyen/acc01` (2), `Nguyen/acc02` (1), `Nguyen/acc03` (1) | Không có `report.zip` hoàn tất ở thư mục cấp ngoài `Milestone1/<run_id>/`; đã tải `report.zip` + `backup_receipt.json` ở checkpoint cuối cùng trong `Milestone1/checkpoints/<run_id>/<latest_ts>/`. Đã lấy đủ `wall_seconds`, `discovery.elapsed_seconds` và RAM cộng dồn của run, nhưng **thiếu breakdown `download_s` và `references_s` từng bài** cho các checkpoint #1..#(N−1) và phần công việc dở sau checkpoint cuối trước khi Colab ngắt. |
| **M1 — Thiếu timestamp bắt đầu trực tiếp (`environment.json`)** | `Khanh/acc02` (`8eea00dc`), `Khanh/acc03` (`78174595`) + `13` run `cp_only` trên | Thiếu `recorded_at_utc`; khoảng thời gian chạy được tái dựng bằng `backup_receipt.created_at_utc - benchmark.wall_seconds` (chính xác sát thời điểm backup). |
| **M2 — `benchmark_receipt_<run_id>.json`, `resource_samples_*.csv` & thời gian Drive/unpack** | Cả `12/12` account (Colab) | Thư mục `Milestone2/<Alias>/<hash>/full/` trên Drive chỉ để `m2_stats.json`, `<Alias>_m2_report.txt` và `full.tar.gz` (nén toàn bộ corpus M2 + Parquet). File `benchmark_receipt_*.json` và `resource_samples_*.csv` nằm trong `full.tar.gz` nên chưa giải nén; thông số phần cứng Colab được xác nhận gián tiếp qua `recovery_manifest: /content/arxiv-m2-work/...`. Thời gian tải `preparationM2` ZIP từ Drive + giải nén không được ghi log riêng trong `m2_stats.json` hay `*_m2_report.txt`. |

---
