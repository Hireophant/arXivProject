# Khang — Model, thực nghiệm và phân tích kết quả cho poster

Cập nhật 01/12/2026 theo gói cuối **`m3_submission_rebuild_20261130`**. Đọc [nguồn và số liệu dùng chung](README.md). Các checkbox là phần cần chuẩn bị cho poster.

**Bàn giao:** đoạn Methods/Model, bảng split, bảng so sánh validation, bảng hoặc biểu đồ test, một ca phân tích lỗi, kết luận và lời thuyết trình. Khang tự viết và kiểm phần model; phối hợp Nguyên về feature và Khánh về nhãn.

## 1. Giải thích model và cách tạo top 5

- [ ] Viết 2–3 câu định nghĩa bài toán supervised pair scoring để xếp hạng references. Một mẫu là cặp `(BibTeX entry, reference candidate)` trong **cùng publication**, có vector 7 feature của Nguyên. MATCH tạo một cặp dương và các cặp còn lại âm; NO_MATCH tạo toàn cặp âm. Không lấy candidate từ bài khác.
- [ ] Giải thích Logistic Regression học xác suất cặp khớp, dùng xác suất lớp dương làm điểm rồi xếp giảm dần trong mỗi entry. Model đã chọn là **`lr-1-plain`**, `C=1`, L2, `class_weight=None`, `solver=lbfgs`, `max_iter=500`, seed 42. Giải thích ngắn C điều khiển regularization; poster chỉ giữ tham số cần thiết, ghi chú nguồn giữ cấu hình đầy đủ.
- [ ] Chuẩn bị sơ đồ **entry–candidate → 7 feature → điểm LR → xếp hạng trong entry → cand_1…cand_5**. Khi bằng điểm, runner dùng thứ tự ID chuẩn hóa; ít hơn 5 candidate thì điền null. Phân biệt điểm, thứ hạng và ground truth.
- [ ] Giải thích baseline thực tế của runner: `2 × I(arxiv_id_signal = 1) + 0.7 × title_jaccard + 0.3 × author_jaccard`. Nêu ý nghĩa ưu tiên ID trùng và phối hợp title/author. Kiểm công thức với runner của gói cuối trước khi trình bày chi tiết.

## 2. Trình bày split và dữ liệu train

- [ ] Dựng bảng split theo **publication**, mọi version của một bài cùng tập. Nhóm 4 người: valid/test mỗi tập 4 manual + 4 automatic, train dùng phần còn lại. Phân biệt số bài, entry có nhãn và số cặp train.

| Tập | Bài manual | Bài automatic | Entries có nhãn |
|---|---:|---:|---:|
| Train | 12 | 1.990 | 90.423 |
| Validation | 4 | 4 | 448 |
| Test | 4 | 4 | 428 |
| Tổng | 20 | 1.998 | 91.299 |

Valid/test lấy từ manifest model; train entries = 91.299 − 448 − 428. Đối chiếu ID từng bài với selection khóa đúng hash ở [README](README.md), không lấy selection draft chỉ vì cùng tên folder.

- [ ] Mô tả sampling **chỉ ở train**: giữ mọi positive, tối đa 4 negative có baseline cao nhất và tối đa 4 negative ngẫu nhiên còn lại/entry. `validation.json` của gói cuối ghi **591.800 cặp train, 35.703 cặp dương, 76.443 mục có cặp được lấy mẫu**. Kiểm ý nghĩa query có candidate trước khi dùng số này; không gọi đó là tổng 90.423 entry có nhãn. Khi đánh giá phải xếp trên toàn candidate pool của entry.
- [ ] Ghi rõ feature được tính từ metadata, nhãn dùng làm target và để chấm điểm; ground truth không được dùng để sắp hạng hay tạo feature. Kiểm cách giữ entry không có candidate trong mẫu số và cách loại PENDING/chưa nhãn.

## 3. So sánh cấu hình và giải thích chọn model

- [ ] Làm bảng validation đầy đủ **baseline + 10 cấu hình học** trong ghi chú: LR (C=1 plain, C=1 balanced, C=10 plain), XGBoost (depth 3/5), LambdaMART (depth 3/5), Extra Trees (leaf 4/16), HistGradientBoosting. Poster có thể gộp theo họ model, ghi số cấu hình và đánh dấu LR được chọn.
- [ ] Bảng có tên/cấu hình, MRR@5 manual, automatic, tổng. Cả 11 cấu hình đạt **258/448 = 0,575893**; manual **161/213 = 0,755869**, automatic **97/235 = 0,412766**. Fit trên train và chọn trên validation. Khi hòa, rule ưu tiên estimator đã fit rồi cấu hình đầu tiên theo thứ tự định sẵn: LR C=1 plain. Giải thích đây là phá hòa, không phải LR có điểm cao hơn các model khác.
- [ ] Ghi nguồn từ `frozen.json` và `run_manifest.json` của gói cuối. Model và split được khóa trước khi chấm test. [Kết quả validation và test](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

## Kết quả chính trên test

Nguồn: [Kết quả held-out của gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#53-test-cuối-có-bao-nhiêu-mục-đúng-và-điểm-tính-thế-nào). Hai ranker có cùng điểm:

| Test | Bài | Entries Q | Tổng reciprocal rank | Baseline MRR@5 | LR MRR@5 |
|---|---:|---:|---:|---:|---:|
| Manual | 4 | 260 | 189 | 0,726923 | 0,726923 |
| Automatic | 4 | 168 | 102 | 0,607143 | 0,607143 |
| Tổng | 8 | 428 | 291 | **0,679907** | **0,679907** |

- [ ] Chuẩn bị bảng trên hoặc biểu đồ baseline/LR cho ba phạm vi, có Q và nguồn trong caption. Không suy ra thắng/hòa từng bài từ điểm gộp; muốn báo theo bài phải tính bảng từng bài.
- [ ] Viết `MRR@5 = sum(RR@5)/Q`: RR=1/rank khi đáp án trong top 5, còn lại 0. Q gồm **mọi entry test có nhãn hợp lệ**, kể cả NO_MATCH; PENDING/chưa nhãn bị loại. NO_MATCH góp 0 theo cách tính pipeline, không coi một dự đoán bỏ trống là 1 điểm.
- [ ] Phân biệt dòng predictions và mẫu số chấm. Gói cuối xuất 91.299 dòng tương ứng với các mục có nhãn, trong đó 428 dòng test.

## 4. Phân tích lỗi, ý nghĩa và giới hạn

- [ ] Trình bày phân rã test đã đối chiếu: **291 MATCH + 137 NO_MATCH**, tất cả 291 MATCH ở hạng 1.
- [ ] Ghi rõ hai mẫu số: **291/428 = 0,679907** cho toàn bộ test và **291/291 = 1,000000** khi chỉ xét MATCH.
- [ ] Nếu dùng ca `Büyükçolaka`, ghi rõ ca hạng 11 thuộc replay cũ và bài này nằm ngoài selection gói cuối. Ca `CaNeGui09` trong [phần Nguyên](Nguyen-task.md) minh họa sửa metadata trên train của gói cuối.
- [ ] Viết kết luận **LR hòa baseline**, chưa có bằng chứng LR tốt hơn heuristic. Automatic labels dùng tín hiệu ID/title/author gần với model nên điểm automatic chưa chứng minh chất lượng trên nhãn độc lập; báo manual/automatic riêng. Test gồm 8 bài, nên cần ghi giới hạn khả năng khái quát.
- [ ] Đề xuất một hướng cải thiện gắn với lỗi thật, như xử lý metadata thiếu hoặc bổ sung tín hiệu khi các feature hòa. Đây là hướng tiếp theo, chưa có điểm đo. Nếu dùng ablation của Nguyên, kiểm cùng snapshot/split/metric và ghi riêng phạm vi thí nghiệm.

**Câu kết có thể dùng:** “Trên 428 mục test có nhãn từ 8 bài, Logistic Regression và baseline cùng đạt MRR@5 = 0,679907. Cả hai xếp đúng hạng nhất trên 291 mục MATCH.”

## 5. Điều kiện hoàn thành phần Khang

- [ ] Có đoạn model khoảng 80–120 từ, sơ đồ chấm điểm, bảng split và bảng validation; bảng đầy đủ để trong ghi chú nếu poster thiếu chỗ. Đây là gợi ý biên tập, không phải giới hạn từ của đề.
- [ ] Có bảng/biểu đồ test, công thức và chú thích NO_MATCH, một ca lỗi đã xác minh, kết luận và giới hạn khoảng 3 câu.
- [ ] Mỗi bảng/hình có caption, mẫu số, file nguồn/đường dẫn trong gói cuối, hash cần đối chiếu và cách tái tạo. Ghi rõ phần còn chờ kiểm.
- [ ] Chuẩn bị lời trình bày 1–2 phút; trả lời được vì sao chọn LR khi hòa, vì sao MRR dưới 1, labels khác predictions thế nào, vì sao split theo bài, sampling có làm thiếu candidate khi test không và vì sao quy mô 8 bài giới hạn khả năng khái quát.
- [ ] Tự rà số cùng Khánh/Nguyên, đưa phần đã chuẩn bị vào poster chung và kiểm bản A2 cuối. Hoàn thành khi số khớp artifacts, nội dung đọc được và Khang giải thích được kết quả.

Căn cứ: [đề M3](../../ARXIV_PROJECT_FULL.md#milestone-matching), [split và model của gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số) và [runner](../../scripts/run_m3_khang.py).
