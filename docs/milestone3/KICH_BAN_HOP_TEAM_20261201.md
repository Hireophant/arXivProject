# Kịch bản họp team ngày 01/12/2026

## 1. Mở đầu trong 60 giây

> Nguyên đã duyệt gói M1–M3 trạng thái READY làm bản nộp local. Gói có sáu bảng đã qua verifier. M1 cải thiện độ phủ candidate pool bằng DOI arXiv, thêm 2.165 tham chiếu có ngày nộp đã xác minh. M2 đưa vào 293 chỉnh sửa BibTeX có bằng chứng từ source và giữ đủ citation key. M3 cải thiện nhãn và cách đánh giá, giữ 7 feature vì model vẫn hòa baseline trên test.
>
> Poster tập trung vào kết quả xếp hạng M3. Cả baseline và Logistic Regression xếp đúng hạng 1 ở 291/291 mục có đáp án. Khi tính toàn bộ 428 nhãn test, cả hai đạt MRR@5 0,679907. Team dừng tối ưu tốc độ M1 cho đợt này.

[Handoff và quyết định duyệt](../../output/m3_submission_rebuild_20261130/HANDOFF.md) · [Manifest gói READY](../../output/m3_submission_rebuild_20261130/submission/staged_release/staging_manifest.json)

## 2. Đối thủ làm tốt điều gì và team đã áp dụng ra sao

| Đối thủ                | Điểm đáng học                                                                                                                                             | Team mình đã áp dụng hoặc thử                                                                                                                                                                       |
| ------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ahtuan171`             | Tổng hợp M1 theo bài, version và trạng thái. Có 16 feature, gồm liên kết M2 → M3.                                                                   | Học cách kiểm kê phạm vi và xác định tín hiệu M2 có phân biệt được từng ứng viên hay không. Đã thử tín hiệu so câu trích dẫn với từng ứng viên.                           |
| `hcmus-arxiv-reference` | Mã lỗi theo version và mẫu kiểm heading cố định để so parser trước–sau. Có 4 tín hiệu M3 gốc và các biến thể.                             | Dùng trước–sau trên cùng input, giữ đơn vị đếm rõ, kiểm cả output đã pass. Điểm M3 công bố có mẫu số riêng và artifact đúng lượt test chưa được đối chiếu đầy đủ. |
| `VincesPowder`          | 31 feature mặc định, phân tầng manual test theo độ khó, feature điểm tương đối giữa ứng viên.                                                 | Tạo lát cắt ca khó riêng và thử các tín hiệu tương đối trên cùng pool và split. Chưa thấy kết quả đã lưu đủ để định lượng lợi ích ở phía họ.                          |
| Nhóm 8 `kjwce`         | 43 feature trong lượt thử cũ, ML vẫn hòa heuristic trên validation. Có audit `NO_MATCH` để tách thiếu ứng viên khỏi lỗi ranking.             | Áp dụng truy vết ID vắng pool, kiểm lại MRR theo hai mẫu số, rà quota manual và tách chiến thắng của model khỏi việc cải thiện nguồn dữ liệu.                                         |
| `thinhelzan842`         | Có ca lỗi M2 cụ thể về `input`, `import`, wrapper root và `comment`. Liệt kê 25 feature, có ý tưởng dùng text gốc và câu chứa citation. | Kiểm các ca parser trên nền code team. Đã thử riêng text `bibitem` gốc và ngữ cảnh citation. Bảng điểm M3 phía họ còn `TBD` trong ref đã review.                                   |

**Điểm cần nói:** Khác số feature, corpus, quota hoặc mẫu số sẽ làm điểm giữa các nhóm khó so trực tiếp. Nhóm 8 là ví dụ rõ rằng nhiều feature vẫn có thể hòa baseline. Tiêu chí M3 công khai còn xét đúng pipeline, phân tích, schema, khả năng tái lập và phần trình bày. [Bản phân tích 5 đối thủ](../../COMPETITOR_ANALYSIS_ALL_5.md) · [Đề M3](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/matching/#grading-criteria)

## 3. M1 · Candidate pool đã cải thiện, tăng tốc đang được kiểm chứng

### Dữ liệu đã đưa vào bản nộp

- DOI fallback nhận DOI dạng `10.48550/arXiv.<id>` khi thiếu ID arXiv trực tiếp, kiểm ID và lưu nguồn định danh. Ví dụ, DOI của *UniDB++* dẫn tới `2505.21528` dù Semantic Scholar thiếu trường `externalIds.ArXiv`.
- Dùng lại dữ liệu crawl đã lưu và xác minh ngày nộp. Snapshot được duyệt có **368.418 dòng references**, thêm **2.165** dòng có ngày nộp đã xác minh và **0** dòng bị loại so với mốc trước. Cả 12 shard references khớp hash snapshot DOI. Đây là cải thiện độ phủ ứng viên có bằng chứng. [Biên nhận rebuild DOI](../../output/m3_submission_rebuild_20261130/submission/m1_doi_rebuild_receipt.json)

### Thử nghiệm tốc độ đã lưu để tham khảo

| Thay đổi                                                                  | Mẫu và đối chứng                                                                       | Kết quả                                                                                                                                                                                                       | Quyết định                                                                                                   |
| --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Cache kết quả phân giải kiểu `TypedDict` của manifest               | 32 bài từ pack Danh/acc02, 3 lượt mỗi bản, offline                                    | Lượt đầu **7,14 → 4,79 s** (−32,9%). Resume **8,18 → 5,04 s** (−38,4%). Đầu ra từng bài, ngày đã xác minh và ca retry khớp.                                                       | Giữ trên nhánh tối ưu. Vẫn chạy đủ validation, fsync và thay file nguyên tử.                        |
| `OVERLAP_S2` lấy trang references trong lúc tải source của cùng bài | 3 bài, 6 phiên bản, 3 lượt mỗi cấu hình, độ trễ mô phỏng                       | Lượt đầu **4,17 → 2,92 s** (−30,1%). Resume **0,87 → 0,85 s**, trong độ dao động. Đầu ra và 56 ngày đã xác minh khớp.                                                            | Giữ chế độ thử nghiệm. Một worker S2, tra ngày và ghi manifest trên luồng chính.                    |
| `OVERLAP_S2` trên Colab CPU và Drive thật                              | Cùng 40 bài dải Danh, 56 phiên bản, một lượt tuần tự và một lượt chạy chồng | Tổng **948,43 → 380,57 s** (15:48 → 6:21). Chuẩn bị index **347,81 → 5,28 s** do lượt sau dùng lại index. Sau khi trừ khoản này **600,62 → 375,28 s** (10:01 → 6:15, −37,5%). | Pilot nhanh hơn. Cần xử lý ca 429 và lặp lại với cùng trạng thái index trước khi bật mặc định. |

Ở Colab, cả **363 file source và metadata** khớp SHA-256, trạng thái tải khớp cả 56 phiên bản. References khớp ở **39/40 bài**. Bài `2606.15752` bị S2 trả 429 cả 3 lần ở lượt bật, thiếu **63 dòng references** so với lượt tắt. Hai bài `partial` xuất hiện ở cả hai lượt. Thời gian tải source riêng cũng dao động, nên mức giảm 37,5% là chênh lệch quan sát của cả cặp sau khi trừ index. Để so đủ dữ liệu, cần retry riêng bài 429, xác minh references và cộng thời gian retry vào lượt bật. Phần replay đã qua 47 test liên quan đến DOI, tra ngày, retry và tiến độ account.

**So với đối thủ.** Mốc Colab lịch sử của team là **263,24 giờ cộng dồn qua 107 phiên** và **82,35 giờ hoạt động ước tính sau khi gộp phần chạy trùng**. VincesPowder báo khoảng 20,3 giờ qua bốn lượt nối tiếp. Các nhóm khác trải từ ít nhất 38,8 giờ (Group8, thiếu log) đến khoảng 94,6 giờ (ahtuan171), với thinhelzan842 khoảng 52,7 giờ và hcmus-arxiv-reference khoảng 56,6 giờ. Phạm vi xử lý và cách tính thời gian khác nhau. Pilot 40 bài chưa đủ để dự báo 20.000 bài hay tuyên bố bắt kịp đối thủ.

[Báo cáo 12 account](BENCHMARK_M1_M2_12_ACCOUNTS.md) · [Benchmark cache manifest](../../output/m1_speed_benchmark/README.md) · [Replay chạy chồng S2](../../output/m1_s2_overlap/README.md)

## 4. M2 · Sửa metadata có bằng chứng, giữ cấu trúc và citation key

- **Đã sửa gì:** Nhận diện thêm URL/ID arXiv trong BibTeX, gồm dạng `Arxiv. <id>`, `abs/<id>` kiểu CoRR và `arxiv. org` bị xuống dòng. Sửa phân tách tác giả, tiêu đề và venue ở các ca đã truy từ TeX gốc. Đối chứng sớm trên Danh/acc02 ghi **29 URL bổ sung trên 18 bài**, giữ đủ URL cũ và **1.440 EXPORT_READY**. Đây là một phép thử riêng trên một account.
- **Kiểm lại đủ 12 account:** Replay dùng cùng source và recovery giữa mốc `16d4c62` và `7532255`. So toàn bộ đầu ra parser hiện tại với bản nộp lịch sử, `EXPORT_READY` từ **18.902 xuống 18.899**, **147 key thêm và 529 key mất**. Diff này tích lũy cả các thay đổi parser trước bản vá mới. Đối chứng cùng recovery giữa trước và sau bản vá giữ **18.899 EXPORT_READY** ở cả hai lượt, với **1 key thêm và 2 key mất**.
- **Gói đã duyệt dùng overlay có kiểm chứng:** Chọn **293 dòng BibTeX trên 201 bài**, gồm **291 URL** từng trống và **2 ca sửa tác giả/tiêu đề/venue**. Giữ toàn bộ citation key lịch sử. Trong phép đối chiếu phạm vi overlay, `papers`, `references`, `elements`, `hierarchy` giữ nguyên theo hash so với đầu vào overlay. References của gói đã được cập nhật riêng ở M1.
- **Tác động thấy được:** Trên Parquet đã xuất, `CaNeGui09` và `NZHFB25` ở bài `2602.03378` đều xếp đúng đích hạng 1. Trong handoff DOI trước đó, `CaNeGui09` nằm ngoài top 5 và `NZHFB25` đã hạng 1. Hai ca này thuộc train. Kết luận M2 là metadata đầy đủ và đúng hơn ở các dòng đã kiểm, chưa có số liệu để tuyên bố tăng tốc M2.

[So sánh theo 12 account và hai ca cụ thể](../../output/m3_submission_rebuild_20261130/HANDOFF.md#m2-comparisons) · [Ledger 293 dòng đã sửa](../../output/m3_submission_rebuild_20261130/submission/accepted_m2_edits.jsonl) · [Kiểm phạm vi overlay](../../output/m3_submission_rebuild_20261130/submission/overlay_scope_verification.json)

## 5. M3 · Split mới, cách chọn model và kết quả theo mẫu số

### 5.1. Chọn và khóa split theo bài

Từ corpus 20.000 bài, M3 chọn **2.018 bài** gồm **20 bài manual và 1.998 bài auto**. Split mới dùng cho bộ DOI/manual v2, sau đó được khóa và giữ nguyên khi dựng gói cuối. Mỗi bài cùng toàn bộ nhãn của bài chỉ thuộc một tập. Validation và test đều có **4 bài manual + 4 bài auto**. Các bài này dành riêng cho chọn model hoặc chấm cuối, còn phần lớn dữ liệu nằm ở train.

| Tập       |           Bài manual + auto |               Nhãn manual + auto |                MATCH / tổng nhãn | NO_MATCH |
| ---------- | ---------------------------: | --------------------------------: | ---------------------------------: | -------: |
| Train      | 12 + 1.990 = **2.002** |   826 + 89.597 = **90.423** | 35.703 / 90.423 (**39,48%**) |   54.720 |
| Validation |          4 + 4 = **8** |         213 + 235 = **448** |       258 / 448 (**57,59%**) |      190 |
| Test       |          4 + 4 = **8** |         260 + 168 = **428** |       291 / 428 (**67,99%**) |      137 |
| Tổng      | 20 + 1.998 = **2.018** | 1.299 + 90.000 = **91.299** | 36.252 / 91.299 (**39,71%**) |   55.047 |

Manual v2 có **858/1.299 MATCH (66,05%)**. Cả **20/20 bài** đạt quota ít nhất 20 cặp khớp đúng, thấp nhất 26. Sáu mục do Nguyên review được ghi đúng provenance. Trong tập auto, một nhãn train đổi từ `NO_MATCH` sang `MATCH` sau khi xác minh URL từ source. [Manifest split](../../output/m3_submission_rebuild_20261130/submission/locked_selection/selection_manifest.json) · [Danh sách bài theo tập](../../output/m3_submission_rebuild_20261130/submission/locked_selection/publications.csv) · [Tổng hợp nhãn](../../output/m3_submission_rebuild_20261130/submission/labels/summary.json)

### 5.2. Huấn luyện trên train, chọn trên validation

1. Giữ cùng candidate pool và **7 feature** cho các cấu hình học máy. Các feature mô tả tương đồng tiêu đề và tác giả, tín hiệu arXiv ID, thiếu tiêu đề/tác giả, trigram tiêu đề và độ phủ tác giả.
2. Tập train tạo **591.800 cặp nhãn–ứng viên** từ **76.443 mục có cặp được lấy mẫu**. Giữ toàn bộ **35.703 cặp dương**, lấy tối đa 4 ứng viên âm đầu bảng baseline và tối đa 4 ứng viên âm ngẫu nhiên còn lại cho mỗi mục. Đây là số cặp để fit, còn 90.423 là tổng số nhãn ở train.
3. So heuristic baseline với **10 cấu hình đã fit** trên cùng **448 nhãn validation**. Tất cả hòa **258/448 = 0,575893**, gồm manual **161/213 = 0,755869** và auto **97/235 = 0,412766**.

| Họ model                   | Cấu hình đã thử                               | MRR@5 validation của từng cấu hình |
| --------------------------- | -------------------------------------------------- | -------------------------------------: |
| Heuristic                   | Baseline theo ID, tiêu đề và tác giả         |                     258/448 = 0,575893 |
| Logistic Regression         | `lr-1-plain`, `lr-1-balanced`, `lr-10-plain` |                     258/448 = 0,575893 |
| XGBoost classifier          | `xgb-d3`, `xgb-d5`                             |                     258/448 = 0,575893 |
| LambdaMART                  | `lambdamart-d3`, `lambdamart-d5`               |                     258/448 = 0,575893 |
| Extra Trees                 | `extra-trees-leaf4`, `extra-trees-leaf16`      |                     258/448 = 0,575893 |
| Histogram Gradient Boosting | `hist-gradient`                                  |                     258/448 = 0,575893 |

Quy tắc phá hòa đã định trước ưu tiên model đã fit, rồi lấy cấu hình đứng đầu theo thứ tự khai báo. Vì vậy chọn **`lr-1-plain` (C=1)**, khóa model và hash đầu vào trước khi mở test. Trên test cuối chỉ so **baseline với model đã khóa**. [Kết quả 11 cấu hình trên validation](../../output/m3_submission_rebuild_20261130/submission/model_run/validation.json) · [Biên nhận khóa model](../../output/m3_submission_rebuild_20261130/submission/model_run/frozen.json)

### 5.3. Test cuối có bao nhiêu mục đúng và điểm tính thế nào?

MRR@5 lấy trung bình điểm nghịch đảo thứ hạng. Đúng hạng 1 được 1 điểm, hạng 2 được 1/2, ngoài top 5 được 0. Theo phép chấm của bộ này, `NO_MATCH` đóng góp 0 khi tính trên toàn bộ nhãn. Cả hai ranker đều đưa đúng ứng viên lên hạng 1 ở **291/291 mục MATCH**, nên tổng điểm là 291 trong cả hai cách tính.

| Phạm vi test                  |         MATCH |      NO_MATCH |               Baseline MRR@5 |          LR đã khóa MRR@5 |
| ------------------------------ | ------------: | ------------: | ---------------------------: | ---------------------------: |
| Manual, toàn bộ 4 bài       |           189 |            71 | 189/260 = **0,726923** | 189/260 = **0,726923** |
| Auto, toàn bộ 4 bài         |           102 |            66 | 102/168 = **0,607143** | 102/168 = **0,607143** |
| Toàn bộ 8 bài               | **291** | **137** | 291/428 = **0,679907** | 291/428 = **0,679907** |
| Chỉ các mục có nhãn MATCH | **291** |            — | 291/291 = **1,000000** | 291/291 = **1,000000** |

Theo từng bài, LR **thắng 0, hòa 8, thua 0**. Hai ca metadata M2 được sửa ở bài `2602.03378` thuộc train. Dùng chúng để minh họa metadata tốt hơn giúp tìm đúng đích. [Bảng held-out theo nhóm và từng bài](../../output/m3_submission_rebuild_20261130/submission/model_run/heldout_comparison.json)

### 5.4. So với bản cũ và quyết định giữ 7 feature

| Lượt đánh giá                    |           Nhãn test |    MRR@5 toàn bộ |   MRR@5 chỉ MATCH |
| ------------------------------------- | -------------------: | -----------------: | -----------------: |
| Replay lịch sử                      | 248 nhãn, 146 MATCH | 145/248 = 0,584677 | 145/146 = 0,993151 |
| Gói READY, Logistic Regression       | 428 nhãn, 291 MATCH | 291/428 = 0,679907 | 291/291 = 1,000000 |
| Gói READY, baseline trên cùng test | 428 nhãn, 291 MATCH | 291/428 = 0,679907 | 291/291 = 1,000000 |

Hai bộ test có thành phần và mẫu số khác nhau. Dùng hai dòng gói READY để kết luận về model. Trên split mới, cả hai ranker đã đạt trần của phép chấm trên các mục MATCH. Các thử nghiệm thêm ngữ cảnh câu trích dẫn, điểm tương đối giữa ứng viên và tín hiệu BibTeX gốc chưa cho thấy lợi ích ổn định để đổi bộ 7 feature.

> M3 cải thiện ở nhãn đã kiểm, cách khóa split và quy trình đánh giá. Với cùng 428 nhãn test, Logistic Regression và baseline hòa. Muốn phân biệt ranker ở lượt sau, cần tập khó đã xác minh, có cả MATCH lẫn NO_MATCH và giữ test riêng từ đầu.

[Handoff M3](../../output/m3_submission_rebuild_20261130/HANDOFF.md#seven-feature-ranking) · [Ablation](../../output/m3_manual_quota_review_20261130/feature_decision_v1/feature_ablation.json)

## 6. Câu hỏi hay gặp

| Câu hỏi                                          | Câu trả lời ngắn                                                                                                                                                                                                   |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Team có thực sự cải tiến gì?                 | Có. M1 thêm 2.165 tham chiếu đã xác minh. M2 sửa 293 dòng BibTeX có bằng chứng. M3 cải thiện dữ liệu và quy trình đánh giá. M1 còn có kết quả giảm chi phí local và pilot Colab nhanh hơn. |
| M1 chạy 20.000 bài mất bao lâu?                | Dùng lịch sử Colab để dự trù và ghi rõ cách tính. Cặp pilot chưa đủ để chốt dự báo vì index ở hai trạng thái, mạng dao động và lượt bật còn một ca 429.                               |
| Parser mới có thay toàn bộ đầu ra M2 không? | Bản nộp dùng overlay 293 dòng đã kiểm source. Replay đầy đủ được giữ để đối chứng và phát hiện rủi ro mất key.                                                                                |
| M3 có đạt 1,0 không?                           | Có trên **291/291 nhãn MATCH** cho cả baseline và model. Trên toàn bộ **428** nhãn test, cả hai đạt **0,679907**.                                                                        |

## 7. Chốt trong cuộc họp

1. **Bản nộp local đã duyệt.** Giữ snapshot READY, chưa publish. Verifier đã kiểm đủ sáu bảng. Log review độc lập xác nhận 60 hash shard nguồn, 293 chỉnh sửa BibTeX và MRR@5 của hai ranker. [Log review](../../output/m3_submission_rebuild_20261130/submission/independent_review.log)
2. **Dừng tối ưu tốc độ M1 cho đợt này.** Giữ kết quả thử trên nhánh riêng. Poster trình bày chất lượng xếp hạng M3 và nhắc M1/M2 khi giải thích dữ liệu đầu vào.
3. **M2 và M3 chốt cho đợt này.** Nếu đánh giá M3 tiếp, dùng tập khó có cả MATCH lẫn NO_MATCH, khóa theo bài và giữ test ngoài quá trình chọn feature/model.

> Tụi mình có cải thiện dữ liệu M1 và M2 đo được, gói nộp đã duyệt, và bằng chứng để giữ thiết kế xếp hạng M3. Poster dùng số liệu gói READY và hai mẫu số test đã kiểm.
