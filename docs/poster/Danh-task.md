# Danh — Mở đầu, tổng quan pipeline và sản phẩm cho poster

Cập nhật 01/12/2026 theo phiên **`20261130T134615Z-08eb9902`**. Đọc [phân công, nguồn và số liệu chung](README.md). Danh chuẩn bị bài toán, tổng quan và thông tin sản phẩm; **cleaning, labeling/gán nhãn và ví dụ nhãn do Khánh phụ trách**. Mỗi người tự viết và kiểm phần mình, cả nhóm cùng đưa nội dung vào poster ở buổi thiết kế.

## 1. Mở đầu và sơ đồ tổng quan

- [ ] Viết tên đề tài, tên nhóm, thành viên, lớp/chương trình đúng thông tin nộp.
- [ ] Viết 1–2 câu: ghép BibTeX chuẩn hóa từ M2 với references có arXiv ID trong metadata M1 của **cùng bài**, đầu ra tối đa 5 candidate đã xếp hạng cho mỗi entry. Nêu mục tiêu tìm đúng reference khi dữ liệu không đồng nhất.
- [ ] Chuẩn bị sơ đồ **M1 metadata/references → M2 LaTeX/BibTeX → M3 cleaning & labels (Khánh), features (Nguyên) → model/top 5/MRR@5 (Khang) → dataset**. Viết lời nối ở mức tổng quan; nội dung kỹ thuật cleaning/labels do Khánh cung cấp. Nhãn dùng để train/chấm điểm, feature là đầu vào model.
- [ ] Chọn thông điệp đóng góp có bằng chứng: pipeline nối M1–M3, đặc trưng giải thích được, kết quả xếp hạng và dataset có thể tái lập. Dùng đúng kết luận [Khang](Khang-task.md#kết-quả-chính-trên-test): LR hòa baseline, MRR@5 **0,584677 trên 248 entry test có nhãn**. Không dùng số gói khác hay tuyên bố model thắng baseline.

## 2. Quy mô corpus và sản phẩm

- [ ] Chuẩn bị bảng nhỏ từ `dataset-staging-manifest.json` của phiên Drive: 20.000 papers; 366.253 references; 8.900.012 elements; 11.531.959 hierarchy edges; 812.721 BibTeX entries; 91.073 predictions. Chọn vài số có ý nghĩa trên poster, ghi đầy đủ nguồn/phạm vi trong ghi chú.
- [ ] Phân biệt corpus **20.000 bài** với pool matching **2.018 bài** và **248 labeled entries test**. Thống kê nhãn do Khánh cung cấp, điểm model do Khang cung cấp. Không biến counts thành tỷ lệ dedup hay chất lượng nếu chưa có phép đo.
- [ ] Viết mô tả dataset sáu bảng `papers`, `references`, `elements`, `hierarchy`, `bibtex`, `predictions` dưới dạng sharded Parquet và dataset card. Staging ghi READY; xác nhận trạng thái publish thực tế trước khi ghi dataset đã công khai.
- [ ] Chuẩn bị URL/QR của dataset Hugging Face và repo GitHub khi có link thật; kiểm mở được khi chưa đăng nhập, trỏ đúng sản phẩm. Ghi hướng dẫn tái lập ở repo, còn tài liệu nhãn và feature do owner tương ứng kiểm nội dung.

## 3. Cùng nhóm đối chiếu đề và ghép nội dung

| Phần cần có | Người chuẩn bị/kiểm |
|---|---|
| Bài toán, tổng quan M1–M3, corpus và sản phẩm | Danh |
| Cleaning, manual/automatic, định dạng nhãn, ví dụ và chất lượng nhãn | Khánh |
| Đủ 7 feature, lý do từng feature và phân tích dữ liệu minh họa | Nguyên |
| Split, baseline/model, chọn cấu hình, MRR@5 và phân tích/giới hạn | Khang |
| Chọn nội dung nổi bật, thiết kế A2, đọc thử và luyện trình bày | Cả nhóm |

- [ ] Danh mang vào buổi thiết kế: phần mở đầu, chữ/chú thích sơ đồ, bảng quy mô, thông tin nhóm, link/QR và nguồn. Các bạn mang phần đã tự chuẩn bị; cả nhóm cùng đặt vào poster, rà thuật ngữ và số liệu.
- [ ] Kiểm cùng phiên dữ liệu, caption có mẫu số/nguồn và ngôn ngữ chính thức của chương trình; không đánh dấu hoàn thành phần chuyên môn thay owner.

## 4. Định dạng và bản nộp chung

- [ ] Cùng nhóm kiểm **một file PPTX, một trang A2 dọc 420 × 594 mm**, chữ/hình đọc được ở kích thước in. Poster ưu tiên phần chất lượng, kết quả nổi bật và điểm riêng theo đề, không nhồi toàn báo cáo M1/M2.
- [ ] Xác nhận hạn nộp từ Moodle/thông báo lớp. Bộ nộp theo nhóm gồm PPTX và hai link công khai Hugging Face/GitHub. Cả nhóm duyệt trước khi nộp; sau khi poster được chấp nhận mới in và trình bày. Chưa có bằng chứng thì để trạng thái chưa nộp/chưa publish.

Căn cứ: [đề M3](../../ARXIV_PROJECT_FULL.md#milestone-matching), phần Submission Format, Poster and Poster Session và Grading Criteria. Phân công này áp dụng cho poster; không dùng tên artifact lịch sử để quy công việc labeling cho Danh.
