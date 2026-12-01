# Phân công chuẩn bị poster — phiên M3 ngày 30/11/2026

Cập nhật 01/12/2026 theo yêu cầu nhóm. Đây là task chuẩn bị nội dung, chưa phải poster đã thiết kế hay các phần đã nghiệm thu.

| Người | Nội dung tự chuẩn bị và trình bày |
|---|---|
| [Danh](Danh-task.md) | Mở đầu, bài toán, sơ đồ tổng quan, quy mô corpus và sản phẩm/dataset/repo |
| [Khánh](Khanh-task.md) | Cleaning, labeling/gán nhãn thủ công và tự động, định dạng nhãn, thống kê và ví dụ nhãn |
| [Nguyên](Nguyen-task.md) | Đủ 7 feature, lý do tạo và phân tích minh họa bằng dữ liệu thật |
| [Khang](Khang-task.md) | Model, baseline, split, chọn cấu hình, MRR@5, bảng/biểu đồ và phân tích lỗi/giới hạn |

Mỗi người tự hoàn thiện chữ, bảng/hình, caption, nguồn và lời trình bày phần mình trước buổi thiết kế. Cả nhóm cùng đưa nội dung vào poster và duyệt bản cuối. **Cleaning và labeling/gán nhãn do Khánh phụ trách; Danh không nhận task viết hay thực hiện phần này trong phân công poster.** Tên CSV trong provenance chỉ là tên artifact, không dùng để suy ra ai trực tiếp làm nghiệp vụ.

## Nguồn kết quả dùng chung

- [Folder Milestone3](https://drive.google.com/drive/folders/1QHfhnBdu7pcTBslWrb9ul_pco4OygWWr) → [phiên `20261130T134615Z-08eb9902`](https://drive.google.com/drive/folders/1ZIKaF0e1PdHoacd8YCMbRGvIhXgQY12b).
- [Folder model](https://drive.google.com/drive/folders/1clUBrljynXifJPGDYdOe-ukiG1mhD-J4): đã đọc trực tiếp `run_manifest.json`, `validation.json` ngày 01/12. Model hoàn tất lúc `2026-11-30T13:51:31Z` (20:51:31 giờ Việt Nam), scope **Historical real-corpus replay**, `historical_replay=true`.
- `dataset-staging-manifest.json` tại gốc phiên: đã đọc trực tiếp, tạo lúc `2026-11-30T14:00:01Z` (21:00:01 giờ Việt Nam), `acceptance.status=READY`, `final_acceptance=true`, blockers rỗng. Đây là trạng thái staging do manifest ghi nhận, chưa xác nhận publish Hugging Face hay nộp Moodle.

| Khóa đối chiếu | Giá trị của phiên Drive |
|---|---|
| Snapshot | `30c898493f57759ce87a44686c681cda23a2866a2db699143930f68af727f3b1` |
| Selection hash | `e77da9aade16ca05fc40af67bda10165b393e3f4a19dbbdb7b9407907c42502a` |
| Labels SHA-256, JSONL giải nén | `01d566932486d560d37f9e4fb42021975e947e53a9742ab60561b6574eadc99e` |
| Model SHA-256 | `2856257d312be32f43bc4f23d353e3796b70dd76d39c7a099293c4fefabe7c02` |
| Predictions SHA-256 | `13ee09e2df607d16896d88b233792191efcfe7604b1f01d9dd7f5ee0cf17c9a3` |

[Labels local](../../data-M3/handoff/khang-model/labels.jsonl.gz) đã được giải nén, tính SHA-256 và đếm, **khớp labels hash trên Drive**, nên dùng được để xác minh quy mô nhãn dưới đây. Model/predictions local khác hash Drive; không gọi chúng là cùng file chỉ vì điểm giống nhau. Các link `output/m3_submission_rebuild_20261130/...` của task trước không có trong checkout này và số liệu gói đó khác phiên Drive, nên đã thay bằng nguồn phiên đang dùng.

## Số liệu thống nhất

| Nhãn | Bài | Entries có nhãn | MATCH | NO_MATCH |
|---|---:|---:|---:|---:|
| Manual | 20 | 400 | 198 | 202 |
| Automatic | 1.998 | 90.000 | 35.159 | 54.841 |
| Tổng | 2.018 | 90.400 | 35.357 | 55.043 |

Mỗi bài manual trong bộ này có **20 labeled entries**, không phải 20 positive. Không dùng số 1.299 manual/91.299 tổng từ gói khác. Automatic phủ `1.998/(20.000−20) = 10%`; Khánh trình bày thêm bằng chứng mỗi bài automatic được gán mọi entry và tình trạng review thực tế.

| Chỉ số model | Giá trị |
|---|---|
| Model chọn | Logistic Regression `lr-1-plain`, C=1; hòa baseline/các cấu hình còn lại trên validation |
| Validation, cả 11 cấu hình | 140/315 = 0,444444 |
| Test manual, baseline và LR | 43/80 = 0,537500 |
| Test automatic, baseline và LR | 102/168 = 0,607143 |
| Test tổng, baseline và LR | **145/248 = 0,584677** |
| Predictions | 91.073 dòng: train 90.171, valid 542, test 360 |

Theo manifest dataset: `papers` **20.000**, `references` **366.253**, `elements` **8.900.012**, `hierarchy` **11.531.959**, `bibtex` **812.721**, `predictions` **91.073** dòng. Năm bảng đầu mỗi bảng 12 shards, predictions 1 shard. Không suy ra tỷ lệ dedup từ số elements khi chưa có mẫu số trước dedup.

## Yêu cầu đề và điều kiện hoàn thành

Đọc [ARXIV_PROJECT_FULL.md — M3](../../ARXIV_PROJECT_FULL.md#milestone-matching), đặc biệt Data Labelling, Feature Engineering, Data Modeling, Model Evaluation, Submission Format và Poster and Poster Session.

- Định dạng nhãn phải được trình bày trên poster và tài liệu repo: Khánh.
- Ý tưởng của **từng feature** phải có giải thích và phân tích dữ liệu minh họa trên poster/repo: Nguyên.
- Model và MRR@5 trên test cần đúng mẫu số, split và có phân tích: Khang. Nhóm 4 người: valid/test mỗi tập 4 manual + 4 automatic; train là các bài đã gán còn lại.
- Đề yêu cầu chọn phần chất lượng, kết quả nổi bật và điểm riêng của nhóm. **Nhóm chưa chốt nội dung này; để cả nhóm bàn sau, chưa giao Danh chuẩn bị thông điệp đóng góp.** Bảng/hình và ca lỗi trong task là cách nhóm chuẩn bị, không phải số lượng hình bắt buộc của đề.
- **Một file PPTX, một trang A2 dọc 420 × 594 mm**, ngôn ngữ chính thức của chương trình; nộp theo nhóm trên Moodle cùng link dataset Hugging Face công khai và repo GitHub công khai. Dataset gồm sáu bảng sharded Parquet, schema đúng đề, có dataset card. In và trình bày sau khi được duyệt; không nộp muộn.

- [ ] Mỗi người có nội dung ngắn đặt lên poster và ghi chú chi tiết để kiểm số/trả lời câu hỏi.
- [ ] Mọi bảng/hình dùng cùng phiên Drive hoặc ghi riêng phạm vi thí nghiệm; có caption, mẫu số và nguồn. Điểm test dùng chung ở [task Khang](Khang-task.md#kết-quả-chính-trên-test).
- [ ] Cả nhóm chọn bố cục, đặt nội dung vào PPTX và kiểm chữ/hình đọc được ở A2; rà thuật ngữ, thành viên, ngôn ngữ và kết luận.
- [ ] Kiểm file PPTX, hai URL công khai, hạn nộp trên Moodle/thông báo lớp. READY của staging không thay cho publish, duyệt poster hay nộp bài.
