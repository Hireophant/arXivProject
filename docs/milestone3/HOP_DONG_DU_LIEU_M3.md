# Hợp đồng dữ liệu M3 — phiên bản m3-contract-1.0

Ngày 13/11/2026. Đọc cùng [checklist](CHECKLIST_HOP_CHOT_M3.md) và [plan phân công](PHAN_CONG_MILESTONE_3_4_NGUOI.md).

Đây là cách tổ chức triển khai do Codex chọn theo yêu cầu lead để các owner làm độc lập. Các hướng chuyên môn giữ theo đề xuất Khánh/Nguyên/Khang. Những quyết định chuyên môn chưa được xác nhận nằm ở mục 9; không biến thành đồng thuận của nhóm. **Cập nhật 14/11:** `contracts.py`, bộ đọc/kiểm pack JSONL trong `inputs.py` và generator `samples.py` đã có; xem [hướng dẫn bộ đầu vào](HUONG_DAN_BO_DAU_VAO_M3.md). Các module nghiệp vụ cleaning/labelling/features/model/evaluation/pipeline/export chưa triển khai.

## 1. Thư mục và cách đọc

```text
data/milestone3/
  inputs/<snapshot_id>/
    manifest.json
    tables/{papers,references,bibtex,elements,hierarchy}/*.parquet
    inventory.csv
  selections/<selection_id>/
    publications.csv
    manual_entries.csv
  annotations/<selection_id>/labels.jsonl
  runs/<run_id>/
    clean_entries/*.parquet
    clean_references/*.parquet
    features/*.parquet
    scores/*.parquet
    predictions/*.parquet
    metrics.json
    run_manifest.json
```

Corpus và outputs chạy thật nằm ngoài Git. Ngoại lệ là các mẫu nhỏ cố định do lead chuẩn bị trong `data-M3/{khanh,nguyen,khang,danh}/`, được chia sẻ cùng code; AI chỉ đọc README/manifest của folder owner, không tự sinh lại hoặc sửa pack. Module xử lý nhận records theo một publication hoặc iterator batches; không tự mount Drive, giải nén, tải API hay quyết định đường dẫn của người khác. Lead lo I/O, snapshot, retry, checkpoint và backup. Fixtures tổng hợp nhỏ có thể tạo bằng Python trong tests, phải đánh dấu `synthetic`; không cần corpus để chạy unit tests.

`manifest.json` đầu vào M3 gồm `contract_version`, `snapshot_id`, `created_at`, `source_datasets` (dataset/run/hash ZIP), `publication_count`, `files` (path tương đối, table, rows, sha256), `excluded_publications` (ID và reason), `m1_readiness` theo bài. Snapshot ID dựa trên hash inventory có thứ tự; thay bytes đầu vào phải tạo snapshot khác. Hash chứng minh bytes ổn định, không thay việc kiểm coverage/schema.

`inventory.csv`: `arxiv_id,dataset,source_arxiv_id,m2_export_ready,bibtex_count,reference_count,m1_status,reason`. `reference_count` trống khi chưa biết; số 0 chỉ dùng khi có bằng chứng fetch hoàn tất và không có reference arXiv. Cùng publication xuất hiện ở nhiều dataset phải đối chiếu, không cộng lặp hay âm thầm lấy bản cuối.

## 2. Bảng nguồn

| Bảng | Cột, kiểu |
|---|---|
| bibtex | `arxiv_id: str`, `citation_key: str`, `entry_type: str?`, `title: str?`, `authors: list[str]?`, `year: int64?`, `doi: str?`, `journal: str?`, `url: str?` |
| references | `arxiv_id: str`, `ref_arxiv_id: str`, `ref_title: str?`, `ref_authors: list[str]?`, `ref_submission_date: str?`, `ref_s2_id: str?` |
| papers | `arxiv_id: str`, `title: str?`, `authors: list[str]?`, `submission_date: str?`, `revised_dates: list[str]?`, `venue: str?` |
| elements | `element_id: str`, `arxiv_id: str`, `kind: str?`, `content: str?` |
| hierarchy | `arxiv_id: str`, `version: int64?`, `element_id: str`, `parent_id: str` |

`?` cho phép null, còn khóa bắt buộc khác rỗng. `bibtex` khóa `(arxiv_id,citation_key)`; `references` khóa `(arxiv_id,ref_arxiv_id)`. Các bảng dùng schema explicit, không nhét object JSON vào ô. Chuẩn hóa ID trên bản làm việc M3 và xuất cuối thống nhất, không sửa bytes M2 gốc.

Quy tắc ID: bỏ prefix URL arXiv/`arXiv:`, hậu tố `vN`; dạng mới `2606-15734` chuyển thành `2606.15734` khi đúng mẫu ID mới. Giữ ID cũ dạng `hep-th/9901001`, không thay mọi dấu `-` toàn chuỗi. Đầu vào sai định dạng phải trả lỗi có vị trí, không đoán. `citation_key` giữ nguyên, phân biệt hoa thường. Candidate luôn từ `references` của đúng publication, dedup theo ID sau chuẩn hóa; records trùng nhưng metadata xung đột phải báo để lead xử lý.

Không có DOI/năm xuất bản ở phía references. DOI `10.48550/arXiv.<id>` có thể dùng để **rút arXiv ID**; DOI tạp chí thông thường không được so với một DOI candidate không tồn tại. Ngày submission không được âm thầm coi là năm xuất bản.

## 3. Dữ liệu sau cleaning

Lead định nghĩa các `TypedDict` dưới đây trong `src/matching/contracts.py`; records là Python dict, dùng `None` cho null. Kiểu list/tuple không tự đổi giữa các module. Kiểu bảng Parquet phải đọc lại về đúng records.

`EntryRow`, `ReferenceRow` tương ứng nguyên cột nguồn ở mục 2. `CleanEntry` giữ mọi cột EntryRow và thêm:

| Cột | Kiểu và ý nghĩa |
|---|---|
| title_clean | `str`, thiếu là `""`; lowercase, wrapper LaTeX đã bóc, gộp khoảng trắng, giữ số/ký hiệu có nghĩa |
| author_keys | `list[str]`, dạng `surname initials`, ví dụ `vaswani a`; thiếu là `[]` |
| authors_incomplete | `bool`, phát hiện `others`/`et al.` |
| cited_arxiv_ids | `list[str]`, ID khác nhau đã chuẩn hóa, rút từ URL/journal/DOI arXiv, sắp tăng dần |
| title_missing | `bool`, thiếu/rỗng sau clean |
| authors_missing | `bool`, không có author key dùng được |

`CleanReference` giữ mọi cột ReferenceRow và thêm `title_clean,author_keys,authors_incomplete,title_missing,authors_missing` cùng kiểu như trên. Không tự thêm DOI/year.

Khánh viết chuẩn hóa tên một lần, Nguyên dùng kết quả. Nguyên có thể test với CleanEntry/CleanReference tự tạo từ hợp đồng trước khi cleaning thật xong. Quy tắc tên phức tạp chưa quyết định (tổ chức, hậu tố, họ ghép khó) phải đưa ví dụ hỏi Khánh, cập nhật quy tắc được xác nhận ngay trong hợp đồng/task và bổ sung golden cases; không để mỗi module đoán một kiểu.

## 4. Nhãn và selection

`publications.csv`: `arxiv_id,pool,partition,annotator,reviewer,status`. `pool` là `manual|automatic`, `partition` là `train|valid|test`; một ID chỉ một dòng. `status` là `provisional|locked`. Manual và automatic không giao nhau; mọi versions cùng partition.

`manual_entries.csv`: `arxiv_id,citation_key`; mỗi bài manual chọn tối thiểu 20 keys tồn tại. Mẫu đã tạo chọn đúng 20, không yêu cầu gán mọi entry manual. Automatic phải hoàn tất **mọi entry** của bài được chọn.

`LabelRow` trong `labels.jsonl`:

| Cột | Kiểu / ràng buộc |
|---|---|
| arxiv_id, citation_key | `str`, khóa entry tồn tại |
| status | `MATCH|NO_MATCH|PENDING` |
| groundtruth_arxiv_id | `str?`; MATCH bắt buộc ID trong candidates cùng bài; NO_MATCH/PENDING bắt buộc null |
| label_source | `manual|automatic`, nguồn pool/nhãn ban đầu |
| annotator | `str`, người hoặc rule version tạo nhãn |
| reviewer | `str?`, người kiểm lại |
| evidence | `str`, lý do/bằng chứng hay rule đã qua; PENDING ghi điểm chưa rõ |
| rule_version | `str?`, version matcher nếu automatic |

Review tay một nhãn automatic vẫn giữ pool automatic và reviewer thật, không đếm lại vào 20 bài manual. CSV dùng ô trống biểu diễn null; importer kiểm status để phân biệt NO_MATCH và PENDING, không đọc literal `"None"` thành ID. Không nối label vào feature trước khi tính điểm.

Nhãn cặp được join theo entry: MATCH tạo 1 positive và các negative; NO_MATCH tạo toàn negative; PENDING không vào train/metric. Nhãn MATCH ngoài candidate pool là lỗi dữ liệu; không biến thành negative. Entry không có candidates vẫn có trong registry/nhãn/predictions; không có feature rows, top 5 toàn null. M1 missing khác pool rỗng đã xác minh.

## 5. Bảng feature — Nguyên bàn giao

`FeatureRow` gồm ba khóa `arxiv_id,citation_key,ref_arxiv_id: str` và 7 cột **theo thứ tự cố định**:

```text
title_jaccard, author_jaccard, arxiv_id_signal,
title_missing, authors_missing, title_char_3gram, author_coverage
```

Tất cả numeric hữu hạn; Parquet dùng `float64` cho điểm và signal, `int8` cho cờ. `FEATURE_COLUMNS` là tuple tên cột trên trong contracts; Khang chọn subset bằng tên, không đoán thứ tự dict.

- `title_jaccard`: so tập từ Unicode chữ/số, lowercase từ title_clean, tách bởi ký tự không phải chữ/số. Không bỏ stop words; số và ký tự Part I/II vẫn thành token. Hai tập rỗng trả 0.
- `author_jaccard`: giao/hợp của tập author_keys, không tính lặp; hợp rỗng trả 0.
- `arxiv_id_signal`: entry không có cited ID thì 0; đúng một cited ID và bằng candidate thì +1, khác thì -1. Nếu nhiều ID khác nhau: đánh dấu xung đột để review, signal 0 cho mọi candidate; không chọn ID đầu. Registry xung đột đi vào diagnostic riêng của cleaning, không thành feature thứ 8.
- `title_missing`, `authors_missing`: OR cờ thiếu của hai phía, chuyển 0/1. Khi thiếu title, cả title_jaccard/title_char_3gram = 0; khi thiếu authors, author_jaccard/author_coverage = 0.
- `title_char_3gram`: chuỗi title_clean chỉ giữ chữ/số Unicode; tập cửa sổ 3 ký tự, tính giao/hợp. Chuỗi dài <3 không sinh gram; hợp rỗng trả 0. Trường hợp title ngắn có điểm từ cao nhưng điểm gram 0 là hành vi đã quy định.
- `author_coverage`: số author keys chung chia số keys của tập ít phần tử hơn; min=0 trả 0.

Mỗi entry ghép toàn bộ candidate cùng bài; không loại candidate chỉ vì title thiếu, ID khác, hay điểm thấp. Features không chứa label, partition, annotator, rule decision hoặc ground truth. Chưa dùng TF-IDF, embeddings, hierarchy; nếu đề xuất thêm phải hỏi owner/lead và kiểm trên validation.

Ví dụ synthetic cho mọi owner dùng: title hai phía `Alpha Beta` / `Beta Alpha` có title_jaccard=1; `author_keys=["nguyen a","le b"]` / `["nguyen a"]` có author_jaccard=0.5 và coverage=1; entry thiếu ID thì signal=0. Không gọi đây là kết quả trên dữ liệu thật.

## 6. Model, scores, ranking và metric

`TrainingRow` = FeatureRow + `label: int8`; tập train/valid/test được lấy bằng publication manifest. Metadata partition/source giữ riêng khỏi ma trận X. `ScoreRow` = ba khóa + `score: float64` hữu hạn. Baseline thêm ưu tiên ID riêng khi rank; model dùng score mô hình. Không tự áp cutoff xác suất để xóa candidate; top 5 là bài toán xếp hạng.

`PredictionRow`: `arxiv_id: str,citation_key: str,partition: str,groundtruth_arxiv_id: str?,cand_1: str?,...,cand_5: str?` đúng schema đề. Khóa entry duy nhất. Sort score giảm, hòa điểm sort normalized ref ID tăng; không lặp ID, thiếu vị trí điền null. Ranking nhận thêm registry entries để không làm mất bài/entry không có feature rows.

Ground truth nullable trong bản xuất không tự biểu diễn được PENDING/NO_MATCH: metric luôn join LabelRow, không suy status từ groundtruth null. Xuất predictions cho mọi BibTeX entry của publications thuộc split; manual entries chưa gán nhãn vẫn có prediction và groundtruth null nhưng bị loại khỏi metric/train. Không tạo predictions cho bài ngoài selections.

MRR@5 = tổng reciprocal rank trên **toàn bộ labeled entries test** chia số labeled entries test. MATCH trong top 5 nhận 1/rank, ngoài top 5 hoặc NO_MATCH nhận 0. Không trung bình đồng trọng số từng publication. Báo cáo cả tổng và manual/automatic riêng, với count; nếu mẫu số=0 trả `null` và count=0, không báo điểm 0 giả. Nếu entry đã labeled mà prediction thiếu phải báo lỗi coverage, không âm thầm bỏ entry.

## 7. API dự kiến để code song song

Các signature sau là hợp đồng triển khai, chưa phải code đã tồn tại. `Path`, `Iterable`, `Sequence` là kiểu chuẩn Python; các Row và Config do lead khai báo trong contracts trước consumer.

Riêng các Row đã có dưới dạng TypedDict, các Config/ModelBundle là dataclass trong code chung. `load_input_manifest` và `iter_publications` hiện đọc gói phát triển `m3-jsonl-pack-1.0`; adapter production Parquet/nối M1 thuộc D2 còn lại. `iter_publications(root, *, allow_missing_m1=False)` thêm keyword tùy chọn cho **cleaning-only**; mặc định từ chối missing M1. `read_pack_table(root, table)` và `read_annotation_csv(path)` là helper bàn giao đã có. Không đổi records khi bổ sung adapter khác.

| Owner / file | API công khai |
|---|---|
| Danh / inputs.py | `load_input_manifest(root: Path) -> dict`; `iter_publications(root: Path) -> Iterable[PublicationInput]` |
| Khánh / cleaning.py | `clean_entry(row: EntryRow) -> CleanEntry`; `clean_reference(row: ReferenceRow) -> CleanReference` |
| Khánh / labelling.py | `suggest_label(entry: CleanEntry, candidates: Sequence[CleanReference], config: MatcherConfig) -> LabelRow`; `validate_labels(labels: Sequence[LabelRow], entries: Sequence[EntryRow], references: Sequence[ReferenceRow]) -> None` |
| Nguyên / features.py | `build_features(entries: Sequence[CleanEntry], references: Sequence[CleanReference]) -> list[FeatureRow]` |
| Khang / modeling.py | `fit_model(train: Sequence[TrainingRow], config: ModelConfig) -> ModelBundle`; `score_pairs(model: ModelBundle, rows: Sequence[FeatureRow]) -> list[ScoreRow]`; `baseline_scores(rows: Sequence[FeatureRow]) -> list[ScoreRow]` |
| Khang / evaluation.py | `rank_candidates(scores: Sequence[ScoreRow], entries: Sequence[EntryRow], partition_by_id: dict[str,str]) -> list[PredictionRow]`; `evaluate_mrr(predictions: Sequence[PredictionRow], labels: Sequence[LabelRow], test_ids: set[str]) -> dict` |
| Danh / splitting.py | `validate_selection(publications: list[dict], labels: Sequence[LabelRow], corpus_count: int) -> None` |
| Danh / export.py | `export_predictions(rows: Sequence[PredictionRow], destination: Path) -> Path` |
| Danh / pipeline.py | `run_matching(input_root: Path, selection_root: Path, labels_path: Path, output_root: Path, config: RunConfig) -> Path` |

`PublicationInput`: `arxiv_id: str,entries: list[EntryRow],references: list[ReferenceRow],m1_status: str`. `MatcherConfig`: `rule_version: str,title_threshold: float,year_policy: str,no_match_policy: str`; các chính sách phải được chọn rõ trước production. `ModelConfig`: `kind: str,feature_columns: tuple[str,...],random_state: int,class_weight: str|None,parameters: dict`. `ModelBundle` lưu estimator, feature_columns, config, contract_version; không nhận test labels trong fit.

Tiền điều kiện của `suggest_label` và `validate_labels`: caller đã kiểm M1 readiness bằng PublicationInput/manifest. Chữ ký chỉ nhận candidates không thể tự phân biệt danh sách rỗng do thiếu fetch với rỗng đã xác minh; input adapter/pipeline bắt buộc chặn `MISSING_M1` trước khi gọi. Unit test label validator không được giả vờ kiểm readiness mà nó không nhận.

`rank_candidates` chưa nhận labels nên khởi tạo `groundtruth_arxiv_id=None`; pipeline join LabelRow bằng entry key sau ranking để điền ground truth cho bản xuất. Không truyền ground truth vào scorer hoặc sort. Nhãn PENDING giữ null; metric vẫn nhận labels riêng để phân biệt status.

`RunConfig`: `contract_version: str,random_state: int,matcher: MatcherConfig,model: ModelConfig`; baseline thử có trọng số title=0.7, author=0.3 theo Khang, ghi trong run manifest. Lead có thể cụ thể hóa kiểu cấu hình khi khai báo code, không đổi tên/signature/cột mà thiếu cập nhật hợp đồng và consumers.

Baseline Scores dùng score ưu tiên ID `2*(signal==1)+0.7*title_jaccard+0.3*author_jaccard`; đây là cách mã hóa ưu tiên ID của Khang, không phải xác suất. Vì phần còn lại trong [0,1], ID trùng luôn đứng trước. ID conflict không tự tạo MATCH.

### 7.1. Quy tắc giao tiếp để không tự suy diễn khi tích hợp

- Giữ nguyên signatures mục 7; tất cả paths thành `Path` ở caller. Records đầu vào chỉ đọc, không mutate dict/list hoặc giữ cache toàn cục giữa các run. Trả list records mới; không print/pip/mount/HTTP trong hàm nghiệp vụ.
- `build_features` có thể nhận nhiều publications, nhưng chỉ sinh tích Descartes entry × references của cùng `arxiv_id`; không ghép chéo. Registry entries/pool rỗng được Danh giữ riêng. Output rows sắp theo `(arxiv_id,citation_key,ref_arxiv_id)`; list tác giả nguồn giữ thứ tự nguồn.
- Khánh trả `author_keys` đã bỏ trùng và sắp tăng dần; mọi đặc trưng tác giả dùng set keys, không tự parse lại tên. `cited_arxiv_ids` chứa >1 ID chính là tín hiệu conflict để caller ghi diagnostic; không thêm key diagnostic vào CleanEntry. Chuẩn hóa tên khó vẫn phải hỏi Khánh theo Q1–Q3, không chốt thay owner.
- Danh/D4 join FeatureRow với LabelRow bằng entry key và chỉ chuyển TrainingRow thuộc train vào `fit_model`. Khang kiểm numeric/classes/feature subset; không nhận toàn bộ feature corpus rồi tự chia rows. PENDING không tạo training rows. Validation cho experiments giữ ngoài fit input, không dùng test cho early stopping.
- `score_pairs` trả đúng một ScoreRow cho mỗi input pair và giữ key alignment; score phải finite. `baseline_scores` dùng công thức ưu tiên ID đã ghi ở mục 7, cũng trả ScoreRow; `rank_candidates` dùng cùng score sort cho baseline và model. Không tạo hai cơ chế ưu tiên ID khác nhau.
- `rank_candidates` nhận registry chỉ gồm các bài trong `partition_by_id`; caller lọc trước. Nếu registry có bài không thuộc mapping thì báo ValueError có ID. Score key trùng/ngoài registry hoặc candidate duplicate phải báo lỗi, không âm thầm drop. Entry hợp lệ có 0 candidates vẫn trả một PredictionRow top5 null. Thiếu scores khi input vốn có candidates là lỗi coverage do pipeline đối chiếu với feature/pool registry, không nhầm với verified empty.
- `evaluate_mrr` chỉ dùng labels hoàn tất thuộc test_ids; thiếu prediction cho entry cần đánh giá là lỗi. Metric trả dict có các khóa `mrr_at_5`, `labeled_entries`, `reciprocal_rank_sum`, `manual`, `automatic`; hai nhóm cuối là dict cùng ba khóa numeric đầu. Không labeled: MRR=None, count=0, sum=0.0. Diagnostic bổ sung đặt trong `diagnostics`, không thay tên metric chung.
- Lỗi cột/kiểu/ID/khóa/NaN trái hợp đồng: ValueError có table/key/reason. Artifact thiếu: FileNotFoundError; output đã tồn tại: FileExistsError. Trường hợp metadata nullable hợp lệ dùng missing flags theo mục 5; không bắt lỗi rộng rồi trả dữ liệu giả.
- Khang sở hữu save/load ModelBundle và mô tả lệnh/API bàn giao trong tài liệu mình; Danh chỉ gọi wrapper đã nhận, không tự serialize estimator theo cách khác. Nếu có scaler/preprocessor phải đóng cùng estimator để score sau load nhất quán; chỉ load artifacts tin cậy do nhóm tạo.
- Các yêu cầu này là quy tắc tích hợp do lead/Codex chuẩn bị; không tự ghi thành quyết định fuzzy/model chuyên môn đã được owner xác nhận. D1 review interface với các consumer trước khi tích hợp.

## 8. Bộ mẫu giúp làm độc lập

Lead cung cấp fixtures bằng code trong `tests/matching_cases.py`, xuất được records ngay khi chưa có module nghiệp vụ. Tối thiểu gồm: một MATCH đứng hạng 2; một NO_MATCH; một PENDING; hai bài có cùng citation_key; title/authors thiếu; ID mới/cũ/version và ID xung đột; Part I/II; authors rút gọn; <5 candidates; 0 candidates đã xác minh; thiếu M1; hòa điểm; label ngoài pool; features NaN; cùng bài hai versions; duplicate ID sau normalize.

Fixtures tổng hợp có đáp án là kỳ vọng của test, không tính vào quota/benchmark. Fixture feature cho Khang được tạo từ số khai báo trong test, không phải giả vờ output module Nguyên đã chạy. Module dùng dependency injection hoặc records trực tiếp; không thêm bản sao thuật toán của đồng đội để thay fixtures. Các golden cleaning cases được Khánh xác nhận một lần rồi cả nhóm giữ chung.

## 9. Các quyết định còn cần người phụ trách xác nhận

| Mã | Câu cần chốt | Owner | Việc vẫn làm được ngay |
|---|---|---|---|
| Q1 | Cascade không qua cửa nào: đưa PENDING để review hay NO_MATCH dự đoán có audit? K2/K3 đang khác nhau. Không gọi heuristic thất bại là xác nhận tay. | Khánh + Danh | Cleaning, nhãn tay, validator, matcher trả PENDING tạm thời |
| Q2 | Cửa 2/3 khi không có năm xuất bản candidate: bỏ điều kiện năm hay giữ làm review hint với nguồn bổ sung nào? Không có DOI candidate để so trực tiếp. | Khánh + Danh | ID arXiv, so title/authors, unit tests; chưa phát hành cascade production |
| Q3 | Ngưỡng fuzzy/cách đo nào trong cascade, audit chọn mẫu và tiêu chí chấp nhận nhãn tự động? Mục tiêu 98% chưa là kết quả thực nghiệm. | Khánh | Thử trên manual train; không tune bằng test |
| Q4 | Lead xác nhận 4 người × 5.000 = 20.000 bài; M=20 thì automatic≥1.998. Nguồn M1 một acc đã kiểm trong preparationM2. Còn inventory đủ 12 acc, xử lý blockers và hạn nộp thực tế. | Danh | Adapter, fixtures, quota theo scope đã xác nhận; chưa ký full-corpus acceptance |

Q1/Q2 chỉ chặn quyết định production của matcher, không khóa toàn kế hoạch. Hướng tạm thời dùng PENDING nhằm giữ thông tin chưa rõ, **không phải thay nhóm chốt chính sách cuối**. Chưa hoàn tất PENDING thì chưa ký automatic publication hoàn thành.
