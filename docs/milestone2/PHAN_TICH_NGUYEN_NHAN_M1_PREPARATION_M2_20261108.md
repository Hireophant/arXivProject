# Kiểm toán nguyên nhân lỗi M1 → preparation → M2 — 08/11/2026

> Báo cáo lịch sử của lượt kiểm tra trước khi hợp nhất upstream `05ed4cc`. Revision, số liệu và trạng thái commit/push bên dưới chỉ áp dụng tại thời điểm báo cáo. Kết quả tích hợp mới xem [KET_QUA_HOP_NHAT_20261108.md](KET_QUA_HOP_NHAT_20261108.md).

**Kết luận:** phần lớn số bài chưa được bàn giao hiện tại đến từ bộ đọc/chuẩn hóa M2 và cổng chất lượng theo publication. Preparation trong hai ZIP không làm thay đổi byte dữ liệu đã đóng gói. Có lỗi/giới hạn ở M1 thật: 12 version bị chặn; đã tái hiện **2 version bị từ chối chỉ vì tên file dành riêng của Windows**, dù source tải được và tên hợp lệ trên Linux/Colab. Việc bỏ `.bbl/.sty/.cls` là làm đúng whitelist của đề, nhưng tạo khoảng thiếu dependency mà M2 cần nhận diện và công bố, không được nhầm thành mọi source đều đã đủ để biên dịch.

## 1. Phạm vi và phép kiểm đã chạy lại

- Đã đọc lại [đề M1 chính thức](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/crawling/) và [đề M2 chính thức](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/parsing/), đối chiếu với `ARXIV_PROJECT_FULL.md`, kế hoạch nhóm và code. Đề chính thức và quy ước nội bộ được phân biệt ở mục 2; không coi mọi checklist của nhóm là câu chữ của giảng viên.
- Đầu vào đúng hai ZIP Desktop được cung cấp. Cả hai thuộc snapshot `f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9`, dataset **Danh**, dải `2606.15734`–`2606.17400`: đối chiếu đủ 1667 ID, không thiếu/thừa trong dải.
- Giải nén lại transport từ ZIP preparation vào **thư mục mới**, chạy `stage_prepared_archive` và `validate_prepared_corpus`; so mọi file với raw đã dùng ở lượt trước.
- Tính lại SHA-256 của 35 archive batch M2 cũ và đối chiếu receipt. Không thấy batch checksum sai.
- Chạy lại đủ **1667 publication / 2226 version** bằng code local hiện tại, không dùng parsed cache. Các hàm owner chạy thật; tracer chỉ ghi diagnostics và thông tin trả về theo công đoạn. Đối chiếu mọi status, gate và diagnostic: **1667/1667 bài khớp hoàn toàn** với lượt đo trước cùng source hash.
- Chạy thêm các bài thuộc gói recovery để phân biệt lỗi parser với thiếu nguồn bibliography; trích source M1 lại từ **23 archive gốc đã xác minh**.
- Tải lại hai archive nhỏ từng bị M1 chặn để tái hiện lỗi. Kiểm thêm các version 404, dừng khi gặp rate limit; chi tiết ở mục 3.
- Không sửa production code, raw hay điều kiện pass trong đợt audit này. Kết quả là parse + finalize + storage validation local, không phải benchmark Colab hoặc lần xuất toàn bộ Parquet mới. Các working/Parquet smoke của lượt trước là evidence riêng.

Source SHA-256 parsing/preparation: `4dc0a7da665f59dd92a5f8608d4f83a2f4e26a87affb59df3d7728ebf18b0e50`; `src/crawling/download.py` SHA-256: `082d9126effadbdd18ded37293ece22bc24753dee50d0c810e888f529df67bc3`. Base Git hiện tại `a39cb1b2841925b1e7d689c63696b6c6fcb3f58c`, kèm bản sửa local đã bàn giao ở lượt trước. Không dùng nhãn revision của ZIP cũ để mô tả code chạy mới.

## 2. Đề yêu cầu gì, nhóm tự quy định thêm gì?

| Điểm đối chiếu | Đề chính thức / quy ước | Hệ quả khi phân tích |
|---|---|---|
| M1 giữ loại file | M1 yêu cầu chỉ extract `.tex/.bib`, giữ lệnh figure trong TeX | Thiếu `.bbl/.sty/.cls` trong working corpus chưa chứng minh crawler sai |
| Version PDF-only | M1 giữ record rỗng; M2 ghi empty, không bỏ version | 91 `empty_no_tex` không phải 91 lỗi crawl |
| Phạm vi M2 | Đề ghi “Process every publication produced in Milestone 1.” | Phải giữ coverage mọi bài/version, không được gọi số được xuất là toàn bộ phạm vi đã hoàn thành |
| Parsing/dedup | M2 yêu cầu compilation path, hierarchy, cleanup, math và reference dedup/union | Các phần này là việc M2 phải xử lý; không quy macro đọc chưa được thành lỗi tải nguồn |
| Gate zero-error cho cả bài | `export_ready` và all-versions-clean là thiết kế của code nhóm | Đề không ghi rằng một warning/error nội bộ phải làm loại toàn bộ publication khỏi bảng |
| Identity phải có DOI/full authors/year | Các luật C3 cụ thể là chính sách dedup của nhóm | Đề yêu cầu gộp đúng reference; không bắt mọi reference phải có đủ các trường này |
| D3 và cấm element rỗng | Quy tắc kiểm tính nhất quán/working-schema của nhóm | Có mục đích bảo vệ dữ liệu, nhưng không đồng nhất từng error của validator với vi phạm câu chữ đề |
| `strict=False` | Chỉ ảnh hưởng published working path | Không đổi `export_ready`; exporter Parquet vẫn lọc bằng cờ này |

Nguồn cho hai hàng M1 là [Requirement M1](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/crawling/#requirement); các nghĩa vụ M2 đối chiếu [Requirement M2](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/parsing/#requirement). Các luật nội bộ được thấy trực tiếp trong code, đặc biệt [src/parsing/validation.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/validation.py:246) và [src/parsing/handoff.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/handoff.py:188).

Không vì gate là quy ước nội bộ mà được xóa error để tăng pass: cần sửa grammar, lấy đúng nguồn hoặc giải identity bằng evidence. Nhưng cũng không thể nói “đề bắt loại 1449 bài” khi chính `finalize_publication` và `handoff` đang áp dụng chính sách đó.

## 3. M1: cái gì đúng, cái gì có vấn đề thật?

### 3.1. Phần đã đối chiếu đúng

Inventory hiện có **2123 ready-TeX + 91 no-TeX + 12 blocked = 2226 version**. 91 no-TeX đều có receipt loại `pdf`; không thấy trường hợp HTTP 404 bị đổi thành PDF-only. Dải assigned ID khớp đủ 1667 bài. Record metadata Semantic Scholar: **1665 success, 2 not_found**.

Đã dùng `prepare_source` trích lại 23 source archive gốc trong gói recovery: **23/23 cho cùng bộ `.tex/.bib` và cùng SHA-256 từng file với preparation**. Đây là bằng chứng M1 không sửa nội dung của 23 version đó. Không ngoại suy thành đã kiểm source archive gốc của toàn bộ 2226 version.

M1 loại file ở [src/crawling/download.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/crawling/download.py:162): chỉ ghi `.tex/.bib`. Receipt “success” nghĩa là tìm/giữ được TeX theo tiêu chí của crawler; **không có nghĩa mọi dependency của compilation đã đủ hoặc M2 sẽ đọc được**.

### 3.2. Hai lỗi do bộ lọc tên file M1 đã tái hiện

| Version | Source tải lại | File bị chặn | Nguyên nhân chính xác |
|---|---:|---|---|
| `2606.16222v1` | HTTP 200, 269250 byte | `sec/con.tex` | Regex cấm tên thiết bị Windows `con` |
| `2606.16656v1` | HTTP 200, 35002 byte | `aux.tex` | Regex cấm tên thiết bị Windows `aux` |

Các file trên là tar member thường; chỗ bị từ chối không phải `../`, đường dẫn tuyệt đối hoặc symlink. Số byte archive tải lại khớp record download thất bại trước đó. Chạy lại **chính M1 hiện tại** trên hai archive vẫn cho `Unsafe archive path.`. Điểm phát sinh: [src/crawling/download.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/crawling/download.py:79), được gọi trước khi whitelist trong `_extract_tar`.

Đây là giới hạn/chính sách portability của M1 làm hụt input hợp lệ trên Linux/Colab, không phải tác giả không nộp TeX, cũng không phải preparation làm mất source. Đề không yêu cầu tên file phải hợp lệ trên Windows. Nếu cần hỗ trợ cả Windows/macOS thì phải có ánh xạ đường dẫn vật lý an toàn ↔ tên logic gốc, giữ include resolution và provenance; không sửa chuỗi TeX tùy tiện hoặc bỏ kiểm path traversal.

Hai source mới chỉ nằm trong thư mục audit; chưa được đưa vào raw snapshot cũ, nên số pass ở mục 6 chưa cộng chúng.

### 3.3. Toàn bộ 12 version M1 bị chặn

| Nguyên nhân trong record M1 | Version |
|---|---|
| HTTP 404 (7) | `2606.15862v2`, `2606.15862v3`, `2606.16511v3`, `2606.16665v3`, `2606.16674v3`, `2606.17028v2`, `2606.17283v2` |
| Windows reserved names đã chứng minh (2) | `2606.16222v1`, `2606.16656v1` |
| Case-colliding archive paths (3) | `2606.16767v1`, `2606.17110v1`, `2606.17110v2` |

Tải lại bốn version đầu của nhóm 404 vẫn nhận 404. Đến `2606.16674v3` server trả 429, không có Retry-After rõ; lượt kiểm dừng, không chuyển mirror/đổi IP. Không khẳng định đã xác minh lại toàn bộ 7 lỗi 404 hay nội dung của 3 archive case-collision.

Case-collision cũng do ràng buộc filesystem của code, không tự chứng minh archive hỏng. M1 kiểm casefold cả member sẽ bị bỏ như hình, và preparation cũng có kiểm casefold riêng. Muốn sửa phải biết hai tên đụng nhau là file nào và có thuộc `.tex/.bib` đang dùng không; sửa một tầng M1 rồi để preparation/Mac/Windows làm mất file ở tầng sau là chưa đủ. Archive gốc của 3 ca còn cần đối chiếu sau khi nguồn cho phép tải.

`permanent` trong module failure chỉ có nghĩa không tự retry theo policy, không phải bằng chứng source vĩnh viễn không thể xuất hiện lại.

## 4. Preparation: chưa thấy hỏng dữ liệu trong hai ZIP

| Phép kiểm chạy lại | Kết quả |
|---|---|
| SHA-256 transport | Khớp receipt: `b92d8af326760e6575d942fff829e60a6001f9ed1515630979e08b80a84d2b96` |
| Fresh restage vs raw cũ | **18664/18664 file trùng byte**, không file thừa/thiếu |
| File nguồn trong đó | **9773 `.tex/.bib`**, 348451672 byte |
| Validation | `valid=True`, `issues=[]`, `complete=False` |
| Coverage | 1667 bài / 2226 version, không pending batch |
| M2 cũ | 35 batch archive khớp SHA-256 receipt và cùng snapshot |

`complete=False` xuất hiện vì 12 version upstream bị chặn, không phải dấu hiệu ZIP giải nén hỏng. Preparation khôi phục theo per-version receipt, so tên file và hash trong [src/preparation/milestone2.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/preparation/milestone2.py:334); validator kiểm inventory/provenance/snapshot tại [src/preparation/validation.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/preparation/validation.py:12).

Hai ZIP không chứa lại cả 105 backup archive M1 ban đầu. Vì vậy đây là chạy lại **transport stage + kiểm toàn vẹn preparation**, không phải tái thực hiện `prepare_corpus` từ mọi backup M1 gốc. Kết luận đúng phạm vi: không có bằng chứng preparation làm mất/sửa thêm dữ liệu so với artifact và receipt có sẵn; không thể dùng hash để chứng minh crawler ban đầu đã thu đủ mọi loại dependency.

## 5. M2: nguyên nhân theo từng nhóm, không gộp tất cả thành lỗi crawl

Đếm publication có error trong lượt raw mới; các hàng chồng lấp, không cộng thành tổng số bài:

| Mã lỗi | Số bài | Công đoạn phát sinh/ảnh hưởng | Căn nguyên và hướng xử lý |
|---|---:|---|---|
| `UNSUPPORTED_CONTENT` | 951 | Gather điều kiện, hierarchy, normalization | Grammar/scope/package của M2 chưa đủ; nhiều source có định nghĩa nguyên văn nhưng parser chưa hiểu. |
| `ROOT_UNRESOLVED` | 37 | M2 gather | Nhiều document owners/template hoặc không nhận ra root ở dialect khác/conditional. |
| `INCLUDE_MISSING` | 11 | M2 gather + dependency raw | Phân biệt thiếu section TeX, include động/external package và đồ họa `.pgf/.tikz` đã nằm ngoài whitelist. |
| `BIBLIOGRAPHY_MISSING` | 144 | Nguồn bibliography → M2 extract | Trong raw không có nguồn được gọi; chưa mặc định là tải nhầm hoặc preparation mất file. |
| `CITATION_UNRESOLVED` | 246 | Normalize và validation | Key không map được; thường là lỗi dây chuyền từ thiếu bib, parse entry hoặc key conflict. |
| `REFERENCE_IDENTITY_REVIEW` | 288 | M2 reference dedup | Chính sách bằng chứng identity chưa quyết được, không phải lỗi network. |
| `KEY_CONFLICT` | 69 | M2 reference dedup | Một key trong version trỏ nhiều cluster; có thể source trùng key hoặc dedup chưa giải được. |
| `INVALID_STRUCTURE` | 17 | Normalize / validate | Cây hoặc nội dung parent-child không nhất quán; cần so raw và grammar, không đổi lỗi thành pass. |
| `INVALID_SCHEMA` | 12 | Working validator | Element rỗng hoặc sai schema nội bộ; 12 ca đã soi source riêng. |
| `OUTPUT_VALIDATION_FAILED` | 29 | Serialize/storage guard | Hệ quả của structure/schema, không đủ căn cứ gọi là lỗi Drive. |
| `BIB_ENTRY_UNPARSED` | 1 | M2 BibTeX reader + source entry | Một bài có entry BibTeX hỏng thật được giữ nguyên từ raw. |
| `PARSE_FATAL` | 1 | Hierarchy sau gather | Một ca body nằm trong dependency `.inc` không có trong corpus. |
| `SOURCE_MISSING_OR_INVALID` | 10 | M1 → preparation input | 12 version/10 bài upstream đã nêu; M2 chưa có input để parse. |

### 5.1. Macro/LaTeX: nút thắt lớn nhất vẫn ở M2

Có **951 bài** mang `UNSUPPORTED_CONTENT`; **563 bài chỉ có nhóm lỗi này** trong diagnostics hiện tại, không kèm lỗi input, bibliography, identity hay storage. Đây là chỉ số mô tả blocker, không phải cam kết cứ bỏ error là 563 bài đúng ngữ nghĩa.

Ví dụ có source để chứng minh:

- `2606.15832`: `preamble.tex` định nghĩa `\algname` bằng font/scale/color và `\xspace`; M2 vẫn báo `Unexpanded command \algname`. Bộ proof inline chưa xử lý đủ tổ hợp này.
- `2606.15737`: `macros.tex` định nghĩa `\myparagraph` bằng `\subparagraph`; đây là heading macro có cấu trúc, không phải thiếu source từ M1.
- `2606.15814`: `\def\beq{\arraycolsep=1.5pt\begin{eqnarray}}` có thêm assignment định dạng trước math boundary. Alias matcher chưa nhận; hệ quả là math bị đọc thành prose, rồi phát thêm lỗi `\frac`, `\nabla`, `\nonumber`... Không nên “sửa” bằng cách cho những lệnh toán ấy chạy tự do trong prose.
- `orcidlink`, `ccsdesc`, các checklist/list styles, custom environments và body-local declarations là các họ cần phân loại ngữ nghĩa trước khi thêm grammar.

Các điểm cần sửa là [src/parsing/khang_macros.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/khang_macros.py:95), `safe_body_declarations` và [src/parsing/hierarchy.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/hierarchy.py:623); normalize phải dùng cùng nghĩa macro với hierarchy. Định nghĩa có mặt trong raw không đồng nghĩa M2 đã mở rộng được. Cũng không được mở mọi macro bất chấp redef/scope.

### 5.2. Root và include

- **42 version / 37 bài** root-unresolved: 39 version có nhiều candidate, 3 không được detector nhận ra class. Các ca `main.tex` + `supplement.tex`, hoặc thư mục template `Style/IEEE/...`, là khó chọn compilation owner, không phải bằng chứng crawl sai.
- Hai no-class version của `2606.15794` dùng plain TeX `\input harvmac`, không có `\documentclass`. Crawler giữ TeX đúng; dialect này nằm ngoài root rule hiện tại.
- `2606.16723v1` có `\documentclass` trong hai nhánh `\IfFileExists` của cùng `main.tex`; detector coi argument command opaque và không thấy root. Đây là giới hạn root discovery của M2.
- **11 bài / 18 version** có 41 include diagnostics; 13 diagnostic ở 3 bài (`2606.15873`, `2606.16535`, `2606.16698`) là `.pgf/.tikz`. Không thể xem mọi include này là section TeX bị mất: phần đồ họa bị loại là hệ quả whitelist. M2 cần nhận diện figure dependency và giữ leaf/tham chiếu phù hợp.
- `2606.15889`: root `paper/main_final_arxiv.tex` gọi `paper/main_final_body_arxiv.inc` nhưng raw không có file đó. Gather báo include missing, sau đó hierarchy báo không có document environment. Đây là chuỗi dependency-missing → fatal, không phải hai lỗi độc lập. `.inc` nằm ngoài whitelist; **chưa có archive gốc của ca này để khẳng định file đã bị lọc hay bản nộp vốn thiếu**, nên không gán chắc cho M1.

Điểm đọc code: [src/parsing/gather.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/gather.py:103) và [src/parsing/gather.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/gather.py:190). Với root nhiều candidate, nên dùng thông tin compilation gốc có provenance hoặc quyết định review; không chọn file đầu tiên để lấy pass.

### 5.3. Bibliography thiếu: tách khỏi Semantic Scholar

**144 bài / 182 version** hiện báo thiếu bibliography trong raw; 181 version không có bất kỳ `.bib` nào, một ca `2606.16025v1` gọi `prl.bib` nhưng chỉ có `main.bib`. Ca tên lệch cần xem archive/source, không tự chọn file khác.

Trong **23 archive đã kiểm**, `.bbl` tồn tại thật, `.tex/.bib` sau M1 tái trích vẫn khớp raw. Đây là bằng chứng cụ thể rằng có bibliography bị loại **đúng whitelist**, không phải preparation tự xóa. Không ngoại suy rằng toàn bộ 144 bài đều giống 23 ca này. Gói recovery giảm số bài mang lỗi thiếu bib từ **144 → 129**, và tăng số bài đạt gate **521 → 528**.

M1 Semantic Scholar tạo matching pool `references`; M2 đọc `.bib`/`\bibitem` để tạo `bibtex` và map citation key. Hai nguồn không thay thế trực tiếp cho nhau. Ví dụ `2606.16908` có S2 `not_found` nhưng vẫn M2 export-ready; thiếu S2 không tự sinh `BIBLIOGRAPHY_MISSING`. Không gọi API trong parser M2 là phù hợp với luồng offline này.

Điểm xử lý là [src/parsing/bibliography.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/bibliography.py:377). Nên bổ sung dependency audit vào preparation receipt, giữ cache archive/provenance tách khỏi working whitelist và dùng supplement được kiểm; không sinh reference từ suy đoán key.

### 5.4. Reference identity/key conflicts

Có **288 bài** identity review và **69 bài** key conflict, union **304 bài**; **83 bài chỉ còn nhóm identity/key** trong diagnostics. Đây là các quy tắc gộp tại [src/parsing/reference_dedup.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/reference_dedup.py:51), không phải M1 tải source lỗi.

Một phần do initials vs full names, thiếu year/DOI hoặc journal khác định dạng; một phần là source key bị dùng lại. Đề cho nhiều field nullable; bản thân thiếu DOI/year không có nghĩa entry phải bị loại. Lỗi ở đây xuất hiện khi thuật toán không chứng minh được identity hoặc tạo map key đơn trị. Cần cải thiện trích field, khai thác DOI/URL/arXiv ID có thật, chuẩn hóa tên và cung cấp evidence cho candidate; không mở rộng initials bằng suy đoán.

### 5.5. Structure/schema/storage

**29 bài** không qua storage: nhóm structure **17**, nhóm schema **12**. Full details đã lưu cho cả 17 structure cases và 12 empty-element cases.

Ví dụ schema không phải lỗi crawl:

- `2606.15992`, `2606.16171` có `\section{}`; nhiều bài có `\paragraph{}`, `\part{}` hoặc `\mbox{}`. Source hợp lệ/định dạng rỗng có thể tạo element rỗng mà validator nội bộ cấm. Cần xử lý semantics/layout mà vẫn giữ body.
- `2606.16748`: source `\let\OldAppendixSection\section` bị lexer đọc target `\section` như heading đang thực thi, tạo heading rỗng. Đây là lỗi phân tích lệnh gán của M2, không phải tác giả viết một heading rỗng và không phải preparation cắt mất title.

D3 tại [src/parsing/normalize.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/normalize.py:399) so nội dung component với ordered children. Các lỗi list/math/header, mask/normalization không đồng nhất có thể làm guard từ chối lưu. Một ca có `Unclosed` còn cần đối chiếu phạm vi source; không được kết luận mọi D3 là source ban đầu sai chỉ từ error name.

Validator không-rỗng tại [src/parsing/validation.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/validation.py:103) là ràng buộc working-schema thêm của code. Cần sửa tree/cleanup, không bỏ guard hàng loạt.

### 5.6. Một lỗi `.bib` có gốc ở nội dung tác giả

`2606.16716v1/v2`, `biblio.bib` có chuỗi `@article{@article{zou2014critical,...` (lồng dư một đầu entry), gây unclosed outer group. File trong raw khớp receipt: M1/preparation đã bảo toàn nội dung lỗi, không tạo ra nó. M2 có thể bổ sung recovery grammar cho prefix lỗi xác định, giữ raw/evidence và không invent field; nếu chưa chứng minh được thì giữ entry lỗi để review. Đây là 1 bài `BIB_ENTRY_UNPARSED` còn lại, không phải sự cố API.

## 6. Gate bàn giao giải thích vì sao số “pass” nhỏ hơn số đã lưu

| Snapshot/code | Bài đạt gate | Working/storage hợp lệ |
|---|---:|---:|
| ZIP M2 cũ, `1d01f92` | 218 | 1492 đã lưu |
| Bản nhóm đã sửa, `a39cb1b` | 284 | 1494 |
| Code local hiện tại, raw cũ | **521** | **1638** |
| Code local hiện tại + recovery đã xác minh | **528** | **1638** |

Cùng raw M1, code mới tăng **303 bài đạt gate** so với ZIP cũ; không phải tăng do crawl lại corpus. Bibliography supplement giúp thêm 7 bài. Trong 528 bài có 450 bài chứa TeX và 78 bài chỉ empty-no-TeX.

- Bản raw hiện tại có **1117 bài working hợp lệ nhưng không export-ready**; có recovery là 1110. “Không vào Parquet” không đồng nghĩa đã mất hết working output.
- Ở bản raw, **45 version có trạng thái parsed nằm trong 35 publication vẫn bị loại**, do version khác/cross-version error. Gate xét toàn publication tại [src/parsing/validation.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/validation.py:264); exporter dùng [src/parsing/handoff.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/handoff.py:196).
- `STRICT=False` không thay kết quả gate: nó chỉ thay published-path trong pipeline. Bật/tắt cờ không sửa parsing hoặc identity.
- Vẫn có 4 bài thuộc mốc 346 trước nay cần review sau khi đọc bibliography đầy đủ hơn: `2606.15830`, `2606.15980`, `2606.16230`, `2606.16487`. Đã công bố ở báo cáo sửa trước, không giấu khỏi số tăng ròng.

## 7. Đọc đúng 5 nhãn trong log bạn gửi

| Nhãn / số | Đơn vị thực | Diễn giải đúng sau khi đối chiếu |
|---|---|---|
| `m1_crawl_failed: 5` | Version | 2 Windows-name rejection + 3 case-collision; không phải 5 lỗi gọi API trong M2 |
| `m1_permanent_source_failure: 7` | Version | 7 source HTTP 404 trong record M1; không gộp thành PDF-only |
| `m2_output_failed: 247` | Version thuộc 175 bài | Cả 175 error gốc đều bắt đầu `Invalid publication for storage:`. Nhãn cũ gom lỗi storage validation vào write failure; chưa có evidence đây là lỗi Drive/disk |
| `m2_parse_or_validation: 1718` | Version | Nhóm tổng của macro, tree, bibliography, cite, identity và validation, không phải 1718 bài độc lập |
| `parsed: 8` | Version | Tự version đã parsed, nhưng publication còn version khác lỗi nên vẫn nằm trong excluded list; `parsed` không phải lỗi riêng |

Tổng là **1985 version records của 1449 bài bị loại**, không phải cộng các nhãn để ra 1667 publication. Một lỗi publication-level cũng có thể áp dụng cho nhiều version. Error macro/identity còn lặp tại node/paragraph/sentence hoặc validator, nên số dòng diagnostic không bằng số nguyên nhân độc lập.

Bản mới đã tách `OUTPUT_VALIDATION_FAILED` khỏi `OUTPUT_WRITE_FAILED` tại [src/parsing/pipeline.py](/Users/danhtruongnguyenthanh/Documents/arXivProject/src/parsing/pipeline.py:430). 35 batch ZIP M2 cũ khớp checksum là bằng chứng bổ sung chống việc tự kết luận corruption transport từ nhãn output-failed.

## 8. Thứ tự khắc phục đề xuất

1. **Sửa acceptance policy M1 cho tên file Linux hợp lệ**, giữ chống traversal/link. Tái tạo receipt và chạy preparation snapshot mới cho hai ca reserved names; không sửa marker thủ công. Với case-collision, kiểm archive gốc và đồng bộ policy M1/preparation/transport/filesystem.
2. **M2 grammar và macro boundaries**: ưu tiên body declarations, alias math có assignment định dạng, heading macros và lệnh `let`/redef; sau đó metadata/style/package signatures và custom environment. Test phải bảo vệ source spans và D3. Đây là nhóm blocker lớn nhất.
3. **Dependency/root audit**: phân loại include body `.tex`/`.inc`, TeX-distribution package và figure `.pgf/.tikz`; dùng compilation metadata có provenance để giải main/template/supplement. Không tự chọn root theo tên khi còn ambiguity.
4. **Bibliography source và identity**: giữ M1 whitelist đúng đề; tiếp tục recovery từ archive đúng version khi được phép tải, kiểm bản thảo/checksum; sửa extraction trước khi giải các candidate identity. Tách source thật hỏng khỏi grammar parser chưa hỗ trợ.
5. **Working schema/normalization**: sửa empty formatting/heading và D3 trên 29 bài cụ thể. Chỉ điều chỉnh severity/gate sau khi có căn cứ ngữ nghĩa; không dùng `strict=False` như cách sửa dữ liệu.
6. Chạy lại toàn corpus sau từng nhóm sửa, so semantic payload/gate/coverage; báo riêng 91 PDF-only, 12 upstream blocked và các ngoại lệ dialect. Benchmark Colab/Book là công việc sau, không thay cho sửa tính đúng.

## 9. Evidence và cách tái lập

Trong `data/m2_stage_audit_20261108/`:

- `input_integrity.json`: transport hash, restage byte comparison, 35 batch receipts.
- `m1_reextraction.json`: tái trích 23 archive bằng M1, hashes và member inventory.
- `blocked_download_probe.json`: hai source nhỏ HTTP 200, path bị chặn và replay M1.
- `remaining_m1_probe.json`: bốn 404 tái kiểm và lần 429 dừng lượt.
- `summary.json`, `publication_causes.csv`: đủ 1667 bài, code/family/gate theo bản cũ và mới.
- `diagnostics.csv`: toàn bộ **77818 error records** kèm công đoạn đầu tiên quan sát được, path/offset và source excerpt khi có.
- `message_variants.csv`: nhóm message, số publication/version/event và ví dụ. Các message có decision ID/key riêng tạo nhiều variant; không diễn giải chúng thành lỗi nguyên nhân độc lập.
- `source_cases.json`, `detail_cases.json`, `structure_cases.json`: root/include/bib và các ca source đã soi kỹ.
- `core.jsonl`, `recovered.jsonl`, `complete.json`, `replay_stages.py`: replay và tracer. `first_observed_stage` là nơi diagnostic xuất hiện lần đầu, **không tự động là nguyên nhân gốc**; bibliography thiếu có thể phát hiện ở M2 nhưng bắt nguồn từ whitelist ở M1.

Không gọi quy trình này là đã crawl lại toàn M1: chỉ dùng archive gốc đã có và các probe public đã nêu, dừng đúng khi 429. Không gọi preparation được chứng nhận tuyệt đối khi chưa có đủ 105 archive M1 đầu vào. Các kết luận chắc chắn, suy luận và phần chưa xác minh được tách trong từng mục.

Hai ZIP là dataset **Danh**; nếu chạy notebook lại phải chọn đúng `DATASET_NAME='Danh'` và snapshot trên. Default `Danh2` trong notebook hiện tại không phải dataset của hai ZIP này. Đây là điều cần kiểm khi chạy lại, không phải kết luận runcũ đã dùng nhầm (runcũ và snapshot đã đối chiếu khớp).
