# Đánh giá trực tiếp Milestone2.zip — 15/11/2026

**Kết luận: đầu ra trên corpus tốt hơn ZIP Schema17/8/7 về độ phủ và số bài bàn giao, không thấy tụt trạng thái hay mất field thành rỗng trong các phép đối chiếu đã chạy. Nhưng code vẫn tái hiện đủ năm nhóm lỗi của review Schema18 trước; lượt Colab này dùng ít RAM hơn Schema17, mất nhiều thời gian hơn. Không kết luận đã sửa hết lỗi hoặc tối ưu mọi mặt.**

## 1. Nguồn và xác thực lượt chạy

- Đọc trực tiếp `/Users/danhtruongnguyenthanh/Desktop/Milestone2.zip`, ZIP ngoài chứa `full.tar.gz`, report và stats. ZIP CRC hợp lệ; stats ngoài ZIP bằng byte với stats trong tar.
- Snapshot preparation: `f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9`, giống mốc so sánh.
- Receipt: `m2-20261115070729-05553805`; Schema18; revision **bdf6664e0450d4d0c3e1674964349f47fc1a3707**, dirty=false; Colab CPU, 2 CPU, 4 workers, Python3.13.18, pyarrow22.0.0, bibtexparser1.4.4.
- 1.667 papers / 2.226 versions; 1.667 processed, 0 skipped, 0 paper-task failures. Cờ force=false không có nghĩa đã resume thiếu bài: skipped thực tế bằng0.
- Nhánh local `Danh-test-M2`, HEAD đúng revision receipt. SHA256 bốn file source M2 được review giống trạng thái review Schema18 trước đó.
- Đã chạy lại toàn corpus từ preparation trên code hiện tại vào thư mục mới: **5.001/5.001 artifact JSONL khớp byte với ZIP Colab**.
- Stats per-paper có 4 khác biệt gather giữa Colab Linux và lượt local Mac: `2606-15821`, `2606-16610`, `2606-17074`, `2606-17127`; liên quan spelling hoa/thường của đường dẫn used/unused. Không khác artifact, trạng thái, unresolved hoặc hash nội dung. Không tuyên bố toàn bộ stats byte-identical. Chi tiết giữ trong `independent_reproduction.json`.

## 2. So sánh trực tiếp các ZIP

| Chỉ số | 12/11 02:41 Schema7 | 12/11 12:00 Schema8 | 14/11 Schema17 | ZIP mới Schema18 |
|---|---:|---:|---:|---:|
| Papers / versions | 1667 / 2226 | 1667 / 2226 | 1667 / 2226 | 1667 / 2226 |
| Export-ready papers | 1384 | 1390 | 1399 | **1463** |
| Parsed versions | 1780 | 1792 | 1803 | **1875** |
| Partial versions | 342 | 330 | 319 | **247** |
| Failed versions | 1 | 1 | 1 | **1** |
| Unresolved key-version | 10424 | 10411 | 10378 | **10276** |
| Elements sau dedup | 785149 | 785496 | 783918 | **783920** |
| Bib rows toàn working output | 62709 | 62738 | 62732 | **62826** |
| Parse time, s | 323.448 | 357.679 | 312.518 | **342.400** |
| Total parse+export, s | 344.935 | 379.541 | 333.620 | **365.234** |
| Peak RSS, MiB | 670.027 | 681.820 | 740.676 | **677.047** |

Đã đọc toàn bộ 5.001 artifact của **từng** ZIP Schema7/8/17 để so với ZIP mới, không chỉ lấy headline từ report:

| Baseline | Bài thay đổi artifact | Bài giữ nguyên toàn bộ artifact | Thêm ready | Mất ready | Parsed version tụt trạng thái |
|---|---:|---:|---:|---:|---:|
| Schema7 | 325 | 1342 | 79 | **0** | **0** |
| Schema8 | 192 | 1475 | 73 | **0** | **0** |
| Schema17 | 58 | 1609 | 64 | **0** | **0** |

So với Schema17: 72 versions partial→parsed, 247 vẫn partial; 1.803 parsed cũ giữ parsed; 12 blocked_input, 91 empty_no_tex, 1 failed giữ nguyên. Tổng unresolved giảm102. Không có entry **cùng exact key** bị mất field vốn nonempty thành rỗng khi so với Schema7/8/17. Phép kiểm này không thay thế việc xác minh ngữ nghĩa của mọi title/author.

ZIP 11/11 Schema4 được đọc stats để làm mốc lịch sử: elements759135, bib62419, unresolved10519. Schema4 không có gate ready tương đương nên không tự gán số ready. ZIP08/11 là engine/layout cũ, không đưa vào bảng hiệu năng tương đương.

## 3. Những cải thiện chứng minh bằng bài thật

| Bài | Schema17 | ZIP mới |
|---|---|---|
| 2606-15769 | Thiếu Utagi2020Temporal/kumar, 56 bib rows, partial | Hết unresolved, 58 bib rows, parsed |
| 2606-16164 | 13 unresolved; bibliography chỉ1 row giả #1 | Hết unresolved, 15 bib rows, không còn #1, parsed |
| 2606-15753 | v4 partial, các v1–v3 parsed | Cả4 versions parsed, giữ52 bib rows |
| 2606-15845 | Thiếu LiuEtAL2024; 28 bib rows, partial | 29 bib rows, parsed |
| 2606-16918 | Partial do gate/root, không thiếu citation | Parsed, giữ17 bib rows |
| 2606-16300 | Thiếu novotny2012principles; 45 bib rows | Hết unresolved, 46 bib rows, parsed |

Cả **63 bài content/gate đã xác nhận lỗi M2** trong inventory cũ đều ready. Thêm2606-16300 đưa tổng tăng thành64.

Kiểm tra riêng88 case-key đã có bằng chứng: không còn unresolved. Trong đó87 key có entry exact; `rudnev2022nerfOSR` ở2606-17049 được dedup hợp lệ về `rudnev2022nerf` (hai record nguồn cùng tài liệu), citation xuất ra dùng canonical key có tồn tại. Đã kiểm trực tiếp rename map, không đánh nhầm việc dedup này thành mất tài liệu.

So Schema17 có62 artifact thay đổi trên58 bài. Trong nhóm1.399 bài ready cũ, chỉ5 artifact của3 bài thay đổi: bibtex2606-15980; cả3 artifact2606-16372; bibtex2606-16937. Không gọi toàn bộ đầu ra bài cũ là bất biến. Diff được giữ để kiểm tra;2606-16937 bỏ entry giả #1, không mất tài liệu thật.

Bốn key không còn giữ spelling cũ trong bibliography: hai #1 giả, một key là cả đoạn macro điều kiện JASA ở2606-16084, và `howell_2000_handbook` ở2606-17008. Trường hợp Howell có record thật dưới key `Howell_2000_Handbook`, title/author/year vẫn có; không kết luận giảm/mất reference chỉ bằng phép trừ tập key.

## 4. Toàn vẹn và bàn giao M3

Không phát hiện lỗi trong các kiểm tra: count/bytes/SHA256 artifact khớp stats, duplicate element ID/bib key, duplicate hierarchy edge, dangling edge, multiple parents, cycle hoặc số root hierarchy khác1 cho version có graph. Marker ready khớp stats; manifest loại đúng204 bài chưa ready.

Parquet kiểm bằng **multiset nội dung từng row**, không chỉ so tổng dòng:

| Dataset | JSONL ready | Parquet | Thiếu/thừa |
|---|---:|---:|---:|
| elements | 671290 | 671290 | 0 / 0 |
| hierarchy | 835177 | 835177 | 0 / 0 |
| bibtex | 59404 | 59404 | 0 / 0 |

Mỗi bảng30 shards. Không có row từ204 bài bị excluded lọt vào Parquet.

**Ready không đồng nghĩa tất cả có text:** có78 bài ready nhưng không có elements, trạng thái empty_no_tex được gate cho phép theo thiết kế. Số bài ready **có elements** là1.385, tăng từ1.321 của Schema17. Cả hai mốc cùng có78 bài zero-output này; không phải lỗi mới do sửa Schema18. M3 nên đọc các bảng Parquet; không được diễn giải1.463 là số bài đều có nội dung text.

## 5. Còn204 bài chưa ready: không gán toàn bộ thành lỗi M2

Đối chiếu ID với hồ sơ kiểm kê có bằng chứng đã lập cho268 bài:

| Nhóm phân loại chính trong inventory | Số bài còn lại |
|---|---:|
| Không tìm thấy định nghĩa bibliography key trong prepared input | 159 |
| Cần xác định root/tài liệu chính | 22 |
| Phụ thuộc TeX cần xem xét | 7 |
| M1/preparation chặn input | 10 |
| Thiếu file body | 1 |
| Backend/case chưa đủ cơ sở tự resolve | 5 |
| **Tổng** | **204** |

Đây là nhóm chính để tránh đếm trùng, không phải mọi bài chỉ có một triệu chứng. Không gọi toàn bộ204 là lỗi M1:22 root và5 backend vẫn cần quyết định dựa trên bằng chứng; cũng không ép M2 tự bịa dữ liệu để đưa chúng thành ready.

Version failed duy nhất vẫn là2606-15889/v1: thiếu `paper/main_final_body_arxiv.inc`, tree không có semantic content. Source thiếu từ trước; Schema18 đã ghi rõ missing include. Không có version failed mới trong lượt ZIP này. `errors.jsonl` rỗng phản ánh không có paper-task exception, không có nghĩa cả2.226 versions đều parsed.

Danh sách đủ204 bài kèm version status, unresolved count, manifest reason và phân loại cũ nằm trong `remaining_204.csv` / `remaining_204.json`.

## 6. Năm nhóm lỗi code trước đây vẫn còn, đã chạy lại

Code source khớp hash của lần review trước; đồng thời đã thực thi lại fixture trên HEAD đúng revision của ZIP. Kết quả giữ trong `current_fixture_recheck.json`:

| Nhóm | Kết quả tái hiện hiện tại |
|---|---|
| Parent crossref khi alias case | Parent→PARENT làm child mất journal/year vốn có |
| Collision qua nhiều .bib | gqa/Gqa thuộc hai record khác nhau vẫn tự chọn một cho GQA và đánh ready |
| Backend Biber | RequirePackage[backend=biber] + bibliographystyle trong macro chưa gọi vẫn bị nhận nhầm thành BibTeX |
| Declaration context | Mask theo dòng làm mất bibitem thật cùng dòng; declaration nhiều dòng vẫn lọt bibitem giả |
| Root trong docs | Hai manuscript khác nhau mất ambiguity khi một bản nằm trong docs/ |

**Đây là lỗi runtime có input/output tái hiện, nhưng chưa chứng minh chúng xảy ra trên bài thật cụ thể trong ZIP này.** Vì vậy kết luận đúng là corpus cải thiện, còn code chưa đáp ứng hết điều kiện regression của lần review trước. Không nói64 bài mới ready đều sai, cũng không nói pass corpus chứng minh không còn lỗi.

Vị trí code, input đầy đủ và hướng sửa từng nhóm: `docs/milestone2/REVIEW_SCHEMA18_20261115.md`, các mục S18-01…S18-05. Trong nhóm declaration, trường hợp nhiều dòng là lỗi còn tồn tại từSchema17; trường hợp nuốt entry thật cùng dòng là regression Schema18.

## 7. Hiệu năng: RAM tốt hơn Schema17, thời gian của lượt này cao hơn

So với ZIP Schema17:

- Parse312.518→342.400s: **+9,56%**.
- Export21.102→22.834s: **+8,21%**; handoff cũng tăng64 bài.
- Total333.620→365.234s: **+31.614s / +9,48%**.
- Peak RSS740.676→677.047MiB: **−8,59%**.

Hai receipt cùng Colab CPU2 core,4 workers và cùng phiên bản Python/dependencies; hostname/runtime khác nhau, mỗi bản chỉ có một lượt trong ZIP. Đây là chênh lệch quan sát được; chưa đủ tách chi phí code ra khỏi biến động máy Colab. Không khẳng định code chậm thêm đúng9,48%; cũng không nói yêu cầu thời gian không tăng đã được chứng minh.

So Schema8, tổng thời gian lượt mới thấp hơn379.541→365.234s, RAM thấp hơn681.820→677.047MiB. So Schema7, total và RAM lại cao hơn. Vì vậy không có kết luận mọi benchmark đều tốt hơn mọi bản cũ.

ZIP mới có receipt Colab thật đúng commit, **khác** với benchmark local gắn nhãn baseline17 nhưng chạy18 đã bị phát hiện trước. Lỗi baseline của script cũ không làm ZIP này thành kết quả giả; nó chỉ không thể dùng để bổ sung kết luận tốc độ giữa hai revision. Sau khi sửa các fixture, cần paired benchmark baseline thật, cùng input/config, nhiều lượt đổi thứ tự và kiểm output để nghiệm thu hiệu năng.

## Evidence

Thư mục `data/m2_zip_schema18_20261115_review/` chứa:

- `archive_comparison.json`: metrics các ZIP, mọi chuyển trạng thái, toàn bộ artifact thay đổi và key/field đối chiếu.
- `integrity_parquet.json`: kiểm toàn vẹn và đối chiếu nội dung Parquet.
- `independent_reproduction.json`: đối chiếu5001 artifact với lượt chạy lại,4 khác biệt stats đường dẫn.
- `source_verification.json`: commit và source hash.
- `case_key_check.json`: kiểm88 key và canonical rename.
- `current_fixture_recheck.json`: tái hiện năm nhóm lỗi còn lại.
- `remaining_204.csv`, `remaining_204.json`, `remaining_summary.json`: không bỏ sót bài excluded.
- `schema17_bib_changes.diff`, `schema17_receipt.json`, `outer_m2_stats.json`, `outer_Danh_m2_report.txt`.
- `inspect_archives.py`, `validate_outputs.py`: script kiểm tra archive và nội dung. Log lượt tái chạy giữ tại `/tmp/m2-latest-zip-review-20261115/independent18.log`.

Không sửa source M2, không commit/push trong lần đánh giá này.
