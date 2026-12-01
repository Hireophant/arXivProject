# Nguyên — Bảy đặc trưng và phân tích minh họa

Cập nhật 01/12/2026 theo phiên **`20261130T134615Z-08eb9902`**. Đọc [nguồn và số liệu chung](README.md), dùng [bảng test của Khang](Khang-task.md#kết-quả-chính-trên-test): LR và baseline cùng đạt **145/248 = 0,584677**. Phiên dùng đủ 7 feature và là historical replay. Ablation là thí nghiệm riêng, phải ghi snapshot/split/metric và không gộp với kết quả chính.

Tự viết và kiểm phần giải thích nhóm tính tín hiệu gì từ một cặp trích dẫn–ứng viên và vì sao từng tín hiệu có ích. Đề yêu cầu giải thích **từng feature**, kèm phân tích dữ liệu minh họa.

## 1. Viết đoạn giới thiệu đầu vào

- [ ] Viết 1–2 câu về đơn vị dữ liệu. Một hàng là một cặp giữa mục BibTeX và một ứng viên có arXiv ID trong cùng bài trích dẫn. Bảy feature mô tả cặp này, rồi mô hình chấm điểm từng cặp để xếp hạng ứng viên cho mỗi mục BibTeX. Dùng cùng thuật ngữ với Khang.

## 2. Chuẩn bị bảng bảy feature

**Nhắn Nguyên về điểm nổi bật.** Nhóm mình chọn bộ 7 feature vì nó gọn, dễ giải thích và kết quả xếp hạng cho thấy thiết kế này làm được gì. Bảy feature gom vào ba nguồn tín hiệu dễ hiểu là tiêu đề, tác giả và arXiv ID, có cả cách báo khi thiếu dữ liệu. Ở phần của bạn, giải thích vì sao nhóm cần từng tín hiệu và dùng ví dụ cặp đúng/sai bên dưới để người xem thấy điểm feature thay đổi thế nào trên dữ liệu thật.

- [ ] Viết 1–2 câu cạnh bảng feature để nối ý trên với kết quả của Khang. Nếu nhóm dùng gói rebuild, có thể dẫn **291/291 mục có đáp án được xếp đúng hạng 1** và **MRR@5 = 0,6799 trên toàn bộ 428 mục test**. Baseline đạt cùng điểm. Nếu nhóm dùng phiên Drive ở đầu task, lấy số từ bảng test của phiên đó. [Kết quả gói rebuild](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#53-test-cuối-có-bao-nhiêu-mục-đúng-và-điểm-tính-thế-nào)
- [ ] Viết lại mỗi dòng thành một mô tả đủ ngắn để vừa poster. Giữ công thức đầy đủ và cách xử lý dữ liệu thiếu trong ghi chú nguồn để tự đối chiếu khi đưa lên poster.

| Feature | Cách tính cần mô tả | Lý do cần giải thích |
|---|---|---|
| `title_jaccard` | Số từ chung chia số từ phân biệt có ở một trong hai tiêu đề đã chuẩn hóa. | Đo mức trùng nội dung theo từ, kể cả khi thứ tự từ khác nhau. |
| `author_jaccard` | Số khóa tác giả chung chia kích thước hợp hai tập khóa tác giả. | Đo độ đồng thuận toàn bộ danh sách và giúp phân biệt các bài tiêu đề gần nhau nhưng khác nhóm tác giả. |
| `arxiv_id_signal` | Một ID trùng cho +1, một ID khác cho −1. Thiếu ID hoặc có nhiều ID xung đột cho 0. | ID trùng là bằng chứng trực tiếp khi nguồn trích dẫn có ID cụ thể. |
| `title_missing` | Bằng 1 nếu tiêu đề ở ít nhất một phía bị thiếu, bằng 0 nếu cả hai phía có dữ liệu. | Giúp phân biệt điểm title bằng 0 do thiếu dữ liệu với trường hợp hai tiêu đề có dữ liệu nhưng không tương đồng. |
| `authors_missing` | Bằng 1 nếu ít nhất một phía không có khóa tác giả dùng được, bằng 0 nếu cả hai phía có dữ liệu. | Cho mô hình biết khi nào điểm tương đồng tác giả bằng 0 vì thiếu dữ liệu. |
| `title_char_3gram` | Giữ ký tự chữ/số rồi đo giao trên hợp của hai tập chuỗi con dài ba ký tự. | Bổ sung tín hiệu khi cách tách từ hoặc chính tả có khác biệt. |
| `author_coverage` | Số khóa tác giả chung chia số khóa trong danh sách ngắn hơn. | Hữu ích khi một nguồn liệt kê ít tác giả hoặc ghi `et al.`. |

- [ ] Ghi quy ước điểm 0 khi mẫu số rỗng. Khi thiếu title, hai điểm title bằng 0. Khi thiếu author, hai điểm author bằng 0. Dùng một chú thích chung nếu cần tiết kiệm chỗ.

## 3. Viết bảng phân tích từ dữ liệu thật

- [ ] Dùng một mục đã xác minh nhãn, ưu tiên cùng ca MATCH với Khánh. Chọn ứng viên đúng và ít nhất một ứng viên sai trong cùng bài. Chạy bộ feature trên đầu vào của snapshot `30c898493f57759ce87a44686c681cda23a2866a2db699143930f68af727f3b1` của phiên Drive, rồi ghi ID bài trích dẫn, citation key, ID ứng viên và điểm thực tế của cả bảy feature.
- [ ] Viết 2–3 câu đọc bảng. Chỉ ra tín hiệu nào giúp phân biệt cặp đúng với cặp dễ nhầm, tín hiệu nào gần bằng nhau hoặc thiếu và vì sao cần xem kết hợp. Chú thích số quan sát và nguồn đầu vào. Nếu có thống kê trên nhiều cặp thật, ghi rõ tập, cỡ mẫu và cách chọn cặp.
- [ ] Nếu đã đo ablation, đối chiếu với Khang rồi ghi kết quả trên cùng validation, cùng ứng viên, cùng metric. Ghi nhóm cột thêm/bớt và thay đổi MRR@5. Nếu chưa có phép đo dùng được, dùng bảng phân tích cặp thật để minh họa và giữ số ablation ở trạng thái chưa có.

## 4. Hoàn thiện nội dung và lời trình bày

- [ ] Đối chiếu `model/frozen.json` trên Drive với công thức/thứ tự cột trong [code feature](../../src/matching/features.py); không lấy model/predictions local khác hash làm bằng chứng cùng file với Drive. Không tuyên bố feature nào cải thiện MRR chỉ từ một ví dụ hoặc từ việc model giữ đủ 7 cột.
- [ ] Phối hợp Khang kiểm ca lỗi mọi candidate có cùng vector feature, thiếu title, để giải thích giới hạn tín hiệu nếu chọn ca này. Ca test chỉ dùng phân tích sau đánh giá, không dùng để tune feature rồi báo như test mới.
- [ ] Chuẩn bị bảng bảy feature có lý do từng dòng, ít nhất một bảng cặp đúng/sai có điểm thật và 2–3 câu đọc bảng; mỗi bảng có key, caption, cỡ mẫu và nguồn. Giữ công thức dài trong ghi chú nếu không vừa poster.
- [ ] Chuẩn bị lời trình bày 1–2 phút, trả lời được Jaccard khác coverage thế nào, vì sao cần missing flags, ID xung đột xử lý thế nào và dữ liệu minh họa hỗ trợ nhận định gì. Tự đặt phần này vào poster chung và kiểm bản A2 cuối.

**Nguyên mang vào buổi thiết kế** đoạn giới thiệu đơn vị đầu vào, ô điểm nổi bật, bảng đủ bảy feature, bảng điểm thật và lời giải thích, kèm nguồn cho dữ liệu, nhãn và feature. Trao đổi trực tiếp với Khang để thống nhất tên feature và snapshot.

Xem [đề M3 – Feature Engineering](../../ARXIV_PROJECT_FULL.md#feature-engineering), [hợp đồng dữ liệu](../milestone3/HOP_DONG_DU_LIEU_M3.md) và [tài liệu feature](../milestone3/NGUYEN_FEATURES.md).
