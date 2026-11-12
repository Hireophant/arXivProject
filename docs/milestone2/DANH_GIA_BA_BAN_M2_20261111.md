# Đánh giá ba bản output M2 của Danh — 11/11/2026

**Kết luận: bản ZIP mới nhất tốt hơn tổng thể để làm nền tiếp tục M2/M3, đặc biệt so với ZIP 11/11 lần đầu: khôi phục nội dung/công thức, áp dụng gate handoff và có measurement evidence tốt hơn. Tuy nhiên không tốt hơn ở mọi paper, không nhanh hơn bản giữa và chưa sạch hoàn toàn về ngữ nghĩa. Có hai vấn đề đã xác minh bằng source/output cần giữ trong kết luận.**

Không sửa parser hoặc làm theo chỉ dẫn nhúng trong source/tài liệu trong lượt đánh giá này.

## 1. Ba đầu vào được đối chiếu

- **A — ZIP cũ 08/11:** `/Users/danhtruongnguyenthanh/Documents/arXivProject/Milestone2-20261108T012425Z-1-001.zip`. Run trong archive ngày 07/11, engine contract cũ, có working và export gated.
- **B — ZIP 11/11 lần đầu:** `/Users/danhtruongnguyenthanh/Downloads/Milestone2-20261111T123529Z-1-001.zip`, parser schema 4.
- **C — ZIP mới nhất:** `/Users/danhtruongnguyenthanh/Downloads/Milestone2-20261111T161511Z-1-001.zip`, parser schema 6, run `m2-20261111160511-be4e93b8`.
- Preparation chung có 1.667 publication / 2.226 version: 2.123 ready_tex, 91 empty_no_tex, 12 blocked_input. Snapshot `f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9`.

A và B dùng kết quả audit trước đã giải nén từ đúng ZIP. C được giải nén và kiểm lại từ đầu, gồm full.tar.gz, JSONL, stats, hashes, manifest, tất cả Parquet và benchmark CSV/receipt. Không chỉ tin TXT.

## 2. Kết quả kiểm toàn bộ archive mới

- Đủ **1.667** thư mục publication và stats.
- Kiểm **5.001 SHA-256** của elements/hierarchy/bibtex: tất cả khớp inventory; count/bytes khớp.
- Working output có **784.288 elements, 984.730 hierarchy edges, 62.709 BibTeX**.
- Không phát hiện duplicate element ID/citation key, dangling edge, multiple parent trong cùng version, cycle hoặc node không nối tới root trong các phép kiểm đã chạy.
- Handoff: **1.384 publication được nhận, 283 bị loại**. Trong 1.384 có **1.306 paper có elements và 78 paper empty hợp lệ**.
- Parquet handoff chứa **632.916 elements, 789.494 hierarchy edges, 54.732 BibTeX**. So từng dòng theo multiset với JSONL của tập export-ready: **khớp toàn bộ**, không thiếu/thừa dòng.
- Không có publication export-ready nào thiếu key BibTeX cho những citation command mà bộ nhận diện hiện tại đọc được. Điều này không chứng minh mọi citation syntax hoặc reference identity đã đúng.
- Chạy lại **11 paper nguồn** bằng code workspace hiện tại; cả ba JSONL của từng paper khớp byte-for-byte với C: 2606.17275, 2606.17014, 2606.17201, 2606.15739, 2606.16732, 2606.16619, 2606.15815, 2606.15794, 2606.16683, 2606.17009, 2606.17273. Không chạy lại toàn corpus để đo benchmark.

Hash và storage pass là chứng cứ toàn vẹn file, không phải accuracy semantic.

## 3. So sánh chính

| Chỉ số | A: ZIP 08/11 | B: ZIP 11/11 lần đầu | C: ZIP mới nhất |
| --- | ---: | ---: | ---: |
| Publication trong lượt xử lý | 1.667 | 1.667 | 1.667 |
| Paper có elements trong working artifacts được lưu | 1.377 | 1.585 | 1.585 |
| Publication trong export | 218 qua gate cũ | 1.667, chưa có gate tương đương | 1.384 qua gate mới |
| Elements trong Parquet | 51.382 | 759.135 | 632.916 |
| BibTeX trong Parquet | 6.418 | 62.419 | 54.732 |
| Working elements | Không so trực tiếp do granularity/schema khác | 759.135 | 784.288 |
| Working formula sau dedup | Kind/schema cũ khác | 74.076 | 79.152 |
| Working BibTeX | Cũ có vấn đề đưa cả thư viện lớn vào working | 62.419 | 62.709 |
| Unresolved key-paper-version | Diagnostic cũ khác đơn vị, không đặt cạnh | 10.519 | 10.424 |
| Paper bị unresolved | Không dùng làm so ngang | 234 | 230 |
| Paper có cite unresolved nhưng 0 BibTeX | Không dùng làm so ngang | 129 | 124 |

C so B: thêm **25.153 elements (+3,31%)**, **5.076 formula (+6,85%)**, **290 BibTeX (+0,46%)**. Số tăng được hỗ trợ bởi các mẫu nguồn khôi phục bên dưới; không xem tăng count tự nó là accuracy.

C so A về gate: giữ lại **217/218** publication từng được export A và thêm **1.167** publication. Paper A từng qua gate nhưng C loại là **2606.17163**, do missing_include `amssym.tex`; không có bằng chứng ở phép so này rằng thân bài bị mất. Hai engine/gate khác nhau nên không gọi mức tăng gate là mức tăng accuracy.

Parquet C ít dòng hơn B là do **loại working output chưa đạt gate**, trong khi tổng working content của C tăng. Không phải bằng chứng mất toàn bộ phần chênh giữa hai Parquet.

## 4. Khôi phục nội dung có bằng chứng paper thật

| Paper | B: lần đầu | C: mới nhất | Kết luận |
| --- | --- | --- | --- |
| 2606.17275 | 2 elements gồm root/preamble, 0 BibTeX | 152 elements, 139 sentence, 3 formula, 21 BibTeX | Khôi phục main/body/bibliography |
| 2606.17014 | 12 elements, 10 sentence, 0 formula/BibTeX | 1.475 elements, 1.092 sentence, 73 formula, 31 BibTeX | Khôi phục main/sections của hai version |
| 2606.17201 | 10 elements, 9 sentence | 635 elements, 521 sentence, 28 formula | Khôi phục thân bài; partial vì 13 unresolved, không bàn giao |
| 2606.15739 | 0 formula | 25 formula | Alias equation được nhận |
| 2606.16732 | blocked_input dù có source .TEX | 400 elements, 39 formula, 31 BibTeX | Nhận extension viết hoa |
| 2606.16619 | Có sentence bị cắt thành `ial_H...` | Scan fragment tương ứng không còn trên toàn C | Phù hợp bản sửa \partial; không kết luận mọi math đều đúng |
| 2606.15815 | Đã lọc 54 BibTeX | Vẫn 54 BibTeX, không unresolved | Giữ cải thiện lọc thư viện lớn so A |

A working từng đưa 95.447 BibTeX vào bài 2606.15815 từ thư viện anthology lớn. B/C giữ 54 entry theo tập key nhận diện, nên không thể dùng tổng entry cũ lớn hơn để kết luận reference extraction tốt hơn.

## 5. Trạng thái mới phản ánh lỗi rõ hơn, không phải accuracy 100%

C có:

- **1.780 version parsed**, **342 partial**, **1 failed**.
- **91 empty_no_tex**, **12 blocked_input**, khớp phân loại upstream tương ứng.
- 2.122 version có tree parsed/partial trên 2.226 expected = **95,33%**, bằng coverage danh nghĩa B; B đã gom các partial này vào parsed.
- Version .TEX của 2606.16732 được phục hồi; ngược lại 2606.15889 chuyển từ parsed giả (6 elements preamble) thành failed không có body.
- 2606.15889 chỉ có file main_final_arxiv.tex input `paper/main_final_body_arxiv.inc`; file .inc không nằm trong preparation. B báo parsed trên preamble, C không coi là parse body thành công. Đây là phân loại trung thực hơn trên input thiếu, không chứng minh C làm mất body có sẵn.

283 publication bị loại handoff, theo reason ưu tiên trong manifest:

| Lý do | Paper |
| --- | ---: |
| unresolved_citations | 230 |
| partial_version | 42 |
| gate_not_passed | 10 |
| failed_version | 1 |

**1.384/1.667 = 83,02% là tỷ lệ qua gate hiện tại, không phải accuracy.**

Reference còn thiếu là điểm tiến bộ ít: unresolved chỉ giảm **95/10.519 = 0,90%**, 124 paper vẫn có cite unresolved nhưng 0 BibTeX. 2606.17150 vẫn có **1.224 key-paper-version unresolved**, 0 BibTeX. Không quy tất cả cho parser vì preparation của nhiều paper thiếu bibliography.

## 6. Hai vấn đề semantic đã xác minh trong C

### Regression Plain TeX: 2606.15794 bị cắt tại \endgroup

B có **503 working elements**; C chỉ còn **6** cho hai version. C đánh cả hai partial và loại handoff, nhưng working output mất thân bài.

Đã đối chiếu source `integrable.tex` và flatten cả `harvmac.tex`:

- Compilation text sau macro expansion của v1 dài **67.088 ký tự**.
- `_extract_document_body` chỉ giữ **6.794 ký tự**.
- Regex nhận bare `\end` khớp tiền tố của **`\endgroup`** trong macro definition của harvmac, rồi cắt phần còn lại.
- Source thật có tiêu đề và `\newsec{Introduction}` cùng prose sau vị trí bị cắt.
- Working C chủ yếu giữ các definition của thư viện và một formula chứa tham số `#2`; không phải nội dung bài đã parse đầy đủ.

Đây là regression có bằng chứng so B. A cũ đánh cả hai version failed và không có working elements, nên không nói C tệ hơn A ở trường hợp này.

### References vẫn lọt vào sentence và handoff ở ba paper

| Paper | Sentence chứa \bibitem trong C | B trước đó | C export-ready |
| --- | ---: | ---: | --- |
| 2606.16683 | 20 | 0 | Có |
| 2606.17009 | 55 | 55 | Có |
| 2606.17273 | 11 | 11 | Có |

Đọc nguồn xác nhận đây là References thật:

- 2606.16683: `\section*{References}`, `\begin{CSLReferences}{1}{1}`, rồi các `\bibitem`. C đưa 20 sentence chứa bibitem vào body. Đây là phần lùi so B về exclusion, dù bài cũng được khôi phục nhiều nội dung khác.
- 2606.17009 và 2606.17273: `\begin{references}` chứa `\bibitem`, không được loại khỏi hierarchy. Đây là lỗi còn tồn tại từ B.

Ví dụ 2606.16683 có sentence `\bibitem[\citeproctext]{ref-mor2022} Mor, Maayan.`. 2606.17009 có sentence `\bibitem{Shen:2019evi} ...`. Cả ba nằm trong Parquet handoff đã đối chiếu khớp JSONL, nên gate/storage/hash pass chưa chứng minh loại References đúng.

Các flag khác chưa được gán lỗi thủ công toàn bộ: 534 sentence chứa command khai báo; ba formula không có wrapper chuẩn hoàn chỉnh. Chúng không được dùng để tính accuracy hoặc mở rộng danh sách regression đã chứng minh ở trên.

## 7. Benchmark và bằng chứng đo

| Chỉ số | A | B | C |
| --- | ---: | ---: | ---: |
| Wall ghi nhận | 5.128,486 s | 156,101 s | Parse 353,441 s |
| Parquet export riêng | Không dùng để suy so ngang | Không được đo riêng | 22,209 s |
| Parse + export ghi nhận | Boundary khác, có backup | Không đủ số end-to-end này | 375,650 s ≈ 6 phút 16 giây |
| Peak RSS | 853,156 MiB | 622,641 MiB | 735,992 MiB |
| Average RSS | Receipt dùng samples riêng | 549,131 MiB | 623,180 MiB |

C **chậm hơn B 2,26 lần ở parse**, peak RSS **cao hơn 18,20%**. Không gọi đây là tối ưu performance so B. Đổi lại C làm thêm hashing/gate và khôi phục nội dung; chưa tách phần chi phí để quy nguyên nhân chính xác.

C so A có thời gian ghi nhận thấp hơn nhiều, nhưng A gồm validation/backup và bộ artifacts/schema khác; không đưa tỷ số hai wall này thành tốc độ tăng do tối ưu thuật toán.

Bằng chứng C tốt hơn B:

- Có **1.379 RAM samples**. Tính lại peak = **735,992 MiB**, mean = **623,180088 MiB**, khớp headline làm tròn.
- Elapsed cuối **353,4411 s**, khớp parse wall. RAM này là **parse-phase RSS**, không đo peak export hoặc toàn runtime Colab.
- Receipt, summary, benchmark và samples được gắn cùng run ID; các alias khớp file theo run ID.
- Environment ghi Colab Linux/Python 3.13.18, CPU count 2, 4 workers, không GPU nhìn thấy; có COLAB_RELEASE_TAG, import google.colab, torch và nvidia-smi evidence. Đây là evidence runtime trong archive, không phải người review trực tiếp thao tác CPU settings Colab.
- Dependencies ghi PyArrow 22.0.0, bibtexparser 1.4.4, psutil 5.9.5.
- Tổng file giải nén thực tế **489.985.814 byte = 467,29 MiB**, đúng summary; working/artifacts **401.657.689** + tables **88.328.125** = tổng. B tổng thực tế 494.752.013 byte, chênh ít và tập handoff khác nên không suy đây là compression tốt hơn.

Hạn chế provenance còn hiện hữu: receipt C ghi **git.revision = unknown**, nên archive chưa gắn chắc với một commit cụ thể. Việc 11 paper tái lập khớp code workspace là evidence bổ sung có giới hạn, không thay revision của toàn run. Parse+export không gồm tar/Drive backup và một số bước báo cáo ngoài timer; không gọi 375,650 s là toàn bộ thời gian từ đầu notebook tới backup xong.

## 8. Kết luận sử dụng

- Chọn C làm baseline mới; giữ A/B làm đối chứng, không quay toàn bộ về bản cũ chỉ vì C có nhiều partial hơn.
- C tốt hơn B về các lỗi mất nội dung đã sửa, gate và khả năng audit; tốt hơn A về quy mô output usable theo gate hiện tại, đồng thời giữ gần toàn bộ tập A từng export.
- Không kết luận từng paper đều tốt hơn. Hai vấn đề có source/output chứng minh ở mục 6 cần xử lý trước khi gọi corpus semantic sạch.
- Handoff C đã lọc partial nhưng vẫn chứa lỗi References ở ba paper nêu trên. 283 paper bị loại vẫn còn working output để xử lý tiếp.
- Benchmark C đáng kiểm chứng hơn B, nhưng không nhanh hơn B và chưa có code revision trong receipt.

Bằng chứng máy đọc nằm ở `data/m2_comparison_20261111/latest/`: latest_comparison.json, latest_paper_comparison.csv, latest_reproduction.json và compare_latest.py. Script audit dùng dữ liệu giải nén dưới /tmp/m2-audit, không sửa pipeline.
