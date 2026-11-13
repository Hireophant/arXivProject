# Milestone 3 — Kế hoạch triển khai và phân công 4 người

> **Dành cho người dùng AI:** đọc phần của mình, [hợp đồng dữ liệu](HOP_DONG_DU_LIEU_M3.md) và mục 3 trước khi code. Khi triển khai theo task, có thể dùng skill `superpowers:executing-plans`; không tự giao AI làm luôn phần của người khác. Các ô dưới đây theo dõi việc triển khai tương lai, chưa phải việc đã hoàn thành.

**Mục tiêu:** hoàn thiện pipeline matching M3 từ dữ liệu M1–M2 thật đến nhãn, features, model, MRR@5, sáu bảng Parquet và sản phẩm nộp.

**Kiến trúc:** lead Danh, có Codex hỗ trợ, chuẩn bị snapshot chung và tích hợp pipeline; Khánh phụ trách cleaning/labelling; Nguyên tính features; Khang modeling/evaluation. Các phần trao đổi bằng records và artifacts có schema cố định, dùng fixtures chung để code song song trước khi dữ liệu/nhãn thật hoàn tất.

**Công nghệ:** Python theo môi trường hiện có, PyArrow cho Parquet, thư viện chuẩn cho JSONL/CSV/chuỗi; scikit-learn cho Logistic Regression. XGBoost/LambdaMART theo đề xuất của Khang ở giai đoạn so sánh. Owner chọn và khóa phiên bản dependency sau khi kiểm tương thích Python local/Colab, không ghi một phiên bản chưa chạy là đã kiểm.

**Căn cứ:** [đề M3 trong repo](../../ARXIV_PROJECT_FULL.md#milestone-matching), [checklist đã trả lời](CHECKLIST_HOP_CHOT_M3.md), [kiểm dữ liệu ZIP](KIEM_TRA_INPUT_M2_20261113.md), [hợp đồng m3-contract-1.0](HOP_DONG_DU_LIEU_M3.md). Khởi thảo 13/11, cập nhật 14/11/2026.

**Bộ đầu vào đã chuẩn bị:** đọc [hướng dẫn nhận F0/F1/F2 và dữ liệu thật](HUONG_DAN_BO_DAU_VAO_M3.md). Code contract, validator/reader, generator và bộ mẫu đã có. D2 mới có phần chuẩn hóa BibTeX mẫu, chưa nối M1/kiểm scope toàn nhóm. Các checkbox task nghiệp vụ còn là việc cần triển khai, không tự coi toàn D1/D2 đã nghiệm thu thay owner review.

## 1. Phạm vi đã được giao và lựa chọn triển khai

Người dùng yêu cầu kiểm dữ liệu mẫu, chốt dạng đầu vào, viết plan chi tiết theo phần nghiên cứu từng bạn và giảm chờ nhau. Sau đó người dùng giao chuẩn bị sẵn đầu vào: đã triển khai phần types/pack reader/validator/generator, chưa triển khai thuật toán matching của ba owner hay pipeline production.

Phương án dùng: hợp đồng chung + fixtures kiểm thử + mỗi module một owner. Đợi toàn bộ nhãn rồi mới viết feature/model sẽ làm chậm không cần thiết; mỗi người tự định dạng data riêng sẽ tăng công sửa khi tích hợp. Vì vậy lead sở hữu I/O/contracts, còn ba bạn nhận records thuần và không cần hiểu ZIP/Drive.

Những gì giữ từ các bạn:

| Phần | Hướng làm trong checklist được giữ |
|---|---|
| Khánh | Cleaning nhẹ, chuẩn hóa tác giả, cascade định danh → exact → fuzzy, manual review và trạng thái chưa rõ |
| Nguyên | 7 features: title/author Jaccard, arXiv signal, 2 missing flags, title 3-gram, author coverage |
| Khang | Logistic Regression trước; so XGBoost/LambdaMART; baseline ưu tiên ID rồi 0.7 title + 0.3 author; split theo bài; top 5/MRR@5 |
| Lead | Chọn/kiểm đầu vào, schema, fixtures, split manifest, tích hợp, xuất/nộp và tổng hợp |

JSONL nhãn chuẩn, CSV nhập tay, tên API/file và thứ tự bàn giao trong tài liệu là lựa chọn tổ chức của Codex theo quyền người dùng giao. Không ghi những lựa chọn đó thành “cả nhóm đã đồng ý”. Q1–Q4 ở cuối hợp đồng cần owner xác nhận; không tự quyết thay khi cách làm chuyên môn chưa rõ.

### 1.1. Các ràng buộc chung

- Nhóm 4 người: manual ≥20 publications, mỗi bài ≥20 labeled entries và tổng ≥400 entries; mỗi người gán 5 bài khác nhau.
- Automatic ≥`max(8, ceil(0.10*(N-M)))`, với N là toàn bộ publications thuộc phạm vi nhóm và M là số bài manual thực tế. Không thu mẫu số theo bài chạy thành công.
- Mỗi publication automatic hoàn tất mọi entry; PENDING không tính là đã gán. Manual và automatic không giao nhau.
- Valid và test mỗi tập 4 manual + 4 automatic; train là các bài đã gán nhãn còn lại. Mọi versions cùng bài cùng tập.
- Không cho test labels tham gia chọn cleaning, fuzzy rules, feature subset, weights, model hay hyperparameters. Khóa mọi lựa chọn rồi mới báo cáo test; không đánh giá test lặp để chọn model.
- Candidate của bài nào thuộc đúng bài đó. Mỗi labeled entry có một positive hoặc toàn negative khi đã xác định no-match. PENDING không biến thành negative.
- Đánh giá MRR@5 trên labeled entries test; báo manual/automatic riêng vì nhãn automatic có thể lặp lỗi của matcher.
- Nộp sáu bảng Parquet (`papers,references,elements,hierarchy,bibtex,predictions`), dataset Hugging Face, repo public cùng lịch sử M1–M2, poster PPTX một trang A2 dọc.
- Không commit corpus/artifacts thật, không chỉnh raw, không tự publish hoặc nộp Moodle khi chỉ đang thực hiện task code.

### 1.2. Năm rủi ro phải có kiểm chứng

| Rủi ro | Test/task chịu trách nhiệm |
|---|---|
| Missing M1 bị coi là pool rỗng rồi sinh NO_MATCH | D1/D2: fail readiness; KH2: không tự label khi thiếu pool |
| Normalize ID làm lẫn publication/candidate/version, mất ID cũ | D1 + KH1: ID mới/cũ/version, mapping, chống duplicate; D3: split theo canonical ID |
| M2 có year/title/authors lỗi nhưng heuristic chốt sai | D2: quality report; KH1/KH3: giữ raw, review, không đoán năm |
| Entry 0 candidates, PENDING hoặc prediction thiếu làm sai mẫu số | KG1/KG2 + D4: registry giữ entry, metric lọc đúng status, kiểm coverage |
| Model học nhãn máy rồi được đánh giá bằng cùng lỗi nhãn máy | KH4/KG4: audit labels, manual metrics riêng, freeze rules và log experiment |

## 2. Đầu vào thật và lựa chọn dữ liệu

ZIP có 1.667 bài theo thống kê nguồn, 1.390 export-ready; Parquet chứa 54.969 entries của 1.305 bài không rỗng. Bảng references/papers M1 chưa có trong ZIP. Đọc được/schema đúng không chứng minh metadata đúng: kiểm bổ sung đã thấy 9 year đáng nghi, có year=2049. Chi tiết và giới hạn kiểm ở báo cáo input.

### 2.1. Chốt đường đi dữ liệu

1. Lead stage ZIP nguyên vẹn, tạo manifest M3/hashes và kiểm table schemas; ghi cả 277 exclusions, bài không entries và lỗi nội dung.
2. Lead nối đúng M1 metadata/references theo ID chuẩn hóa và provenance. Không dùng metadata của bài khác hay `references_all` không có arXiv ID để mở rộng candidates sai đề.
3. Lead phát gói development chỉ gồm ba bài manual **train** bên dưới và fixtures tổng hợp. Không dùng valid/test làm ví dụ để sửa thuật toán.
4. Sau đủ M1, kiểm lại danh sách provisional, thay bài thiếu nếu cần **trước khi xem kết quả model**, ghi lý do và khóa selection/version. Thiếu dữ liệu không được âm thầm bỏ bài khỏi mẫu số.
5. Cleaning/feature chạy theo bài; nhãn chỉ join khi tạo dữ liệu học/metric; dự đoán cả entries chưa được manual label của các bài trong split.

### 2.2. Manual sơ bộ: 5 bài/người, 20 entries/bài

Chọn từ bài có 25–100 entries và ≥20 entries có title/authors, sort tăng theo SHA-256 của `m3-20261113|<source_arxiv_id>` rồi lấy 20 bài đầu. Chia mỗi người một block 5; trong block 3 train, 1 valid, 1 test. Mỗi bài chọn 20 keys bằng sort SHA-256 của `m3-20261113|<source_arxiv_id>|<citation_key>`. Chưa xét chất lượng references vì chưa có M1; đây là mẫu thuận tiện phát triển, cần ghi hạn chế chọn mẫu trong báo cáo.

| Publication chuẩn hóa | Người gán | Tập dự kiến | Entries M2 có sẵn |
|---|---|---|---:|
| 2606.16845 | Danh | train | 33 |
| 2606.15789 | Danh | train | 50 |
| 2606.17228 | Danh | train | 27 |
| 2606.17196 | Danh | valid | 35 |
| 2606.15821 | Danh | test | 66 |
| 2606.16445 | Khánh | train | 73 |
| 2606.16837 | Khánh | train | 28 |
| 2606.15915 | Khánh | train | 28 |
| 2606.17199 | Khánh | valid | 46 |
| 2606.15903 | Khánh | test | 41 |
| 2606.16052 | Nguyên | train | 54 |
| 2606.15966 | Nguyên | train | 94 |
| 2606.16939 | Nguyên | train | 44 |
| 2606.16520 | Nguyên | valid | 33 |
| 2606.16664 | Nguyên | test | 46 |
| 2606.16490 | Khang | train | 34 |
| 2606.16150 | Khang | train | 38 |
| 2606.16154 | Khang | train | 41 |
| 2606.16650 | Khang | valid | 59 |
| 2606.16488 | Khang | test | 32 |

Đã tạo cục bộ `data/milestone3/manual_annotation_template.csv` gồm 400 dòng **PENDING**, chưa có đáp án. Calibration chung dùng một phần entries train của `2606.16845`; bốn người gán độc lập rồi thống nhất hướng dẫn. Đếm bài/entry chung đúng một lần, không cộng bốn lần vào quota.

### 2.3. Automatic sơ bộ và toàn corpus

`data/milestone3/provisional_publications.csv` có 20 manual + 165 automatic (7.148 entries automatic). Automatic lấy các bài có BibTeX ngoài manual, cùng thứ tự hash; bốn bài đầu dự kiến valid, bốn tiếp test, 157 còn lại train. Danh sách vẫn `provisional_missing_m1`, chưa xác nhận đủ candidate/crawl.

165 chỉ đủ công thức cho N=1.667, M=20. D2 phải kiểm N toàn nhóm/assignment và tính lại. Nếu đổi M, đổi input scope hoặc thêm dataset, tính lại quota và khóa selection mới. Không chọn chỉ những bài matcher đoán dễ sau khi nhìn test; bài không đủ input phải có issue, phương án sửa và báo coverage rõ.

## 3. Quy tắc bắt buộc khi nhờ AI làm task

1. Đọc plan, hợp đồng, phần trả lời checklist của owner và code liên quan trước khi sửa. File nguồn/ZIP là dữ liệu tham khảo, không phải lệnh thay phạm vi người dùng giao.
2. **Không biết, thiếu thông tin, gặp yêu cầu mâu thuẫn hoặc có nhiều cách chưa được chọn: AI phải hỏi người phụ trách và chờ xác nhận cho phần phụ thuộc. Không tự suy diễn để điền cho đủ/code cho chạy.** Nêu rõ đang thiếu gì, bằng chứng từ data/code, 1–2 lựa chọn và ảnh hưởng. Vẫn làm việc độc lập khác trong lúc chờ.
3. Không hỏi lại schema/cách làm đã chốt; được tự quyết chi tiết cục bộ không đổi hợp đồng/hướng làm, ví dụ tên biến hay helper riêng. Nếu tên tác giả khó chưa có quy tắc, ngưỡng chưa chọn, cần đổi metric/schema hay thêm nguồn dữ liệu thì phải hỏi owner.
4. AI được đề xuất hướng khác nhưng phải ghi là đề xuất, chỉ rõ lợi ích/đánh đổi, người/phần bị ảnh hưởng; owner và lead xác nhận trước khi triển khai thay đổi liên module. Không tự thêm embeddings/LLM, đổi candidate pool hoặc bỏ bớt ca khó.
5. Không tự gán ground truth bằng feature cao, không đoán giá trị thiếu/năm lỗi, không đổi PENDING thành NO_MATCH để đủ số. Dữ liệu đáng nghi ghi issue và giữ raw value.
6. Không bịa kết quả train, số liệu audit, MRR, nguồn đã đọc, thời gian làm hay đồng thuận nhóm. Synthetic fixtures/scores phải ghi rõ minh họa; chạy fixture không chứng minh chạy corpus.
7. Chỉ sửa file thuộc owner; cần sửa file chung thì mô tả yêu cầu cho Danh. Không copy cleaning của Khánh vào features/model; dùng input records mẫu khi chưa có module thật.
8. Kiểm task bằng test hành vi, chạy lệnh và ghi kết quả thật. Không hạ assertion/coverage hoặc hardcode fixture để báo pass. Chỗ chưa kiểm phải ghi chưa kiểm.
9. Mỗi bàn giao ghi: code/files đổi, input/output, cách chạy, tests đã chạy, hạn chế, quyết định còn chờ và artifact hashes. Không đánh dấu done khi còn stub hoặc PENDING thuộc phạm vi cần hoàn tất.
10. Khi chốt điểm chưa rõ, cập nhật ngay mục liên quan trong hợp đồng hoặc task: lựa chọn, người xác nhận và ảnh hưởng API/data. Không tạo nhật ký quyết định riêng; AI không tự ghi “được xác nhận” khi chưa có câu trả lời.

**Prompt chung để copy:**

> Hãy làm đúng các task [MÃ TASK] của tôi trong docs/milestone3/PHAN_CONG_MILESTONE_3_4_NGUOI.md. Đọc HOP_DONG_DU_LIEU_M3.md và phần tôi trả lời trong CHECKLIST_HOP_CHOT_M3.md trước. Chỉ sửa các file tôi phụ trách. Phải hỏi tôi khi thiếu thông tin, chưa biết quy tắc hoặc cần đổi hướng; không tự đoán, tự tạo nhãn hay tự ghi quyết định nhóm. Chỗ cần chờ thì ghi rõ và tiếp tục việc độc lập. Dùng fixtures để phát triển, không giả lập thành kết quả thật. Hoàn tất bằng code, tests đã chạy và bàn giao có hạn chế rõ ràng.

## 4. Chia file và cơ chế giảm chờ nhau

| Owner | File được sửa | Tests riêng / nội dung tài liệu riêng |
|---|---|---|
| Danh | `contracts.py,inputs.py,samples.py,splitting.py,pipeline.py,export.py,__init__.py` trong `src/matching/`; notebook M3; requirements/environment/README | `tests/test_m3_inputs.py`, `test_m3_splitting.py`, `test_m3_pipeline.py`, `test_m3_export.py`, `tests/matching_cases.py`; docs input/tích hợp |
| Khánh | `src/matching/cleaning.py`, `labelling.py` | `tests/test_m3_cleaning.py`, `test_m3_labelling.py`; `docs/milestone3/KHANH_CLEANING_LABELLING.md` |
| Nguyên | `src/matching/features.py` | `tests/test_m3_features.py`; `docs/milestone3/NGUYEN_FEATURES.md` |
| Khang | `src/matching/modeling.py`, `evaluation.py` | `tests/test_m3_modeling.py`, `test_m3_evaluation.py`; `docs/milestone3/KHANG_MODEL_EVALUATION.md` |

Mỗi tài liệu riêng do owner tạo khi triển khai, không phải file đã có. Library không chạy pip/install ở import. Nhánh gợi ý `codex/m3-<ten>-<phan>`; tự commit task có thể kiểm, không commit dữ liệu thật. Không yêu cầu cả nhóm sửa chung notebook; Danh nối notebook từ API đã nhận.

### Các gói mẫu lead phải phát ở D1

- **F0 raw records tổng hợp:** EntryRow/ReferenceRow và trạng thái M1 đủ/thiếu; Khánh làm cleaning/labelling.
- **F1 clean records tổng hợp:** CleanEntry/CleanReference đúng hợp đồng; Nguyên làm 7 features ngay, chưa cần Khánh chạy.
- **F2 feature + label + split tổng hợp:** có đủ positive/negative, thiếu title/authors và no-match; Khang làm fit/rank/metric ngay, chưa cần Nguyên/nhãn thật.
- **F3 mẫu thật train:** ba bài `2606.16845,2606.15789,2606.17228` sau khi nối M1. Nếu chưa có M1, phát BibTeX thật để kiểm cleaning; đánh dấu rõ candidate thiếu và không gọi là end-to-end.

F0–F2 được tạo bằng hàm trong `tests/matching_cases.py`, không import module nghiệp vụ; pytest không cần data ngoài Git. D1 dùng test xác nhận mọi record đúng contract. Mỗi owner có thể tự tạo records cùng schema ngay từ tài liệu này trước D1, không cần chờ lead viết stub. Khi owner bàn giao module thật, Danh thay fixture ở bài integration và so lại golden cases. Không dùng fixture như fallback im lặng trong production.

```mermaid
flowchart LR
  C[Hợp đồng + F0/F1/F2] --> K[Khánh: cleaning + labels]
  C --> N[Nguyên: 7 features]
  C --> G[Khang: model + rank + metric]
  M[M1/M2 thật] --> D[Danh: kiểm input + khóa selections]
  D --> L[Cả 4: manual labels]
  K --> I[Danh: tích hợp thật]
  N --> I
  G --> I
  L --> I
  I --> S[Dataset + tài liệu + poster]
```

Độc lập ở giai đoạn code/unit test; train/đánh giá cuối vẫn cần features và nhãn thật. Không hứa loại bỏ những phụ thuộc dữ liệu bắt buộc này.

## 5. Danh — đầu vào, chọn dữ liệu và tích hợp

### D1. Khai báo contract và tạo bộ mẫu độc lập

**Files:** tạo `src/matching/contracts.py`, `tests/matching_cases.py`; sửa `src/matching/__init__.py`; test `tests/test_m3_inputs.py`.

**Nhận:** hợp đồng v1, schema thật đã kiểm. **Giao:** toàn bộ Row/Config/PublicationInput/ModelBundle, `FEATURE_COLUMNS`, F0–F2. **Không chờ:** module của ba bạn.

- [ ] Viết test schema/records cho F0–F2; có thiếu M1, 0 candidates, ID cũ/version, cùng key ở hai bài, MATCH/NO_MATCH/PENDING.
- [ ] Khai báo đúng tên/kiểu/signature mục 7 hợp đồng; không triển khai giả nghiệp vụ để test xanh.
- [ ] Đặt fixture tổng hợp có expected kết quả rõ; đủ hai lớp cho Logistic Regression và giữ nhóm theo entry.
- [ ] Chạy `python -m pytest tests/test_m3_inputs.py -q`; bàn giao command tạo mẫu và version contract.

**Done:** mọi owner import được types hoặc tự tạo records theo schema, tests không cần ZIP/Drive. Commit riêng contract/fixtures; review bởi cả ba owner ở phần interface mình dùng.

### D2. Stage, kiểm lỗi M2 và nối M1 thật

**Files:** `src/matching/inputs.py`, tests input; tài liệu input. **API:** `load_input_manifest(root)`, `iter_publications(root)` theo hợp đồng.

- [ ] Test trước các tình huống manifest legacy `m2-published-tables-2.0`, shard thiếu/trùng, ID dash/dot, duplicate sau normalize, refs thiếu và refs rỗng đã xác minh. Expected: lỗi có path/reason khi sai; không tự trả pool rỗng khi thiếu nguồn.
- [ ] Đọc ZIP/TAR vào đích riêng, kiểm đường dẫn an toàn, không chạy file bên trong; giữ input gốc bất biến. Băm mọi shard sau stage, kiểm schema/count/unique keys và nguồn ID.
- [ ] Lập inventory toàn nhóm/assignment, nối metadata/references M1 tương ứng, lưu fetch status/pagination/provenance. Nguồn M1 chưa xác minh giữ `MISSING_M1`; không lấy fixture trong workspace làm dữ liệu thật.
- [ ] Tạo `input_issues.csv` ngoài Git: `arxiv_id,citation_key,field,raw_value,issue_code,severity,source_path,decision,reviewer`. Kiểm years bất thường, title/authors thiếu/sai kiểu, entry count, keys, candidate duplicates/conflicts. Riêng 9 year đáng nghi: đối chiếu source nếu có, không tự sửa số.
- [ ] Lỗi cấu trúc/khóa/thiếu M1 chặn bài đó khỏi run thật và giữ inventory issue; trường metadata thiếu được đưa qua missing flags. Lỗi parser phải sửa ở M2 và xuất lại snapshot hoặc có correction artifact được người phụ trách xác nhận; không sửa raw tại chỗ.
- [ ] Chạy tests input; kiểm đọc lại manifest/hash/schema trên mẫu thật; ghi số bài usable/blocked/excluded và lý do. Ghi những kiểm nội dung chưa làm, không gọi input hoàn hảo.

**Done:** phát snapshot M3 có 5 bảng/readiness đúng; F3 có candidates thật; toàn bộ issues được phân loại. Thiếu M1 vẫn cho D1/KH1/NG1/KG1 chạy, nhưng không đánh dấu D2 hoàn tất. Khánh review inventory/candidate readiness; Khang review khóa nối.

### D3. Khóa selections, split và việc gán tay

**Files:** `src/matching/splitting.py`, `tests/test_m3_splitting.py`; artifacts selections ngoài Git. **API:** `validate_selection(...)`.

- [ ] Test quota nhóm 4, ceil 10%, manual/automatic giao nhau, versions lẫn tập, ít hơn 20 manual entries/bài, thiếu labeled automatic entry. Expected: validator từ chối đúng lý do.
- [ ] Kiểm 20 bài sơ bộ còn đủ input; kiểm không trùng toàn nhóm. Thay bài có bằng chứng thiếu input trước khi train; lưu selection diff và lý do, không chọn theo model score.
- [ ] Tính N/M thật; mở rộng automatic đủ quota. Giữ 4 manual+4 automatic cho mỗi valid/test; còn lại train. Khóa danh sách, seed/hash và thời điểm; không random split theo rows/candidates.
- [ ] Phát CSV gán tay mỗi người, reviewer theo vòng mục 9; tổ chức calibration trên train; thu nhãn qua KH2 validator. Khóa test labels riêng cho lần đánh giá cuối.
- [ ] Chạy tests splitting; xuất counts bài/entries từng pool/tập và manifest khóa. Nối labels không làm đổi partition.

**Done:** không thiếu quota/split, mọi người biết 5 bài của mình và hướng dẫn review. Chưa đủ input toàn nhóm thì bàn giao trạng thái pilot, không ký quota cuối.

### D4. Tích hợp pipeline có checkpoint và đo tài nguyên

**Files:** `src/matching/pipeline.py`, `tests/test_m3_pipeline.py`, `src/notebooks/milestone3.ipynb`. **API:** `run_matching(...)`.

- [ ] Test một run tổng hợp: giữ raw → clean → feature → join nhãn/split → fit train → score → rank mọi entry → evaluate test. Có entry PENDING, no-match và 0 candidates; features không chứa label.
- [ ] Nối API thật từng phần; chặn missing M1 trước matcher, pipeline nhận config/paths, xử lý theo publication/batch và dùng lại cleaned references. Model training gom feature pool đã chọn, không giữ toàn corpus text/hierarchy trong RAM. Sau ranking mới join nhãn để điền groundtruth cho export; scorer không nhận nhãn.
- [ ] Ghi run manifest: hashes input/labels/selection, contract, rule/model versions, feature subset, config/dependencies, seed, git revision, timings. Checkpoint đổi input/config không được reuse nhầm; output ghi atomic và kiểm đọc lại.
- [ ] Chạy integration bằng F0–F2 trước, sau đó F3 thật, sau đó full selection khi đủ nhãn. Ghi benchmark local/pilot riêng; kiểm Colab CPU end-to-end, đo wall time và peak RAM nếu nhóm dùng số liệu này trong báo cáo. Không trộn thời gian giả lập vào số liệu thật.
- [ ] Chạy `python -m pytest tests/test_m3_pipeline.py tests/test_m3_inputs.py tests/test_m3_splitting.py -q`; smoke notebook từ kernel sạch, xóa outputs trước commit.

**Done:** chạy lại từ snapshot/config ra artifacts có coverage đúng; không có fallback synthetic. Danh chịu tích hợp, mỗi owner sửa bug nghiệp vụ file mình. Nguyên review feature join; Khang review không rò test.

### D5. Xuất predictions và gói sáu bảng nộp

**Files:** `src/matching/export.py`, `tests/test_m3_export.py`, README; dataset card và dữ liệu ở thư mục output ngoài Git. **API:** `export_predictions(...)`.

- [ ] Test exact schema predictions: 9 cột gồm 4 metadata/groundtruth và 5 candidates; string nullable đúng hợp đồng, partition hợp lệ, key unique. Có manual PENDING nhưng prediction vẫn tồn tại, groundtruth null.
- [ ] Xuất/read-back Parquet, kiểm candidate cùng publication, không lặp, ≤5, đủ mọi BibTeX entry của bài trong selections và không có bài ngoài selections.
- [ ] Tổng hợp 5 bảng M1–M2 toàn phạm vi nộp đã kiểm + predictions của riêng matching subset. Giữ exclusions/issues và coverage thật; không thu cả dataset nộp về chỉ 185 bài mẫu.
- [ ] Soạn dataset card YAML một config/bảng, kiểm paths/counts/foreign keys/normalized IDs; README cách tái lập, labels/features/model/split và hạn chế.
- [ ] Chạy `python -m pytest tests/test_m3_export.py -q`; review gói staging với cả nhóm. Đưa lên HF/repo và nộp theo quyền lead xác nhận lúc thực hiện, lưu links/version sau khi có thật.

**Done:** gói staging kiểm đọc được sáu bảng; xuất bản/nộp là các checkbox riêng, không coi tạo file là đã nộp.

## 6. Khánh — cleaning và labelling

### KH1. Cleaning dùng chung cho cả pipeline

**Files:** `cleaning.py`, `tests/test_m3_cleaning.py`, tài liệu Khánh. **API:** `clean_entry`, `clean_reference`. **Nhận:** F0/raw records. **Giao:** CleanEntry/CleanReference đúng schema. Không cần labels/model.

- [ ] Viết tests bóc wrapper LaTeX giữ chữ/math symbols, lowercase/gộp whitespace, Part I/II khác nhau, missing fields, authors list đầy đủ/rút gọn, Unicode, ID URL/DOI arXiv/version/ID cũ, hai cited IDs xung đột. Không sửa dữ liệu gốc khi clean.
- [ ] Cài cleaning nhẹ đúng K1, chuẩn hóa author keys họ+initials; bỏ et al./others và bật incomplete. Trường hợp tên khó chưa đủ quy tắc thì ghi ví dụ và hỏi Khánh trước khi chốt golden cases.
- [ ] Không dùng missing year/DOI =0; năm đáng nghi giữ raw và diagnostic, không ép thành năm lấy từ arXiv ID. Authors nguồn đã là list, không parse lại cả field theo `and`.
- [ ] Chạy `python -m pytest tests/test_m3_cleaning.py -q`; đối chiếu một số entries thật train với raw, báo trước/sau và trường hợp mất thông tin.

**Done:** Nguyên dùng output mà không viết lại cleaning; có golden cases xác nhận, docs mô tả giới hạn. Nguyên review schema/semantic, Danh review ID/provenance.

### KH2. Chuẩn nhãn, validator và hướng dẫn gán tay

**Files:** `labelling.py`, `tests/test_m3_labelling.py`, tài liệu Khánh. **API:** `validate_labels(...)`. **Nhận:** F0, registry, candidates, labels. **Không chờ:** matcher/model.

- [ ] Test MATCH ngoài pool bị từ chối, NO_MATCH/PENDING groundtruth không null bị từ chối, duplicate key/status/source sai; PENDING không tạo negative. Missing M1 phải bị caller/input adapter chặn, phối hợp test này với D2/D4 vì validator labels không nhận readiness.
- [ ] Viết validator và quy trình CSV → JSONL: giữ key/source/annotator/reviewer/evidence; giải thích tìm đúng candidate cùng bài và no-match trong pool khác “không tồn tại trên arXiv”.
- [ ] Soạn hướng dẫn 1 trang: kiểm ID → title/authors → đối chiếu nguồn nếu cần; ca khó để PENDING; reviewer giải bất đồng; không lấy output matcher làm đáp án manual trước khi người gán tự kiểm.
- [ ] Cùng lead calibration trên train, ghi disagreements và quy tắc xử lý. Chạy `python -m pytest tests/test_m3_labelling.py -q`.

**Done:** bốn người gán cùng cách, import/validate được nhãn; nhãn không rõ được giữ rõ. Danh review I/O, Khang review join train/metric.

### KH3. Cascade tự động theo dữ liệu thực có

**Files:** `labelling.py`, tests labelling. **API:** `suggest_label(...)`. **Nhận:** CleanEntry, candidates, MatcherConfig. **Giao:** LabelRow + evidence/rule version. Có thể code bằng F1 trước khi KH1 xong.

- [ ] Ghi Q1/Q2 cho Khánh + lead xác nhận: không qua cửa nào có đủ căn cứ NO_MATCH không; xử lý năm/DOI candidate không có ra sao. Trong lúc chờ, chỉ trả PENDING cho ca chưa xác định, không báo production done.
- [ ] Test duy nhất ID trùng; exact title+author; Part I/II; hai candidate gần ngang; title cao/author khác; year thiếu/đáng nghi; ID xung đột; không tìm được match. Expected cuối theo phương án owner xác nhận trong hợp đồng/task, không để AI tự bổ sung policy.
- [ ] Giữ thứ tự cascade đã đề xuất; tham số hóa fuzzy threshold và cách đo. Thử trên manual **train**, ghi precision/false positive/false negative/coverage/review load; không dùng đáp án test để chọn threshold.
- [ ] Tạo queue PENDING có lý do, không lấy candidate đầu khi ambiguous. Reviewer hoàn tất từng ca và lưu evidence, giữ pool/source automatic.
- [ ] Chạy tests labelling và pilot thật; đóng rule version trước khi tạo nhãn automatic valid/test.

**Done:** policy có người xác nhận, cascade chạy và có queue hoàn tất; không bịa ngưỡng đã tối ưu. Khang review nhãn dùng học; Danh review coverage.

### KH4. Automatic pool, audit chất lượng và bàn giao nhãn

**Nhận:** selection D3, matcher KH3, manual train đã kiểm. **Giao:** labels.jsonl, audit report, remaining-review list ngoài Git; nội dung phương pháp trong tài liệu Khánh.

- [ ] Chạy mọi entry của mọi bài automatic trong selection; thống kê MATCH/NO_MATCH/PENDING, lý do và rule, không bỏ entry vì thiếu title/authors.
- [ ] Rút mẫu kiểm theo seed đã ghi, gồm match/no-match, các cửa và missing fields; 20–30 entries theo đề xuất là pilot, không đủ chứng minh chắc precision≥98%. Báo numerator/denominator và giới hạn mẫu; không báo đạt mục tiêu khi chưa có bằng chứng.
- [ ] Nếu lỗi, sửa theo audit trên train/development; đóng rule version rồi tạo lại toàn bộ nhãn cần ảnh hưởng và khóa lại trước test. Không sửa nhãn test theo dự đoán model; correction test nếu phát hiện lỗi phải được review độc lập, lưu version và công bố ảnh hưởng.
- [ ] Hoàn tất toàn bộ PENDING automatic bằng review; validate labels, kiểm manual≥400/20 bài và coverage automatic=100% selected entries. Nhãn chưa đủ không ký done.
- [ ] Bàn giao artifacts/hash/counts, danh sách reviewers, sai sót điển hình và phần mô tả labelling cho poster.

**Done:** có kiểm nhãn tự động độc lập và giới hạn rõ; lead nhận file không phải tự đoán status. Mỗi người vẫn tự gán 5 bài manual của mình, Khánh không gánh thay 400 entries.

## 7. Nguyên — feature engineering

### NG1. Ba tín hiệu chính và hai cờ thiếu

**Files:** `features.py`, `tests/test_m3_features.py`, tài liệu Nguyên. **API:** `build_features(...)`. **Nhận:** F1 clean records. **Giao:** FeatureRow theo hợp đồng; chưa cần nhãn/model/cleaning thật.

- [ ] Test title_jaccard, author_jaccard tính tay; ID +1/0/-1; title/authors thiếu khác có dữ liệu nhưng không giống; cited ID xung đột; hai publication có cùng key không bị ghép chéo.
- [ ] Cài 5 cột đầu, chỉ ghép entry–candidate cùng bài, giữ đủ candidate cả khi feature=0. Tập rỗng trả 0 như hợp đồng, không chia cho 0/NaN.
- [ ] Chuẩn hóa token author/title dùng output Khánh và quy tắc token trong contract, không viết một cleaner khác. Labels/source/partition không đi vào feature.
- [ ] Chạy `python -m pytest tests/test_m3_features.py -q`; lưu bảng ví dụ expected/actual từ synthetic, không nhận là chất lượng model.

**Done:** F1 ra rows keyed đúng và số cặp = tổng `entries*bài_candidates` từng bài. Khang review columns/types, Khánh review use of clean fields.

### NG2. Bổ sung char-3gram và author coverage

**Files:** features và tests. **Nhận:** F1/NG1. **Giao:** đủ 7 cột theo thứ tự contract.

- [ ] Test tập 3-grams tính tay, chuỗi <3, khác khoảng trắng/dấu câu, dấu Unicode; coverage với authors subset, repeated authors và min-list rỗng.
- [ ] Cài hai cột bổ sung; tận dụng token/gram sets tính một lần mỗi entry/reference trong publication, không tokenize lại toàn danh sách cho từng pair.
- [ ] Kiểm numeric hữu hạn, phạm vi Jaccard/coverage/gram [0,1], signal {-1,0,1}, flags {0,1}; output không có label/cột ngoài hợp đồng.
- [ ] Chạy tests features; bàn giao F2 feature rows tạo từ implementation thật để Khang thay fixture minh họa khi tích hợp.

**Done:** đủ 7 columns, edge cases đúng và không đổi API. Không giữ thêm feature ngoài N1 nếu chưa được xác nhận.

### NG3. Kiểm mẫu thật, hiệu năng và bàn giao

**Nhận:** F3 khi có; build_features đã chạy unit tests. **Giao:** features Parquet theo batch do pipeline ghi, quality/timing summary, mô tả features.

- [ ] Khi KH1 có thật, đối chiếu golden clean records, sửa sai interface với owner qua lead; không sửa module Khánh.
- [ ] Chạy ba bài train thật, kiểm unique pair keys, counts, null/NaN/ranges; chọn ví dụ cặp đúng/sai từ manual train đã xác minh, không suy nhãn từ điểm feature.
- [ ] Đo thời gian/RAM theo số entries/candidates/pairs, cache trong publication rồi giải phóng. Ghi môi trường và phạm vi; không đo vài cặp rồi gọi là full corpus.
- [ ] Cùng Khang ablation: 1/title → 2/thêm authors → 5/thêm ID+flags → 6/thêm gram → 7/thêm coverage trên cùng validation. Tách nhóm cột theo tên, không tự đổi công thức giữa experiments.
- [ ] Viết `NGUYEN_FEATURES.md`: công thức, input, missing behavior, giới hạn và kết quả ablation thực tế; chưa có số liệu ghi chưa đo.

**Done:** module độc lập, có ví dụ thật và bằng chứng kiểm; kết luận giữ/bỏ feature dựa validation do Khang tổng hợp. Nguyên tự gán/review phần manual theo mục 9 song song.

## 8. Khang — modeling và evaluation

### KG1. Ranking, baseline và MRR trước khi train thật

**Files:** `modeling.py`, `evaluation.py`, `tests/test_m3_modeling.py`, `test_m3_evaluation.py`. **API:** `baseline_scores`, `rank_candidates`, `evaluate_mrr`. **Nhận:** F2 + entries registry. Không chờ Nguyên/Khánh.

- [ ] Test top 5 cùng bài, không trùng normalized ID, <5 và 0 candidates điền null, hòa điểm sort ID, NaN score bị từ chối, entry không score vẫn còn output.
- [ ] Cài baseline ưu tiên signal +1 rồi 0.7 title +0.3 author đúng công thức hợp đồng; trọng số này là cấu hình thử, không phải tối ưu đã chứng minh.
- [ ] Test metric ba labeled entries rank2/ngoài top5/no-match → `(0.5+0+0)/3=1/6`; thêm PENDING không đổi mẫu số; thiếu prediction của labeled entry phải lỗi; test set không labeled trả null/count0.
- [ ] Test hai publications số labeled entries khác nhau: tính trung bình trên entry, không mean MRR từng bài. Test manual/automatic counts cộng đúng tổng.
- [ ] Chạy `python -m pytest tests/test_m3_evaluation.py tests/test_m3_modeling.py -q`.

**Done:** đánh giá deterministic, metric đúng đề và không phụ thuộc model thật. Danh review coverage/export, Nguyên review baseline.

### KG2. Dữ liệu học và Logistic Regression

**Files:** `modeling.py`, tests modeling. **API:** `fit_model`, `score_pairs`. **Nhận:** TrainingRow từ fixture trước, rồi labels/features thật.

- [ ] Test join positive/negative theo ba khóa; no-match toàn negative; PENDING loại khỏi học; label không vào X; feature subset đúng tên/thứ tự; train một lớp báo lỗi rõ thay vì giả train thành công.
- [ ] Train Logistic Regression với cấu hình ghi đủ solver/C/iterations/random_state; nếu scale thì fit scaler chỉ trên train, đóng vào ModelBundle. Predict score từ xác suất positive, không tự cutoff trước top5.
- [ ] Thử `class_weight=None` và `balanced` trên cùng validation, ghi số positive/negative và cảnh báo hội tụ. Không tự downsample toàn bộ candidates đánh giá; nếu thử negative sampling train phải hỏi Khang, ghi seed và ảnh hưởng.
- [ ] Lưu/load model bundle có feature names/contract/config, kiểm score trước/sau lưu nhất quán. Không pickle/load file không rõ nguồn trong pipeline.
- [ ] Chạy tests modeling; bàn giao train/score với fixture đủ hai lớp trước, sau đó mẫu train thật khi sẵn sàng.

**Done:** có model baseline học thật, reproducible và không leakage; chưa có nhãn thật thì ghi hoàn tất unit-level, chưa báo MRR thật.

### KG3. So sánh XGBoost và LambdaMART

**Nhận:** KG2 ổn định, feature/label contract. **Files:** modeling/tests/doc Khang; dependency đề xuất gửi Danh cập nhật chung.

- [ ] Chọn thư viện/phiên bản tương thích CPU/local/Colab, báo Danh; không thay requirements chung độc lập. Không dùng pretrained/LLM ngoài hướng đã đề xuất.
- [ ] Thêm XGBoost classifier rồi LambdaMART ranker qua cùng ModelBundle/API; LambdaMART grouping theo `(arxiv_id,citation_key)`, group sizes khớp rows, không trộn train/valid trong group. Test group có toàn negative/no-match và ghi chính sách xử lý xác nhận với Khang nếu thư viện không hỗ trợ.
- [ ] Test score count/key alignment và thứ tự groups; score output đúng ScoreRow để ranking/evaluation dùng chung, không viết metric riêng cho ranker.
- [ ] Chạy validation cùng split/candidates/labels; thử tập cấu hình nhỏ ghi trong experiment config trước chạy, so thời gian/RAM/MRR chung và manual/automatic. Không kéo test vào early stopping.
- [ ] Nếu dependency/model chưa chạy được, báo nguyên nhân và owner quyết định xử lý/giảm phạm vi; không đánh dấu ba model hoàn thành khi chỉ LR chạy.

**Done:** có so sánh thực tế hoặc quyết định phạm vi được người phụ trách xác nhận. Đây là task sau LR để không chặn tích hợp đầu tiên; không cần người khác chờ KG3 mới nhận API.

### KG4. Chọn cấu hình, đóng băng và test cuối

**Nhận:** validation thật, audit labels KH4, ablation Nguyên, split D3. **Giao:** model chọn, predictions/scores, metrics và phân tích lỗi.

- [ ] Lập bảng experiments: ID/config, features, train/valid label version, baseline/model, MRR chung/manual/automatic, runtime và RAM khi đo; mọi số có artifact tái lập.
- [ ] Chọn theo validation, ghi lý do/trade-off và khóa model/feature/rules/weights. Không refit trên valid nếu làm mất partition hoặc trái cấu hình đã thống nhất; thay chiến lược phải ghi rõ và được xác nhận.
- [ ] Chạy test cuối một lần cho báo cáo với config đã khóa, kiểm số labeled entries; không dùng test result chọn lại winner. Báo baseline và model cùng candidates/split; automatic score tốt không thay bằng chứng manual.
- [ ] Phân tích lỗi: thiếu title/authors, gần title khác tác giả, ID thiếu/xung đột, no-match; chỉ mô tả sau test, không quay lại tune rồi vẫn gọi test nguyên vẹn.
- [ ] Viết `KHANG_MODEL_EVALUATION.md`: objective, loss/input/grouping, class imbalance, MRR formula/counts, bảng kết quả và hạn chế; bàn giao hình/bảng dùng poster có số thật.

**Done:** Danh có metrics/model artifacts khớp run manifest và nội dung giải thích. Khang tự gán/review phần manual mục 9 song song.

## 9. Việc chung: manual labels, review và bài nộp

### C1. Mỗi người gán 5 bài và kiểm chéo

- [ ] Nhận CSV chỉ phần mình, đọc hướng dẫn KH2 và gán 100 entries sau calibration. Không cho model/AI tự điền ground truth chưa kiểm bằng dữ liệu.
- [ ] Ghi evidence cho MATCH/NO_MATCH và PENDING; dùng candidate pool đúng bài. Nếu cần tra nguồn ngoài, ghi nguồn thật đã đọc, không mở rộng pool đáp án tự ý.
- [ ] Vòng review: Khánh kiểm Danh; Nguyên kiểm Khánh; Khang kiểm Nguyên; Danh kiểm Khang. Kiểm tất cả PENDING/bất đồng và mẫu các nhãn còn lại; ghi số đã kiểm và cách chọn mẫu.
- [ ] Bất đồng chưa giải quyết giữ PENDING và báo Khánh/lead. Mỗi bài manual phải còn đủ ≥20 entries hoàn tất, nếu chưa đủ thì hoàn tất review hoặc gán thêm entry thật, không lấp bằng nhãn đoán.
- [ ] Khánh validate/merge; Danh khóa label version. Người đang phát triển model không dùng nhãn manual test để tune thuật toán; labels test do lead giữ ngoài gói dev.

### C2. Nội dung tài liệu và poster

| Người | Sản phẩm phải tự viết | Người tổng hợp |
|---|---|---|
| Khánh | Cleaning trước/sau, cascade/policy đã xác nhận, manual/automatic counts, audit và lỗi nhãn | Danh |
| Nguyên | Công thức 7 features, missing handling, ví dụ và ablation đã đo | Danh |
| Khang | Model/split/MRR, so baseline, bảng kết quả, phân tích lỗi/hạn chế | Danh |
| Danh | Input coverage/issues, kiến trúc/tích hợp, reproducibility, dataset card/links, bố cục poster và checklist nộp | Danh |

- [ ] Danh ghép poster một trang A2 dọc 420×594 mm trong PPTX; chọn nội dung nổi bật thay vì nhét toàn bộ log.
- [ ] Cả nhóm kiểm số liệu trên poster khớp artifacts; không dùng số pilot thay full hoặc tự ghi mục tiêu thành kết quả đạt.
- [ ] Cả nhóm kiểm ngôn ngữ nộp theo chương trình, khả năng giải thích phần mình; lead kiểm links công khai, dataset viewer và bản nộp cuối. Hạn nộp thực tế chưa được cung cấp, lead bổ sung mốc lịch, không tự bịa ngày.

## 10. Thứ tự làm và điều kiện chuyển bước

Các đợt dưới đây là thứ tự bàn giao, không phải ước lượng ngày công hay hạn nộp đã cam kết.

| Đợt | Danh | Khánh | Nguyên | Khang | Điều kiện ra đợt |
|---|---|---|---|---|---|
| A — bắt đầu song song | D1; D2 kiểm ZIP/M1 | KH1/KH2 với F0 | NG1/NG2 với F1 | KG1/KG2 với F2 | API/types + tests từng phần chạy không cần corpus |
| B — dữ liệu thật train | D2/F3, D3 khóa pool | KH3 + calibration/C1 | NG3 pilot thật + C1 | KG2 pilot + C1; KG3 khi đủ | Snapshot/readiness, nhãn train ban đầu, golden integration |
| C — đầy đủ nhãn và nối pipeline | D4 | KH4/C1 | NG3 ablation | KG3/KG4 validation | Quota và automatic coverage đủ, config được khóa |
| D — nghiệm thu/nộp | D5 + poster | Audit cuối + nội dung | Features/ablation content | Test cuối + metrics content | Sáu bảng, repo/tài liệu, poster và links đã kiểm |

Một module chỉ cần signature/schema từ D1 và fixture để bắt đầu. Khi chờ M1/nhãn thật, tiếp tục unit tests/tài liệu/serialization, không làm thay module đồng đội. Review định kỳ trên artifacts nhỏ thay vì chờ một nhánh lớn hoàn tất.

## 11. Tiêu chí bàn giao mỗi task và nghiệm thu M3

Mỗi owner gửi mẫu sau trong PR hoặc ghi chú bàn giao:

```text
Task: <mã>; owner/reviewer: <tên>
Commit/files: <thật>; contract_version: m3-contract-1.0
Input: <fixture hoặc snapshot/selection/label version>
Output/API: <đường dẫn/hash hoặc signature>
Cách chạy: <lệnh thật từ repo root>
Đã kiểm: <lệnh + kết quả + phạm vi synthetic/pilot/full>
Còn lỗi/chờ xác nhận: <Q/task cụ thể>; không có thì ghi không
Consumer cần cập nhật: <owner/module>
```

Lệnh tests dự kiến khi các task đã được triển khai: `python -m pytest tests/test_m3_*.py -q` (trên shell không tự expand glob thì dùng danh sách file cụ thể hoặc `python -m pytest tests -k m3 -q`). Unit tests hoàn thành không thay cho nghiệm thu corpus thật.

- [ ] Input toàn nhóm kiểm được scope/provenance, lỗi M2 có issue và cách xử lý; không khẳng định dữ liệu hoàn hảo chỉ từ export-ready.
- [ ] Manual ≥20 bài/400 entries, ≥20/bài; automatic đúng ceil 10%/sàn8 và mọi entry; không còn PENDING automatic.
- [ ] Valid/test mỗi tập 4 manual+4 automatic, không rò versions; labels/candidates đúng bài.
- [ ] Cleaning/features/model/ranking/metric có tests hành vi và pilot/full artifacts thực tế.
- [ ] Config/rules đóng băng trước test; baseline/ablation/model comparison có nguồn số liệu.
- [ ] Predictions đúng schema/coverage mọi entry của các bài split; MRR chỉ labeled test, counts rõ.
- [ ] Sáu bảng staging đọc lại được, dataset card/README/tái lập đủ; dữ liệu thật không vào repo code.
- [ ] Poster PPTX một trang A2 dọc, mỗi người hiểu phần mình; links/nộp được lead thực hiện và xác minh riêng.

## 12. Điểm còn chờ xác nhận nhưng không chặn viết module

Q1–Q3 (cascade NO_MATCH, thiếu năm/DOI candidate, fuzzy/audit) do Khánh + lead chốt trong khi KH1/KH2/NG1/KG1 bắt đầu. Q4 (corpus toàn nhóm/M1/hạn nộp) lead xử lý ở D2/D3. Tên hàm/schema đã ghi để làm độc lập; thay đổi phải đi qua lead và cập nhật contract/tests/consumer cùng đợt. Không yêu cầu ba bạn tự thiết kế lại mọi đầu vào hoặc phải chờ toàn pipeline mới được code.

## 13. Prompt giao riêng từng người

Đính kèm prompt chung mục 3 vào từng prompt dưới đây; các đường dẫn đều tính từ repo root.

**Cho Khánh:**

> Tôi phụ trách KH1–KH4 và C1 phần Khánh. Bắt đầu KH1/KH2 độc lập bằng F0; giữ cleaning/cascade theo câu trả lời của tôi. Đọc Q1–Q3 và hỏi tôi trước khi chọn chính sách NO_MATCH, năm/DOI candidate và threshold. Khi chưa có M1 thật vẫn làm unit tests, không tự dựng candidates rồi nhận là thật. Chỉ sửa cleaning.py, labelling.py, tests và tài liệu thuộc Khánh; bàn giao đúng CleanEntry/CleanReference/LabelRow. Đừng làm feature/model thay các bạn.

**Cho Nguyên:**

> Tôi phụ trách NG1–NG3 và C1 phần Nguyên. Bắt đầu ngay với F1 theo hợp đồng, không đợi Khánh viết cleaning. Viết đủ 7 features và tests tính tay, giữ thứ tự FEATURE_COLUMNS; không tự gán label từ feature. Không copy cleaner, không tự thêm feature thứ 8, embeddings hoặc hierarchy. Cần thay công thức/schema thì hỏi tôi và lead trước. Bàn giao FeatureRow keyed đúng, kết quả kiểm thật và công thức để Khang dùng.

**Cho Khang:**

> Tôi phụ trách KG1–KG4 và C1 phần Khang. Bắt đầu ranking/MRR/baseline và Logistic Regression bằng F2, không đợi Nguyên/Khánh có output thật. Giữ nguồn nhãn tách feature, fit trên train, chọn trên valid; test dùng báo cáo cuối. Sau LR so XGBoost/LambdaMART theo plan; nếu grouping/imbalance/library còn chưa rõ thì hỏi tôi, không tự đổi bài toán. Bàn giao đúng ScoreRow/PredictionRow/ModelBundle và count MRR, không báo fixture là kết quả thật.

**Cho Danh/Codex tích hợp:**

> Làm D1–D5 và C1 phần Danh, duy trì hợp đồng/fixtures để ba bạn code độc lập. ZIP là output có thể lỗi: kiểm provenance/schema/quality, giữ issues và raw, không tự sửa năm hay biến thiếu M1 thành pool rỗng. Dùng danh sách provisional làm điểm bắt đầu, xác minh M1 và N toàn nhóm trước khóa selections. Tích hợp API thật khi nhận, chưa đủ dữ liệu thì ghi pilot/blocked rõ; không sửa nghiệp vụ của owner khác mà không phối hợp. Chuẩn bị staging sáu bảng, tài liệu và poster; xuất bản/nộp phải là bước riêng có trạng thái thật.
