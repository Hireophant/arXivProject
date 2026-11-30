# Danh — Nội dung tổng quan và đối chiếu đề

Poster tập trung vào chất lượng xếp hạng M3. Sơ đồ chỉ dùng M1 và M2 để giải thích đầu vào. Dùng [bảng điểm test gói READY](Khang-task.md#kết-quả-chính-trên-test) cho kết quả chung.

Phụ trách phần mở đầu, sơ đồ pipeline và thông tin sản phẩm. Mỗi người tự viết và kiểm phần mình trước buổi thiết kế. Đến buổi đó, cả nhóm đưa trực tiếp từng phần đã chuẩn bị vào poster chung.

## 1. Viết mở đầu và mô tả pipeline

- [ ] Viết tên đề tài, tên nhóm, tên thành viên và thông tin lớp hoặc chương trình theo cách nhóm dùng khi nộp.
- [ ] Viết 1–2 câu nêu bài toán. Nhóm lấy mục BibTeX đã chuẩn hóa ở M2 và tìm tài liệu tham khảo có arXiv ID tương ứng trong metadata M1 của cùng bài. Nêu đầu ra là danh sách tối đa năm ứng viên đã xếp hạng cho mỗi mục.
- [ ] Viết chữ và chú thích cho sơ đồ **M1 thu metadata và references → M2 phân tích LaTeX và trích BibTeX → M3 làm sạch, tạo nhãn và feature → chấm điểm, xếp hạng top 5 → đánh giá MRR@5 và xuất predictions**. Chỉ rõ nhãn dùng để huấn luyện và chấm điểm, còn feature dùng làm đầu vào cho mô hình.
- [ ] Viết mô tả ngắn về dataset và repo. Ghi tên sáu bảng `papers`, `references`, `elements`, `hierarchy`, `bibtex`, `predictions`, hai URL công khai khi đã có và nguồn tái lập kết quả trong repo. Nếu chọn thêm số liệu parsing, mỗi số phải có snapshot, mẫu số và phạm vi.

## 2. Đối chiếu đề cùng cả nhóm tại buổi thiết kế

Mỗi người tự rà phần mình theo bảng dưới đây và đưa nội dung vào poster chung tại buổi thiết kế. Khi đặt các phần cạnh nhau, cả nhóm kiểm thuật ngữ, số liệu dùng chung và ngôn ngữ chính thức của chương trình.

| Mục đối chiếu | Cần thấy trong bộ nội dung hoặc bản nộp | Người xác nhận |
|---|---|---|
| Bài toán và pipeline | Liên hệ M1–M2, ứng viên cùng bài, cleaning, labelling, features, xếp hạng và đánh giá. | Danh |
| Định dạng nhãn trên poster và trong repo | Trường nhãn, một ứng viên dương khi có đáp án, toàn âm khi `NO_MATCH`, phân biệt nhãn manual/automatic. | Khánh |
| Lý do tạo từng feature trên poster và trong repo | Đủ bảy lý do và có phân tích dữ liệu minh họa. | Nguyên |
| Đánh giá và phân tích kết quả | Chia theo bài, top 5, MRR@5 trên test, mẫu số, đối chứng và kết luận khớp với bản chạy. | Khang |
| Phần việc nổi bật do nhóm chọn | Bảng quy mô gán nhãn và ca ghép đúng có bằng chứng, số liệu có nguồn. | Khánh |
| Dataset và khả năng tái lập | Dataset Hugging Face công khai, sáu bảng Parquet, dataset card và repo GitHub công khai có hướng dẫn chạy, tài liệu nhãn và feature. | Danh |

## 3. Yêu cầu thiết kế và nộp chung

- Dùng **một file PPTX, một trang, A2 dọc 420 × 594 mm**. Bản nộp theo nhóm trên Moodle gồm file PPTX và hai link công khai của Hugging Face, GitHub. In và trình bày sau khi poster được duyệt.
- [ ] Kiểm URL bằng phiên chưa đăng nhập khi link đã sẵn sàng. Xác nhận hạn nộp từ Moodle hoặc thông báo lớp. Cả nhóm duyệt nội dung và số liệu trước khi xuất bản nộp.

**Danh mang vào buổi thiết kế** phần mở đầu, lời cho sơ đồ và chú thích, thông tin nhóm và liên kết.

Xem [đề M3 – Submission Format](../ARXIV_PROJECT_FULL.md#submission-format), [đề M3 – Poster and Poster Session](../ARXIV_PROJECT_FULL.md#poster-and-poster-session) và [phân công Milestone 3](../docs/milestone3/PHAN_CONG_MILESTONE_3_4_NGUOI.md).
