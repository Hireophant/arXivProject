# Đối chiếu lại Group 8 và arXivProject — 30/11/2026

## Bản nào được kiểm tra

- **Group 8** đang ở `da3c217`, trùng `main` trên GitHub. Commit mới ngày 30/11 chỉ xóa sáu dòng giới thiệu bộ dataset chung ở đầu README. `src/`, `tests/`, Jupyter Book và bảng kết quả Q&A giữ nguyên so với `e5c26fc`, bản dùng trong review trước. Không có thay đổi thuật toán từ commit này.
- **Nhóm Danh** trên GitHub ở `16d4c62`, Book ở `ee000c3`. Bản workspace đem so có thêm tối ưu cache đường dẫn M2, hai notebook M1 đã cập nhật và phần phân tích feature M3. Đó là các thay đổi cục bộ chưa có trên GitHub. `src/matching` và runner model M3 vẫn khớp `HEAD`.
- **Phạm vi Drive**. M1 và M2 dùng `Danh acc1` khi replay cùng input, gồm 1.667 bài và 2.226 phiên bản. M3 dùng snapshot nhóm 20.000 bài, nhãn và Test đã khóa của lần chạy `G:\My Drive\arXivProject\Milestone3\20261126T122741Z-09f0921f`. Số cả corpus công bố ở Book được ghi rõ ở những phần có phạm vi khác.

[Commit mới của Group 8](https://github.com/kjwce/HCMUS_CSC14119_Group8_arXivProject/commit/da3c2176970d2be18c0c6fda1eb576623a5a800e) · [Báo cáo kiểm tra trước](phan-tich-group-8.md)

## M1 — Group 8 còn hơn ở đâu sau khi Book của bạn đã cập nhật?

| Hạng mục | Group 8 | Bản hiện tại của nhóm Danh | Nhận xét |
|---|---|---|---|
| Mẫu số độ phủ | Đặt cạnh nhau **99,82%** bài hoàn tất, **94,79%** bài có ít nhất một bản TeX và **95,00%** version có TeX. | Book đã có các hàng riêng **19.885/20.000** bài có kết quả nguồn cuối, **18.946/20.000** bài có ít nhất một bản TeX và **26.234/27.608** version có TeX. | Lợi thế về cách tách mẫu số đã được thu hẹp. Hai tỷ lệ TeX giữa hai corpus rất gần, không đủ suy ra crawler nào hơn trên cùng điều kiện mạng. |
| Kích thước archive và thời gian | Họ giải thích bằng ví dụ dưới 1 MB trung bình khoảng **3 giây**, trên 20 MB khoảng **29 giây**. | Book mới thống kê **26.234 version có TeX**, tách cache hit/miss. Ở cache miss, median **3,51 giây** dưới 1 MB và **20,82 giây** từ 20 MB. | Bản bạn đã có câu giải thích tương tự và thêm tách cache. Mean của họ và median của bạn là hai số đo khác nhau. |
| Pacing và số đo bị thiếu | Họ ghi rõ range nào tính khoảng chờ từ đầu request, range nào từ cuối request. Khi mất số byte trước lọc của 5.206 version ở Range 2, tỷ lệ giảm kích thước chỉ tính trên 19.906 bài có đủ số đo. | Nhóm bạn tách tổng thời gian máy khỏi thời gian hoàn tất cả nhóm và ghi rõ benchmark gồm checkpoint nền. Book có **107 lượt** và ghi rõ cỡ mẫu thời gian. | **Điểm họ còn hơn về diễn giải** là đặt khác biệt cấu hình và tác động của log hụt ngay cạnh biểu đồ từng range. Cách gắn nhãn tổng peak disk thành *combined final output* trong code của họ vẫn dễ gây hiểu nhầm. |
| M1 sang M3 | Giải thích rất ngắn gọn **36,7 references/bài**, trong đó **18,3 có arXiv ID**. | Dữ liệu Book cho trung bình **36,78** trên các bài có tổng reference đã xác nhận và **18,32 arXiv refs/bài** trên toàn corpus. | Có thể học cách đặt hai đại lượng cạnh giới hạn pool ở M3, đồng thời giữ chú thích mẫu số của bạn. |

**Phần nên giữ của nhóm bạn.** Trên 28.330 dòng archived có ngày v1 đã xác minh, cách ánh xạ `publicationDate` vào `submission_date` của Group 8 cho **1.286 ngày lệch và 48 ngày trống**. Checkpoint của bạn có bằng chứng độc lập: 14 báo cáo Drive khớp toàn bộ 1.667 ID và 2.226 phiên bản trong transport. Phép kiểm M1 trước đó đã chạy lại xử lý source và reference trên archive, còn phép đo hôm nay đọc lại số liệu Book. Cả hai đều dùng dữ liệu đã lưu.

**Có thể áp dụng thêm.** Mỗi range nên có một dòng ghi cách pacing, trạng thái cache thật, checkpoint nào nằm trong timer và số version có log. Nếu cần tối ưu crawler, ghi thời lượng request/download và thời lượng chờ checkpoint riêng ở lượt thu thập tiếp theo. Bảng hiện có chưa tách được hai phần đó, nên chưa có bằng chứng để đổi cơ chế retry hay checkpoint.

[Book Group 8](../HCMUS_CSC14119_Group8_arXivProject/JupyterBook/chapters/01_milestone1.md#25-runtime-performance-discovery-time-single-paper-latency-and-end-to-end-wall-time) · [Book đã build của nhóm Danh](../data/group8-improvements/book-verified/_build/html/content/milestone1/04_performance.html) · [Số liệu M1 đọc lại](../data/group8-refresh-20261130/m1-comparison.json) · [Bằng chứng 14 báo cáo Drive](../data/group8-report-replay/m1-drive-coverage.json)

## M2 — So tốc độ với parser của bạn đã tối ưu

Mình chạy lại cả hai CLI trên **1.667 bài, 2.226 version**, cùng gói transport đã đối chiếu SHA-256 với Drive, Windows, 4 worker, output mới. Timer là parse và ghi JSONL. Tắt recovery và Parquet ở tất cả lượt để so chung công việc. Mốc **43,21 bài/giây** của Group 8 vẫn là số cũ trên 25.000 bài với 8 worker, có điều kiện khác lần này.

| Chỉ số | Group 8 hiện tại | Nhóm Danh hiện tại | Prototype giảm công việc lặp |
|---|---:|---:|---:|
| Hai lượt parse (giây) | 37,843 / 39,181 | 53,139 / 66,861 | 51,546 / 57,136 |
| Trung vị parse (giây) | **38,512** | **60,000** | **54,341** |
| Bài xử lý mới, không crash | 1.667 | 1.667 | 1.667 |
| Version `parsed` / `partial` | 2.123 / không phân loại | 1.908 / 214 | 1.908 / 214 |
| Bài đủ điều kiện handoff | Không có gate tương đương | 1.488 | 1.488 |
| Citation key–version chưa resolve | 10.420 | 10.242 | 10.242 |

Hai lượt Group 8 có cùng các số đếm corpus. **12 artifact của ba bài đối chiếu** khớp byte giữa hai lượt. Prototype cũng khớp từng byte với bản nhóm Danh ở **6.668 file mỗi lượt**, gồm `elements`, `hierarchy`, `bibtex` và `stats`. Trung vị prototype thay đổi **9,4%** theo hướng giảm thời gian parse. Prototype nhanh hơn ở cả hai cặp, nên đáng kiểm thêm trên Colab CPU có recovery/Parquet trước khi gộp.

**Tại sao Group 8 vẫn có lợi thế tốc độ?** Họ lọc file có khai báo LaTeX đầu tiên và trả về ngay khi thấy một ứng viên. Bản của bạn mở rộng include từ mọi file TeX để tìm đường có đủ khai báo lẫn thân bài, xử lý template/phụ lục và phát hiện nhiều đường biên dịch khả dĩ. Cache dùng chung ở bản bạn đã giảm tra cứu lặp, nhưng vẫn phải thử nhiều đường. Số lượng `parsed` của hai bên không đo cùng điều kiện. Group 8 có thể tạo cây hợp lệ về cấu trúc ngay cả khi cây đã mất thân bài.

- `2606.17275`: Group 8 chọn `preamble.tex`, ra **2 elements và 0 BibTeX**. Bản bạn chọn `main.tex`, giữ **152 elements và 21 BibTeX**.
- `2606.17014`: Group 8 chọn `venue.tex` cho cả hai phiên bản, ra **12 elements và 0 BibTeX**. Bản bạn chọn `main.tex` cho cả hai, giữ **1.475 elements và 31 BibTeX**.
- `2606.15815`: Bộ lọc bibliography đáng giữ của họ **đã có trong project bạn**. Cả hai giữ đúng **54 entry** trên bài có thư viện khoảng **48 MB**.

**Thử tối ưu thêm trên bản sao.** Bản thử nghiệm tái dùng kết quả mở rộng của root thắng, gồm thứ tự file đã dùng và chẩn đoán. Nó cũng dùng hợp các tập file được include để tìm file không có cạnh vào, thay cho duyệt từng cặp file. Cách này giữ nguyên việc thử root và các phép kiểm của bạn. Hai lượt đối chứng được chạy đảo thứ tự. Kết luận về việc gộp thay đổi nằm ở bảng số đo phía trên.

[Code Group 8 chọn root](../HCMUS_CSC14119_Group8_arXivProject/src/m2/gather.py) · [Code hiện tại của nhóm Danh](../src/m2/gather.py) · [Số liệu cập nhật và đối chiếu hash](../data/group8-refresh-20261130/m2-comparison.json) · [Lần tối ưu cache đã kiểm trước đó](../data/group8-improvements/m2-benchmark.json)

## M3 — Hơn ở tín hiệu nào, hơn bao nhiêu trên cùng Test?

| Hạng mục | Group 8 làm tốt ở đâu | Nhóm Danh và quyết định áp dụng |
|---|---|---|
| Chọn bài để gán nhãn | Có shortlist, bài dự phòng, kiểm ngưỡng trước khi gán và thay bảy bài sau Q&A. | Có thể áp dụng quy trình shortlist và dự phòng. **25 so với 20 bài** do số thành viên, cả hai đều năm bài/người. Group 8 có **309 no-match** trong 969 nhãn tay. Tiêu chí 20 match dương của họ sau Q&A khác 20 entry được gán nhãn trong bản đề lưu. |
| Split | Chia theo publication và khóa Train/Validation/Test. | Nhóm bạn cũng chia theo publication và giữ `Danh acc01` ở Train vì đã dùng trong phát triển. Mình chưa thấy phép thử nào cho thấy split của Group 8 tốt hơn. Ưu tiên title khớp chính xác khi shortlist cũng có thể làm mẫu của họ dễ hơn với feature title. |
| Chứng minh feature | Dùng AUC và unique top-1 trên cặp có nhãn tay. Có fuzzy và TF-IDF trên chuỗi thô nhiều trường. | Nhóm bạn đã bổ sung bảng đối chiếu từng feature trên cùng Validation và Test. Lợi thế còn lại có bằng chứng là **đọc được title bị đặt nhầm trong trường khác**, nổi bật nhất khi bảy feature có cùng giá trị ở mọi ứng viên. |
| Matcher tự động | Có điểm và margin để giải thích nhãn. | Trên 80 nhãn Test gán tay của bạn, matcher cố định Group 8 tìm được **37/44 match**, bỏ sót 7. Học cách ghi score/margin phục vụ duyệt, giữ nhãn đã xác minh và hồ sơ nguồn hiện tại. |

Mình chạy inference lại với model đã khóa của mỗi nhóm. Lượt của nhóm Danh tái tạo đúng thứ tự năm ứng viên của **360 dòng Test** trên Drive. Điểm chấm trên **248 dòng có nhãn**. Group 8 dùng feature và model từ lượt huấn luyện đã kiểm chứng trước, còn lần này chạy lại bước rank trên code mới nhất. Các đầu vào Drive và model nhóm Danh đã được kiểm bằng SHA-256. Model nhóm Danh có cảnh báo khác phiên bản scikit-learn khi nạp, nhưng phép so sánh từng dòng xác nhận thứ tự cả năm ứng viên khớp Drive.

| Trên cùng Test | Nhóm Danh hiện tại | Model Group 8 | Baseline Group 8 |
|---|---:|---:|---:|
| Đáp án ở hạng 1 | 145/146 | **146/146** | **146/146** |
| MRR@5 trên mọi nhãn | 0,584677 | **0,588710** | **0,588710** |
| MRR@5 chỉ trên entry có đáp án | 0,993151 | **1,000000** | **1,000000** |
| MRR@5 riêng range Danh, 40 entry Test | 0,575 | **0,600** | **0,600** |

**Ca giải thích toàn bộ điểm chênh.** Ở `2606.18172 / Büyükçolaka`, BibTeX thiếu `title` và câu *On Well-VE-Dominated Graphs* nằm lẫn trong `authors`. Bảy feature của bạn cho 11 ứng viên cùng vector, nên đáp án `2512.12231` rơi xuống hạng 11 theo ID. Group 8 so title ứng viên với chuỗi ghép thô và thu được `blob_partial = 1,0`, `title_contain = 1,0`, TF-IDF cosine khoảng **0,555**. Baseline của họ và model học đều đưa đáp án lên hạng 1. Đây là lợi thế của tín hiệu đầu vào. MRR@5 **0,997951** trên corpus riêng Group 8 dùng **244** entry có đáp án, loại **220** no-match. Khi tính trên mọi entry đã gán nhãn của corpus riêng, điểm là **0,524784**. Hai số đó phục vụ hai mẫu số khác nhau.

**Đề xuất gộp ở M3.** Thử `blob_partial` làm tín hiệu phá hòa khi mọi ứng viên có cùng vector, trước khi thử toàn bộ 43 feature. Trong thí nghiệm hiện có, quy tắc này giữ nguyên Validation, cứu một match trên Test và đổi thứ tự 9 no-match. Chưa có tập holdout tay độc lập để kiểm xem nó có cứu thêm bài khác hay đẩy ứng viên sai lên cao. Mỗi lượt thử nên đo ranking đúng/sai theo publication, số no-match bị thay thứ tự và chi phí tạo feature. Điểm trên Test cũ hữu ích để giữ ca `Büyükçolaka` làm ca hồi quy. Nó chưa đủ để thay model mặc định. Một phép thử riêng ở M2 có thể sửa việc title chui vào authors tại nguồn, rồi so với phương án phục hồi ở M3.

**Thử thêm một guard hẹp hơn fuzzy.** Trong 10 entry có cùng vector bảy feature, chỉ dò ID khi trường `authors` thô có đúng một chuỗi được ghi rõ bằng tiền tố `arXiv` và ID đó có trong pool của bài đang xét. Ca `Büyükçolaka` có chính `Arxiv. 2512.12231`. Quy tắc mới cứu cùng một đáp án và **không đổi thứ tự 9 no-match** trong nhóm tie này. So với `blob_partial`, đây là phương án ít can thiệp hơn và không cần chạy fuzzy qua toàn pool cho ca có ID rõ. Kết quả vẫn thuộc Test đã biết. Cần thử thêm ca có arXiv ID sai, trùng ID hoặc ngoài pool trên một tập độc lập. Hồ sơ nhóm bạn đã có ca `Wang:2025vsx`, trong đó ID `2511.21538` có trong pool nhưng title và tác giả chỉ sang `2507.22494`. Nên giữ bước kiểm xung đột với text và không dùng guard nếu evidence mâu thuẫn. [Hồ sơ ID xung đột của nhóm bạn](../data-M3/workspace/pending-v2.2-trace/id-conflicts.jsonl) [Bằng chứng thử guard ID](../data/group8-refresh-20261130/m3-id-tie-probe.json)
[Kết quả Q&A của Group 8](../HCMUS_CSC14119_Group8_arXivProject/README.md#m3-results-after-the-qa-correction) · [Bảng phân tích feature của bạn](../docs/milestone3/NGUYEN_FEATURES.md#đối-chiếu-tín-hiệu-trên-snapshot-đã-khóa) · [Đối chiếu matcher](../data/group8-report-replay/m3-automatic-matcher.json) · [Phép thử phá hòa](../data/group8-improvements/m3-feature-experiment.json) · [Lượt inference mới của hai nhóm](../data/group8-refresh-20261130/m3-current-replay.json)

## Thứ tự nên làm

1. **M1** thêm cách diễn giải theo range và mẫu số log. Giữ ngày arXiv v1, checkpoint và retry.
2. **M2** ưu tiên phương án giảm công việc lặp khi vẫn giữ root và toàn bộ đầu ra. Chỉ gộp prototype nếu cải thiện lặp lại ở điều kiện đo tương đương và qua đối chiếu từng bài.
3. **M3** giữ baseline và split đã khóa, chuẩn bị một holdout tay mới để kiểm đúng một tín hiệu phá hòa cùng phương án sửa trường ở M2. Chưa có bằng chứng cho việc đổi toàn bộ model, matcher hay feature set.


