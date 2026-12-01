# Khang — Model, thực nghiệm và phân tích kết quả cho poster

Cập nhật 01/12/2026 theo phiên Drive **`20261130T134615Z-08eb9902`**. Đọc [nguồn và số liệu dùng chung](README.md) trước khi làm. Các checkbox là nội dung cần chuẩn bị, chưa đánh dấu hoàn thành chỉ vì đã có artifact chạy.

**Bàn giao:** đoạn Methods/Model, bảng split, bảng so sánh validation, bảng hoặc biểu đồ test, một ca phân tích lỗi, kết luận và lời thuyết trình. Khang tự viết và kiểm phần model; phối hợp Nguyên về feature và Khánh về nhãn.

## 1. Giải thích model và cách tạo top 5

- [ ] Viết 2–3 câu định nghĩa bài toán supervised pair scoring để xếp hạng references. Một mẫu là cặp `(BibTeX entry, reference candidate)` trong **cùng publication**, có vector 7 feature của Nguyên. MATCH tạo một cặp dương và các cặp còn lại âm; NO_MATCH tạo toàn cặp âm. Không lấy candidate từ bài khác.
- [ ] Giải thích Logistic Regression học xác suất cặp khớp, dùng xác suất lớp dương làm điểm rồi xếp giảm dần trong mỗi entry. Model đã chọn là **`lr-1-plain`**, `C=1`, L2, `class_weight=None`, `solver=lbfgs`, `max_iter=500`, seed 42. Giải thích ngắn C điều khiển regularization; poster chỉ giữ tham số cần thiết, ghi chú nguồn giữ cấu hình đầy đủ.
- [ ] Chuẩn bị sơ đồ **entry–candidate → 7 feature → điểm LR → xếp hạng trong entry → cand_1…cand_5**. Khi bằng điểm, runner dùng thứ tự ID chuẩn hóa; ít hơn 5 candidate thì điền null. Phân biệt điểm, thứ hạng và ground truth.
- [ ] Giải thích baseline thực tế của runner: `2 × I(arxiv_id_signal = 1) + 0.7 × title_jaccard + 0.3 × author_jaccard`. Nêu ý nghĩa ưu tiên ID trùng và phối hợp title/author. Kiểm công thức với code/hash của phiên Drive trước khi trình bày chi tiết.

## 2. Trình bày split và dữ liệu train

- [ ] Dựng bảng split theo **publication**, mọi version của một bài cùng tập. Nhóm 4 người: valid/test mỗi tập 4 manual + 4 automatic, train dùng phần còn lại. Phân biệt số bài, entry có nhãn và số cặp train.

| Tập | Bài manual | Bài automatic | Entries có nhãn |
|---|---:|---:|---:|
| Train | 12 | 1.990 | 89.837 |
| Validation | 4 | 4 | 315 |
| Test | 4 | 4 | 248 |
| Tổng | 20 | 1.998 | 90.400 |

Valid/test lấy từ manifest model; train entries = 90.400 − 315 − 248. Đối chiếu ID từng bài với selection khóa đúng hash ở [README](README.md), không lấy selection draft chỉ vì cùng tên folder.

- [ ] Mô tả sampling **chỉ ở train**: giữ mọi positive, tối đa 4 negative có baseline cao nhất và tối đa 4 negative ngẫu nhiên còn lại/entry. `validation.json` trên Drive ghi **586.256 cặp train, 35.071 positive, 75.857 train queries**. Kiểm ý nghĩa query có candidate trước khi dùng số này; không gọi đó là tổng 89.837 entry có nhãn. Khi đánh giá phải xếp trên toàn candidate pool của entry.
- [ ] Ghi rõ feature được tính từ metadata, nhãn dùng làm target và để chấm điểm; ground truth không được dùng để sắp hạng hay tạo feature. Kiểm cách giữ entry không có candidate trong mẫu số và cách loại PENDING/chưa nhãn.

## 3. So sánh cấu hình và giải thích chọn model

- [ ] Làm bảng validation đầy đủ **baseline + 10 cấu hình học** trong ghi chú: LR (C=1 plain, C=1 balanced, C=10 plain), XGBoost (depth 3/5), LambdaMART (depth 3/5), Extra Trees (leaf 4/16), HistGradientBoosting. Poster có thể gộp theo họ model, ghi số cấu hình và đánh dấu LR được chọn.
- [ ] Bảng có tên/cấu hình, MRR@5 manual, automatic, tổng. Cả 11 cấu hình đạt **140/315 = 0,444444**; manual **43/80 = 0,537500**, automatic **97/235 = 0,412766**. Fit trên train và chọn trên validation. Khi hòa, rule ưu tiên estimator đã fit rồi cấu hình đầu tiên theo thứ tự định sẵn: LR C=1 plain. Giải thích đây là phá hòa, không phải LR có điểm cao hơn các model khác.
- [ ] Đọc `model/frozen.json` trên Drive, ghi thời điểm khóa, cấu hình, feature order, dependency và hash của đúng phiên. `run_manifest.json` ghi **`historical_replay=true`**, scope **Historical real-corpus replay**: mô tả là chạy lại trên split đã từng được đánh giá. Không mô tả đây là test mới chưa từng xem. Thí nghiệm mới phải có phạm vi riêng, không dùng test để tune.

## Kết quả chính trên test

Nguồn: `model/run_manifest.json` trong [folder model của phiên Drive](https://drive.google.com/drive/folders/1clUBrljynXifJPGDYdOe-ukiG1mhD-J4). Hai ranker có cùng điểm:

| Test | Bài | Entries Q | Tổng reciprocal rank | Baseline MRR@5 | LR MRR@5 |
|---|---:|---:|---:|---:|---:|
| Manual | 4 | 80 | 43 | 0,537500 | 0,537500 |
| Automatic | 4 | 168 | 102 | 0,607143 | 0,607143 |
| Tổng | 8 | 248 | 145 | **0,584677** | **0,584677** |

- [ ] Chuẩn bị bảng trên hoặc biểu đồ baseline/LR cho ba phạm vi, có Q và nguồn trong caption. Không suy ra thắng/hòa từng bài từ điểm gộp; muốn báo theo bài phải tính bảng từng bài.
- [ ] Viết `MRR@5 = sum(RR@5)/Q`: RR=1/rank khi đáp án trong top 5, còn lại 0. Q gồm **mọi entry test có nhãn hợp lệ**, kể cả NO_MATCH; PENDING/chưa nhãn bị loại. NO_MATCH góp 0 theo cách tính pipeline, không coi một dự đoán bỏ trống là 1 điểm.
- [ ] Giải thích vì sao **360 dòng predictions test** nhưng chỉ **248 entry được chấm**: predictions xuất mọi BibTeX entry của các bài đã chọn, metric chỉ dùng entry có nhãn. Toàn bảng có 91.073 dòng (train 90.171, valid 542, test 360). Không lấy số dòng Parquet làm Q.

## 4. Phân tích lỗi, ý nghĩa và giới hạn

- [ ] Đối chiếu labels đúng hash với predictions để đếm MATCH, NO_MATCH, MATCH hạng 1/2–5/ngoài top 5. Labels cùng hash và bàn giao local ghi test **146 MATCH + 102 NO_MATCH**, 145 MATCH hạng 1, một MATCH ngoài top 5. Xác nhận lại bằng predictions Drive trước khi đưa phân rã này lên poster.
- [ ] Nếu phân rã được xác nhận, giải thích trần MATCH **146/248 = 0,588710** và điểm trên MATCH riêng **145/146 = 0,993151**. Điểm chính vẫn **145/248**. Không ghi đạt 100%, gọi MRR là accuracy hay gọi match-only là điểm toàn test.
- [ ] Kiểm lại ca lỗi từ bàn giao local: bài `2606.18172`, citation key `Büyükçolaka`, đáp án `2512.12231`, hạng 11/11; các cặp có cùng vector bảy feature, thiếu title. Truy raw/clean, feature, top 5, ground truth và tie-break của đúng snapshot Drive. Nếu xác nhận, làm bảng nhỏ và 2 câu giải thích việc thiếu tín hiệu phân biệt khiến thứ tự phụ thuộc ID. Không sửa nhãn/feature rồi gộp điểm mới vào phiên này.
- [ ] Viết kết luận **LR hòa baseline**, chưa có bằng chứng LR tốt hơn heuristic. Automatic labels dùng tín hiệu ID/title/author gần với model nên điểm automatic chưa chứng minh chất lượng trên nhãn độc lập; báo manual/automatic riêng. Test chỉ 8 bài và là historical replay, nên cần ghi giới hạn khả năng khái quát.
- [ ] Đề xuất một hướng cải thiện gắn với lỗi thật, như xử lý metadata thiếu hoặc bổ sung tín hiệu khi các feature hòa. Đây là hướng tiếp theo, chưa có điểm đo. Nếu dùng ablation của Nguyên, kiểm cùng snapshot/split/metric và ghi riêng phạm vi thí nghiệm.

**Câu kết có thể dùng:** “Trên 248 entry test có nhãn thuộc 8 publication của phiên chạy lại, Logistic Regression và baseline cùng đạt MRR@5 = 0,584677. Kết quả chưa cho thấy lợi thế xếp hạng của mô hình học so với baseline.”

## 5. Điều kiện hoàn thành phần Khang

- [ ] Có đoạn model khoảng 80–120 từ, sơ đồ chấm điểm, bảng split và bảng validation; bảng đầy đủ để trong ghi chú nếu poster thiếu chỗ. Đây là gợi ý biên tập, không phải giới hạn từ của đề.
- [ ] Có bảng/biểu đồ test, công thức và chú thích NO_MATCH, một ca lỗi đã xác minh, kết luận và giới hạn khoảng 3 câu.
- [ ] Mỗi bảng/hình có caption, mẫu số, file nguồn/đường dẫn trong phiên Drive, hash cần đối chiếu và cách tái tạo. Ghi rõ phần còn chờ kiểm.
- [ ] Chuẩn bị lời trình bày 1–2 phút; trả lời được vì sao chọn LR khi hòa, vì sao MRR dưới 1, labels khác predictions thế nào, vì sao split theo bài, sampling có làm thiếu candidate khi test không và historical replay nghĩa là gì.
- [ ] Tự rà số cùng Khánh/Nguyên, đưa phần đã chuẩn bị vào poster chung và kiểm bản A2 cuối. Hoàn thành khi số khớp artifacts, nội dung đọc được và Khang giải thích được kết quả.

Căn cứ: [đề M3](../../ARXIV_PROJECT_FULL.md#milestone-matching), nhất là Data Modeling, Model Evaluation và Poster and Poster Session; [bàn giao local tham khảo](../../data-M3/handoff/khang-model/README.md), [runner](../../scripts/run_m3_khang.py). Model/predictions local khác hash Drive, chỉ dùng làm nguồn hỗ trợ có đối chiếu.
