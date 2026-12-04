# Phân công chuẩn bị poster — phiên M3 ngày 30/11/2026

Tài liệu ghi phân công, số liệu và quy cách nộp poster. Bản PowerPoint hiện có (`05.pptx` trong thư mục lưu ngoài repo).

| Người | Nội dung tự chuẩn bị và trình bày |
|---|---|
| [Danh](Danh-task.md) | Mở đầu, bài toán, sơ đồ tổng quan, quy mô corpus và sản phẩm/dataset/repo |
| [Khánh](Khanh-task.md) | Cleaning, labeling/gán nhãn thủ công và tự động, định dạng nhãn, thống kê và ví dụ nhãn |
| [Nguyên](Nguyen-task.md) | Đủ 7 feature, lý do tạo và phân tích minh họa bằng dữ liệu thật |
| [Khang](Khang-task.md) | Model, baseline, split, chọn cấu hình, MRR@5, bảng/biểu đồ và phân tích lỗi/giới hạn |

Mỗi người tự hoàn thiện chữ, bảng/hình, caption, nguồn và lời trình bày phần mình trước buổi thiết kế. Cả nhóm cùng đưa nội dung vào poster và duyệt bản cuối. **Cleaning và labeling/gán nhãn do Khánh phụ trách; Danh không nhận task viết hay thực hiện phần này trong phân công poster.** Tên CSV trong provenance chỉ là tên artifact, không dùng để suy ra ai trực tiếp làm nghiệp vụ.

## Nguồn kết quả dùng chung

Poster dùng **gói rebuild ngày 30/11**, được nhóm duyệt và đạt READY khi staging. [Bảng số liệu và provenance của gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

- Snapshot `07b7195349408e1ae652b0d8e5dfb3a553f30ac65c08af4c6d6ed8d84a2f7b84`.
- Selection hash `c19e67b2f29e09834a51dd3416cde20b392542db6be5f88a9875cc61c3fa1e2f`.
- Manifest split đã khóa (`data-M3/handoff/m3-submission-20261130/locked_selection/selection_manifest.json` trong thư mục lưu ngoài repo). Hai manifest `model_run/run_manifest.json` và `staged_release/staging_manifest.json` nằm trong output của lượt rebuild.
- Phiên Drive `20261130T134615Z-08eb9902` là replay lịch sử trên split khác. [Bảng đối chiếu hai phiên](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#54-so-với-bản-cũ-và-quyết-định-giữ-7-feature).

## Số liệu thống nhất

| Nguồn nhãn | Bài | Mục có nhãn | MATCH | NO_MATCH |
|---|---:|---:|---:|---:|
| Manual v2 | 20 | 1.299 | 858 | 441 |
| Automatic | 1.998 | 90.000 | 35.394 | 54.606 |
| Tổng | 2.018 | 91.299 | 36.252 | 55.047 |

Cả 20 bài manual có ít nhất 20 mục MATCH, số thấp nhất là 26. Automatic phủ 1.998/19.980 = 10% số bài ngoài nhóm gán tay. [Nhãn và split](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

| Chỉ số | Kết quả |
|---|---|
| Split theo bài | Train 2.002 bài, 90.423 mục. Validation 8 bài, 448 mục. Test 8 bài, 428 mục. |
| Validation, baseline và 10 cấu hình đã fit | 258/448 = 0,575893 |
| Model khóa | Logistic Regression `lr-1-plain`, C=1, 7 đặc trưng |
| Test manual, baseline và LR | 189/260 = 0,726923 |
| Test automatic, baseline và LR | 102/168 = 0,607143 |
| Test tổng, baseline và LR | **291/428 = 0,679907** |
| Chỉ xét MATCH trong test | **291/291 mục ở hạng 1** |
| Predictions | 91.299 dòng gồm train 90.423, validation 448, test 428 |

Gói cuối có **20.000 papers**, **368.418 references**, **8.900.012 elements**, **11.531.959 hierarchy edges**, **812.721 BibTeX entries** và **91.299 predictions**. Năm bảng đầu mỗi bảng 12 shard, predictions có 1 shard. [Quy mô và xác minh gói nộp](../milestone3/KICH_BAN_HOP_TEAM_20261201.md).

## Yêu cầu đề và điều kiện hoàn thành

Đọc [đề M3 chính thức](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/matching/), đặc biệt Data Labelling, Feature Engineering, Data Modeling, Model Evaluation, Submission Format và Poster and Poster Session.

- Định dạng nhãn phải được trình bày trên poster và tài liệu repo: Khánh.
- Ý tưởng của **từng feature** phải có giải thích và phân tích dữ liệu minh họa trên poster/repo: Nguyên.
- Model và MRR@5 trên test cần đúng mẫu số, split và có phân tích: Khang. Nhóm 4 người: valid/test mỗi tập 4 manual + 4 automatic; train là các bài đã gán còn lại.
- Đề yêu cầu chọn phần chất lượng, kết quả nổi bật và điểm riêng của nhóm. **Nhóm chưa chốt nội dung này; để cả nhóm bàn sau, chưa giao Danh chuẩn bị thông điệp đóng góp.** Bảng/hình và ca lỗi trong task là cách nhóm chuẩn bị, không phải số lượng hình bắt buộc của đề.
- **Một file PPTX, một trang A2 dọc 420 × 594 mm**, ngôn ngữ chính thức của chương trình; nộp theo nhóm trên Moodle cùng link dataset Hugging Face công khai và repo GitHub công khai. Dataset gồm sáu bảng sharded Parquet, schema đúng đề, có dataset card. In và trình bày sau khi được duyệt; không nộp muộn.

- [ ] Mỗi người có nội dung ngắn đặt lên poster và ghi chú chi tiết để kiểm số/trả lời câu hỏi.
- [ ] Mọi bảng/hình dùng cùng gói rebuild hoặc ghi riêng phạm vi thí nghiệm; có caption, mẫu số và nguồn. Điểm test dùng chung ở [task Khang](Khang-task.md#kết-quả-chính-trên-test).
- [ ] Cả nhóm chọn bố cục, đặt nội dung vào PPTX và kiểm chữ/hình đọc được ở A2; rà thuật ngữ, thành viên, ngôn ngữ và kết luận.
- [ ] Kiểm file PPTX, hai URL công khai, hạn nộp trên Moodle/thông báo lớp. Xác nhận riêng việc đăng dataset, duyệt poster và nộp bài trên Moodle.
