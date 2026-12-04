# Báo cáo bàn giao tự kiểm M1–M3 trên nhánh `audit/m3-qa-and-pool`

> **Mốc lịch sử.** Số liệu replay trong tài liệu phục vụ truy vết. Dùng [kết quả M3 gói READY ngày 30/11](KICH_BAN_HOP_TEAM_20261201.md#53-test-cuối-có-bao-nhiêu-mục-đúng-và-điểm-tính-thế-nào) cho poster và báo cáo hiện tại.

- **Baseline đối chiếu:** `master` @ `16d4c62`
- **HEAD hiện tại:** `e68250f` trên nhánh `audit/m3-qa-and-pool` (gồm 2 commit M2 cục bộ: `13b9f13` và `e68250f`; chưa merge, chưa push, chưa đụng vào các file khóa trong `data-M3/` hay `master`).
- **Môi trường:** Conda env `arxiv-project` (`/Users/huynhduynguyen/miniconda3/envs/arxiv-project`, Python `3.11.18`, `pandas 2.3.3`, `pyarrow 22.0.0`, `scikit-learn 1.9.1`, `xgboost 3.4.2`, `bibtexparser 1.4.4`, `joblib 1.6.0`, `pytest 9.2.0`, `git-lfs 3.8.1`).
- **Thư mục output/cache riêng:** `output/audit_m1_m3/` và `/private/tmp/...`.

---

## 1. Bảng tổng hợp kết quả và khuyến nghị giữ / bỏ

| Hạng mục | Đầu vào & phạm vi đã kiểm | Kết quả trước → sau | Đề xuất |
|---|---|---|---|
| **Vá M2 `normalize_arxiv()`** (`src/m2/bib.py`, commits `13b9f13` + `e68250f`) | Đầy đủ **1.667 bài / 2.189 version / 60.128 dòng BibTeX** của `Danh/acc02` (`snapshot e7f39a7ea...`, SHA-256 transport ZIP `fb1403c7...`) | `export_ready`: `1.440 → 1.440`; `unresolved_citation_keys`: `10.130 → 10.130`. Khôi phục đúng **+29 arXiv URL trên 18 bài**, **0 URL bị rớt**, **0 sai khác trường khác**; chặn URL ngoài arXiv, đuôi `.pdfx`/`.pdf.exe`, `v2oops`, `v0`, `2512.122311`, `10.1000/10.48550/...` | **GIỮ** (`13b9f13` + `e68250f`) — tăng độ đầy đủ metadata/URL an toàn trên corpus thật (`0` hồi quy sau khi bảo toàn CoRR `abs/` và `arxiv. org`) |
| **Bản vá M3 `_CITED`** (`src/matching/cleaning.py`) | Kiểm đối chứng + test âm `v1` | Giữ nguyên bản gốc `16d4c62` (`git diff 16d4c62 -- src/matching/cleaning.py` rỗng) | **BỎ / ĐỂ NGOÀI** — tránh làm `cleaning v1` ném `ValueError` trên chuỗi lỗi; URL chuẩn do M2 sinh đã đủ cho `cleaning.py` |
| **Truy vết `22/202` ID vắng khỏi pool** (M1 `references_all.json`) | Tất cả **8 bài** thuộc **7 gói `transport`** từ Drive (`NGUON_12_ACC_M3.csv`), `pagination_complete=True` trên cả `8/8` | **`0/22`** mất trong pipeline sau khi S2 trả `ArXiv` ID; **`10/22`** S2 trả về trong `references_all.json` nhưng **thiếu `externalIds.ArXiv`** (4 bài đã link DOI/CorpusId, 6 stub PDF chưa link); **`12/22`** vắng/không nhận diện được trong `/references` của S2 | **GIỮ nguyên filter M1** (chưa sửa code M1 vì dữ liệu S2 tại nguồn thiếu `externalIds.ArXiv`; nếu mở rộng pool sau cần đánh giá riêng) |
| **Tái lập M3 baseline toàn corpus** (`scripts/run_m3_khang.py --replay-historical`) | Đầy đủ **20.000 bài** trong `m3-khanh-handoff-20261119.zip` (LFS SHA-256 `4fcd41b3...`, `2.018` bài chọn) | Khớp **từng dòng (row-for-row identical)** với `91.073` dòng của `predictions.parquet` đã khóa (`Valid all 0,444444 / match 1,000000`; `Test all 0,584677 / match 0,993151`) | **Mốc đối chiếu lịch sử** (`lr-1-plain`, `7_base`) |
| **Ablation đặc trưng M3** (`+ first_author_match`, `+ year`) | Toàn bộ `2.018` bài (`89.837` train = `586.256` cặp mẫu, `315` valid, `248` test), cố định pool/split/sampler (mang tính **thăm dò** trên split hiện tại vì chờ Q&A) | `+ first_author_match`: **+0,000000** trên cả Valid & Test (`lr-1-plain` và `xgb-d3`). `+ year`: **+0,000000** trên Valid (`140/140` đã bão hòa) và `xgb-d3` Test; chỉ `+0,001008` all (`+0,001712` match) trên `lr-1-plain` Test do `1` ca `Büyükçolaka` (trong khi **30,7% valid và 38,6% test `MATCH` bị lệch năm** giữa BibTeX và arXiv v1) | **CHƯA ĐƯA VÀO `FEATURE_COLUMNS`** — giữ `7_base` cho tới khi có tập gán tay mới sau Q&A |

---

## 2. Bước 1 · Đối chứng M2 trên source thật (`Danh/acc02`, `16d4c62` vs `e68250f`)

### 2.1. Manifest đầu vào & quy trình phát hiện hồi quy
- **Nguồn:** `Danh/acc02` (`Danh1`) từ NGUON_12_ACC_M3.csv (`docs/milestone3/NGUON_12_ACC_M3.csv` trong thư mục lưu ngoài repo), tải từ Google Drive transport ID `1XEka7HSQcOwwMZqty3dNsUdlvlzq5P5O` (`Danh1_transport.zip`, `144.049.448 B`, SHA-256 `fb1403c7fcf391f0a689cf526247485bdd5a80aa26313c87020aa28872d58da2`, khớp receipt `1FVbKs6mWrvqh-jzAd_x8X4qjhYrwTdgN`, `snapshot_id: e7f39a7ea4166a92fdabf120e8d78eefcb2ae06f7f50637a3901aefb79961905`, `1.667` bài, `2.189` versions).
- **Lợi ích thực nghiệm khi chạy mẫu khóa 100 bài → toàn 1.667 bài:**
  1. Ở lần chạy mẫu khóa **100 bài** (`70 unresolved_citations` + `30 EXPORT_READY`), `13b9f13` giúp khôi phục `9` URL mới nhưng làm rớt `1` URL ở `2606-17660 / chen2023seed` (`CoRR, volume = {abs/2310.00749}`) do nhánh bare `abs/` bị gỡ bỏ.
  2. Sau khi khôi phục nhánh `|(?<![\w./-])abs/` và chạy toàn bộ **1.667 bài**, phát hiện thêm `4` URL rớt thuộc dạng PDF line-wrap có khoảng trắng sau dấu chấm (`journal={URL https://arxiv. org/abs/...}` ở `2606-18286 / wei2024magicoder`, `2606-18844 / deepseekmath`, `2606-18844 / shinn2023reflexion`, `2606-19057 / ye2024justice`).
  3. Sau khi mở rộng nhận `arxiv\.\s*org/(?:abs|pdf)/` và commit `e68250f`, chạy lại toàn bộ **1.667 bài (`60.128` entries)** đạt **0 URL bị rớt**, **+29 URL mới**, **0 sai khác các trường khác**.

### 2.2. Số liệu trước–sau trên toàn 1.667 bài (`Danh/acc02`, `--workers 6 --parquet --export-mode working`)

| Chỉ số | `16d4c62` (baseline) | `e68250f` (đã vá) | Thay đổi |
|---|---:|---:|---|
| `papers_processed` / `papers_failed` | `1.667 / 0` | `1.667 / 0` | Không đổi |
| `papers_export_ready` | `1.440` | `1.440` | `0` bài đổi trạng thái |
| `bibtex_entries_after_dedup` | `60.128` | `60.128` | `0` |
| `unresolved_citation_keys` / `unresolved_nocite_keys` | `10.130 / 2` | `10.130 / 2` | `0` (bản vá chỉ tác động trích xuất ID/URL) |
| Entry có `url` mới được khôi phục | — | **29** (trên **18** bài) | **+29 arXiv URL**, **0 URL bị mất** |
| Thời gian chạy / `peak_ram_mb` | `29,596 s` / `1068,1 MB` | `29,661 s` / `1091,3 MB` | Tương đương |

**Một số ca tiêu biểu đã đối chiếu trực tiếp với source `.tex` / `.bib`:**
- `2606.18172`: `Büyükçolaka` (`Preprint. Arxiv. 2512.12231 (2025).`) và `BDJKRTproduct` (`Preprint. ArXiv. 2508.16338 (2025).`) → khôi phục `https://arxiv.org/abs/2512.12231` và `https://arxiv.org/abs/2508.16338`; qua M3 gốc giữ hạng `1/11 → 1/11` so với `master` (`arxiv_id_signal: 0.0 → 1.0`, score `0.541936 → 0.999909`).
- `2606.18188`: `kitaev1995quantum` (`journal={arXiv preprint quant-ph/9511026}`) → `https://arxiv.org/abs/quant-ph/9511026`.
- `2606.18364`: `brauner2006spontaneous` (`hep-ph/0606300`) và `pich1998effective` (`hep-ph/9806303`) → khôi phục đủ URL.
- `2606.18523`: 4 entry dùng `\DOIprefix\doi{10.48550/arXiv....}` (`khanam_yolov11_2024`, `khanam_yolov5_2024`, `sapkota_yolo26_2025`, `yaseen_yolov8_2024`) → khôi phục đủ 4 URL `2410.17725`, `2407.20892`, `2509.25164`, `2408.15857`.
- `2606.17660`: `chen2023seed` (`CoRR volume={abs/2310.00749}`) và `2606.18286` / `2606.18844` / `2606.19057` (`https://arxiv. org/abs/...`) → được bảo toàn 100%.

*(Bằng chứng chi tiết: `output/audit_m1_m3/m2_full_danh_acc02/full_1667_comparison.json`.)*

### 2.3. Tác động đối chứng của 29 URL mới lên selection M3 (`m3_impact_of_29_recovered_urls.json`)
Đối chiếu **29 entry (`18` bài)** được bổ sung URL ở `Danh/acc02` với selection M3 (`2.018` bài), chạy lại `clean_entry` + `build_features` + `lr-1-plain.joblib` trên **cùng candidate pool, model và split**, chỉ cập nhật URL/metadata M2 mới:

- **Số mục giao selection M3:** **4 / 29** entry (trên **2 / 18** bài: `2606.18172` ở `test`, `2606.18245` ở `train`; `25` entry còn lại nằm ngoài selection M3).
- **`arxiv_id_signal` đổi ở 4 / 4 mục:**
  - `2606.18172 / Büyükçolaka` (`test | manual | MATCH`): `url: None → https://arxiv.org/abs/2512.12231`, `arxiv_id_signal: 0 → +1`. So với bản **corpus lịch sử `2026-11-18`** (vốn còn `title=None`), riêng việc thêm URL này đưa GT `2512.12231` từ **hạng `11 → 1`**. Trên predictions lịch sử, thay riêng kết quả của mục test đã đối chứng và giữ nguyên các mục còn lại thì MRR@5 tính lại là `0,588710` (`146/248`) trên toàn bộ mục và `1,000000` (`146/146`) trên nhóm có đáp án; điểm test tái lập từ lần chạy đầy đủ vẫn là **`0,584677` / `0,993151`**. So với **`master @ 16d4c62`** (đã khôi phục `title` nên vốn đã xếp hạng `1/11`), thứ hạng giữ **`1/11 → 1/11`**.
  - `2606.18172 / BDJKRTproduct` (`test | manual | MATCH`): `url: None → https://arxiv.org/abs/2508.16338`, `arxiv_id_signal: 0 → +1`, thứ hạng giữ **`1 → 1`**.
  - `2606.18245 / Tor-vanishing` (`train | automatic | MATCH`): `url: None → https://arxiv.org/abs/2506.21764`, `arxiv_id_signal: 0 → +1`, thứ hạng giữ **`1 → 1`**.
  - `2606.18245 / HypersurfaceII` (`train | automatic | NO_MATCH`): `url: None → https://arxiv.org/abs/2506.23241`, `arxiv_id_signal: 0 → -1` (`2506.23241` không nằm trong pool), thứ hạng giữ nguyên (`top1: 2404.14938`).
- **Kết luận cho bước tiếp theo:** Nên dừng vòng tối ưu M3 trên split cũ ở đây (bằng chứng hiện tại chưa đủ để dự báo mức lợi ích của việc chạy lại 11 account còn lại lên điểm M3). Nếu mục tiêu tiếp theo là cải thiện metadata xuất bản, có thể chạy lại M2 trên các account còn lại và kiểm diff độc lập với Q&A; nếu mục tiêu là chứng minh tăng điểm M3, cần **chốt Q&A và khóa một tập gán tay mới**.

---

## 3. Bước 2 · Truy vết 22/202 mục manual có ID vắng khỏi pool M1

Lần vết toàn bộ `22` ca (`8` bài thuộc `7` tài khoản trong `NGUON_12_ACC_M3.csv`: `Danh/acc02`, `Danh/acc03`, `Khanh/acc02`, `Khang/acc02`, `Khang/acc03`, `Nguyen/acc02`, `Nguyen/acc03`), kiểm trực tiếp `references_all.json`, `references.json` và `reference_result.json` (`pagination_complete = True` và `m1_status = READY` trên cả 8/8 bài):

1. **`0 / 22` ca bị rơi trong pipeline sau khi S2 đã trả `externalIds.ArXiv`:** mọi reference có `externalIds['ArXiv']` trong S2 đều đi qua đủ tới `references.json` và candidate pool M3.
2. **`10 / 22` ca S2 CÓ trả về trong `references_all.json` nhưng THIẾU `externalIds['ArXiv']` (`arxiv_id = None`):**
   - **4 ca S2 liên kết sang bản xuất bản/CorpusId mà không gắn ID arXiv:** `2606.19420 / Bellazzini:2025bay` (`2512.13780`, S2 chỉ có `DOI 10.1007/JHEP07(2026)235`), `2606.19420 / Colangelo:2000dp` (`hep-ph/0010175`, chỉ có `CorpusId 16053543`), `2606.19420 / Eckner:2024ggx` (`2401.08736`, chỉ có `DOI 10.1103/physrevd.111.126005`), `2606.18428 / 200907800` (`2009.07800`, chỉ có `DOI 10.3390/a13110305` + `DBLP`).
   - **6 ca S2 chỉ trả stub trích xuất từ PDF (`externalIds = {}`):** `2606.18428 / 211105977` (`2111.05977`), `2602.23105 / zhou2025onerec` (`2508.20900`), `2602.23105 / wei2025oneloc` (`2508.14646`, title bị dính chữ không dấu cách), `2602.23105 / guo2017deepfm` (`1703.04247`, title dính chữ không dấu cách), `2602.04072 / karpowicz2025fundamental` (`2506.06382`), `2606.20730 / LIGOScientific:2017zic` (`1710.05834`).
3. **`12 / 22` ca vắng hoặc không nhận diện được trong response `/references` của S2:** `2602.02289` (`2` ca), `2602.23105` (`2` ca: `liu2025onerec`, `guo2025onesug`), `2602.04072` (`1` ca: `yang2024qcircuitnet`), `2609.05600` (`6` ca, có 1 stub garbled `(cid:32)Lokas`), `2609.06292` (`1` ca: `prabhuQuantumComputationalDisplacement2026`).

*(Bằng chứng chi tiết đồng bộ tỷ lệ `10 / 12`: `output/audit_m1_m3/m2_coverage_and_ids/manual_22_absent_ids_traced.json` — đã cập nhật 2 dòng `2602.23105 / wei2025oneloc` và `guo2017deepfm` kèm record S2 đối khớp không dấu cách từ `Khanh_acc02.zip`.)*

---

## 4. Bước 3 · Benchmark & ablation M3 trên toàn bộ 2.018 bài

### 4.1. Xác minh đầu vào LFS & tái lập baseline `16d4c62`
- Đã cài `git-lfs 3.8.1` trong env `arxiv-project` và pull `data-M3/handoff/khanh-20261119/m3-khanh-handoff-20261119.zip` (`1.332.797.173 B`, SHA-256 khớp `4fcd41b3dbc5451f07138c1dc9f4e00b818ec2272678c04ef5f751227b858ecc`; `common_inventory.csv` SHA-256 `95de12e2...`).
- Chạy `python -m scripts.run_m3_khang prepare / select / final --replay-historical` vào `outputs/audit_m1_m3/m3_baseline_replay/` và `/private/tmp/m3_replay_cache`:
  - Khớp **từng dòng (row-for-row identical)** với cả **`91.073` dòng** của `data-M3/handoff/khang-model/predictions/predictions.parquet` (`train: 90.171`, `valid: 542`, `test: 360`).
  - Tất cả 11 model ứng viên đạt **`0.444444`** trên `valid`, chọn `lr-1-plain`:
    - **Valid (`315` có nhãn = `80` manual + `235` auto; `140 MATCH`):** `MRR@5(all) = 0.444444` (manual `0.537500`, auto `0.412766`); `MRR@5(match-only) = 1.000000` (`140/140`).
    - **Test (`248` có nhãn = `80` manual + `168` auto; `146 MATCH`):** `MRR@5(all) = 0.584677` (manual `0.537500`, auto `0.607143`); `MRR@5(match-only) = 0.993151` (`145/146`: manual `43/44 = 0.977273`, auto `102/102 = 1.000000`).

### 4.2. ID slices toàn corpus (Valid `315` & Test `248`) & giới hạn pool
- Tất cả `140/140` (Valid), `146/146` (Test) và `35.071/35.071` (Train) đích `MATCH` đã gán nhãn đều nằm trong candidate pool (do quy trình gán nhãn khóa theo pool, nên không đo recall độc lập với các reference bị S2 bỏ sót ở upstream; ghi nhận thêm trên Train có `57` ca auto `MATCH` dù `single_id_absent_from_pool` do trùng bản nộp trên arXiv).
- **Valid (`315`):** `48 MATCH` có `single_id_in_pool` (`15` manual, `33` auto), `92 MATCH` thiếu ID (`28` manual, `64` auto), `24 NO_MATCH` có `single_id_absent_from_pool` (`2` manual, `22` auto), `151 NO_MATCH` thiếu ID (`35` manual, `116` auto), `0` conflict.
- **Test (`248`):** `30 MATCH` có `single_id_in_pool` (`17` manual, `13` auto), `116 MATCH` thiếu ID (`27` manual, `89` auto), `13 NO_MATCH` có `single_id_absent_from_pool` (`8` manual, `5` auto), `89 NO_MATCH` thiếu ID (`28` manual, `61` auto), `0` conflict.

### 4.3. Bảng Ablation toàn corpus (Thăm dò trên cùng pool, split `v1/v3` và `train_sample` `586.256` cặp / `35.071` dương)

Độ bao phủ đặc trưng mới trước khi fit:
- **Valid:** `315/315` entry có năm và tác giả đầu; nhưng trên `140` cặp `MATCH` chỉ có **`97/140 (69.3%)`** trùng năm (`43/140 = 30.7%` lệch năm).
- **Test:** `245/248` entry có năm, `248/248` có tác giả đầu; trên `146` cặp `MATCH` chỉ có **`89/145 (61.4%)`** trùng năm (**`56/145 = 38.6%` lệch năm**, `1` thiếu).

| Estimator & Cấu hình | Valid `all` / `match` (manual \| auto) | Test `all` / `match` | Test manual (`all` / `match`) | Test auto (`all` / `match`) | Thắng/Hòa/Thua (Test) |
|---|---:|---:|---:|---:|---|
| **`lr-1-plain` · `7_base`** | `0.444444 / 1.000000` (`0.5375 / 1.0` \| `0.4128 / 1.0`) | `0.584677 / 0.993151` | `0.537500 / 0.977273` | `0.607143 / 1.000000` | — |
| **`lr-1-plain` · `+ first_author_match`** | `0.444444 / 1.000000` | `0.584677 / 0.993151` | `0.537500 / 0.977273` | `0.607143 / 1.000000` | `0 / 248 / 0` |
| **`lr-1-plain` · `+ year`** | `0.444444 / 1.000000` | `0.585685 / 0.994863` | `0.540625 / 0.982955` | `0.607143 / 1.000000` | `1 / 247 / 0` (`Hit@5: 1.0`) |
| **`lr-1-plain` · `+ first_author_match + year`** | `0.444444 / 1.000000` | `0.585685 / 0.994863` | `0.540625 / 0.982955` | `0.607143 / 1.000000` | `1 / 247 / 0` |
| **`xgb-d3` · `7_base`** | `0.444444 / 1.000000` | `0.584677 / 0.993151` | `0.537500 / 0.977273` | `0.607143 / 1.000000` | — |
| **`xgb-d3` · `+ first_author_match` / `+ year` / `+ both`** | `0.444444 / 1.000000` | `0.584677 / 0.993151` | `0.537500 / 0.977273` | `0.607143 / 1.000000` | `0 / 248 / 0` ở cả 3 biến thể |

*(Bằng chứng: `output/audit_m1_m3/m4_m3_diagnostics/full_corpus_diagnostics_and_ablation.json`.)*

---

## 5. Kiểm thử & phần còn chờ quyết định

### 5.1. Kiểm thử chạy sau commit cuối `e68250f`
1. `M1 + M2-audit + full M3` (`TMPDIR=/private/tmp /Users/huynhduynguyen/miniconda3/envs/arxiv-project/bin/python -m pytest -q tests/test_reference_dates.py tests/test_account_progress.py tests/test_retry_and_notebook.py tests/test_m2_audit_regressions.py tests/test_m3_*.py`):
   - **289 passed, 13 skipped, 129 subtests passed** (exit code `0`).
2. `Full M2 suite` (`TMPDIR=/private/tmp /Users/huynhduynguyen/miniconda3/envs/arxiv-project/bin/python -m pytest -q tests/test_m2_*.py`):
   - **774 passed, 37 skipped, 133 subtests passed, 1 failed** — `TestFiveProvenGroups.test_s18_05_independent_scientific_paper_in_docs_directory` (lỗi có sẵn trên `16d4c62` do quy tắc `docs/` tại `src/m2/gather.py:64`, không do bản vá `src/m2/bib.py`).

### 5.2. Hạng mục còn chờ tại thời điểm audit
- **Q&A về M3:** cần chốt mẫu số chính thức (`all` vs `match-only`) và việc có phải rà/thay 20 bài manual để đạt `>= 20 MATCH/bài` hay không trước khi xây dựng tập gán tay độc lập mới và đánh giá lại M3 sau sửa M2 toàn 12 account.
- **Re-run M2 + M3 toàn 12 account:** đã chứng minh thành công quy trình trên 100% bài của `Danh/acc02` (`1.667` bài chạy trong `~29,7 s`). Việc chạy lại toàn bộ 12 account (`11` gói `transport` còn lại) và re-build pack M3 để đo mức tăng MRR@5 toàn cục sau sửa M2 hoàn toàn khả thi về kỹ thuật, chỉ nên chạy sau khi nhóm chốt phạm vi Q&A.
- **Thử nghiệm `citation sentence` / `*_by_ref`:** chưa chạy ở vòng này vì ưu tiên khóa bản vá M2, audit `22` ca M1 và chạy ablation metadata chuẩn trên toàn corpus (`7_base` đã bão hòa `140/140` valid và `145/146` test).

---

## 6. Diff cuối (`git diff 16d4c62 -- src/`) & Lệnh tái lập

```bash
# 1. Xem 2 commit M2 cục bộ và diff mã nguồn
git log --oneline 16d4c62..HEAD
git diff 16d4c62 -- src/

# 2. Chạy suite M1, M2-audit và toàn bộ M3 sau e68250f
TMPDIR=/private/tmp /Users/huynhduynguyen/miniconda3/envs/arxiv-project/bin/python -m pytest -q \
  tests/test_reference_dates.py tests/test_account_progress.py tests/test_retry_and_notebook.py \
  tests/test_m2_audit_regressions.py tests/test_m3_*.py

# 3. Chạy full M2 suite trên macOS
TMPDIR=/private/tmp /Users/huynhduynguyen/miniconda3/envs/arxiv-project/bin/python -m pytest -q tests/test_m2_*.py

# 4. Đối chiếu artifact các bước đã chạy
ls -la output/audit_m1_m3/m2_full_danh_acc02/ \
       output/audit_m1_m3/m2_coverage_and_ids/ \
       output/audit_m1_m3/m4_m3_diagnostics/ \
       outputs/audit_m1_m3/m3_baseline_replay/
```
