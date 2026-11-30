# Nguyên — Bảy đặc trưng và phân tích minh họa

Dùng [kết quả gói READY](Khang-task.md#kết-quả-chính-trên-test) khi liên hệ feature với điểm test. Cả 7 feature được giữ và model hòa baseline. Các lượt ablation là bằng chứng thử nghiệm riêng.

Tự viết và kiểm phần giải thích nhóm tính tín hiệu gì từ một cặp trích dẫn–ứng viên và vì sao từng tín hiệu có ích. Đề yêu cầu giải thích **từng feature**, kèm phân tích dữ liệu minh họa.

## 1. Viết đoạn giới thiệu đầu vào

- [ ] Viết 1–2 câu về đơn vị dữ liệu. Một hàng là một cặp giữa mục BibTeX và một ứng viên có arXiv ID trong cùng bài trích dẫn. Bảy feature mô tả cặp này, rồi mô hình chấm điểm từng cặp để xếp hạng ứng viên cho mỗi mục BibTeX. Dùng cùng thuật ngữ với Khang.

## 2. Chuẩn bị bảng bảy feature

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

- [ ] Dùng một mục đã xác minh nhãn, ưu tiên cùng ca MATCH với Khánh. Chọn ứng viên đúng và ít nhất một ứng viên sai trong cùng bài. Chạy bộ feature trên đầu vào của snapshot nhóm dùng, rồi ghi ID bài trích dẫn, citation key, ID ứng viên và điểm thực tế của cả bảy feature.
- [ ] Viết 2–3 câu đọc bảng. Chỉ ra tín hiệu nào giúp phân biệt cặp đúng với cặp dễ nhầm, tín hiệu nào gần bằng nhau hoặc thiếu và vì sao cần xem kết hợp. Chú thích số quan sát và nguồn đầu vào. Nếu có thống kê trên nhiều cặp thật, ghi rõ tập, cỡ mẫu và cách chọn cặp.
- [ ] Nếu đã đo ablation, đối chiếu với Khang rồi ghi kết quả trên cùng validation, cùng ứng viên, cùng metric. Ghi nhóm cột thêm/bớt và thay đổi MRR@5. Nếu chưa có phép đo dùng được, dùng bảng phân tích cặp thật để minh họa và giữ số ablation ở trạng thái chưa có.

**Nguyên mang vào buổi thiết kế** đoạn giới thiệu đơn vị đầu vào, bảng đủ bảy feature, bảng điểm thật và lời giải thích, kèm nguồn cho dữ liệu, nhãn và feature. Trao đổi trực tiếp với Khang để thống nhất tên feature và snapshot.

Xem [đề M3 – Feature Engineering](../ARXIV_PROJECT_FULL.md#feature-engineering), [hợp đồng dữ liệu](../docs/milestone3/HOP_DONG_DU_LIEU_M3.md) và [tài liệu feature](../docs/milestone3/NGUYEN_FEATURES.md).
