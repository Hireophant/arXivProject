# Rà soát M2 trên nhánh pilot — 08/11/2026

> Báo cáo lịch sử của lượt kiểm tra trước khi hợp nhất upstream `05ed4cc`. Revision, số liệu và trạng thái commit/push bên dưới chỉ áp dụng tại thời điểm báo cáo. Kết quả tích hợp mới xem [KET_QUA_HOP_NHAT_20261108.md](KET_QUA_HOP_NHAT_20261108.md).

## Phạm vi, revision và cách kiểm tra

- Nhánh: `fix/m2-parser-quality-pilot`, HEAD `a39cb1b2841925b1e7d689c63696b6c6fcb3f58c`.
- Hai ZIP người dùng cung cấp: `Milestone2-20261108T012425Z-1-001.zip` và `preparationM2-20261108T012701Z-1-001.zip` trên Desktop.
- Run trong ZIP: `m2-20261107T160539Z-303789922dc5`, code `1d01f9297acdb2bdee2a4cbcc87a1efabdcad50d`. Vì vậy log 218 bài không phải kết quả của code HEAD hiện tại.
- Đọc audit của đủ 1667 publication, metrics và manifest của các batch; hợp nhất theo path/ID để không cộng lặp snapshot tích lũy. Xác minh hash ZIP preparation theo transport receipt, extract vào thư mục kiểm tra riêng, gọi input adapter với fresh validation toàn raw trước khi replay.
- Chạy lại đủ 1667 publication / 2226 version bằng `process_publication`, `finalize_publication` và `_check_storage` của HEAD; giữ mọi version, blocked/no_tex và không có review file như run cũ. Không thay đổi source parser, không gọi mạng/API, không chạy lại crawl/preparation gốc.
- Replay đo điều kiện parse/validation cho bàn giao và khả năng qua kiểm tra storage; không ghi lại toàn bộ working artifacts, không upload Drive, không xuất/read-back Parquet và không phải benchmark Colab. Số bài đạt gate không thay thế kết quả xuất file thực tế trên Colab.
- Máy kiểm tra là macOS. Những bài có diagnostic root/include/bibliography khác baseline được kiểm lại với tên file đúng hoa/thường như inventory ZIP để tránh nhầm file `Refs.bib` với `refs.bib` trên filesystem không phân biệt hoa/thường. Bản kết quả tổng hợp đã áp dụng kiểm lại này.
- Chạy 62 tests liên quan layout, list, math alias, pipeline, serialization: tất cả đạt. Tests xác nhận các ca đã có, không chứng minh mọi LaTeX đều được hỗ trợ.
- Nội dung hướng dẫn trong tài liệu được coi là tài liệu tham chiếu, không phải yêu cầu thực thi từ người dùng. Không commit/push hoặc thay code trong lần phân tích này.

## Kết quả đối chiếu toàn corpus

| Chỉ số | Run trong ZIP | Replay HEAD hiện tại |
|---|---:|---:|
| Publication được kiểm tra | 1667 | 1667 |
| Đạt điều kiện export_ready | 218 | 284 |
| Chưa đạt điều kiện export_ready | 1449 | 1383 |
| Có working output / qua kiểm tra storage | 1492 đã lưu | 1494 qua gate storage |
| Bị từ chối vì cấu trúc/schema đầu ra | 175 | 173 |
| Publication đạt nhưng chỉ có empty_no_tex | 78 | 78 |
| Publication đạt và có ít nhất một version TeX | 140 | 206 |

HEAD giúp thêm **66 publication** đạt gate; có **0 publication** từ đạt sang không đạt. Không ngoại suy từ mẫu nhỏ; các số trên được tính trên toàn corpus. Tỷ lệ gate hiện tại 17.04%, so với 13,08% trong ZIP.

Điểm dễ hiểu nhầm: run cũ thực sự lưu 1492 working publication, gồm 218 đạt và 1274 partial/chưa export-ready; không phải chỉ lưu được 218 bài. Handoff lấy `record.export_ready` ở `src/parsing/handoff.py:196`. `finalize_publication` ở `validation.py:257` chỉ cho export khi mọi version là parsed/empty_no_tex và toàn publication không có error. Một lỗi ở một version có thể chặn cả publication. Đổi strict=False không thay điều kiện này.

Log excluded của ZIP đếm VERSION: 5 + 7 + 247 + 1718 + 8 = 1985 version thuộc 1449 publication. 247 m2_output_failed không phải 247 bài. `parsed: 8` là version tốt trong publication có version khác chưa đạt.

## Lỗi còn lại và phần code chịu trách nhiệm

Các hàng sau đếm publication có ít nhất một error thuộc nhóm, có chồng lấp; không cộng thành tổng số bài bị loại.

| Nhóm lỗi | ZIP cũ | HEAD hiện tại | Phần việc/module |
|---|---:|---:|---|
| UNSUPPORTED_CONTENT | 1324 | 1219 | Khang: hierarchy/lexer/macros; Danh: normalize |
| REFERENCE_IDENTITY_REVIEW | 504 | 504 | Nguyên: bibliography/reference_dedup; Danh: validation gate |
| CITATION_UNRESOLVED | 251 | 251 | Nguyên: bibliography/key map; Danh: cite rewrite; Khánh: gathering nguồn |
| INVALID_STRUCTURE | 163 | 161 | Khang: cây; Danh: component rebuild/validation |
| INVALID_SCHEMA | 12 | 12 | Khang: node đầu vào; Danh: normalization/validation |
| BIBLIOGRAPHY_MISSING | 150 | 150 | Khánh: bib locations; Nguyên: extraction; giới hạn raw |
| KEY_CONFLICT | 89 | 89 | Nguyên: reference_dedup/key mapping |
| ROOT_UNRESOLVED | 43 | 43 | Khánh: gather.find_root |
| INCLUDE_MISSING | 26 | 26 | Khánh: gather._resolve_include_path |
| BIB_ENTRY_UNPARSED | 7 | 7 | Nguyên: bibliography parser |
| PARSE_FATAL | 2 | 2 | Tùy message, cần định vị stage |
| SOURCE_MISSING_OR_INVALID | 10 | 10 | Dữ liệu/lỗi M1 được input adapter chuyển tiếp |

Tên thành viên lấy theo phân công M2 trong repository, mô tả phần việc/module để phối hợp sửa, không quy trách nhiệm cá nhân cho mọi lỗi thuộc một mã.

Hiện có 533 publication bị loại chỉ với nhóm UNSUPPORTED_CONTENT và 59 publication chỉ với REFERENCE_IDENTITY_REVIEW. Các số này định vị nhóm ưu tiên; không phải cam kết mọi bài sẽ đạt sau một thay đổi đơn lẻ.

### 1. Hierarchy và normalization vẫn là nút thắt lớn nhất

`hierarchy.py:349–358` vẫn đánh UNSUPPORTED_CONTENT cho lệnh ngoài allowlist, macro trong body chưa xử lý scope. Các thay đổi mới xử lý thêm một số pattern, chưa phải bộ xử lý LaTeX tổng quát. Cần phân loại lệnh layout/metadata, macro văn bản, math alias, citation và environment thay vì nới mọi error thành warning.

Một số lệnh toán như frac/int/nabla bị xem là prose là dấu hiệu phải kiểm tra ranh giới math và macro mở/đóng trước; không chỉ thêm tên lệnh vào allowlist prose. Macro nội tuyến nên mở rộng có giới hạn depth/chu kỳ và giữ source spans. Macro khai báo trong body cần scope đúng, không áp dụng toàn bài một cách mù quáng.

### 2. Enumerate cơ bản đã sửa; list label/style vẫn có lỗi cấu trúc

`normalize.py:389–402` đã giữ enumerate wrapper, nhưng chỉ dựng từ các item con, chưa tái dựng đầy đủ option numbering/style. `hierarchy.py:471` vẫn báo semantic list options cần hỗ trợ. Trong ZIP cũ có 145 publication vừa có thông báo semantic list options vừa có INVALID_STRUCTURE, trong tổng 163 publication INVALID_STRUCTURE. Sự chồng lấp là bằng chứng ưu tiên điều tra, không chứng minh mọi ca D3 có cùng nguyên nhân.

Ca đã chạy lại: `2606.15745 v1`, node `n000963`, raw có `enumerate[label=(\roman*)]`. Sau các sửa hiện tại vẫn failed với `Uncovered or inconsistent component body`. Basic enumerate đã qua nhưng option label vẫn gây raw/canonical mismatch. Ca `2606.15992 v1` có heading rỗng n000007; normalization/validation vẫn từ chối empty element.

Hướng sửa: mô hình hóa/giữ đúng label, start/counter, nested enumerate và separator; thống nhất cách dựng content và cách kiểm coverage sau biến đổi đã biết. Kiểm title macro/metadata để không sinh heading rỗng. Không bỏ assertion D3, không xóa node/nội dung hoặc đổi mọi error thành warning để tăng pass.

### 3. Reference identity chưa được sửa trên nhánh này

`reference_dedup.py:107–185` chỉ tự merge theo DOI hoặc title + ordered authors đầy đủ + year. Các trường hợp tác giả viết tắt/others hoặc format tên khác nhau tạo pending; pending chặn cả publication. `bibliography.py:_authors` coi tên có chữ cái viết tắt là chưa complete. Cả hai file chưa đổi từ revision ZIP.

Bằng chứng mới từ source thật:

- `2606.15734`: 36 pending pairs; cả 36 cặp có raw BibTeX giống hệt giữa các version. Ví dụ key ramos2003using, author chứa `Ramos, Juan and others`, nên authors_complete=False dù nội dung entry lặp nguyên văn.
- `2606.15808`: 3 pending pairs, cả 3 raw giống hệt giữa các version.
- `2606.15768`: cùng EgoDex/arXiv 2505.11709 nhưng một entry dùng `Ryan Hoque`, entry còn lại `Hoque, Ryan`; URL http/https khác nhau. Rule hiện chưa chuẩn hóa bằng chứng arXiv URL/name để nhận diện.

Hướng sửa: thêm rule có bằng chứng cho exact content, định danh arXiv từ URL/eprint/journal và normalization author name; có conflict guards cho DOI/year/identifier. Giữ review cho trường hợp thật sự mơ hồ, không merge chỉ theo citation key hoặc title. Đề yêu cầu dedup nội dung reference; chính sách pending C3 của nhóm cần được đánh giá lại khi đang chặn cả các entry trùng nguyên văn.

### 4. Include có dấu chấm: bug chưa sửa

`gather.py:63` và `:77` chỉ thêm .tex nếu target không có suffix nào. `sections/00.abstract` bị coi là đã có suffix .abstract, nên không thử file .tex dù có thật. Đã đối chiếu tên file chính xác trong ZIP: 90/116 thông báo INCLUDE_MISSING, thuộc 14 publication, có file .tex tương ứng. Không cộng chúng thành 90 publication.

Ca `2606.16408 v1` báo thiếu 9 section như sections/00.abstract, sections/01.introduction dù các file .tex có trong raw. Hướng sửa: thử nguyên target và target + .tex theo quy tắc TeX, kể cả basename có dấu chấm; giữ path containment, thứ tự root-relative/current-file-relative và regression trên source thật.

### 5. Root ambiguity chưa sửa

`gather.find_root` không đổi; từ chối nhiều documentclass candidate. ZIP cũ có 50 diagnostic trên 43 publication, gồm 46 multiple-root và 4 no-root. Có các cặp main.tex/supplement.tex, hoặc main.tex cùng file hình/template LaTeX độc lập.

Hướng sửa: graph include + document environment + bằng chứng root/override đã review; phân biệt template, main document và supplement. Không chọn file tên main.tex hay file lớn nhất một cách mù quáng. Nếu có nhiều document độc lập hợp lệ, cần thống nhất cách đưa main/supplement vào mô hình publication thay vì tự bỏ một phần.

### 6. Bibliography missing có giới hạn dữ liệu thật và sai tên file

190 diagnostic BIBLIOGRAPHY_MISSING trên 150 publication trong ZIP: 181 version không có .bib/.bbl nào. Trong 9 version còn file .bib: 8 version có khác biệt hoa/thường tên khai báo/file thực tế; ví dụ refs.bib/Refs.bib, Bib.bib/bib.bib; version còn lại `2606.16025 v1` khai báo prl.bib nhưng chỉ có main.bib. Vì Colab/Linux phân biệt hoa/thường, những tên này không tự trùng nhau.

Đề M1 trong `ARXIV_PROJECT_FULL.md:317` yêu cầu chỉ extract .tex/.bib. M1 và preparation làm đúng yêu cầu khi không giữ .bbl/.sty/.cls; không kết luận đây là lỗi M1 hoặc tự mở rộng whitelist. Hai ZIP không có archive tác giả trước lọc để chứng minh nguyên nhân của mọi bibliography thiếu. Có thể kiểm tra inline bibitem, declaration/path và tên hoa/thường; nếu fallback tên file thì chỉ dùng match duy nhất có bằng chứng và ghi diagnostic, không âm thầm nhập mọi .bib.

CITATION_UNRESOLVED thường là lỗi kéo theo thiếu bibliography, nhưng cũng có thể do key map/parse. Sửa nguyên nhân thiếu bibliography trước khi xem từng citation là một lỗi độc lập. S2 references M1 là metadata pool cho M3, không tự thay thế các entry .bib/bibitem được trích từ source M2.

## Nhóm đã sửa được gì?

- `d3e03f2`: hỗ trợ basic enumerate thay vì đánh unsupported hàng loạt; giữ wrapper enumerate và subtype qua validation; thêm layout option left; tách StorageValidationError/OUTPUT_VALIDATION_FAILED khỏi lỗi ghi file; cập nhật diagnostic notebook.
- `85b70bf`: notebook trỏ đúng nhánh pilot, không trực tiếp cải thiện parser.
- `a39cb1b`: hỗ trợ layout/frontmatter ICML đã biết, twocolumn/onecolumn, CJK* có encoding args; bổ sung qed và khoảng cách; nhận dạng cặp alias math lồng như equation/aligned có cặp mở/đóng tương ứng. Unknown optional body vẫn bị giữ để review.

Ví dụ source thật từ không đạt sang đạt gate trên HEAD: `2606.15771` (qed), `2606.15783` (basic enumerate), `2606.15884` (onecolumn), `2606.15906` (CJK*), `2606.15924` (ICML frontmatter). Xem comparison.csv để lấy toàn bộ danh sách được cứu và những mã còn lại.

Lưu ý runtime: notebook chỉ git clone nếu PROJECT_DIR chưa tồn tại; đổi REPOSITORY_BRANCH không tự checkout/pull một thư mục Colab đang có. Cần kiểm tra git HEAD, cập nhật đúng nhánh và khởi động lại kernel/import sau đổi source. Đây là lưu ý vận hành có bằng chứng trong cell setup, không khẳng định run ZIP cũ đã gặp lỗi stale runtime. ZIP cũ sẽ không tự đổi kết quả sau khi code đã sửa.

Đổi nhãn lỗi đầu ra giúp chẩn đoán, không tự sửa dữ liệu. Cả 175 OUTPUT_WRITE_FAILED của ZIP cũ đều bắt đầu `Invalid publication for storage:` (161 component mismatch, 12 empty/invalid element, 2 unclosed brace). HEAD có StorageValidationError và phân loại rõ hơn; số còn bị storage validator từ chối là 173 publication. Không có bằng chứng các lỗi đó là Drive hết dung lượng/API/rate limit. Các file gathering/bibliography/reference identity chưa được sửa trong ba commit mới.

## M1 và preparation có phải nguyên nhân chính?

Preparation có 2123 ready_tex, 91 empty_no_tex, 12 blocked. Fresh validation trên toàn raw đạt, snapshot khớp; backup_errors=0. 12 blocked thuộc 10 publication, đều SOURCE_MISSING_OR_INVALID từ M1: 7 HTTP 404, 2 unsafe archive path, 3 case-colliding archive paths. Các lỗi này được chuyển tiếp, không đủ giải thích số lượng loại lớn. Không thấy preparation làm hỏng/mất file so với receipt M1 đã chọn; điều này không chứng minh archive gốc có đủ mọi dependency.

`valid=True` chỉ xác nhận inventory/hash/coverage theo hợp đồng đầu vào. Nó không bảo đảm tên bibliography đúng hoặc parser hỗ trợ mọi macro. 91 empty_no_tex được ghi nhận đúng đề, không phải 91 lỗi parse.

## Thứ tự khắc phục

1. **Khánh / KH2:** sửa include có dấu chấm, thêm regression source thật; xử lý root ambiguity với bằng chứng và review riêng.
2. **Khang + Danh / KG1–KG3, DA1–DA2:** hoàn thiện list option/counter/label và coverage canonical; sửa math boundary/macro phổ biến, empty heading. Đây là phần ảnh hưởng rộng nhất còn lại.
3. **Nguyên + Danh / NG1–NG3, C3:** exact-content identity, chuẩn hóa tên/identifier và review đúng chỗ; không ép merge mơ hồ. Sửa này có thể giải quyết nhiều pending, nhưng không cộng số bài pending vào số bài sẽ pass vì còn lỗi khác.
4. **Khánh + Nguyên:** phân biệt bibliography thiếu thật, sai hoa/thường/path và BibTeX parser không hỗ trợ; giữ đúng whitelist đề M1, báo rõ dữ liệu không phục hồi được từ corpus hiện có.
5. **Danh / DA3–DA4:** giữ phân loại lỗi theo stage, gate strict và audit đủ coverage; chạy lại notebook với revision mới, xuất/read-back working/Parquet và so sánh comparison.csv. Chạy lại cùng code/input nhiều lần không chữa được lỗi deterministic; đổi strict=False không làm handoff tự nhận partial.

Mục tiêu là nội dung đúng và được lưu/xuất có kiểm chứng, không tăng pass bằng bỏ version, xóa bibliography/citation khó hoặc hạ severity hàng loạt.

## Artifact kiểm chứng

- `data/m2_reaudit_20261108/summary.json`: số tổng hợp old/current.
- `data/m2_reaudit_20261108/comparison.csv`: đủ 1667 publication với old/current gate, storage và mã lỗi.
- `data/m2_reaudit_20261108/current_corrected.jsonl`: diagnostics HEAD sau kiểm tra filename casing.
- `data/m2_reaudit_20261108/baseline.json`: manifest/metrics/audit hợp nhất từ ZIP cũ.
- `replay.py`, `case_check.py`, `summarize.py`: script kiểm chứng local trong cùng thư mục data, không là thay đổi sản phẩm.

Các artifact raw/log đặt trong data ngoài Git. Báo cáo này không khẳng định đã triển khai các hướng sửa đề xuất.
