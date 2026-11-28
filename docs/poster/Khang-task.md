# Khang — Mô hình, cách chia tập và kết quả MRR@5

Tự viết và kiểm phần giải thích cách một cặp được chấm điểm, cách người xem đọc kết quả và kết luận nào được số liệu hỗ trợ.

**Bản chạy dùng cho poster** là lần chạy ngày **26/11/2026**, mã `20261126T122741Z-09f0921f`. Manifest ghi `Historical real-corpus replay`, tức chạy lại trên corpus thật với snapshot, nhãn và split đã có. Manifest staging của dataset ghi `READY` và `final_acceptance = true`. Khi chú thích bảng điểm, ghi rõ đây là kết quả chạy lại ngày 26/11 trên split đã khóa.

## 1. Mô tả mô hình và đối chứng

- [ ] Viết 2–3 câu về **Logistic Regression (`lr-1-plain`, `C=1`, không dùng class weight)**. Mô hình học nhãn nhị phân với 7 feature trên mỗi cặp BibTeX–ứng viên, rồi dùng điểm của các cặp để xếp hạng top 5 cho từng mục BibTeX. Bản khóa ghi seed 42.
- [ ] Viết một câu về baseline. Điểm bằng `2 × chỉ báo ID trùng + 0,7 × title_jaccard + 0,3 × author_jaccard`. Có thể diễn giải ngắn trên poster là ưu tiên ID trùng, rồi xét độ giống tiêu đề và tác giả.
- [ ] Tóm tắt cách chọn mô hình. Baseline và 10 cấu hình học máy cùng đạt **MRR@5 = 0,444444** trên **315 mục validation**. Theo quy tắc khi hòa trong manifest, nhóm ưu tiên mô hình đã huấn luyện rồi lấy cấu hình đầu tiên theo thứ tự đã định, tức `lr-1-plain`. Cấu hình được khóa trước bước chấm test của lần chạy này. Nếu nói đến lấy mẫu âm trong train, ghi rõ khi chấm điểm nhóm vẫn xếp hạng toàn bộ ứng viên của mỗi mục.

## 2. Chuẩn bị bảng chia dữ liệu

- [ ] Đối chiếu manifest rồi lập bảng chia theo **bài báo**. Mỗi bài và mọi phiên bản của nó nằm trong một tập. Tách số bài khỏi số mục có nhãn.

| Tập | Bài manual | Bài automatic | Tổng bài | Số mục có nhãn | Số dòng predictions |
|---|---:|---:|---:|---:|---:|
| Train | 12 | 1.990 | 2.002 | 89.837 | 90.171 |
| Validation | 4 | 4 | 8 | 315 | 542 |
| Test | 4 | 4 | 8 | 248 | 360 |

Lần chạy xuất **91.073 dòng predictions**. Cột này gồm cả các mục BibTeX chưa gán nhãn. Mẫu số MRR@5 trên test là **248 mục đã gán nhãn**.

## 3. Viết bảng MRR@5 và đoạn kết luận

- [ ] Viết định nghĩa ngắn cho poster. Một mục Test nhận `1/hạng` nếu đáp án nằm trong top 5, nhận 0 nếu đáp án ngoài top 5 hoặc mục là `NO_MATCH`. MRR@5 là trung bình trên toàn bộ mục test đã chốt nhãn. Mẫu số của lần chạy dưới đây là 248 mục, gồm cả 102 mục `NO_MATCH`.
- [ ] Dùng bảng test của bản chạy ngày **26/11/2026**. Baseline và Logistic Regression được chấm trên cùng ứng viên, cùng split và cùng metric.

| Nhóm mục test | Số mục có nhãn | Baseline MRR@5 | Logistic Regression MRR@5 |
|---|---:|---:|---:|
| Manual | 80 | 0,537500 | 0,537500 |
| Automatic | 168 | 0,607143 | 0,607143 |
| Tổng | 248 | 0,584677 | 0,584677 |

- [ ] Viết một câu kết luận rằng hai phương pháp hòa trên lần chạy này. Có thể ghi cả hai đưa 145/146 mục có đáp án lên hạng 1, với mẫu số 146 chỉ gồm các mục `MATCH`. Giải thích automatic được chấm theo nhãn tạo từ quy trình tự động, còn manual được chấm theo nhãn gán tay.
- [ ] Giữ mã lần chạy và các manifest bên dưới trong ghi chú nguồn. Chuẩn bị giải thích vì sao cả hai cùng đạt 0,584677 và việc lần chạy ngày 26/11 dùng lại split đã có. Có thể để ca lỗi trong ghi chú thuyết trình.

**Khang mang vào buổi thiết kế** đoạn mô tả mô hình và baseline, bảng chia tập, đoạn định nghĩa MRR@5, bảng test và kết luận, cùng nguồn và trạng thái của kết quả.

## Nguồn đối chiếu

- [Manifest khóa mô hình](<G:/My Drive/arXivProject/Milestone3/20261126T122741Z-09f0921f/model/frozen.json>) và [bảng chọn theo validation](<G:/My Drive/arXivProject/Milestone3/20261126T122741Z-09f0921f/model/validation.json>).
- [Manifest điểm test](<G:/My Drive/arXivProject/Milestone3/20261126T122741Z-09f0921f/model/run_manifest.json>) và [kết quả predictions](<G:/My Drive/arXivProject/Milestone3/20261126T122741Z-09f0921f/model/predictions/predictions.parquet>).
- [Manifest chia dataset theo thành viên](<G:/My Drive/arXivProject/Milestone3/20261126T122741Z-09f0921f/datasets/split-manifest.json>), [manifest staging](<G:/My Drive/arXivProject/Milestone3/20261126T122741Z-09f0921f/dataset-staging-manifest.json>) và [selection theo tập train/validation/test có cùng selection hash](../data-M3/handoff/khang-20261120/locked/selection_manifest.json).
- [Đề M3 – Data Modeling](../ARXIV_PROJECT_FULL.md#data-modeling) và [runner tính baseline](../scripts/run_m3_khang.py).
