# Audit M3: Quota Manual Pool, Hai Mẫu Số MRR@5 & Chẩn Đoán Candidate Pool

> **Mốc lịch sử.** Số liệu replay trong tài liệu phục vụ truy vết. Dùng [kết quả M3 gói READY ngày 30/11](KICH_BAN_HOP_TEAM_20261201.md#53-test-cuối-có-bao-nhiêu-mục-đúng-và-điểm-tính-thế-nào) cho poster và báo cáo hiện tại.

- **Nhánh thực hiện:** `audit/m3-qa-and-pool` (tách từ `master` @ `16d4c62`)
- **Artifact đối chiếu (không chỉnh sửa):**
  - `data-M3/handoff/khang-20261120/locked/{annotation_context.jsonl, publications.csv}`
  - `data-M3/handoff/khang-model/{labels.jsonl.gz, validation.json, run_manifest.json}`
- **Ngày kiểm tra:** 2026-11-29

---

## 1. Hai mẫu số MRR@5 từ artifact đã khóa (`validation.json` & `run_manifest.json`)

| Tập | Nhóm | Labeled (`n_all`) | Có đích (`MATCH`) | `rr_sum` | MRR@5 toàn bộ (`rr_sum / n_all`) | MRR@5 có đích (`rr_sum / MATCH`) |
|---|---|---:|---:|---:|---:|---:|
| **Valid** | **Tổng** | **315** | **140** | **140,0** | **0,444444** | **1,000000** |
| Valid | Manual | 80 | 43 | 43,0 | 0,537500 | 1,000000 |
| Valid | Automatic | 235 | 97 | 97,0 | 0,412766 | 1,000000 |
| **Test** | **Tổng** | **248** | **146** | **145,0** | **0,584677** | **0,993151** |
| Test | Manual | 80 | 44 | 43,0 | 0,537500 | 0,977273 |
| Test | Automatic | 168 | 102 | 102,0 | 0,607143 | 1,000000 |

- Theo mẫu số **toàn bộ mục** (tính `NO_MATCH` = `0`): Valid = `0,444444`, Test = `0,584677`.
- Theo mẫu số **chỉ gồm mục có đáp án** (nếu áp dụng phản hồi Q&A mà Nhóm 8 dẫn): Valid = `1,000000` (`140/140`), Test = `0,993151` (`145/146`).

---

## 2. Audit Quota Manual Pool (20 bài, 400 entries)

| `arxiv_id` | Tập | Số ứng viên (`candidates`) | `entries` đã gán | `MATCH` | `NO_MATCH` | Đạt $\ge 20$ `MATCH`? |
|---|---|---:|---:|---:|---:|:---:|
| `2602.00251` | train | 30 | 20 | 7 | 13 | Không |
| `2602.00504` | train | 41 | 20 | 19 | 1 | Không |
| `2602.02289` | valid | 62 | 20 | 13 | 7 | Không |
| `2602.04072` | train | 14 | 20 | 8 | 12 | Không |
| `2602.04120` | train | 14 | 20 | 14 | 6 | Không |
| `2602.21959` | valid | **3** | 20 | **0** | 20 | Không |
| `2602.23081` | train | 8 | 20 | 8 | 12 | Không |
| `2602.23105` | train | 11 | 20 | 7 | 13 | Không |
| `2602.23752` | train | 19 | 20 | 14 | 6 | Không |
| `2606.15817` | train | 12 | 20 | 5 | 15 | Không |
| `2606.18172` | test | 11 | 20 | 9 | 11 | Không |
| `2606.18428` | test | 26 | 20 | 15 | 5 | Không |
| `2606.18645` | valid | 37 | 20 | 13 | 7 | Không |
| `2606.19420` | train | 80 | 20 | 10 | 10 | Không |
| `2606.20648` | train | **5** | 20 | **0** | 20 | Không |
| `2606.20730` | train | 30 | 20 | 19 | 1 | Không |
| `2609.03906` | test | 29 | 20 | 19 | 1 | Không |
| `2609.04354` | valid | 24 | 20 | 17 | 3 | Không |
| `2609.05600` | test | **7** | 20 | **1** | 19 | Không |
| `2609.06292` | train | **3** | 20 | **0** | 20 | Không |
| **Tổng (20 bài)** | — | — | **400** | **198** | **202** | **0 / 20** |

**Hai nguyên nhân gốc rễ khiến `0/20` bài đạt $\ge 20$ `MATCH`:**
1. Template `manual_entries.csv` **cắt đúng 20 entries/bài** (`2602.00504`, `2606.20730`, `2609.03906` đều đạt `19/20`, mỗi bài chỉ cần tìm thêm **1 cặp khớp đã xác minh** nếu giữ bài).
2. **11/20 bài** có số ứng viên candidate pool $< 20$ (`2602.04072`: 14, `2602.04120`: 14, `2602.21959`: 3, `2602.23081`: 8, `2602.23105`: 11, `2602.23752`: 19, `2606.15817`: 12, `2606.18172`: 11, `2606.20648`: 5, `2609.05600`: 7, `2609.06292`: 3). *Lưu ý:* kết luận “không thể có 20 `MATCH`” chỉ đúng nếu quota yêu cầu 20 reference **khác nhau** hoặc có ràng buộc một-một giữa entry và reference.

**Kết luận hành động trước bước kế tiếp:**
- Cần xác nhận với nhóm/TA xem **phản hồi Q&A** (yêu cầu $\ge 20$ `MATCH`/bài manual và đổi mẫu số MRR@5) có áp dụng cho team mình không:
  - Nếu **chỉ đổi mẫu số**: chỉ tính lại điểm trên `predictions.parquet` hiện có (`145/146 = 0,9932`).
  - Nếu **phải đạt $\ge 20$ `MATCH`/bài manual**: cần rà lại cả 20 bài (gán thêm cặp khớp đã xác minh cho các bài còn dư như nhóm `19/20`, hoặc thay các bài có `< 20` ứng viên), rồi train và đánh giá lại.

---

## 3. Chẩn đoán `NO_MATCH` trên Manual Pool (theo phương pháp `feature_evidence.py` của Nhóm 8)

Phân tích `202` mục `NO_MATCH` trong `annotation_context.jsonl` (`url`, `doi`, `journal`, `title`):

| Nhóm nguyên nhân | Số mục | Tỷ lệ / 202 `NO_MATCH` | Ghi chú |
|---|---:|---:|---|
| Có arXiv ID có tiền tố rõ (`arxiv.org/abs\|pdf/`, `10.48550/arxiv.`, `arxiv:`) nhưng **vắng khỏi candidate pool** | **22** | **10,89%** | Tập trung nhiều ở `2609.05600` (6 mục) và `2602.23105` (5 mục). Bước tiếp theo là lần theo dữ liệu S2 thô và bảng `references` qua từng bước lọc, chuẩn hóa |
| Chỉ khớp số trần `YYMM.NNNNN` (không có tiền tố) & vắng khỏi pool | 2 | 0,99% | Cả 2 đều là dương tính giả của regex trần (`2024.00126`, `2007.70731` — số báo/trang IEEE) → củng cố lý do dùng regex có tiền tố |
| Không có arXiv ID trong trường BibTeX | 178 | 88,12% | Tài liệu ngoài arXiv hoặc arXiv không ghi ID |
| Kiểm tra chéo ID có tiền tố khớp trong pool nhưng gán `NO_MATCH` | **0** | **0%** | Phép kiểm theo ID có tiền tố **chưa phát hiện** mục `NO_MATCH` nào có ID khớp trong pool (các lỗi nhãn không có ID rõ vẫn nằm ngoài phép kiểm này) |

---

## 4. Phân tích ca lỗi Test duy nhất (`2606.18172 / Büyükçolaka`, hạng `11/11`)

Kiểm tra trực tiếp bằng `src.matching.cleaning` + `src.matching.features` trên tập Test manual:
- **Mục lỗi:** `arxiv_id = 2606.18172`, `citation_key = Büyükçolaka`, `groundtruth = 2512.12231` (`11` ứng viên trong pool).
- **Vector 7 features của cả 11 ứng viên đều giống hệt nhau:**
  `title_jaccard=0.0, author_jaccard=0.0, arxiv_id_signal=0.0, title_missing=1, authors_missing=0, title_char_3gram=0.0, author_coverage=0.0` → xếp theo ID từ điển nên `2512.12231` rơi xuống hạng **`11/11`**.
- **Hiện trạng quan sát được & các bước cần kiểm chứng tiếp:**
  1. **M2 → M3 (`title=None`):** Trong `annotation_context.jsonl`, tiêu đề và mã arXiv của entry nằm trong `authors[1]`:
     `authors = ['Y. Büyükçolaka', 'On Well-VE-Dominated Graphs. Preprint. Arxiv. 2512.12231']`, `year = 2025`. Cần kiểm source TeX hoặc `.bbl` gốc của `2606.18172` để xác định chính xác chỗ `src/m2/bib.py` đưa đoạn đó vào sai trường.
  2. **Cleaning M3 (`src/matching/cleaning.py:350`):** `_cited_ids()` trên `master` chỉ đọc `('url', 'journal', 'doi')` (không đọc `title` hay `authors`), và pattern `_CITED` yêu cầu `arxiv:` có dấu hai chấm (`(?<![\w./])arxiv:\s*`) nên mẫu `Arxiv. 2512.12231` chưa khớp tiền tố hiện tại.
  3. **Giới hạn của `year` & lệch 1 chữ ở họ tác giả:** Entry ghi `Büyükçolaka` còn đáp án `2512.12231` ghi `Yasemin Büyükçolak` → `author_jaccard = 0.0`. Đáng chú ý là **trong 11 ứng viên có tới 4 ứng viên cùng năm 2025** (`2503.05562`, `2507.18272`, `2508.16338`, `2512.12231`), nên **thêm feature năm riêng lẻ sẽ không giải quyết được ca này** — cần khôi phục đúng `title` / ID từ khâu parse M2.
