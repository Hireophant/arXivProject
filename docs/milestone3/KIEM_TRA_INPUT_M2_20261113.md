# Kiểm tra dữ liệu mẫu M2 ngày 13/11/2026

## 1. Nguồn và cách kiểm

- ZIP người dùng gửi: `C:/Users/ADMIN/Downloads/Milestone2-20261113T163609Z-1-001.zip`.
- SHA-256 ZIP: `6a735fc607533ac11c47a515b494d2716997a3f3c66a6165658f6f3603720695`.
- Trong ZIP: `Milestone2/Danh/f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9/full/`, gồm báo cáo, thống kê và `full.tar.gz`.
- Đã duyệt thành viên TAR; đọc `m2_stats.json`, `paper_stats.jsonl`, `tables/manifest.json`; đọc trực tiếp schema và dữ liệu cả 84 shard Parquet. Không chạy lại parser, không sửa nguồn.
- Manifest SHA-256: `48db999aa402633f7c530919b4369af11e32369185249c6c334470382d1ca703`.
- Bản trích cục bộ: `data/milestone3/input_sample/full/`. Thống kê kiểm trực tiếp: `data/milestone3/input_audit.json`. Dữ liệu này nằm ngoài Git theo `.gitignore`.
- `pyarrow==22.0.0` phục vụ kiểm tra được cài riêng tại `data/milestone3/tools/`; không thay môi trường hay dependencies của sản phẩm.

## 2. Kết quả đã quan sát

Run do nguồn ghi nhận: `m2-20261112115122-c9139364`, parser schema version `8`. Thống kê nguồn ghi 1.667 bài đã xử lý, 1.390 export-ready và 277 bị loại khi export. Đây là một dataset `Danh`, chưa có bằng chứng là toàn bộ corpus của cả nhóm.

| Bảng thực có | Shards | Rows đọc trực tiếp | Publications có ít nhất một row |
|---|---:|---:|---:|
| bibtex | 28 | 54.969 | 1.305 |
| elements | 28 | 636.634 | 1.312 |
| hierarchy | 28 | 794.302 | 1.312 |

Các shard của từng bảng có cùng schema. Không có khóa `(arxiv_id, citation_key)` trùng trong `bibtex`. Đối chiếu `paper_stats.jsonl`: trong 1.390 bài export-ready có đúng 1.305 bài BibTeX không rỗng và 1.312 bài elements không rỗng; tổng BibTeX/elements cũng khớp Parquet. Vì vậy không lấy số ID xuất hiện trong một bảng thay cho số publication của corpus.

Kiểm bổ sung sau lưu ý của người dùng: không thấy duplicate element ID, duplicate hierarchy edge, cạnh trỏ element/parent không tồn tại (parent rỗng được coi là root theo biểu diễn nguồn), self-parent hay version không nguyên dương. Đây chưa phải kiểm đầy đủ chu trình/cấu trúc cây hoặc tính đúng của nội dung.

**Có 9 entries có year đáng nghi** theo phép sàng lọc khoảng `[1500, 2027]`. Ví dụ thật: `2606-15816`, key `DDL2`, year **2049**. Đây là cờ cần đối chiếu, chưa chứng minh nguyên nhân là parser hay metadata gốc. Không tự sửa 2049 thành một năm đoán, không dùng năm này làm điều kiện loại match. Chưa thấy key rỗng, authors sai kiểu list hoặc item tác giả rỗng trong phép kiểm bổ sung. Ngày cập nhật phần kiểm bổ sung: 14/11/2026; tên file giữ theo ngày bắt đầu kiểm.

| Trường BibTeX rỗng/null | Số entries |
|---|---:|
| title | 2.468 |
| authors | 392 |
| year | 507 |
| doi | 36.897 |
| journal | 10.920 |
| url | 31.942 |

Có 1.100 publications chứa ít nhất 20 entries. Kiểu `authors` đã là `list<string>`; không yêu cầu Nguyên/Khánh parse lại nguyên một chuỗi BibTeX bằng dấu `and`. ID publication trong mẫu đang dùng dạng thư mục `2606-15734`; nội bộ M3 chuẩn hóa sang `2606.15734` và giữ mapping nguồn.

Ví dụ thật: entry `2021arXiv210100027G` của `2606-15734` có DOI `10.48550/arxiv.2101.00027`, URL `https://arxiv.org/abs/2101.00027`, year `2020`. Mã trong URL là mã **bài được trích dẫn**; không nhầm với mã publication chứa entry. Ví dụ cũng cho thấy không nên ép năm BibTeX bằng năm arXiv ID.

## 3. Những gì ZIP chưa cung cấp

Không có bảng `papers`, `references`, metadata M1 hay candidate pool của các bài. Chưa có ground truth M3. `manifest.json` trong ZIP là `m2-published-tables-2.0`, chỉ kê row counts và exclusions, không có hash từng shard hay danh sách đầy đủ bài included. Không dùng validator dành riêng cho manifest mới của `src/parsing/handoff.py` rồi kết luận ZIP lỗi; cần adapter nhận đúng định dạng legacy này và tạo manifest M3 mới có hashes.

Trong workspace có dữ liệu kiểm thử/M1 cũ. Chúng không được tự ghép vào ZIP mới: khác phạm vi, snapshot hoặc có thể là fixture. Lead phải xác minh đúng publication, provenance và độ đầy đủ references trước khi dùng làm candidate pool. Thiếu `references` là `MISSING_M1`, không đồng nghĩa candidate pool rỗng và không tạo nhãn NO_MATCH.

## 4. Quyết định dùng làm đầu vào

1. Dùng `full/tables/bibtex/*.parquet` làm BibTeX chuẩn cho M3; `elements`, `hierarchy` giữ để nộp cuối, chưa dùng làm features ban đầu.
2. Lead bổ sung `papers` và `references` từ M1 tương ứng; xuất về schema trong [hợp đồng](HOP_DONG_DU_LIEU_M3.md). Không cần ba bạn tự khôi phục/crawl lại dữ liệu.
3. Bản JSONL per-publication là nguồn đối chiếu/audit, không trộn thêm entries của 277 bài bị loại vào Parquet khi chưa sửa và xuất lại M2.
4. Chốt JSONL làm nhãn chuẩn nội bộ; CSV UTF-8 là bảng nhập/xuất để gán tay. Không yêu cầu Google Sheets hoặc kết nối tài khoản để code hoạt động.
5. Chọn sơ bộ manual 20 bài/400 entries và automatic 165 bài/7.148 entries từ phần có BibTeX. Đây là lựa chọn kỹ thuật chuẩn bị của Codex theo yêu cầu lead, chưa phải nhãn hoàn thành hay xác nhận của cả nhóm. Danh sách/partition chỉ được khóa sau khi đủ M1.

Hai file đã chuẩn bị cục bộ: `data/milestone3/provisional_publications.csv` (185 bài) và `data/milestone3/manual_annotation_template.csv` (400 dòng PENDING). Không commit dữ liệu này; lead đóng gói bàn giao ngoài Git. Danh sách manual được ghi lại trong [plan phân công](PHAN_CONG_MILESTONE_3_4_NGUOI.md).

Nếu chỉ xét 1.667 bài trong mẫu, ngoài manual có 1.647 bài, cần `max(8, ceil(0.1*1647)) = 165` bài automatic. Đây **không phải quota cuối cho toàn nhóm**. Lead kiểm toàn bộ assignment/corpus trước khi khóa số automatic; không thu mẫu số xuống 1.305 hay 1.390 chỉ vì phần đó dễ dùng.

## 5. Kết luận và giới hạn

Đủ dữ liệu thật để chốt schema BibTeX, chọn mẫu sơ bộ và chia task độc lập. ZIP là đầu ra cần kiểm, không phải ground truth hay bằng chứng M2 hoàn toàn chính xác. Chưa thể chốt nhãn đúng, candidate thật, split production hay chứng minh đáp ứng toàn corpus M3. Các phần thiếu/lỗi được giao cụ thể cho lead trong plan; không chặn Khánh/Nguyên/Khang viết và kiểm module bằng fixtures theo hợp đồng.
