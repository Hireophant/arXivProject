# Review đồ án arXiv của HCMUS CSC14119 Group 8

**Ngày kiểm tra 29/11/2026.** Đánh giá dưới góc nhìn giảng viên. Repo được kiểm tra là `HCMUS_CSC14119_Group8_arXivProject`, commit `e5c26fc`. Nguồn đối chiếu gốc là `G:\My Drive\arXivProject`. M1 và M2 dùng phần cá nhân của Danh, tài khoản `acc1`, gồm 1.667 bài từ `2606.15734` đến `2606.17400`. M3 dùng lần chạy chung ngày 26/11, gồm bốn thành viên, 20.000 bài nguồn và 2.018 bài được chọn cho matching.

## 1. Điểm nổi bật của Group 8 khi chấm độc lập

1. **Biến các số đo crawl thành một câu chuyện có thể kiểm tra.** Họ phân biệt tỷ lệ xử lý xong, tỷ lệ publication có TeX và tỷ lệ version có TeX. Họ liên kết thời gian với kích thước archive, nêu cấu hình pacing và giải thích chính xác tập số đo bị hụt sau khi Colab ngắt. Đây là điểm mạnh về báo cáo thực nghiệm. [Chương M1](../HCMUS_CSC14119_Group8_arXivProject/JupyterBook/chapters/01_milestone1.md#2-results--performance-evaluation)
2. **M2 tổ chức theo compilation path và dùng chung phần nội dung giữa các phiên bản.** Gather, hierarchy, normalize, bib và store có trách nhiệm rõ. Element không đổi có thể được tái sử dụng qua các phiên bản, trong khi mỗi version giữ các cạnh hierarchy riêng. Parser chọn entry theo citation đã dùng và có đường đọc BibTeX nhanh kèm fallback. Ở bài `2606.15815`, bibliography khoảng 48 MB, kỹ thuật này giúp đầu ra tập trung vào 54 entry thực sự cần. [Chương M2](../HCMUS_CSC14119_Group8_arXivProject/JupyterBook/chapters/02_milestone2.md) · [Mã lọc BibTeX](../HCMUS_CSC14119_Group8_arXivProject/src/m2/bib.py)
3. **M3 diễn giải được feature ở cấp từng cặp citation–reference.** Họ fit TF-IDF trên Train và phân tích ROC-AUC cùng tỷ lệ xếp đúng duy nhất ở hạng nhất trên nhãn tay. Ví dụ, Jaccard họ tác giả có AUC **0,995** và unique top-1 **93,7%** trên mẫu gán tay của lần chạy lưu trữ. Họ còn tách nhóm no-match có arXiv ID ngoài pool khỏi nhóm chưa tìm thấy bằng chứng arXiv. Đây là phần trình bày khoa học nổi bật nhất. [Phân tích feature](../HCMUS_CSC14119_Group8_arXivProject/README.md#feature-evidence-on-reviewed-labels) · [Phân tích kết quả lưu trữ](../HCMUS_CSC14119_Group8_arXivProject/README.md#analysis-of-the-results)
4. **Quy trình bàn giao dữ liệu có đường kiểm rõ.** Repo cung cấp CLI từ crawl tới xuất Parquet, kiểm dữ liệu sau khi ghi, chia sáu bảng theo danh sách phân công gốc và kiểm từng tập con với corpus nguồn. Việc một người ngoài lần theo được đường đi của dữ liệu là một điểm cộng độc lập với MRR. [Mã kiểm và chia dữ liệu](../HCMUS_CSC14119_Group8_arXivProject/src/m3/split_dataset.py)

## 2. M1 — Crawl, báo cáo và dữ liệu cá nhân của Danh

### Họ làm tốt hơn ở đâu

- **Diễn giải mẫu số.** Trên 25.000 bài, Group 8 báo **99,82%** bài có mọi phiên bản tới trạng thái cuối, **94,79%** bài có ít nhất một phiên bản TeX và **95,00%** phiên bản có TeX. Ba câu trả lời phục vụ ba câu hỏi khác nhau. Họ còn chia **49 lỗi tải** thành **39 lỗi đứt kết nối** và **10 lỗi 429** để người đọc biết lỗi nằm ở bước nào.
- **Giải thích phần đuôi của thời gian.** Median mỗi bài **3,5 giây**, mean **8,3 giây**, P95 **23,3 giây**. Archive dưới 1 MB mất khoảng 3 giây, trên 20 MB khoảng 29 giây. Họ ghi công khai hai cách tính khoảng chờ request giữa các range và giải thích ảnh hưởng khi đem các range ra so.
- **Nói rõ phần log bị mất và tác động.** Range 2 mất số byte trước lọc của **5.206 version**. Họ tính mức giảm **95,6%** chỉ trên **19.906 bài** có dữ liệu trước/sau. Họ trình bày riêng **13,3 giờ của range chậm nhất** và **38,8 giờ cộng các range**, đồng thời ghi discovery chỉ còn số liệu ở ba range. Báo cáo của Danh cũng có percentile, tài nguyên, mẫu số và điều kiện checkpoint. Group 8 nhỉnh hơn ở cách đưa nguyên nhân ngay cạnh số liệu.
- **Liên kết với M3.** Họ có **36,7 reference/bài**, trong đó **18,3 có arXiv ID**. Chỉ nhóm thứ hai vào pool ứng viên arXiv, nên việc chia số đo ở M1 giúp giải thích giới hạn của M3.

[Nguồn M1 của Group 8](../HCMUS_CSC14119_Group8_arXivProject/JupyterBook/chapters/01_milestone1.md) · [Benchmark trong Book của nhóm Danh](../arXiv-report/book/content/milestone1/04_performance.ipynb)

### Đối chiếu trên Drive

Các báo cáo M1 Drive phủ 1.667 bài cá nhân và 2.226 version. Trong đó **2.123 có TeX, 91 không có TeX và 12 lỗi tải**. Group 8 báo tỷ lệ lỗi tải **49/34.373 ≈ 0,14%**, Danh **12/2.226 ≈ 0,54%**. Tỷ lệ version có TeX lần lượt khoảng **95,00%** và **95,37%**. Hai range khác nhau. Số này mô tả kết quả thu thập và chưa đo ưu thế crawler trên cùng điều kiện mạng.

Danh có phần khôi phục bền hơn khi chạy Colab, với checkpoint Drive, kiểm hash và retry theo tác vụ. Với ngày nộp reference, Danh truy nguồn arXiv v1 và giữ bằng chứng. Group 8 lấy `publicationDate` của Semantic Scholar rồi gán vào `submission_date`, nên có rủi ro đổi nghĩa trường.

**Chạy lại các bước xử lý M1 áp dụng được cho dữ liệu đã lưu.** Mình đối chiếu ID và version từ cả **14 `report.zip`** với manifest transport. Khi chạy hàm Group 8 trên source đã lưu, cả **2.123 version có TeX** giữ nguyên byte của **9.773 file**. Phép thử đóng gói lại các file đã giữ thành tar để chạy hàm unpack/lọc. Vì M1 đã loại ảnh trước khi lưu, dữ liệu này chỉ đo khả năng giữ source. Discovery, tải HTTP, retry theo thời gian thực và tỷ lệ giảm byte trên archive gốc chưa được chạy lại.

Hàm chuyển reference của Group 8 xử lý **57.968 dòng archived**, gồm **28.330 dòng có arXiv ID và ngày v1 xác minh được**. So ở độ chính xác ngày, **1.286 dòng ra ngày khác** và **48 dòng mất ngày**, tổng cộng khoảng **4,71%**. Ví dụ, bài `2606.15734` trỏ tới `1909.01066` có ngày arXiv v1 **03/09/2019**, còn kết quả Group 8 là **01/09/2019**. Bài `2606.15737` trỏ tới `1511.00938` có v1 **03/11/2015**, nhưng lấy từ Semantic Scholar thành **01/03/2014**. Các ngày này xuất phát từ hai trường đã lưu trên Drive.

[Đối chiếu 14 báo cáo Drive](../data/group8-report-replay/m1-drive-coverage.json) · [Số đếm và ví dụ replay M1](../data/group8-report-replay/m1-offline-replay.json)

[Pipeline checkpoint của Danh](../README.md#multiple-colab-sessions-and-retry) · [Tra ngày arXiv v1](../src/crawling/dates.py) · [Hàm chuyển reference Group 8](../HCMUS_CSC14119_Group8_arXivProject/src/m1/scraper_m1.py)

## 3. M2 — Chạy lại toàn bộ range cá nhân và kiểm bottleneck

### Hai loại số đo

- **Lần chạy lịch sử.** Group 8 xử lý mới **25.000 bài trong 578,593 giây** với 8 worker, tương ứng **43,21 bài/giây**. Đồng hồ tính pha parse và ghi JSONL. Lần schema 21 của Danh trên Drive dùng 4 worker, **441,814 giây parse**, **31,403 giây export**, tương ứng **3,77 bài/giây** khi parse và **3,52 bài/giây** nếu tính cả export. Hai lượt lịch sử khác corpus, môi trường, số worker và công việc.
- **Chạy lại cùng source.** Gói `preparationM2/transport/Danh-f0f5a1…-e4ff93e7.zip` có SHA-256 `b92d8af326760e6575d942fff829e60a6001f9ed1515630979e08b80a84d2b96`, khớp receipt trên Drive. Cả hai parser nhận đúng 1.667 bài và 2.226 version. Mình chuyển `sources/vN` thành `vN` ở bản sao workspace và thêm danh sách version vào metadata để CLI Group 8 đọc được. Hai lượt chạy lại dùng cùng máy Windows, 4 worker, output mới, JSONL và tắt recovery/Parquet. Schema 21 dùng commit `d150eb6` ghi ở báo cáo Drive. Bản Drive gốc có recovery và export riêng, vẫn là mốc tham chiếu chính cho kết quả nộp.

| Chỉ số | Group 8 · schema 3 | Danh · schema 21 | Danh · kết quả gốc trên Drive |
|---|---:|---:|---:|
| Publication xử lý mới, không crash | 1.667 | 1.667 | 1.667 |
| Wall time pha parse | **18,654 giây** | **49,040 giây** | 441,814 giây |
| Throughput pha parse | **89,36 bài/giây** | **33,99 bài/giây** | 3,77 bài/giây |
| RAM đỉnh lấy mẫu | 251,71 MiB | 287,29 MiB | 2.067,76 MiB |
| Phân loại version | 2.123 parsed, 103 empty | 1.908 parsed, 214 partial, 1 failed, 12 blocked, 91 no-TeX | 2.047 parsed, 75 partial, 1 failed, 12 blocked, 91 no-TeX |
| Publication qua gate handoff | CLI không có gate tương đương | 1.488 | 1.596 |
| Citation key–version chưa resolve | 10.420 | 10.242 | 2.092 |
| Publication có key chưa resolve | 233 | 152 | — |
| Elements / BibTeX sau dedup | 672.210 / 62.450 | 783.900 / 62.847 | 783.903 / 69.117 |

**Kết luận từ cùng input.** Group 8 hoàn tất pha parse nhanh khoảng **2,63 lần** trên máy kiểm tra. Cả hai xử lý xong đủ 1.667 bài. 103 phiên bản `empty` bên Group 8 bao gồm 91 version no-TeX và 12 version bị chặn ở input. Hai runner định nghĩa `parsed` và kiểm handoff khác nhau. Ví dụ cùng bài `2606.17275`, Group 8 chọn `preamble.tex`, ra **2 elements, 0 BibTeX** và ghi `parsed`. Schema 21 chọn `main.tex`, ra **152 elements, 21 BibTeX**. Ở `2606.17014`, Group 8 chọn `venue.tex` cho hai version, ra **12 elements, 0 BibTeX**. Schema 21 chọn `main.tex` cho cả hai, ra **1.475 elements, 31 BibTeX**. Group 8 ghi 0 key chưa resolve ở cả hai bài vì parser đã bỏ phần chứa citation. Hai ca này giải thích vì sao tỷ lệ `parsed` cần kiểm cùng nội dung đầu ra.

[Đối chứng đủ 1.667 bài và root của từng ca](../data/group8-report-replay/m2-full-comparison.json) · [Output Group 8 bài `2606.17275`](../data/group8-report-replay/m2-group8/2606-17275/stats.json) · [Output schema 21 bài `2606.17275`](../data/group8-report-replay/m2-schema21/2606-17275/stats.json)

### Vì sao Group 8 nhanh hơn

Đối chứng trước đó trên 160 bài `Danh acc3`, cùng source và 4 worker, cho Group 8 **2,21–5,71 giây**, schema 21 **13,35–13,72 giây**, qua hai lượt mỗi bên. Profiling 40 bài trong mẫu, một worker, cho `_choose_root` **0,28 giây** ở Group 8 và **17,57 giây** ở schema 21. Đây là thời gian tích lũy từ profiler trên máy Windows, phần thời gian bên trong hàm đã bao gồm các lời gọi con.

Group 8 sàng theo khai báo LaTeX trước, trả về ngay khi chỉ có một ứng viên và chỉ mở rộng các ứng viên còn lại. Schema 21 dựng thử compilation path từ **mọi** file TeX, tìm cả khai báo lẫn thân bài sau khi mở rộng, phân biệt phụ lục và kiểm nhiều root khả dĩ. Mỗi lượt thử lại dựng chỉ mục đường dẫn và có thể duyệt lại include. Ở mẫu này, bỏ manifest chung khỏi đầu vào vẫn cho schema 21 **13,38–15,19 giây**. Bằng chứng chỉ vào bước tìm root và xử lý include mạnh hơn giả thuyết đọc manifest là nguyên nhân chính. Các bước kiểm cây, xử lý macro và kiểm citation cũng làm hai runner khác workload.

Lợi thế độc lập ở bibliography là lọc các entry được sử dụng. Ở bài `2606.15815`, bản parser cũ của Danh từng giữ **95.447 entry**, trong khi cách tiếp cận Group 8 giữ **54 entry**, và lần schema 21 trên Drive cũng giữ 54 entry, 0 key chưa resolve. Schema 21 đã thừa hưởng cải tiến này từ engine Group 8.

[Benchmark lịch sử Group 8](../HCMUS_CSC14119_Group8_arXivProject/JupyterBook/chapters/02_milestone2.md#25-parser-performance) · [Thống kê gốc M2 đọc từ Drive](../data/group8-report-replay/m2-drive-reference.json) · [Đối chứng 160 bài](../data/group8-m2-probe/comparison.json) · [Profile Group 8](../data/group8-m2-probe/profile_group8.json) · [Profile schema 21](../data/group8-m2-probe/profile_schema21.json) · [Bằng chứng bibliography 48 MB](../docs/milestone2/SO_SANH_M2_CU_MOI_20261111.md)

## 4. M3 — Thiết kế, chạy lại và đối chiếu với kết quả nhóm

### Chọn bài, gán nhãn và chia tập

Group 8 có **25 bài gán tay vì có năm người**, nhóm Danh có **20 bài vì có bốn người**. Cả hai đều năm bài/người. Group 8 có **969 nhãn tay gồm 660 match và 309 no-match**. Sau Q&A họ nói mỗi bài có ít nhất 20 match dương, đã thay bảy bài và công khai việc dùng AI hỗ trợ rồi người duyệt. Nhóm Danh có **400 nhãn tay gồm 198 match và 202 no-match**. Mỗi bài có đúng 20 entry được gán nhãn, khớp câu chữ bản đề lưu trong repo. Yêu cầu 20 entry gán nhãn và yêu cầu 20 match dương là hai tiêu chí khác nhau.

Group 8 hơn ở **có shortlist, bài dự phòng, kiểm khả năng đạt quota trước khi gán**. Cả hai chia theo publication. Nhóm Danh giữ `acc01` ở Train vì đã dùng range này trong lúc phát triển. Chưa thấy lợi thế rõ của Group 8 ở nguyên tắc tách Train/Validation/Test. Việc shortlist ưu tiên bài dễ có nhiều title khớp chính xác có thể làm phần manual thuận lợi hơn cho feature title.

### Kiểm xuất Parquet từ đầu ra M1–M2 mới

CLI Group 8 đã xuất và đọc kiểm lại **năm bảng nguồn** trên toàn bộ `acc1`: **1.667 papers, 28.330 references, 672.210 elements, 834.646 hierarchy edges và 62.450 BibTeX**. Gói khoảng **65,59 MB**, xuất và kiểm mất **85,791 giây** trên máy kiểm tra. Điều này chứng minh schema và quan hệ mà exporter kiểm đều qua. Hai ca chọn sai root vẫn lọt qua vì cây thiếu nội dung vẫn có thể hợp lệ về cấu trúc. Bảng predictions của phép thử model thuộc snapshot 20.000 bài gốc, nên được kiểm riêng, tránh ghép dự đoán với các BibTeX key sinh ra từ parser khác.

[Báo cáo xuất và kiểm năm bảng](../data/group8-report-replay/m3-acc1-corpus/export_report.json)
### Chạy lại matcher tự động với ngưỡng cố định

Mình áp dụng đúng matcher Group 8, threshold **0,68** và margin **0,05**, lên cùng **90.400 entry đã chốt nhãn**. Nhãn của matcher chỉ dùng chẩn đoán, còn thí nghiệm model giữ nguyên nhãn gốc. Trên **80 entry Test gán tay**, matcher Group 8 trùng **73/80** nhãn. Nó tìm được đúng **37/44 match**, bỏ sót **7** và giữ đúng **36 no-match**. Trên **90.000 entry có nhãn tự động của nhóm Danh**, hai bên đồng ý **89.265**. Group 8 nhận thêm **667 match**, bỏ **68 match** mà nhãn gốc chấp nhận. Các bất đồng ở tập tự động cần người duyệt để kết luận bên nào đúng. Đây là phép đo khác với MRR của model xếp hạng.

[Kết quả chạy lại matcher](../data/group8-report-replay/m3-automatic-matcher.json) · [Code matcher Group 8](../HCMUS_CSC14119_Group8_arXivProject/src/m3/matcher.py)
### Feature và kết quả trên cùng Test

Nhóm Danh đã viết rõ công thức bảy feature và kiểm trên dữ liệu ví dụ. Group 8 làm thêm phân tích từng feature trên cặp có nhãn và đưa vào tín hiệu fuzzy/TF-IDF trên chuỗi ghép `title + journal + authors`. Mình chạy lại code tạo **43 feature**, fit TF-IDF trên Train, huấn luyện hai cấu hình Logistic SGD và Histogram Gradient Boosting, chọn trên Validation, rồi đọc predictions Test để chấm lại. Bản đối chiếu gốc là `G:\My Drive\arXivProject\Milestone3\20261126T122741Z-09f0921f\model`.

| Trên cùng Test của nhóm Danh | Model gốc trên Drive | Group 8 huấn luyện lại | Baseline cố định Group 8 |
|---|---:|---:|---:|
| MRR@5 trên **248 entry đã gán nhãn** | 0,584677 | **0,588710** | **0,588710** |
| MRR@5 trên **146 entry có đáp án** | 0,993151 | **1,000000** | **1,000000** |
| Đáp án ở hạng nhất | 145/146 | **146/146** | **146/146** |
| MRR@5 trên **80 entry Test gán tay** | 0,537500 | **0,550000** | **0,550000** |
| MRR@5 trên **168 entry Test gán tự động** | 0,607143 | 0,607143 | 0,607143 |
| MRR@5 riêng **40 entry Test thuộc range Danh** | 0,575000 | **0,600000** | **0,600000** |

Replay giữ nguyên tám bài Test, pool ứng viên và **248 nhãn**. File gốc có 360 prediction rows Test, trong đó 112 entry chưa có nhãn để chấm. CLI Group 8 yêu cầu ít nhất một ứng viên, nên 223 bài Train và một bài Validation có pool rỗng nằm ngoài bước tạo feature. 82 nhãn của bài Validation đó đều là no-match, nên việc loại chúng không đổi mẫu số lựa chọn model của Group 8, vốn chỉ lấy entry có đáp án. Mình giữ trường năm xuất bản reference ở trạng thái thiếu như snapshot. Pipeline tạo **2.259.315 cặp** cho **76.338 entry** và chọn Logistic SGD `alpha=0,0001`. Cả hai SGD, histogram gradient boosting và heuristic baseline đều đạt **1,0** trên tiêu chí Validation của Group 8. Đây là replay trên Test đã từng xem, nên số liệu đo khác biệt trên tập cũ.

[Manifest feature mới](../data/group8-report-replay/m3-features/features_manifest.json) · [Lượt huấn luyện mới](../data/group8-report-replay/m3-model/training_report.json) · [Đối chiếu nhãn và predictions với Drive](../data/group8-report-replay/m3-drive-comparison.json)

### Cách đọc kết quả

Group 8 cải thiện đúng một citation `Büyükçolaka` ở bài `2606.18172`. Trong BibTeX, `title` rỗng, còn chuỗi *On Well-VE-Dominated Graphs* bị lẫn trong `authors`. Bảy feature của nhóm Danh cho cùng vector ở cả 11 ứng viên, nên đáp án `2512.12231` đứng hạng 11 khi phá hòa theo ID. Group 8 đọc chuỗi tác giả thô vào chuỗi ghép, cho đáp án thật `blob_partial = 1,0`, `title_contain = 1,0`, TF-IDF cosine khoảng **0,555** và điểm baseline khoảng **0,766**. Đáp án lên hạng nhất ngay từ baseline, trước khi áp dụng Logistic SGD. Lợi thế thực tế nằm ở **cách trích tín hiệu từ metadata sai trường**. Cả hai model học hòa baseline riêng của mình trên tập Test này.

Với kết quả trên corpus riêng của Group 8 sau Q&A, **0,997951** dùng 244 entry có đáp án trong 464 entry Test. Có **220 no-match**. Khi đưa tất cả 464 entry đã gán nhãn vào mẫu số, họ đạt **0,524784**. Kết quả trên corpus riêng và replay trên nhóm Danh có phạm vi khác nhau. Bảng chạy lại trên cùng nhãn là phép so trực tiếp trong báo cáo này.

[Code feature Group 8](../HCMUS_CSC14119_Group8_arXivProject/src/m3/feature_engineering.py) · [Nhãn và kết quả Group 8 sau Q&A](../HCMUS_CSC14119_Group8_arXivProject/README.md#m3-results-after-the-qa-correction) · [Feature nhóm Danh](../docs/milestone3/NGUYEN_FEATURES.md) · [Bằng chứng Test và ca xếp hạng](../data/group8-report-replay/m3-drive-comparison.json)

## 5. Khuyết điểm của Group 8 có bằng chứng

| Mức ảnh hưởng | Khuyết điểm | Bằng chứng và vì sao đáng trừ |
|---|---|---|
| **Cao** | **M2 có thể bỏ cả thân bài và vẫn báo `parsed`.** | Ca tái hiện đặt `\documentclass` trong `preamble.tex`, còn `main.tex` gọi preamble và chứa `\begin{document}`. Chạy lại trên bài thật `2606.17275` xác nhận Group 8 chọn preamble và chỉ ra 2 elements, 0 BibTeX. Ở `2606.17014`, họ chọn `venue.tex` cho hai version và thu được 12 elements, 0 BibTeX. Cả hai bài vẫn được ghi `parsed` và qua bước kiểm cấu trúc Parquet. Cờ `parsed` không phát hiện được lỗi mất thân bài. [Code chọn root](../HCMUS_CSC14119_Group8_arXivProject/src/m2/gather.py) · [Đối chiếu trên bài thật](../docs/milestone2/SO_SANH_M2_CU_MOI_20261111.md) |
| **Cao** | **M1 dùng ngày của Semantic Scholar cho trường ngày nộp reference.** | `build_references` lấy `publicationDate` và lưu trực tiếp vào `submission_date`. Ngày phát hành/đăng được index có thể khác ngày nộp arXiv v1. Phần replay M1 ghi lại số hàng lệch, thiếu và ví dụ ID cụ thể từ archive để kiểm. [Code chuyển ngày](../HCMUS_CSC14119_Group8_arXivProject/src/m1/scraper_m1.py) · [Kết quả replay ngày](../data/group8-report-replay/m1-offline-replay.json) |
| **Cao** | **Headline M3 dễ khiến người đọc bỏ qua no-match và chưa chứng minh lợi ích của ML.** | Họ công khai cách tính, nhưng **0,997951** loại **220/464** dòng Test khỏi mẫu số chính. Điểm đó đánh giá ranking có điều kiện, không đánh giá khả năng từ chối ghép. Model đã chọn hòa baseline ở Validation. Trên replay của nhóm Danh, baseline cố định và model cũng cùng **146/146 hạng nhất**. Phần công lao hiện chứng minh được là feature và cách tính điểm, không phải thuật toán học. [Code MRR](../HCMUS_CSC14119_Group8_arXivProject/src/m3/evaluate.py) · [Đối chiếu baseline](../data/group8-report-replay/m3-drive-comparison.json) |
| **Vừa** | **Tập manual ưu tiên bài dễ và phân tích feature chưa chứng minh tính tổng quát.** | `audit.py` ưu tiên bốn easy và một medium nếu đủ. Easy yêu cầu ít nhất 20 title khớp chính xác và metadata BibTeX đầy đủ từ 90%. Phân tích feature trong README dùng cả manual Train và thuộc lần lưu trữ trước Q&A. AUC và unique top-1 mô tả tập đó, chưa chứng minh cải thiện độc lập trên holdout khó hoặc hiệu quả khi bỏ từng nhóm feature. [Code audit](../HCMUS_CSC14119_Group8_arXivProject/src/m3/audit.py) · [Phạm vi phân tích feature](../HCMUS_CSC14119_Group8_arXivProject/README.md#feature-evidence-on-reviewed-labels) |
| **Vừa** | **Một số cách đặt tên số đo M1 dễ gây hiểu sai, bằng chứng checkout chưa đủ để dựng lại toàn bộ Book.** | Bảng gọi tổng peak disk của năm range là *combined final output*. Giá trị 13,3 giờ từ range chậm nhất là proxy, các mốc chung của cả nhóm mới đo được makespan thực. Checkout có manifest năm range nhưng thiếu các file log crawl/S2/resource mà script Book đọc. Có thể kiểm code và số đã công bố, chưa dựng lại mọi đồ thị từ repo này. [Code tổng hợp](../HCMUS_CSC14119_Group8_arXivProject/JupyterBook/analysis/m1_analysis.py) · [Thư mục log trong checkout](../HCMUS_CSC14119_Group8_arXivProject/JupyterBook/range_logs/) |

Suite trong checkout Group 8 chạy đạt **105 test và 5 subtest**. Hai lỗi chọn root trên corpus vẫn xuất hiện, nên kết quả suite xác nhận các ca đã được viết test và cần được đọc cùng chứng cứ từ bài thật.

**Nhận xét chấm cuối.** Group 8 có ba đóng góp đáng ghi nhận: trình bày benchmark crawl dễ kiểm, parser nhanh với bộ lọc thư viện BibTeX, và phân tích feature gắn với dữ liệu gán tay. Điểm cần bảo vệ khi vấn đáp là độ đúng của compilation path, định nghĩa ngày nộp reference và mức cải thiện thực sự so với baseline. Hai điểm mạnh nhất khi đối chiếu với nhóm Danh là tốc độ M2 trên cùng input và tín hiệu M3 cứu được citation có metadata sai trường.







