# Khang — Mô hình, chia tập và MRR@5 cho poster

Dùng gói local **READY ngày 30/11/2026** đã được Nguyên duyệt. Poster tập trung vào chất lượng xếp hạng M3. M1 và M2 xuất hiện trong sơ đồ để giải thích nguồn candidate pool và BibTeX.

## Kết quả chính trên test

**Cả Logistic Regression và baseline xếp đúng hạng 1 cho 291/291 mục có đáp án.** Khi tính cả 137 mục `NO_MATCH`, cả hai đạt **MRR@5 = 291/428 = 0,679907**. Theo bài, model thắng 0, hòa 8, thua 0.

| Phạm vi test | MATCH | NO_MATCH | MRR@5 của mỗi ranker |
|---|---:|---:|---:|
| Manual, 4 bài | 189 | 71 | 189/260 = 0,726923 |
| Auto, 4 bài | 102 | 66 | 102/168 = 0,607143 |
| Toàn bộ | 291 | 137 | **291/428 = 0,679907** |
| Chỉ MATCH | 291 | — | **291/291 = 1,000000** |

MRR@5 lấy trung bình điểm nghịch đảo thứ hạng. Đúng hạng 1 được 1 điểm. Đáp án ngoài top 5 và mục `NO_MATCH` góp 0 trong chỉ số toàn bộ. [Đối chiếu test](../../output/m3_submission_rebuild_20261130/submission/model_run/heldout_comparison.json)

## Cách chia tập và chọn model

| Tập | Bài manual + auto | Nhãn |
|---|---:|---:|
| Train | 12 + 1.990 | 90.423 |
| Validation | 4 + 4 | 448 |
| Test | 4 + 4 | 428 |
| Tổng | **2.018** | **91.299** |

Chia và khóa theo bài. Baseline chấm theo ID arXiv, tiêu đề và tác giả. Fit 10 cấu hình dùng 7 feature trên train rồi so cùng baseline trên validation. Cả 11 cấu hình đạt **258/448 = 0,575893** trên toàn bộ validation. Quy tắc phá hòa chọn Logistic Regression `lr-1-plain` (C=1, seed 42). Khóa model trước khi chấm test. [Split](../../output/m3_submission_rebuild_20261130/submission/locked_selection/selection_manifest.json) · [Validation](../../output/m3_submission_rebuild_20261130/submission/model_run/validation.json) · [Khóa model](../../output/m3_submission_rebuild_20261130/submission/model_run/frozen.json)

**Câu dùng trên poster.** Trên test đã khóa theo bài, cả hai phương pháp xếp hạng 1 cho toàn bộ 291 mục MATCH. Mô hình học máy hòa baseline trên cả hai mẫu số. [Manifest gói READY](../../output/m3_submission_rebuild_20261130/submission/staged_release/staging_manifest.json)
