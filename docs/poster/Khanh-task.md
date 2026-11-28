# Khánh — Làm sạch dữ liệu, gán nhãn và ví dụ nổi bật

Phụ trách nội dung giúp người xem hiểu một mục BibTeX trở thành một nhãn như thế nào. Tự viết và kiểm phần này trước buổi thiết kế, giữ nguồn kiểm chứng ngay dưới từng bảng hoặc ví dụ.

## 1. Làm sạch dữ liệu trước khi ghép

- [ ] Viết 2–3 câu mô tả các bước thực sự dùng trên cả mục BibTeX và ứng viên. Nêu cách chuẩn hóa tiêu đề, tên tác giả và cách rút arXiv ID từ các trường có dấu hiệu arXiv.
- [ ] Chọn một mục thật, ghi ID bài trích dẫn và citation key, rồi điền bảng trước/sau cho 2–3 trường có thay đổi đáng kể. Kèm ghi chú ngắn về cách giữ dấu hiệu thiếu dữ liệu hoặc ID xung đột nếu ví dụ có ca đó.

## 2. Trình bày quy trình và định dạng nhãn

- [ ] Viết cách nhóm gán tay và kiểm chéo, gồm người gán dựa vào bằng chứng nào và người kiểm làm gì khi bất đồng. Tóm tắt quy tắc tự động thực tế của bản chọn đưa lên poster, theo thứ tự áp dụng, dấu hiệu dùng để ghép và cách xử lý ca thiếu bằng chứng. Đối chiếu release và kết quả review trước khi ghi phiên bản quy tắc hay ngưỡng cụ thể.
- [ ] Chuẩn bị sơ đồ hoặc bảng nhỏ có hai trường hợp. Với `MATCH`, một ứng viên đúng nhận 1, các ứng viên còn lại cùng bài nhận 0. Với `NO_MATCH`, tất cả ứng viên cùng bài nhận 0. `PENDING` là chưa chốt và bị loại khỏi huấn luyện, đánh giá. Mục chưa gán nhãn cũng không tham gia hai bước này.
- [ ] Ghi định dạng mà nhóm lưu thực tế. Một dòng nhãn được định danh bằng `arxiv_id` của bài trích dẫn và `citation_key`, có `status`, `groundtruth_arxiv_id` và `label_source`. Dùng chú thích ngắn cho `evidence`, `annotator`, `reviewer` và `rule_version` để người xem biết truy lại nguồn bằng cách nào. Giá trị `groundtruth_arxiv_id` rỗng cần đọc cùng `status`.

## 3. Chuẩn bị điểm nổi bật của poster

- [ ] Lập bảng với các cột **nguồn nhãn, số bài, số mục BibTeX có nhãn**. Số tham chiếu từ bản bàn giao chạy thử là **20 bài / 400 mục gán tay**, **1.998 bài / 90.000 mục tự động**, tổng **2.018 bài / 90.400 mục**. Đối chiếu 20 mục trở lên mỗi bài manual, 400 mục toàn nhóm và coverage mọi mục của từng bài automatic. Với inventory 20.000 bài và 20 bài manual, ngưỡng 10% là 1.998 bài.
- [ ] Xác nhận bản nhãn được phép dùng cho số liệu cuối. Manifest automatic v3 lưu trong repo ghi `pending_count = 0` và `REVIEW_REQUIRED`. Ghi rõ tình trạng review và phạm vi đã kiểm nếu vẫn dùng số từ bản này. Chỉ mô tả các nhãn đã được kiểm chéo trong phạm vi có bằng chứng.
- [ ] Chọn **một ca MATCH đã xác minh**, ưu tiên ca có bằng chứng dễ đọc. Viết nội dung theo thứ tự **mục BibTeX gốc → dấu hiệu nhận diện → arXiv ID đúng**. Kèm ID bài trích dẫn, citation key, nguồn nhãn, trường đối chiếu và vị trí của dòng nhãn trong bản đã chốt. Trao đổi trực tiếp với Nguyên nếu hai phần dùng chung ví dụ.
- [ ] Chuẩn bị một ca `NO_MATCH` đã xác minh để minh họa định dạng nhãn. Giải thích ngắn vì sao ứng viên trong bài không khớp. Nếu chọn đưa thống kê audit lên poster, ghi số mẫu và cách chọn mẫu.

**Khánh mang vào buổi thiết kế** đoạn cleaning và bảng trước/sau, phần mô tả quy trình và định dạng nhãn, bảng số lượng nhãn, ca MATCH nổi bật và ca NO_MATCH, kèm nguồn và trạng thái xác nhận của từng số liệu.

Xem [đề M3 – Data Labelling](../ARXIV_PROJECT_FULL.md#data-labelling), [hợp đồng dữ liệu](../docs/milestone3/HOP_DONG_DU_LIEU_M3.md), [tài liệu cleaning và labelling](../docs/milestone3/KHANH_CLEANING_LABELLING.md), [manifest automatic v3](../data-M3/handoff/khanh-20261121/automatic-v3-final-manifest.json) và [bản bàn giao lần chạy](../data-M3/handoff/khang-model/README.md).
