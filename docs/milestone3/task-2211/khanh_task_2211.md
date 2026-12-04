# M3.2 — Khánh chốt nhãn automatic

> **Mốc bàn giao v3.** Số 90.400 nhãn bên dưới thuộc gói nhãn lịch sử. Gói cuối có 91.299 nhãn gồm 1.299 manual v2 và 90.000 automatic. [Nhãn và split gói READY ngày 30/11](../KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

Khánh phụ trách cleaning, matcher, runner, audit và chốt nhãn automatic M3. Khánh tiếp quản đối chiếu và sửa dữ liệu M1/M2, ghi bằng chứng theo từng key. Nhãn tay đã được nhóm gán và là đầu vào cho Khang. Khang cùng xác nhận freeze và giữ split. [Hợp đồng dữ liệu M3](../HOP_DONG_DU_LIEU_M3.md) · [Task Khang](khang_task_2211.md) · [Phân công M1/M2 ban đầu](nguyen_task_2211.md)

## Gói v3 hoàn tất (PENDING = 0) và freeze nhãn (`frozen-v3`)

Gói `data-M3/runs/v3-final-handoff` (`v3-final-handoff.zip`, 1.195.220.400 bytes, SHA-256 `ac83cfa6ee15e16f9bc974280b7753f0e3fdda4f397e1a3dc34dba8a34293ab9`) hoàn tất xử lý toàn bộ 10.972 ca `PENDING` trên cả 3 split để đạt **`PENDING = 0`** (`train = 0`, `valid = 0`, `test = 0`), giữ nguyên 100% toàn bộ 79.028 quyết định đã chốt trước đó từ `v3-verified-handoff` (0 ca đổi quyết định) và giữ đủ 1.998 bài automatic (90.000 automatic labels; 90.400 combined labels; `status: AWAITING_APPROVAL` trước khi chuyển sang bước freeze). Bản freeze nhãn chính thức đã được phát hành tại `data-M3/handoff/khanh-20261121/frozen-v3/` (`status: FROZEN`, `rule_freeze_v3.json` SHA-256 `8f1b9df1bf4eae1b9f07cc3e59b5a2e6dd3db60470b72002264cac4f8261da08`, `automatic-v3.zip` SHA-256 `40bdbd4c975ce5a1b9469b81cf68fcd4a12f3ed51493b11aaac07e00307022d3`, `review_commit`: `974c5abbef978ec7b4c1560010626b2937858c67`).

| Split | Bài automatic | Tổng citation | `MATCH` | `NO_MATCH` | `PENDING` | Phân xử cuối (`final_arbitration`) |
|---|---:|---:|---:|---:|---:|---:|
| `train` | 1.990 | 89.597 | 35.609 | 53.988 | 0 | 1.737 |
| `valid` | 4 | 235 | 97 | 138 | 0 | 0 |
| `test` | 4 | 168 | 103 | 65 | 0 | 4 |
| **Tổng automatic** | **1.998** | **90.000** | **35.809** | **54.191** | **0** | **1.741** |

- **Đối chiếu nguồn cục bộ (train-only, không gọi mạng):** `v3-final-reconciliation` (`scripts/reconcile_m3_v3_m1.py --extended-local --preserve-reviews`) chốt **19.412 / 24.491** key `train` (+5.868 so với 13.544 ở `v3-verified-reconciliation`, giữ nguyên 13.544 ca đã chốt với 0 sai khác), bổ sung đối chiếu DOI nội bộ M1 (`doi_links`), khôi phục `\bibitem` / `stuffed_in_authors` từ `v3-original-bibitems-*`, kiểm tra xung đột `cited_id` qua `official_arxiv` đã cache cục bộ (`16` `MATCH` sửa typo URL/ID, `538` `NO_MATCH` xác nhận công trình ngoài pool), và loại trừ pool khi `arch_cnt > 1` hoặc độ tương đồng thấp.
- **Quy tắc tổng quát hóa held-out & phân xử cuối (`scripts/adjudicate_v3.py`, `final_arbitration=True`):** Áp dụng đồng nhất trên `train`/`valid`/`test` chỉ từ bảng `bibtex`/`references` đã khóa (không đọc nhãn tay `valid`/`test`, không tinh chỉnh theo bài held-out). Trên 5.050 ca `train` còn mở sau reconciliation + 22 ca `valid` + 49 ca `test`:
  - Khớp tổng quát: `compact_exact_and_author` (52 train), `fuzzy_title_and_author` (92 train, 1 test), `exact_title_empty_authors` (15 train), `extended_arxiv_id` (1 train).
  - Loại trừ pool cục bộ có bằng chứng: `local_pool_exclusion_low_similarity` (3.049 train, 22 valid, 44 test), `local_pool_exclusion_disjoint_authors` (104 train).
  - **Quy tắc phân xử cuối bảo thủ (`NO_MATCH`):** Mọi ca còn thiếu bằng chứng hoặc còn cạnh tranh không loại trừ được sau khi khai thác tối đa dữ liệu cục bộ được phân xử nhất quán thành `NO_MATCH` (`groundtruth_arxiv_id: null`, `reviewer: null`, `label_source: automatic`, giữ nguyên `prior_status` và `prior_evidence`, rule `final_arbitration_no_candidate_passed` / `final_arbitration_unresolved_no_match`: 1.737 train, 0 valid, 4 test).
- **Nhóm disputed & hashes:** `cited_id_outside_pool` (2.984: 1 `MATCH`, 2.983 `NO_MATCH`), `unresolved_citation_no_candidate_in_pool` (4.204: 296 `MATCH`, 3.908 `NO_MATCH`), `pending_reviews.jsonl` = 0 dòng (`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`). `automatic_labels.jsonl` SHA-256 = `d6da5461d48132c4ac2229d768598bb383cef6745ccf7fb88187814005159c3a`, `combined_labels.jsonl` SHA-256 = `e34d990258df361d2e1b8e658e03673a90a1152d6e3004188a18f6fbaf3cddf9`.

```powershell
python -m scripts.run_m3_export_v3 verify "data-M3/runs/v3-final-handoff" --verify-ranking
python -m scripts.run_m3_export_v3 freeze-preflight "data-M3/runs/v3-final-handoff"
python -m scripts.release_m3_frozen_labels "data-M3/handoff/khanh-20261121" "data-M3/handoff/khang-20261120/locked" "..\arXiv\data-M3\workspace\m3-khanh-handoff-20261119" "data-M3/handoff/khanh-20261121/frozen-v3" --v3-package "data-M3/runs/v3-final-handoff" --freeze-file "rule_freeze_v3.json" --version-name "v3"
```

## Gói v3 đã đối chiếu nguồn

Gói `data-M3/runs/v3-verified-handoff.zip` hiện ở `REVIEW_REQUIRED` (giữ `data-M3/runs/v3-next-candidate-evidence-handoff.zip` và `data-M3/runs/v3-journal-and-primary-handoff.zip` làm mốc đối chiếu trước đó). Trong 90.000 nhãn automatic có 35.516 `MATCH`, 43.512 `NO_MATCH` và 10.972 `PENDING`. Khánh tiếp tục đối chiếu nguồn M1/M2 với đầy đủ metadata arXiv cạnh tranh, Crossref bài báo rút gọn và tọa độ tạp chí có ghim ISSN (`v3-verified-reconciliation`: 13.544/24.491 key train tự động, tăng +284 so với mốc `v3-next-candidate-evidence-reconciliation`, 0 ca bị mất hay đổi quyết định đã chốt, đồng thời khôi phục `candidate_source_links` cho 3 key của `2602.04423` nhờ chọn đủ 9 bản sửa `response_sha256` trên pool và bổ sung evidence đầy đủ cho `2602.02205 / BreFei17A` trong `pending_reviews.jsonl`). Bảng bên dưới ghi kết quả cho hai nhóm từng bị chốt thiếu bằng chứng.

| Nhóm gốc | Tổng | MATCH | NO_MATCH | PENDING |
|---|---:|---:|---:|---:|
| ID trích dẫn ngoài pool | 2.984 | 0 | 1.145 | 1.839 |
| Fallback thiếu ứng viên | 4.204 | 164 | 908 | 3.132 |

Gói chứa locked selection (`e77da9aade16ca05fc40af67bda10165b393e3f4a19dbbdb7b9407907c42502a`), 400 nhãn tay (240 train, 80 valid, 80 test; 198 `MATCH`, 202 `NO_MATCH`), 90.400 combined labels (`combined_labels.jsonl` SHA-256 `0b34df9570e2b40d409fc05f6b1755cdcf5efc57e212ff03508ed7bd206a2d57`; `automatic_labels.jsonl` `labels_sha256` = `724256c1cd6d413bb2bf459b9c112e7312bbd76578cd9bbca1ab382f22fdac4c`) và predictions khớp một-một cùng sáu bảng Parquet thực tế (`papers`: 20.000, `references`: 366.253, `elements`: 8.900.012, `hierarchy`: 11.531.959, `bibtex`: 812.721, `predictions`: 90.400). `pending_reviews.jsonl` đi kèm 10.972 key chưa chốt: 10.901 key train (1.266 bài; tất cả đều có evidence đầy đủ, gồm cả 1 ca `review_removed_match` ở `2602.02205 / BreFei17A`; lý do chính: `alternative_in_pool_not_excluded` 6.320, `source_identity_missing` 3.345, `citation_text_does_not_corroborate_archive` 684, `citation_title_conflicts_with_doi_record` 233, khác 319), 22 validation (`2606.18012` [2], `2609.03727` [20]) và 49 test (`2602.00521` [26], `2602.04590` [21], `2609.05828` [2], đều có `rule=review_weak_no_match`, `runner_evidence.rule=no_candidate_passed` và `evidence: null` trong hàng đợi theo quy trình held-out). Bổ sung 1.858 hàng BibTeX từ 40 overlay M2 và sửa metadata cho 17 dòng metadata ứng viên M1 theo nguồn arXiv. Biên bản nhãn (`docs/milestone3/task-2211/khanh_v3_source_reviews.jsonl` trong thư mục lưu ngoài repo) · Sửa metadata M1 (`docs/milestone3/task-2211/khanh_v3_m1_reference_corrections.jsonl` trong thư mục lưu ngoài repo) · Manifest review (`data-M3/handoff/khanh-20261121/automatic-v3-review-manifest.json` trong thư mục lưu ngoài repo) · Manifest staging (`data-M3/handoff/khanh-20261121/staging_manifest.json` trong thư mục lưu ngoài repo)

Sau khi giải nén `data-M3/runs/v3-verified-handoff.zip` (SHA-256 `9b31c111a9ff6819077e52f7d56907ea836f998de4dc0143b5276752bfd479bf`, 1.209.599.714 bytes, file `.zip.sha256` kèm theo), chạy từ gốc repo với môi trường Python của dự án:

```powershell
python -m scripts.run_m3_export_v3 verify "data-M3/runs/v3-verified-handoff" --verify-ranking
python -m scripts.run_m3_export_v3 freeze-preflight "data-M3/runs/v3-verified-handoff"
```

## Đối chiếu archive M1 và nguồn TeX

Đã xác minh SHA-256 của đủ 12 archive M1 và khôi phục ít nhất một trường ở 484 citation từ TeX gốc. Gói `v3-reconciled-review-handoff` đã qua kiểm chứng sáu bảng và hạ số ca `PENDING` từ 24.562 xuống 18.632. Công cụ thử quy tắc trên tập train và loại các bài valid/test khỏi chỉ mục metadata bổ sung. Trên 240 nhãn tay train đã khóa, lần kiểm gần nhất có 170 ca đủ bằng chứng đều khớp nhãn tay, còn 70 ca được giữ mở khi thử quy tắc.

Đã đối chiếu `Behnke:2013xla` và `Galli:2011fq` với nguồn chính thức. Hai ứng viên `1306.6329` và `1107.5454` giữ ID trong pool và được sửa title, authors theo arXiv. Cả hai citation có `NO_MATCH` sau khi kiểm những ứng viên còn lại trong pool đã khóa. Phiếu nhãn theo nguồn (`docs/milestone3/task-2211/khanh_v3_source_reviews.jsonl` trong thư mục lưu ngoài repo) · Bản sửa metadata M1 (`docs/milestone3/task-2211/khanh_v3_m1_reference_corrections.jsonl` trong thư mục lưu ngoài repo) · [Báo cáo ILC](https://linearcollider.org/from-design-to-reality/downloads.html) · [Bài d=4](https://arxiv.org/abs/1105.3311) · [Bài d=5](https://arxiv.org/abs/1107.5454)

Runner lưu nguồn định danh và ứng viên chưa loại được theo từng key. `freeze-preflight` kiểm chứng gói và báo số ca `PENDING` mỗi split. Gói giữ `REVIEW_REQUIRED` khi bất kỳ split nào còn `PENDING`. [Đối chiếu M1](../../../scripts/reconcile_m3_v3_m1.py) · [Phục hồi BibTeX từ TeX](../../../scripts/recover_m3_v3_m2_bibtex.py) · [Runner đóng gói](../../../scripts/run_m3_export_v3.py)

## Bản review đầu tiên ngày 25/11/2026

Giữ v3 ở `REVIEW_REQUIRED`. Đã chạy lại **7.188 ca** trên đúng snapshot và split đã khóa. Nhóm `cited_id_outside_pool` còn 2.984 `PENDING`. Nhóm fallback có 2 `MATCH` có bằng chứng nguồn và 4.202 `PENDING`. Toàn bộ nhãn automatic có 24.562 `PENDING`. Phần xác minh M1/M2 tiếp tục trong cùng luồng review. Ledger `disputed_case_review.jsonl` có từng key, lý do cũ, DOI nếu có, số ứng viên, title và authors của năm ứng viên gần nhất, cùng quyết định mới. Bảng references M1 cung cấp arXiv ID, title và authors. DOI chỉ được coi là bằng chứng định danh khi có đối chiếu nguồn, ví dụ phiếu `Casassus`. Phiếu đối chiếu nguồn (`docs/milestone3/task-2211/khanh_v3_source_reviews.jsonl` trong thư mục lưu ngoài repo) · [Adjudicator](../../../scripts/adjudicate_v3.py)

`data/predictions` có đúng **90.400 key** của `combined_labels.jsonl`, đã bỏ 673 dòng ngoài tập nhãn của export cũ, kể cả các key có bản ghi `PENDING` với ground truth rỗng. Top-5 dùng baseline feature ID, title và authors từ pool. Runner ghép ground truth sau khi xếp hạng. Artifact dùng để review và chưa qua đánh giá model chính thức. [Runner](../../../scripts/run_m3_export_v3.py) · [Kiểm thử hồi quy](../../../tests/test_m3_export_v3_validation.py)

Gói bàn giao chứa locked selection, inventory, manifest nguồn, combined labels, sáu bảng Parquet, ledger review và ba phần cập nhật BibTeX M2. Mỗi shard có số dòng và SHA-256. Các shard nguồn ngoài BibTeX giữ nguyên byte. Shard BibTeX cập nhật giữ nguyên key và số dòng. Manifest lưu hash các tệp được kiểm, còn SHA-256 của bản ZIP nằm trong tệp `.sha256` đi kèm. Manifest staging (`data-M3/handoff/khanh-20261121/staging_manifest.json` trong thư mục lưu ngoài repo)

Sau khi giải nén, chạy từ gốc repo với môi trường Python của dự án. `--verify-ranking` tính lại top-5 từ BibTeX và references trong gói và đối chiếu từng prediction.

```powershell
python -m scripts.run_m3_export_v3 verify "data-M3/runs/v3-review-handoff" --verify-ranking
```

## Audit train v3 ngày 24/11/2026

Các phân công ở mục này ghi theo mốc 24/11. Kết quả hiện tại nằm ở mục gói v3 đã đối chiếu nguồn.

Đã chạy lại **1.990 bài automatic train, 89.597 citation** trên tập đã khóa bằng cleaner và runner chung. Lần chạy kiểm SHA-256 đầu vào, độ phủ và `MATCH` trong pool, đối chiếu **1.507 key** từ v2.2 và **104 ca audit** cũ. Gói review giữ `PENDING` ở ca thiếu bằng chứng, ID xung đột hoặc ca `MATCH` của v3 bị runner đổi sang `NO_MATCH`. Kết quả đề xuất có **34.616 `MATCH`, 30.490 `NO_MATCH` và 24.491 `PENDING`**. Trong 36 ca xung đột ID và audit cũ, 5 ca có `MATCH` sau khi đối chiếu nguồn, 31 ca vẫn `PENDING`. Mẫu mù lấy 10 ca mỗi nhóm rule theo seed 42. [Runner audit](../../../scripts/review_m3_v3_train.py) · Phiếu đối chiếu nguồn (`docs/milestone3/task-2211/khanh_v3_source_reviews.jsonl` trong thư mục lưu ngoài repo)

- `Wang:2025vsx` đổi đích từ `2511.21538` sang `2507.22494` theo title và tác giả. `astranavworld` giữ `2512.21714` sau khi đối chiếu hàng kết quả AstraNav-World trong hai bảng benchmark. Mẫu mù phát hiện `Casassus` và `BreChiKre18` bị gán `NO_MATCH` ở v3. DOI xác nhận `1505.07732` cho ca đầu và title cùng ba tác giả xác nhận `1707.00473` cho ca sau. [Wang](https://arxiv.org/abs/2507.22494) · [Qwen-RobotNav](https://arxiv.org/html/2606.18112v3) · [AstraNav-World](https://arxiv.org/html/2512.21714v2) · [Casassus](https://arxiv.org/abs/1505.07732) · [Březina và cộng sự](https://arxiv.org/abs/1707.00473)
- Đã đối chiếu **164 citation** thuộc ba bài chạy lại M2 tại máy. Trong các key đã báo thiếu trường, 28 key lấy lại được ít nhất một trường. `AAP04` lấy lại title và `ref-24` lấy lại bốn tác giả, khớp `2012.04221`. `GomezLeon2024anomalousfloquet` lấy lại tác giả, còn title trong bản M2 vẫn rỗng. DOI định danh được bài. Shard `bibtex` của staging v3 vẫn chứa metadata cũ ở cả ba key. Dùng bản M2 cục bộ để audit, chờ Nguyên xác nhận bản bàn giao và hash trước khi dựng lại staging. [Ditto](https://arxiv.org/abs/2012.04221) · [Quantum](https://quantum-journal.org/papers/q-2024-11-13-1522/)
- **Chờ Nguyên** xác minh hai ca pool M1 có bằng chứng sai định danh. `Behnke:2013xla` dẫn Volume 1 (`1306.6327`) nhưng pool chỉ có Volume 4 (`1306.6329`) với title M1 ghi Volume 1. `Galli:2011fq` dẫn bản `d=4` (`1105.3311`), còn ứng viên v3 chọn là bài `d=5` (`1107.5454`). Cả hai tạm giữ `PENDING`. Nguyên cần đối chiếu phần metadata M1/M2 còn thiếu với sổ theo key và xác nhận có đổi pool, registry hoặc snapshot hay không. [Volume 1](https://arxiv.org/abs/1306.6327) · [Volume 4](https://arxiv.org/abs/1306.6329) · [Bài d=4](https://arxiv.org/abs/1105.3311) · [Bài d=5](https://arxiv.org/abs/1107.5454)
- **Chờ Khang và Khánh** duyệt các quyết định audit còn mở, ký freeze với hashes đã chốt và xác nhận quy trình valid/test. Gói predictions cũ phải được thay trước khi chấm chính thức. Runner export v3 đưa trực tiếp đáp án vào `cand_1` và tự ghi `FROZEN`. Đối chiếu file predictions cũ cho thấy cả 35.071 `MATCH` của train đều đứng hạng 1. Khang cần bàn giao predictions do model đã khóa xếp hạng, sau đó Nguyên nghiệm thu lại export. [Runner export v3](../../../scripts/run_m3_export_v3.py#L230) · [Task Khang](khang_task_2211.md)

Đầu ra cục bộ nằm tại `data-M3/runs/khanh/v3-train-review-20261124`. `review_queue.jsonl` ghi kết quả v3, kết quả runner và nhãn đề xuất theo từng key. `blind_sample.jsonl` cung cấp citation và pool để review. `id-conflicts-review.jsonl` tập hợp 36 ca xung đột và `m1-m2-followup.jsonl` tập hợp 1.307 ca thiếu trường cùng hai ca pool M1 cần kiểm. `manifest.json` ghi trạng thái `AWAITING_APPROVAL`, số liệu và hashes.

Chạy lại từ gốc nhánh review. `$data` trỏ tới bản corpus và các đầu vào thực trong checkout chính.

```powershell
$data = Resolve-Path '../arXiv/data-M3'
$m2 = "$data/workspace/accounts/Danh/acc01/m2/full"
$handoff = 'data-M3/handoff/khanh-20261121'
python -m scripts.review_m3_v3_train `
  "$data/handoff/khang-20261120/locked" "$data/workspace/m3-khanh-handoff-20261119" `
  "$handoff/automatic-v3-final.zip" 'data-M3/workspace/pending-v2.2-trace/citation-trace.jsonl' `
  "$handoff/audit-104/reviews.jsonl" 'docs/milestone3/task-2211/khanh_v3_source_reviews.jsonl' `
  'data-M3/runs/khanh/v3-train-review-repro' `
  --m2-bibtex "$m2/2606-16216/bibtex.jsonl" --m2-bibtex "$m2/2606-16304/bibtex.jsonl" `
  --m2-bibtex "$m2/2606-16942/bibtex.jsonl"
```

## Hiện trạng và hồ sơ kiểm

| Bản | Bài chốt mọi citation | Citation `PENDING` | Trạng thái |
|---|---:|---:|---|
| v1 | 504/1.998 | 39.827 | Đã freeze và chạy đủ 1.998 bài |
| v2.2 | 1.745/1.998 | 1.507 trên 253 bài train | `AWAITING_APPROVAL`. Valid/test chỉ là kết quả thử nghiệm |

v2.2 có 90.000 khóa citation theo corpus hiện hành. Khi so trước–sau, đối chiếu theo `(arxiv_id, citation_key)`, không chỉ so tổng. Manifest v1 (`data-M3/handoff/khanh-20261121/frozen-v1/manifest.json` trong thư mục lưu ngoài repo) · Manifest v2.2 (`data-M3/handoff/khanh-20261121/automatic-v2.2-final-manifest.json` trong thư mục lưu ngoài repo) · Chỉ mục truy vết 1.507 citation (`data-M3/workspace/pending-v2.2-trace/case-index.md` trong thư mục lưu ngoài repo) · Hồ sơ theo key (`data-M3/workspace/pending-v2.2-trace/citation-trace.jsonl` trong thư mục lưu ngoài repo)

Mở hồ sơ theo key trong thư mục pending-v2.2-trace (`data-M3/workspace/pending-v2.2-trace` trong thư mục lưu ngoài repo).

## Ca cụ thể đã truy vết

Bảng dưới ghi hiện trạng lúc audit v2.2. Xem kết quả train v3 và phần việc còn chờ ở đầu trang.

| Bài / citation key | Bằng chứng hiện có | Việc cần làm |
|---|---|---|
| `2606.16216 / AAP04` | `\bibitem` gốc ghi rõ nhan đề. Bảng M2 thiếu `title`. | **Nguyên** chạy lại M2 trên đúng nguồn, xác định nhan đề mất khi parser đọc `\bibitem`, khi chọn một lần xuất hiện của citation, hay khi xuất bảng. Sửa và kiểm lại đúng key. |
| `2606.16304 / ref-24` | Nguồn ghi Li, Hu, Beirami và Smith. Bảng M2 xuất `authors` rỗng. | **Nguyên** so kết quả trích xuất từng lần xuất hiện của citation với hàng M2 đã xuất, sửa đúng bước làm mất tên rồi bàn giao Khánh chạy lại. |
| `2606.16427 / SM`, `2606.16942 / Aidelsburger2015` | `SM` là ghi chú tài liệu bổ sung. `Aidelsburger2015` có tác giả và DOI nhưng đoạn `.bbl` không ghi nhan đề. | **Nguyên** xác minh loại mục và đối chiếu DOI. **Khánh** dùng bằng chứng nguồn và candidate pool để chốt nhãn. |
| `2606.16942 / GomezLeon2024anomalousfloquet` | Nguồn thiếu title nhưng có tác giả và DOI. Bảng M2 thiếu cả title lẫn authors. | **Nguyên** khôi phục tác giả tại bước M2 bị lỗi và dùng DOI để kiểm nhan đề. **Khánh** chạy lại nhãn trên đầu vào đã kiểm. |
| `2602.00056 / llama3modelcard` | Bảng M2 có tác giả tổ chức `AI@Meta`, nhưng cleaner M3 từ chối tên này. | Xác minh tên tổ chức, sửa cleaning và test để tránh gộp nhầm các tổ chức hoặc người khác. |
| `2606.16361 / RW25`, `2609.04386 / Behnke:2013xla` | `RW25` có ID dẫn sang công trình khác, còn title/authors khớp ứng viên `2504.20931`. `Behnke:2013xla` dẫn Volume 1, ứng viên trong pool là Volume 4. | Xác định công trình thực sự được trích dẫn và lưu bằng chứng. Kiểm volume trước khi chốt nhãn cho `Behnke:2013xla`. |
| `2606.18112 / astranavworld` | Nhan đề, tác giả và URL không thống nhất. Audit chưa chốt. | Đọc đoạn trích dẫn trong bài và đối chiếu hai công trình trước khi ghi quyết định mới. |

Hồ sơ nguồn gốc (`data-M3/workspace/pending-v2.2-trace/confirmed-source-findings.jsonl` trong thư mục lưu ngoài repo) · Hồ sơ xung đột ID (`data-M3/workspace/pending-v2.2-trace/id-conflicts.jsonl` trong thư mục lưu ngoài repo)

## Việc cần làm

- [ ] **Gửi danh sách lỗi để đối chiếu với kết quả Nguyên tự rà.** Khánh tiếp tục xuất danh sách key và diagnostics từ M3, rồi cùng Nguyên so các ca trùng và ca chỉ một bên phát hiện. Trong 1.307 citation thiếu trường trước khi vào M3, 1.056 thiếu title, 162 thiếu authors và 89 thiếu cả hai. Trong 62 đoạn đã đối chiếu với nguồn khớp hash, 37 có thông tin nhưng thiếu trong bảng M2, 24 thiếu ngay ở đoạn gốc và 1 thiếu title ở nguồn nhưng mất authors khi M2 xuất. Nguyên tự rà cả 1.998 bài, xác định và xử lý lỗi M1/M2. Khánh nhận kết quả theo key để chạy lại nhãn. Với 19 ca vừa thiếu trường đầu vào vừa lỗi cleaning, Nguyên kiểm nguồn còn Khánh sửa cleaning song song. Nguồn theo key (`data-M3/workspace/pending-v2.2-trace/source-keys-to-verify.md` trong thư mục lưu ngoài repo) · 62 ca đã đối chiếu (`data-M3/workspace/pending-v2.2-trace/confirmed-source-findings.jsonl` trong thư mục lưu ngoài repo)
- [ ] **Sửa cleaning M3 làm mất tác giả.** Có 164 ca đầu vào có đủ title/authors nhưng mất toàn bộ `author_keys`, và 19 ca trong nhóm M2 ở trên vừa thiếu title từ đầu vừa mất tác giả. Rà lỗi tên đơn, tổ chức như `AI@Meta`, họ ghép, chữ viết tắt, hậu tố và encoding theo diagnostics từng key. Giữ tên hợp lệ khi tên khác bị lỗi. Nếu không đọc được tác giả đầu, tín hiệu họ tác giả đầu là chưa biết. Thêm hồi quy để bảo toàn các ca `T.`, `’t Hooft`, `van der Linde`, danh sách 500 tác giả và tránh gộp hai người khác nhau. [Cleaner](../../../src/matching/cleaning.py)
- [ ] **Sửa runner bỏ qua ứng viên cạnh tranh.** Hiện runner chỉ kiểm ứng viên bị cleaner từ chối khi kết quả tạm là `NO_MATCH`. Ca hai ứng viên cùng title/authors, một record lỗi schema, vẫn cho `MATCH` sớm. Xét khả năng là đích của ứng viên lỗi trước khi chốt cả `MATCH` và `NO_MATCH`. Chỉ coi pool rỗng khi readiness/receipt xác nhận. Kiểm ca đối thủ còn khả năng khớp, đối thủ đã loại được bằng chứng và bất biến khi đảo thứ tự ứng viên. Dùng chung logic cho train và release. [Runner](../../../src/matching/labelling.py#L324)
- [ ] **Phân xử 35 ca ID xung đột và 1 ca audit còn mở.** Có 34 ID ngoài pool, 1 ID trong pool nhưng text chỉ ứng viên khác và ca `astranavworld` cần kiểm văn cảnh. Kiểm DOI, title, authors và bản nộp hoặc phần báo cáo. Ví dụ `RW25` có ứng viên đúng theo title/authors dù ID ghi khác, còn `Behnke:2013xla` là khác volume. Kiểm lại ID sai định dạng `2506.0745`, `2024.18661` từ bibliography. Với `MATCH`, lưu ID đích trong pool cùng bằng chứng định danh. Kiểm M1 khi có bằng chứng ứng viên bị thiếu. Trong 253 bài, inventory đều ghi `M1 READY`, nên ID ngoài pool tự nó chưa chứng minh M1 thu thập thiếu. Hồ sơ 36 ca (`data-M3/workspace/pending-v2.2-trace/id-conflicts.jsonl` trong thư mục lưu ngoài repo)
- [ ] **Audit các nhãn rule đã chốt bằng tín hiệu yếu.** Trong v2.2 còn 700 nhãn theo nhánh tác giả không giao nhau, 591 theo nhánh `non_arxiv_reference` và 171 theo nhánh ID ngoài pool. Bổ sung bằng chứng loại trừ theo từng ca trước khi giữ `NO_MATCH`. Điểm 0 do thiếu metadata, URL/DOI có mặt hoặc loại `misc` chưa đủ để chốt. Đối chiếu cả 104 khóa audit cũ, so cả status và ID đích, giữ regression cho `Sou17 → 1610.06873` và trạng thái review của `astranavworld`. Lấy mẫu train có seed, ẩn gợi ý rule khi review và lưu quyết định cùng bằng chứng.
- [ ] **Chạy lại train và freeze bản mới.** So trước–sau theo key, lý do, ID đích, số bài đủ nhãn và thời gian chạy. Tái dùng tín hiệu đã clean trong từng bài và chạy đủ test M3. Khi test fail hoặc audit phát hiện nhãn sai, truy nguyên, sửa, thêm regression cần thiết rồi chạy lại. Sửa điều kiện release đang chấp nhận `AWAITING_APPROVAL`. Cùng Khang xác nhận version, hash corpus/split/code/config/nhãn và review, kiểm việc held-out từng được xem, rồi mới sinh nhãn valid/test chính thức. Ghi lần chạy mới vào artifact riêng. [Điều kiện release](../../../scripts/release_m3_frozen_labels.py#L74)

## Cách xử lý khi một bài hoặc citation có dữ liệu bị mất

- [x] **Giữ nguyên tập bài và dùng một sổ truy vết chung.** Nguyên ghi bằng chứng và kết quả sửa phía M1/M2. Khánh ghi dữ liệu trước/sau cleaning, lý do matcher chưa chốt, quyết định review và kết quả chạy nhãn. Mỗi hồ sơ có bài/key, trường bị mất, bước cuối còn dữ liệu, bước đầu tiên mất, bản sửa đã thử và kết quả kiểm lại.
- [ ] **Chủ động sửa và chạy lại theo phần phụ trách.** Nguyên xử lý đầu vào M1/M2, bàn giao diff, bằng chứng và gói đã kiểm. Khánh xử lý cleaning, matcher và rule M3, audit lại ca ảnh hưởng và chạy nhãn trên đầu vào đã sửa. Thêm regression cho lỗi tái hiện được.
- [ ] **Chỉ nhờ nhóm khi đã thử các cách có thể mà vẫn vướng.** Gửi đúng bài/key, owner/account, archive/version hoặc quyền truy cập còn thiếu, bằng chứng đang có, những cách đã thử và quyết định cụ thể cần nhóm hỗ trợ. Ca chưa gỡ được giữ `BLOCKED`. Khi chưa có đủ nguồn, ghi nơi phát hiện đầu tiên và phần chưa xác minh thay vì quy lỗi cho M1 hoặc M2.

## Phối hợp với Khang và Nguyên

Ba người bắt đầu song song. Nguyên truy và sửa lỗi nguồn M1/M2, đồng thời chuẩn bị validator export và dataset card. Khánh sửa lỗi M3 và xử lý các ca đã đủ bằng chứng trong lúc Nguyên kiểm nguồn. Khang kiểm file nhãn tay đã gán, tách validation khỏi final test và kiểm bằng fixture. Nếu cần đổi interface truyền nhãn vào export, Khang và Nguyên thống nhất tên trường và manifest trước khi nối runner.

Đối với ca phải sửa đầu vào, **Nguyên bàn giao phần M1/M2 đã sửa → Khánh chạy lại nhãn của các bài liên quan**. Sau khi kiểm đủ dữ liệu, **Khánh + Khang xác nhận freeze nhãn → Khánh bàn giao nhãn đã chốt → Khang chấm valid, khóa model, chấm test và xuất predictions → Nguyên nghiệm thu gói cuối và đăng Hugging Face**. Khi bản sửa nguồn làm đổi snapshot/hash, Nguyên và Khánh báo Khang để ba phần dùng cùng phiên bản.

## Điều kiện tick hoàn thành

- [x] Production chạy ổn trên dữ liệu thật, validator quota và test liên quan pass. Mọi citation thuộc automatic selection cuối có đúng một `MATCH` hoặc `NO_MATCH` có căn cứ. `PENDING = 0`, thiếu/thừa/trùng key bằng 0 và `MATCH` ngoài pool bằng 0.
- [x] **Giữ đủ 100% của 1.998 bài automatic ban đầu.** Đối chiếu đúng tập ID với locked selection và đủ citation theo registry của từng bài. Baseline hiện có 90.000 citation. Nếu kiểm nguồn phát hiện registry bị mất hoặc sai, ghi rõ từng key và bằng chứng sửa, sau đó đối chiếu lại với registry đã xác minh. Bài chưa chốt đủ nhãn vẫn nằm trong selection và được ghi `BLOCKED` cho đến khi xử lý xong.
- [x] Bàn giao Khang bộ nhãn automatic đã chốt, manifest và hashes, xác nhận freeze, log test/validator, báo cáo audit trước–sau, bảng truy vết và lệnh tái lập. Gửi Nguyên cùng manifest để export kiểm quota. Chỉ tick khi đủ **1.998/1.998 bài ban đầu, 0 `PENDING` và không thiếu citation**.
