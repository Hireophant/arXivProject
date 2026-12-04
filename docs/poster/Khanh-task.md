# Khánh — Cleaning, labeling/gán nhãn và ví dụ cho poster

Cập nhật 01/12/2026 theo gói cuối **`m3_submission_rebuild_20261130`**. Đọc [nguồn và số liệu chung](README.md). Khánh phụ trách trọn phần nội dung **làm sạch, labeling/gán nhãn thủ công và tự động, định dạng nhãn, quy mô và ví dụ**. Danh chuẩn bị tổng quan/sản phẩm; phần nghiệp vụ nhãn và giải thích nhãn do Khánh tự viết, kiểm và trình bày.

**Trạng thái bàn giao ngày 02/12/2026.** Khánh đã hoàn thành nội dung cho ba ô cột trái của poster A2 (`poster-a2.html#card-cleaning-title` trong thư mục lưu ngoài repo), [ghi chú đối chiếu](#hai-mục-trong-danh-mục-tài-liệu-tham-khảo-của-cùng-một-bài) và [lời thuyết trình](#lời-trình-bày-của-khánh-khoảng-12-phút). Số liệu 30/11 dùng kết quả nhóm đã công bố trong repo. Hai ví dụ đã được đối chiếu trực tiếp với nguồn TeX và cả 56 ứng viên. Phạm vi kiểm trực tiếp của từng phiên dữ liệu được ghi ở cuối mục **Quy mô và phạm vi kiểm**.

## 1. Trình bày cleaning thực tế

- [x] Đã mô tả quy tắc chuẩn hóa tiêu đề, khóa tác giả và rút arXiv ID. Đã chạy cleaner v2 trên mục sách và các reference cục bộ, đối chiếu cách áp dụng trong gói 30/11 với [bản ghi của Nguyên](Nguyen-task.md).
- [x] Chọn một entry thật, ghi `arxiv_id` bài trích dẫn + `citation_key`, làm bảng trước/sau cho 2–3 trường thay đổi đáng kể. Giữ bản gốc để truy lại; giải thích missing flags và ID xung đột nếu có. Dùng cùng ca với Nguyên khi phù hợp.

## 2. Giải thích quy trình gán nhãn

- [x] Viết cách gán manual, bằng chứng đối chiếu và kiểm chéo: người gán xem gì, người kiểm xác nhận thế nào, xử lý bất đồng ra sao. Chỉ ghi tên người trực tiếp gán/kiểm khi có bằng chứng; không suy từ tên CSV sang đóng góp cá nhân.
- [x] Đã mô tả cascade, ghi ngưỡng của các phiên v1 và v3-review theo cấu hình tương ứng. Với gói 30/11, biên bản nhóm xác nhận 90.000 nhãn automatic và một mục train chuyển sang MATCH sau khi kiểm URL nguồn.
- [x] Mô tả phạm vi kiểm nhãn. READY xác nhận gói qua validator, còn nhận định về kiểm thủ công cần dựa trên số mục, cách chọn mẫu và provenance. [Nguồn gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

## 3. Định dạng nhãn bắt buộc phải thấy trên poster

Đề yêu cầu trình bày định dạng nhãn cả trên poster và repo; chỉ ghi “có manual và automatic” là chưa đủ.

- [x] Làm bảng hoặc sơ đồ hai trường hợp trong cùng publication: **MATCH** có một candidate đúng nhận 1, còn lại 0; **NO_MATCH** có cả hàng candidate bằng 0. PENDING/chưa nhãn không tham gia train/metric; không tự chuyển thành negative.
- [x] Trình bày một dòng nhãn thực tế, dùng key `(arxiv_id, citation_key)` và các trường `status`, `groundtruth_arxiv_id`, `label_source`. Chú thích ngắn `evidence`, `annotator`, `reviewer`, `rule_version` để truy nguồn. Ground truth rỗng phải đọc cùng status.
- [x] Phân biệt entry có nhãn, số cặp entry–candidate và số dòng predictions. Đã đối chiếu quy ước NO_MATCH/MRR@5 với [phần Khang](Khang-task.md).

## 4. Chuẩn bị bảng quy mô và đối chiếu yêu cầu

Nguồn dữ liệu: [Tổng hợp nhãn và split của gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

| Pool | Bài | Mục có nhãn | MATCH | NO_MATCH |
|---|---:|---:|---:|---:|
| Manual v2 | 20 | 1.299 | 858 | 441 |
| Automatic | 1.998 | 90.000 | 35.394 | 54.606 |
| Tổng | 2.018 | 91.299 | 36.252 | 55.047 |

- [x] Viết caption về 20 bài gán tay và 1.998 bài gán tự động. Trong gói cuối, cả 20 bài manual có ít nhất 20 MATCH, thấp nhất là 26. Automatic phủ 1.998/19.980 = 10% số bài ngoài nhóm manual.
- [x] Đã đối chiếu quy mô và tỷ lệ phủ của gói 30/11 với biên bản nhóm. Đã đếm PENDING, khóa thiếu và khóa trùng trên toàn bộ phiên bàn giao có file cục bộ. Bảng dưới ghi rõ snapshot, mẫu số và phạm vi áp dụng.

## 5. Chọn ví dụ và hoàn thiện nội dung

- [x] Đã xác minh MATCH `2602.03378 / CaNeGui09 → 0709.1163` từ TeX và reference. Nhãn manual ở dòng 189 của gói 30/11 dẫn theo [ghi chú đối chiếu của Nguyên](Nguyen-task.md). Hash của các nguồn đã mở trực tiếp được ghi bên dưới.
- [x] Chọn một **NO_MATCH đã xác minh**, giải thích vì sao không có reference tương ứng trong candidate pool cùng bài. Không dùng một ca chỉ thiếu metadata làm bằng chứng chắc chắn NO_MATCH.
- [x] Chuẩn bị đoạn cleaning, bảng trước/sau, sơ đồ nhãn, bảng quy mô, ca MATCH/NO_MATCH và caption/nguồn; chọn bản rút gọn vừa poster, giữ phần chi tiết làm ghi chú.
- [x] Chuẩn bị lời trình bày 1–2 phút về cleaning, manual/automatic, số cặp dương và NO_MATCH. Đã đưa nội dung vào poster HTML chung và kiểm bản in thử một trang A2 dọc. Ba ô của Khánh hiển thị đủ chữ, bảng và sơ đồ.

**Bước duyệt của nhóm.** Bản đã kiểm là poster HTML và bản in thử một trang A2 dọc. Sau khi ghép bản PowerPoint nộp, nhóm cần kiểm ba ô của Khánh trên slide cuối. [Yêu cầu nộp poster](README.md#yêu-cầu-đề-và-điều-kiện-hoàn-thành).

## Hai mục trong danh mục tài liệu tham khảo của cùng một bài

Bài trích dẫn `2602.03378` có 90 mục trong kết quả thu thập references. M1 ghi nhận đã đọc hết các trang và giữ 56 reference có arXiv ID. Tập 56 ID trong dữ liệu thu thập trùng với tập 56 ID phân biệt trong shard references. Cả 56 đều có tiêu đề và khóa tác giả dùng được. Với bài này, đầu vào cho bước rebuild DOI trả về `has_doi=False` và `has_missing_date=False` theo điều kiện chọn bài của script. Bảng feature của nhóm cũng ghi 56 ứng viên cho bài này ở snapshot cuối. [Mã rebuild M1](../../scripts/rebuild_m1_doi_references.py) · [Đối chiếu của Nguyên](Nguyen-task.md).

| Khóa BibTeX | Bằng chứng trong bản TeX gốc | Đối chiếu với cùng 56 ứng viên |
|---|---|---|
| **CaNeGui09** · MATCH | `main.tex`, dòng 1216. Castro Neto, Guinea, Peres, Novoselov và Geim, *The electronic properties of graphene*, Rev. Mod. Phys. **81** (2009). | Reference `0709.1163` có cùng tiêu đề sau chuẩn hóa. Hai khóa tác giả chung là `guinea f` và `geim ak` theo feature của gói cuối. Bản ghi nguồn M1 còn có DOI `10.1103/RevModPhys.81.109`. Có một cặp dương và 55 cặp âm. |
| **ReSi78** · NO_MATCH | `main.tex`, dòng 1284. M. Reed và B. Simon, *Methods of Modern Mathematical Physics, vol IV: Analysis of Operators*, Academic, 1978. | Cuốn sách có mặt trong danh sách đầy đủ 90 references nhưng bản ghi của nó không có arXiv ID. Đã đối chiếu tiêu đề và tác giả của cả 56 ứng viên có ID. Không ứng viên nào có tiêu đề của cuốn sách hoặc họ Reed hay Simon. Cả 56 cặp đều âm. Đây là kết luận từ nguồn và pool. Dòng nhãn lưu cho `ReSi78` trong rebuild còn chờ đọc. |

**Tách sửa parser khỏi cleaning.** Với `CaNeGui09`, việc đưa tên bài từ trường tạp chí về trường tiêu đề là chỉnh sửa M2 đối chiếu TeX, được nhóm định vị ở dòng 265 của `accepted_m2_edits.jsonl`. Sau đó cleaner M3 chuẩn hóa tiêu đề của hai phía. Bảng dưới minh họa riêng bước M3 bằng mục sách `ReSi78` từ shard BibTeX cục bộ. [Đối chiếu M2](Nguyen-task.md) · [Cleaner v2](../../src/matching/cleaning.py).

| Trường | Trước `clean_entry` | Sau `clean_entry(..., version="v2")` |
|---|---|---|
| `title` → `title_clean` | Methods of Modern Mathematical Physics, vol IV: Analysis of Operators | methods of modern mathematical physics, vol iv: analysis of operators |
| `authors` → `author_keys` | `["M. Reed", "B. Simon"]` | `["reed m", "simon b"]` |

Ở mục này, `title_missing`, `authors_missing` và `authors_incomplete` đều là `false`. `cited_arxiv_ids=[]` vì các trường URL, journal và DOI không cung cấp dấu hiệu arXiv hợp lệ. Cleaner giữ các trường gốc, bóc wrapper LaTeX, chuẩn hóa Unicode, chữ hoa/thường và khoảng trắng ở tiêu đề BibTeX lẫn reference. Với tác giả, nó khử khóa lặp và sắp khóa theo thứ tự. Danh sách dùng được nhưng bị rút gọn có thể bật `authors_incomplete`; khi không còn khóa dùng được thì `authors_missing=true`. Nếu thấy nhiều ID khác nhau trong một mục, cleaner giữ toàn bộ ID và feature `arxiv_id_signal` bằng 0. [Cleaner](../../src/matching/cleaning.py) · [Feature](../../src/matching/features.py).

### Cách truy lại hai ví dụ

- Mở ZIP transport của Nguyen/acc03, mã gói `0ce21fca7faff8e2c3a3fbb44bcecec452d269c0357e0a791e712fcc5c472a2f`. Trong ZIP, mở `2602-03378/sources/v1/main.tex` (SHA-256 `2de4d160f4149f5bf1fe99723790e3bea590cf864ac93a125f9ea322221b87c7`), `2602-03378/references_all.json` (`908b1c1f5c8055d873a1f07fec0b7542f92727d65b8640edb21ecc43af658109`) và `2602-03378/reference_result.json` (`dbffc53fd1e4b11b7b670798b96bcd4661e4803bf099c3a71f551c7b1346b48b`). Sổ bàn giao 12 account (`docs/milestone3/NGUON_12_ACC_M3.csv` trong thư mục lưu ngoài repo).
- Trong `data-M3/workspace/m3-khanh-handoff-20261119/corpus/tables/`, lọc hai shard `bibtex/Nguyen-acc03.parquet` (SHA-256 `ff640dcb0635dff1f7642ead2b62a29d1d7b27a07fe65bf21b2fcce520469f3b`) và `references/Nguyen-acc03.parquet` (`6c552a4b6b1bc7839726c3aa4331bea99a1f0a4cc12c5efea23bd37841e5a203`) theo bài. Chạy `clean_entry` trên `ReSi78`, `clean_reference` trên cả 56 references. So tên sách và hai họ tác giả với từng ứng viên. Đây là hash các đầu vào cục bộ đã đọc.
- Với **MATCH**, bản ghi kiểm tra của Nguyên định vị dòng **189** (đếm từ 1, sau giải nén) trong `submission/model_run/labels.jsonl.gz` của gói cuối. Các trường dưới đây được trích theo bản ghi kiểm tra đó. Trong checkout hiện tại, `data-M3/handoff/khang-model/` mang snapshot `30c89849…` và selection `e77da9aa…`. Gói cần đối chiếu mang snapshot `07b71953…` và selection `c19e67b2…`. [Bản ghi kiểm tra của Nguyên](Nguyen-task.md) · [Định danh đầy đủ của gói cuối](README.md).

## Gán nhãn và đọc một dòng nhãn

**Manual.** Người gán đọc nguyên mục BibTeX, kiểm tra đã có đủ pool của bài, rồi so arXiv ID, tiêu đề, tác giả và nguồn trích dẫn khi cần. Một định danh đúng trong pool cho MATCH. Với NO_MATCH, người gán phải có căn cứ loại toàn bộ pool. Người kiểm tự đối chiếu lại, ghi bằng chứng cùng kết luận. Nếu hai bên bất đồng, giữ PENDING và lý do cho đến khi thống nhất trên nguồn. Biên bản cuối ghi nhận sáu mục được Nguyên review. Muốn quy một mục cụ thể cho cá nhân phải đọc trường provenance của chính dòng đó. [Quy trình manual và kiểm chéo](../milestone3/task-1311/KHANH_CLEANING_LABELLING.md#3-kh2--hướng-dẫn-gán-nhãn-và-kiểm-chéo) · [Biên bản gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md).

**Automatic.** Cascade lấy ID trực tiếp nếu bằng chứng nhất quán, sau đó xét tiêu đề giống hệt kèm họ tác giả đầu, tiếp đến là tiêu đề gần giống kèm khóa tác giả chung. Nhiều ứng viên hợp lý, ID mâu thuẫn hoặc dữ liệu chưa đủ được chuyển sang bước rà lại. Phiên train `khanh-cascade-m3-v1` ghi Jaccard theo từ ≥0,90 và bỏ điều kiện năm. Script `khanh-cascade-m3-v3-review` có bước phân xử bổ sung, trong đó một nhánh fuzzy xét đồng thời Jaccard theo từ và theo bộ ba ký tự, số từ và tác giả chung. Cụ thể, với ít nhất bốn từ và có tác giả chung, nhánh này nhận (từ ≥0,85 và cụm ba ký tự ≥0,85) hoặc (từ ≥0,77, cụm ba ký tự ≥0,87 và thỏa điều kiện năm). Cần đúng một ứng viên qua các phép thử để nhánh đó chốt MATCH. Bản historical `automatic-v3-final-manifest.json` tự ghi phạm vi trước review. **Kết quả gói 30/11** là 90.000 mục automatic, trong đó một mục train đổi từ NO_MATCH thành MATCH khi URL trong source xác nhận ứng viên. Cần đọc `rule_version` và `evidence` từng dòng để gắn ngưỡng với quyết định cụ thể trong gói cuối. Manifest trước review (`data-M3/handoff/khanh-20261121/automatic-v3-final-manifest.json` trong thư mục lưu ngoài repo) · Quyết định freeze v1 (`data-M3/handoff/khanh-20261121/rule_freeze_v1.json` trong thư mục lưu ngoài repo) · [Mã phân xử v3](../../scripts/adjudicate_v3.py) · [Biên bản rebuild](../milestone3/KICH_BAN_HOP_TEAM_20261201.md).

| `arxiv_id` | `citation_key` | `status` | `groundtruth_arxiv_id` | `label_source` |
|---|---|---|---|---|
| 2602.03378 | CaNeGui09 | MATCH | 0709.1163 | manual |

Đây là năm trường của mục train do Nguyên định vị ở dòng 189. `evidence` lưu căn cứ, `annotator` ghi người hoặc rule gán, `reviewer` ghi người kiểm khi có, `rule_version` nhận diện phiên bản quy tắc. Bảng chỉ trích các trường có nguồn. [Đối chiếu dòng nhãn](Nguyen-task.md) · [Schema LabelRow](../../src/matching/contracts.py).

| Trạng thái một entry | Ứng viên A | Ứng viên B | Ứng viên C | Ý nghĩa |
|---|---:|---:|---:|---|
| MATCH, đích B | 0 | 1 | 0 | Có đúng một cặp dương trong pool của bài. |
| NO_MATCH, đích null | 0 | 0 | 0 | Mọi cặp đều âm. Entry vẫn vào mẫu số MRR@5 với đóng góp 0. |
| PENDING, đích null | — | — | — | Chưa có quyết định. Cả PENDING và entry chưa gán đều nằm ngoài train và metric. |

Sơ đồ có ba ứng viên minh họa. Với dữ liệu thật, **entry**, **cặp entry–candidate** và **dòng prediction** có đơn vị khác nhau. Trong gói cuối có 91.299 entry được gán và 91.299 dòng prediction, mỗi dòng chứa tối đa năm ID được xếp hạng. Riêng train có 90.423 nhãn, từ đó lấy mẫu 591.800 cặp để fit. [Mẫu số và split của nhóm](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số) · [Quy ước chấm của Khang](Khang-task.md).

## Quy mô và phạm vi kiểm

Caption cho bảng ở mục 4 và trên poster. Trong 20.000 bài, 20 bài gán tay có tổng cộng 1.299 mục. Cả 20 đạt quota ≥20 MATCH/bài, thấp nhất là 26. Nhóm gán tự động phủ 1.998/19.980 = 10% số bài còn lại, với 90.000 mục. Hai nguồn cộng thành 36.252 MATCH + 55.047 NO_MATCH = 91.299 quyết định. Tổng hai trạng thái bằng toàn bộ số mục có nhãn đã báo cáo. [Bảng quy mô và split](README.md).

**Phạm vi kiểm tay.** Trong pilot ngày 15/11, Khánh đã kiểm 30 trong 33 mục của một bài train. Mẫu lấy ngẫu nhiên không hoàn lại từ khóa đã sắp xếp, seed 42. Có 29/30 quyết định ban đầu khớp kết quả kiểm và một NO_MATCH được sửa thành MATCH. Đây là kết quả của mẫu pilot. Trạng thái READY của gói nộp xác nhận validator đã kiểm các bảng. Với gói cuối, biên bản cung cấp tổng nhãn và các lần review nêu trên. Các số tổng không đủ để phát hiện một khóa thiếu bị bù bởi một khóa trùng. [Phiếu và kết quả pilot](../milestone3/task-1311/KHANH_CLEANING_LABELLING.md#8-kết-quả-khánh-kiểm-thủ-công-đủ-30-entries) · [Biên bản READY](../milestone3/KICH_BAN_HOP_TEAM_20261201.md).

**Kiểm trực tiếp phiên bàn giao lịch sử.** Snapshot `30c89849…`, selection `e77da9aa…`. SHA-256 của JSONL sau giải nén khớp `inputs.labels_hash` (`01d566932486d560d37f9e4fb42021975e947e53a9742ab60561b6574eadc99e`). Đã kiểm hash các shard BibTeX, rồi so từng khóa `(arxiv_id, citation_key)` với danh sách manual đã khóa hoặc toàn bộ khóa BibTeX thuộc các bài automatic đã chọn. Phép kiểm bao phủ toàn bộ 90.400 dòng của phiên này. Manifest nhãn lịch sử (`data-M3/handoff/khang-model/run_manifest.json` trong thư mục lưu ngoài repo) · [Selection đã khóa](https://github.com/Hireophant/arXivProject/blob/d746ccd5db7d6008c5555219a777064deb5125db/data-M3/handoff/khang-20261120/locked/selection_manifest.json).

| Pool lịch sử | Khóa cần có | Dòng nhãn | Khóa thiếu | Khóa ngoài danh sách | Dòng trùng khóa | PENDING |
|---|---:|---:|---:|---:|---:|---:|
| Manual | 400 | 400 | 0 | 0 | 0 | 0 |
| Automatic | 90.000 | 90.000 | 0 | 0 | 0 | 0 |

**Giới hạn đối với gói 30/11.** Nhóm đã ghi nhận tổng 91.299 quyết định và vị trí dòng nhãn của ca graphene. Khi thiếu file gốc, các phép sau vẫn chưa được chạy lại độc lập trên snapshot `07b71953…`: tính hash file nhãn, đọc nguyên văn các trường provenance, kiểm phiên bản rule của từng dòng, so tập khóa để đếm khóa thiếu/trùng/PENDING và chạy lại cleaner trên đúng shard rebuild. Vì vậy poster dùng số liệu của nhóm cho gói cuối. Bảng kiểm 90.400 dòng phía trên chỉ áp dụng cho phiên lịch sử. [Định danh gói cuối](README.md) · [Runner đọc nhãn](../../scripts/run_m3_khang.py).

## Lời trình bày của Khánh (khoảng 1–2 phút)

> Mỗi mục BibTeX đặt ra một câu hỏi: trong danh sách reference của bài đang xét, có công trình nào đúng với mục này không? Đầu tiên, nhóm đưa tiêu đề và tên tác giả về dạng dễ so sánh. Ví dụ, tên “M. Reed” trở thành khóa “reed m”. Đây là bước cleaning. Gán nhãn là bước quyết định ứng viên nào đúng, nếu có.
>
> Với 20 bài gán tay, người gán so mục gốc với các ứng viên của chính bài đó và ghi bằng chứng để người kiểm đối chiếu. Với 1.998 bài gán tự động, quy tắc xét arXiv ID, rồi đến tiêu đề và tác giả. Trong lần dựng gói cuối, kiểm lại một URL trong nguồn đã giúp sửa một nhãn train thành MATCH.
>
> Hai mục trên poster thuộc cùng một bài, với 56 ứng viên. Mục graphene khớp tiêu đề của bài 0709.1163 và có tác giả chung. Vì vậy đúng một cặp nhận 1. Cũng trong danh mục tài liệu ấy, Reed và Simon được trích dẫn cho một cuốn sách. Cả 56 ứng viên đều khác cuốn sách, nên tất cả nhận 0. Một mục chưa đủ căn cứ thì giữ PENDING và chưa đưa vào huấn luyện hay chấm điểm.
>
> Tổng cộng có 91.299 mục đã gán nhãn. Đó là số mục BibTeX. Mỗi mục có thể tạo nhiều cặp để học nhưng chỉ có một dòng dự đoán.
