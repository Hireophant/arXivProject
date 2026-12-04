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

## Nội dung và ghi chú thuyết trình

Phần trình bày ngắn nằm trong poster A2 (`poster-a2.html` trong thư mục lưu ngoài repo). Các bảng và lời thoại dưới đây dùng kết quả gói `m3_submission_rebuild_20261130`, với snapshot và selection hash đầy đủ ở [README](README.md).

### Model và split

Mỗi mẫu là một cặp gồm mục BibTeX và một ứng viên trích dẫn trong cùng bài, biểu diễn bằng bảy đặc trưng metadata. Với mục MATCH, ứng viên đúng là cặp dương và các ứng viên còn lại là cặp âm. Với NO_MATCH, toàn bộ cặp là âm. Logistic Regression học xác suất khớp của từng cặp. Khi dự đoán, mô hình sắp xếp toàn bộ ứng viên của từng mục theo xác suất giảm dần, phá hòa bằng arXiv ID đã chuẩn hóa và giữ tối đa năm ứng viên. Nếu thiếu ứng viên, các cột top 5 còn trống nhận `null`. Ground truth là đáp án dùng để tạo target huấn luyện và chấm điểm.

```mermaid
flowchart LR
    A["BibTeX và ứng viên cùng bài"] --> B["7 đặc trưng metadata"]
    B --> C["LR tính xác suất khớp"]
    C --> D["Xếp hạng theo mục BibTeX"]
    D --> E["cand_1 … cand_5"]
```

**Sơ đồ chấm điểm một mục BibTeX.** Runner tính đặc trưng cho toàn bộ ứng viên trong cùng bài khi xếp hạng. Các bảng dự đoán gán ground truth sau khi đã xếp thứ tự. [Runner](../../scripts/run_m3_khang.py) · [Đặc trưng đầu vào](Nguyen-task.md).

- **Baseline** dùng `2 × I(arxiv_id_signal = 1) + 0,7 × title_jaccard + 0,3 × author_jaccard`. Điểm cộng 2 ưu tiên ứng viên trùng arXiv ID. Tiêu đề và tác giả giúp phân biệt khi tín hiệu ID giống nhau. [Runner](../../scripts/run_m3_khang.py).
- **Logistic Regression** dùng `lr-1-plain`, `C=1`, L2, `class_weight=None`, `solver=lbfgs`, `max_iter=500` và seed 42. Trong cấu hình này, `C` là nghịch đảo độ mạnh regularization. [Runner](../../scripts/run_m3_khang.py) · [Quy tắc chọn và khóa model](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#52-huấn-luyện-trên-train-chọn-trên-validation).
- **Split và sampling** dùng số bài và số mục ở bảng mục 2. Đơn vị chia là bài, gồm mọi version của bài, để giữ các mục cùng publication trong cùng tập. Sampler chỉ dùng cho tập train. Nó giữ toàn bộ 35.703 cặp dương, tối đa 4 cặp âm có điểm baseline cao nhất và tối đa 4 cặp âm ngẫu nhiên còn lại mỗi mục. Có 591.800 cặp từ 76.443 mục có cặp được lấy mẫu. Mục có nhãn hợp lệ dù pool rỗng vẫn giữ trong mẫu số khi chấm. [Số liệu gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số) · [Evaluator](../../src/matching/evaluation.py).

### Kết quả validation

| Cấu hình | Manual Q=213 | Automatic Q=235 | Tổng Q=448 |
|---|---:|---:|---:|
| Baseline theo ID, tiêu đề và tác giả | 0,755869 | 0,412766 | 0,575893 |
| **`lr-1-plain` (được chọn)** | 0,755869 | 0,412766 | 0,575893 |
| `lr-1-balanced` | 0,755869 | 0,412766 | 0,575893 |
| `lr-10-plain` | 0,755869 | 0,412766 | 0,575893 |
| `xgb-d3` | 0,755869 | 0,412766 | 0,575893 |
| `xgb-d5` | 0,755869 | 0,412766 | 0,575893 |
| `lambdamart-d3` | 0,755869 | 0,412766 | 0,575893 |
| `lambdamart-d5` | 0,755869 | 0,412766 | 0,575893 |
| `extra-trees-leaf4` | 0,755869 | 0,412766 | 0,575893 |
| `extra-trees-leaf16` | 0,755869 | 0,412766 | 0,575893 |
| `hist-gradient` | 0,755869 | 0,412766 | 0,575893 |

**MRR@5 trên 448 mục từ 8 bài validation.** Tổng điểm nghịch đảo lần lượt là 161, 97 và 258 cho manual, automatic và toàn bộ. Khi bằng điểm, runner ưu tiên cấu hình đã fit rồi lấy cấu hình đầu tiên theo thứ tự khai báo. Cấu hình được khóa trước khi chấm test. Nguồn gốc là `model_run/validation.json` và `model_run/frozen.json` trong thư mục `submission/`. [Đối chiếu kết quả validation](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#52-huấn-luyện-trên-train-chọn-trên-validation).

### Chấm test và phân tích lỗi

**MRR@5 trên 428 mục từ 8 bài test.** Baseline và LR cùng đạt 189/260 = 0,726923 trên manual, 102/168 = 0,607143 trên automatic và 291/428 = 0,679907 trên toàn bộ. Mỗi MATCH được cả hai ranker xếp đúng hạng 1, nên trên 291 mục MATCH điểm đạt 1,000000. Trong cách chấm này, 137 mục NO_MATCH đóng góp 0 và vẫn nằm trong mẫu số. PENDING và mục chưa nhãn nằm ngoài mẫu số. Gói nộp có 91.299 dòng predictions, gồm 428 dòng test. [Bảng và mẫu số test](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#53-test-cuối-có-bao-nhiêu-mục-đúng-và-điểm-tính-thế-nào).

**Ca khó trong replay lịch sử.** Với bài `2606.18172`, mục `Büyükçolaka` có đáp án `2512.12231` đứng thứ 11 trong 11 ứng viên. Cả 11 vector đặc trưng trùng nhau khi mục BibTeX thiếu tiêu đề và các tín hiệu tương đồng bằng 0, nên thứ tự arXiv ID quyết định hạng. Một thử nghiệm trên đúng corpus lịch sử cho thấy khôi phục URL arXiv đưa đáp án lên hạng 1. Bài này nằm ngoài cả ba tập của gói cuối. Hướng thử tiếp là kiểm tra khả năng khôi phục metadata trên một tập ca khó đã xác minh và khóa theo bài. [Audit ca lỗi](../milestone3/AUDIT_M3_QA_AND_POOL.md#4-phân-tích-ca-lỗi-test-duy-nhất-260618172--büyükçolaka-hạng-1111) · [Thử nghiệm khôi phục URL](../milestone3/BAO_CAO_BAN_GIAO_M1_M3.md) · [Phạm vi ca lịch sử](Nguyen-task.md).

Khi có gói gốc, đối chiếu snapshot và selection hash trong `locked_selection/selection_manifest.json` và `model_run/run_manifest.json`, rồi nhóm `locked_selection/publications.csv` theo tập và nguồn nhãn để kiểm bảng split. Đọc `model_run/validation.json` để dựng lại bảng validation, kiểm model được chọn trong `model_run/frozen.json` và lấy tổng RR cùng Q từ `model_run/heldout_comparison.json` để dựng bảng test. Với kết quả LR, có thể tái tính bằng `evaluate_mrr` trên predictions và nhãn test của đúng selection. Bản điền này đã đối chiếu báo cáo gói cuối và runner trong repo. Các artifact gốc của gói rebuild chưa có trong checkout để kiểm trực tiếp. [Đường dẫn và hash](README.md) · [Cách chấm điểm](../../src/matching/evaluation.py).

### Lời trình bày khoảng 1–2 phút

> Mỗi mục BibTeX được so với các ứng viên trong cùng bài bằng bảy đặc trưng metadata. Logistic Regression cho xác suất khớp để xếp hạng và giữ lại năm ứng viên đầu. Nhóm chia theo bài để các mục và version của một bài luôn ở cùng tập. Tập train có 2.002 bài, còn validation và test mỗi tập có bốn bài gán tay và bốn bài gán tự động. Sampling giảm số cặp âm lúc huấn luyện. Lúc chấm, cả hai ranker đều dùng toàn bộ ứng viên của từng mục.
>
> Baseline và mười cấu hình đã fit cùng đạt 0,5759 trên validation. Theo quy tắc phá hòa, nhóm khóa Logistic Regression với C bằng 1 trước khi chấm test. Cả hai ranker cùng đạt 0,6799 trên 428 mục test. Chúng đưa đúng đáp án lên đầu ở cả 291 mục MATCH. 137 mục NO_MATCH vẫn nằm trong mẫu số và đóng góp 0, nên nếu chỉ xét MATCH thì điểm là 1,0.
>
> Với tám bài test và nhãn tự động dùng các tín hiệu gần với các đặc trưng xếp hạng, kết quả này chưa cho thấy lợi thế của Logistic Regression. Trong lượt thử cũ, có một mục thiếu tiêu đề khiến 11 ứng viên hòa điểm và đáp án rơi xuống hạng 11. Khôi phục URL đã đưa đáp án lên đầu trong thử nghiệm riêng trên dữ liệu cũ. Ca đó gợi ý nên đánh giá thêm trên một tập ca khó đã xác minh.
