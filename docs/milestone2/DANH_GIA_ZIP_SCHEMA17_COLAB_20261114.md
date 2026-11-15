# Đánh giá ZIP M2 Colab ngày 14/11/2026

**Kết luận: ZIP mới tốt hơn hai ZIP Schema7/8 về chất lượng đầu ra và số bài bàn giao M3. Không phát hiện hồi quy trong các kiểm tra đã thực hiện. RAM của lượt Colab mới cao hơn; không gọi mọi chỉ số đều cải thiện.**

ZIP được kiểm tra trực tiếp: `/Users/danhtruongnguyenthanh/Desktop/Milestone2-20261114T120917Z-1-001.zip`. Nội dung cần giải nén hai lớp: ZIP ngoài → `Milestone2/Danh/<snapshot>/full/full.tar.gz` → `full/`.

## 1. Đúng code, đúng corpus, không phải kết quả resume thiếu bài

- Schema17; receipt ghi commit `ddb9bf1f7fce38cc5344b48a77861fce9bc06a40`, `dirty=false`.
- Cùng snapshot preparation `f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9`.
- 1667 papers / 2226 versions; **1667 fresh, 0 skipped, 0 paper-task failures**.
- Đã lấy source bất biến từ commit trên, đối chiếu SHA256 với source Schema17 được kiểm chứng trước, rồi chạy lại toàn corpus từ preparation ZIP gốc. **5001/5001 artifact JSONL của ZIP Colab trùng SHA256 với lượt tái chạy độc lập**. Không đổi branch hoặc source của checkout M3 hiện tại.
- ZIP CRC không có member hỏng; `m2_stats.json` ngoài và trong tar giống nhau. Artifact hashes/counts/bytes khớp stats từng bài.

## 2. So sánh các ZIP

| Chỉ số | 12/11 02:41 — Schema7 | 12/11 12:00 — Schema8 | 14/11 — Schema17 |
|---|---:|---:|---:|
| Export-ready papers | 1384 | 1390 | **1399** |
| Parsed versions | 1780 | 1792 | **1803** |
| Partial versions | 342 | 330 | **319** |
| Failed versions | 1 | 1 | **1** |
| Unresolved citation key-version | 10424 | 10411 | **10378** |
| Elements sau dedup | 785149 | 785496 | **783918** |
| Bibliography rows toàn working output | 62709 | 62738 | **62732** |
| Parse / total time | 323.448 / 344.935 s | 357.679 / 379.541 s | **312.518 / 333.620 s** |
| Peak RSS | 670.027 MiB | 681.820 MiB | **740.676 MiB** |

So Schema8: 139 bài đổi artifact, 1528 bài còn lại giữ nguyên; **9 bài thêm vào handoff, 0 bài rớt handoff**, 11 versions từ partial sang parsed và không version parsed nào chuyển sang partial/failed.

Chín bài mới export-ready: `2606-15764`, `2606-15974`, `2606-16113`, `2606-16170`, `2606-16330`, `2606-16450`, `2606-16835`, `2606-17004`, `2606-17323`.

So Schema7: 275 bài đổi artifact, 15 bài thêm vào handoff, 0 bài rớt; 23 versions partial → parsed, không parsed → partial/failed.

ZIP 11/11 Schema4: 1382 bài đổi artifact; tổng elements 759135 → 783918, bibliography 62419 → 62732, unresolved 10519 → 10378. Schema4 không ghi `papers_export_ready` tương đương trong stats nên không tự suy ra số này. Không so parse time Schema4 trực tiếp với total time bản mới.

ZIP 08/11 dùng engine/layout cũ: manifest handoff xác nhận 218/1667 publications được xuất. Đây là mốc lịch sử với cơ chế gate khác; không dùng chênh lệch số bài đơn lẻ để khẳng định mọi ngữ nghĩa đều đúng hơn.

## 3. Những cải thiện có bằng chứng trong bài thật

- **2606-15991:** code trong figure giữ đúng `bh1 % H`; Schema8 làm mất `% H`.
- **2606-16187:** giữ `arr[x % 16];`; Schema8 cắt thành `arr[x`.
- **2606-16412:** giữ `#f~`; Schema8 đổi thành `#f `.
- **2606-16893:** đoạn chứa `\verb6$6` được tách câu đúng ranh giới; không còn dồn đoạn tiếp theo vào cùng sentence như bản cũ.
- **2606-16653:** 22 bibliography rows được bổ sung metadata kế thừa; số row có journal tăng **1 → 23**, không bịa thêm entry. Bài vẫn partial do unresolved `Krenn_2025ab`; không nâng trạng thái để đẹp số.
- **2606-16252:** 15 rows cải thiện metadata kế thừa xuyên file, giữ nguyên 60 bibliography rows.
- **2606-15764:** bỏ false unresolved `IEEEexample:BSTcontrol`, giữ nguyên 32 bibliography rows thật; chuyển export-ready.
- **2606-15974:** citation alias display labels không còn thành các key giả như `DiaSumFact`, `DialSummEval`, `SummEdits`; giữ nguyên 59 bibliography rows và hết unresolved.
- **2606-16113:** không còn key giả `#2` / `Feature Tweak`, giữ 62 bibliography rows.
- **2606-17323:** `\SMref` được xử lý thành các key thật; giữ 157 bibliography rows và hết unresolved.

### Vì sao bibliography giảm 6 rows so Schema8?

Cả 6 rows bị bỏ đều có `entry_type=ieeetranbstctl`, key `IEEEexample:BSTcontrol` hoặc `IEEEtran:BSTcontrol`, không có title/authors/year/journal. Source gọi chúng bằng `\bstctlcite{...}`, không phải tài liệu khoa học bị mất:

| Paper | TeX source có control command |
|---|---|
| 2606-15910 | sources/v2/main.tex:51 |
| 2606-15942 | sources/v1/final_rel1.tex:61 |
| 2606-16359 | sources/v1/main.tex:59 |
| 2606-16564 | sources/v1/main.tex:75 |
| 2606-16723 | sources/v2/main.tex:33 |
| 2606-16750 | sources/v1/main.tex:41 |

Không có cùng citation key nào bị mất field vốn nonempty (title/authors/year/journal/DOI/URL) khi đối chiếu với Schema4/7/8. Ít row hơn ở đây không phải bằng chứng mất tài liệu tham khảo thật.

## 4. Toàn vẹn và handoff M3

- 5001 artifact hashes/counts/bytes hợp lệ; không thấy duplicate element IDs/bibliography keys, dangling edges, multiple parents hoặc cycle/disconnected hierarchy trong kiểm tra.
- `full/tables/` có ba dataset, mỗi dataset 28 Parquet shards:
  - elements: **639649 rows**.
  - hierarchy: **797350 rows**.
  - bibtex: **55459 rows**.
- Multiset hash từng bảng Parquet bằng JSONL của 1399 bài export-ready; không lẫn working partial vào handoff.
- M3 có thể dùng ba bảng này cho phần M2; `papers` và `references` lấy từ M1/preparation, không có sẵn trong ZIP M2 này.

## 5. Hiệu năng và giới hạn

Receipt cả Schema7/8/17 ghi Colab CPU, Python3.13.18, 2 logical CPUs và 4 workers. Resource CSV của bản mới có 1221 samples; peak **740.676 MiB**, mean **620.488 MiB** khớp receipt.

Lượt mới total time giảm **12.10%** so Schema8 và **3.28%** so Schema7; peak RSS tăng tương ứng **8.63%** và **10.54%**. Đây là so sánh các lượt Colab riêng biệt, không phải benchmark đối đầu trên một runtime nên không bảo đảm toàn bộ chênh lệch do code.

Vẫn còn **268 publications không được bàn giao**. Lý do đại diện trong manifest: 218 unresolved citations, 39 partial_version, 10 gate_not_passed, 1 failed_version. Không đồng nhất số bài này với 319 partial versions, hoặc tự quy toàn bộ nguyên nhân cho M1/M2. Failed version vẫn là `2606-15889/v1`, không có failed version mới so Schema7/8.

Kết luận chỉ trong phạm vi ZIP/corpus và các checks đã thực hiện. Hash khớp bản tái chạy chứng minh kết quả Colab đúng bản Schema17 đã kiểm chứng, không chứng minh tuyệt đối mọi nội dung khoa học đều không còn lỗi.

## Evidence

`data/m2_comparison_20261114_zip/`:

- `audit.json`: diff từng bài với Schema4/7/8, graph/inventory, canonical hashes và Parquet.
- `examples_and_receipt_validation.json`: code examples, metadata trước/sau, 6 control records và source line, CRC/receipt/resource validation.
- `paper_stats_validation.json`, `summary.json`.

Lượt này chỉ đánh giá, không sửa parser hoặc commit/push.
