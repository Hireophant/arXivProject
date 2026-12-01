# Nguyên — Bảy đặc trưng và phân tích minh họa

Nguồn poster là gói cuối `m3_submission_rebuild_20261130`, đã khóa split và đạt READY. [Bàn giao gói cuối](../../output/m3_submission_rebuild_20261130/HANDOFF.md) · [Tổng hợp cho buổi họp](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

## Nội dung đặt lên poster

### 7 đặc trưng, 291/291 đáp án ở hạng 1

Trên split test đã khóa, Logistic Regression và baseline đều đưa **291/291 mục MATCH** lên hạng nhất. Tính trên **toàn bộ 428 mục test có nhãn**, gồm cả 137 mục NO_MATCH, hai ranker cùng đạt **MRR@5 = 0,679907**. [Kết quả test gói cuối](../../output/m3_submission_rebuild_20261130/submission/model_run/heldout_comparison.json).

Mỗi hàng đầu vào là một cặp giữa **mục BibTeX** và **ứng viên có arXiv ID** trong cùng bài trích dẫn. Logistic Regression dùng bảy đặc trưng để chấm điểm từng cặp và xếp hạng các ứng viên cho mỗi mục BibTeX.

**Thiết kế bám sát cách metadata sai lệch.** So khớp theo từ và theo cụm ba ký tự để xử lý khác biệt cách viết tiêu đề. Dùng coverage để nhận ra danh sách tác giả rút gọn và Jaccard để đo mức trùng của cả hai danh sách. Hai cờ báo thiếu giữ lại thông tin về trường rỗng. Một arXiv ID rõ ràng cho tín hiệu trực tiếp, còn ID xung đột được xử lý trung tính.

**Kết quả trên validation.** Với cùng dữ liệu, baseline và 10 cấu hình đã fit cùng đạt **258/448 = 0,575893 MRR@5**. Mô hình được khóa là Logistic Regression với 7 đặc trưng. [Kết quả validation](../../output/m3_submission_rebuild_20261130/submission/model_run/validation.json).

**Bảng 1. Bảy đặc trưng trên mỗi cặp** `(arxiv_id, citation_key, ref_arxiv_id)`. Bảng định nghĩa gồm 7 dòng, áp dụng cho từng cặp. [Mã tính feature](../../src/matching/features.py) · [Model freeze của gói cuối](../../output/m3_submission_rebuild_20261130/submission/model_run/frozen.json).

| Đặc trưng | Cách tính | Tín hiệu dùng để làm gì |
|---|---|---|
| `title_jaccard` | Từ chung / tổng số từ phân biệt của hai tiêu đề. | Đo mức trùng từ, kể cả khi đổi thứ tự. |
| `author_jaccard` | Khóa tác giả chung / tổng số khóa phân biệt của hai bên. | Đo độ trùng của cả hai danh sách khi tiêu đề gần nhau. |
| `arxiv_id_signal` | ID duy nhất trùng: +1. ID duy nhất khác: −1. Thiếu hoặc xung đột ID: 0. | Tận dụng mã định danh trực tiếp khi BibTeX có một ID rõ ràng. |
| `title_missing` | 1 nếu ít nhất một bên thiếu tiêu đề, còn lại 0. | Phân biệt thiếu tiêu đề với có tiêu đề nhưng điểm trùng bằng 0. |
| `authors_missing` | 1 nếu ít nhất một bên thiếu khóa tác giả dùng được, còn lại 0. | Phân biệt thiếu tác giả với hai danh sách có đủ dữ liệu nhưng không trùng. |
| `title_char_3gram` | Bộ ba ký tự chung / tổng số bộ ba phân biệt, sau khi chỉ giữ chữ và số. | Nhận ra phần tên bài vẫn giống khi cách tách từ hoặc chính tả khác. |
| `author_coverage` | Khóa tác giả chung / số khóa của bên có ít khóa hơn. | Nhận ra một danh sách rút gọn nằm trong danh sách kia. |

*Quy ước.* Mẫu số bằng 0 cho điểm 0. Thiếu tiêu đề hoặc tác giả làm cả hai điểm tương đồng của trường đó bằng 0.

**Bảng 2. Từ sửa metadata đến xếp đúng** `(2602.03378, CaNeGui09)`. Hiển thị 2/56 ứng viên của một mục train có nhãn MATCH manual trong gói cuối. [Biên bản sửa M2](../../output/m3_submission_rebuild_20261130/submission/accepted_m2_edits.jsonl) · [Predictions gói cuối](../../output/m3_submission_rebuild_20261130/submission/model_run/predictions/predictions.parquet).

| Đặc trưng | `0709.1163` · đúng, hạng 1 | `0907.2021` · sai, hạng 2 |
|---|---:|---:|
| `title_jaccard` | **1,000** | 0,222 |
| `author_jaccard` | **0,250** | 0,000 |
| `arxiv_id_signal` | 0 | 0 |
| `title_missing` | 0 | 0 |
| `authors_missing` | 0 | 0 |
| `title_char_3gram` | **1,000** | 0,367 |
| `author_coverage` | **0,400** | 0,000 |

Parser cũ đưa tiêu đề *The Electronic Properties of Graphene* vào trường tạp chí. Sau khi sửa theo nguồn, hai điểm tiêu đề của cặp đúng đều đạt 1,000 dù BibTeX thiếu arXiv ID và khóa tác giả chỉ trùng một phần. Đáp án từ ngoài top 5 trong gói DOI trước đó lên hạng 1 trong gói cuối. [Bàn giao gói cuối](../../output/m3_submission_rebuild_20261130/HANDOFF.md).

## Ghi chú đối chiếu

- **Mẫu số.** Gói cuối có 428 nhãn test trên 8 bài, gồm 291 MATCH và 137 NO_MATCH. LR có 291 đáp án ở hạng nhất khi đối chiếu predictions với labels theo `(arxiv_id, citation_key)`. Số **858 MATCH trên 1.299 nhãn manual v2** tính trên cả ba tập, gồm 508 train, 161 validation và 189 test. [Split khóa](../../output/m3_submission_rebuild_20261130/submission/locked_selection/selection_manifest.json) · [Tổng hợp nhãn](../../output/m3_submission_rebuild_20261130/submission/labels/summary.json) · [Run manifest](../../output/m3_submission_rebuild_20261130/submission/model_run/run_manifest.json).
- **Công thức.** Jaccard lấy kích thước giao chia kích thước hợp của hai tập. Coverage tác giả lấy kích thước giao chia kích thước tập khóa nhỏ hơn. Với 3-gram, chuyển tiêu đề sang chữ thường, giữ chữ và số, rồi trượt cửa sổ ba ký tự trên chuỗi đã nối. Tín hiệu ID xét các ID phân biệt trích từ BibTeX. [Cleaner](../../src/matching/cleaning.py) · [Feature builder](../../src/matching/features.py).
- **Tái lập Bảng 2.** Snapshot `07b7195349408e1ae652b0d8e5dfb3a553f30ac65c08af4c6d6ed8d84a2f7b84`. Lọc bài `2602.03378` trong hai shard `tables/bibtex/Nguyen-acc03.parquet` và `tables/references/Nguyen-acc03.parquet` của corpus. Giữ entry `CaNeGui09` và cả 56 ứng viên, chạy `clean_entry(..., version='v2')`, `clean_reference(..., version='v2')` rồi `build_features`. Dòng 189 trong labels giải nén là MATCH, đích `0709.1163`. Dòng 265 trong biên bản sửa M2 ghi bản trước và sau. [Corpus manifest](../../output/m3_submission_rebuild_20261130/submission/corpus/manifest.json) · [Nhãn](../../output/m3_submission_rebuild_20261130/submission/model_run/labels.jsonl.gz) · [Biên bản sửa M2](../../output/m3_submission_rebuild_20261130/submission/accepted_m2_edits.jsonl).
- **Freeze.** Hash của `frozen.json`, labels và predictions khớp run manifest. Thứ tự bảy cột khớp `FEATURE_COLUMNS`. [Model freeze](../../output/m3_submission_rebuild_20261130/submission/model_run/frozen.json) · [Contract](../../src/matching/contracts.py).
- **Ca lịch sử `Büyükçolaka`.** Trong phiên Drive cũ, mục này thuộc test và đáp án `2512.12231` đứng hạng 11/11. Thử nghiệm riêng trên corpus lịch sử khôi phục URL và đưa đáp án lên hạng 1. Gói cuối ghi ca `2606.18172 / Büyükçolaka` trong danh sách chỉnh sửa bỏ qua, với lý do nằm ngoài tiêu chí overlay. Trong corpus gói cuối, mục này vẫn thiếu title và URL, và bài `2606.18172` nằm ngoài cả ba tập của selection mới. [Kết quả thử bản vá](../milestone3/BAO_CAO_BAN_GIAO_M1_M3.md) · [Danh sách chỉnh sửa bỏ qua](../../output/m3_submission_rebuild_20261130/submission/skipped_m2_edits.jsonl) · [Danh sách bài đã khóa](../../output/m3_submission_rebuild_20261130/submission/locked_selection/publications.csv).
- **Ablation lịch sử.** Điểm validation 0,444444 khi thử thêm năm hoặc trùng tác giả đầu thuộc split lịch sử. Kết quả validation của gói cuối ở trên là phép so các cấu hình model trên cùng bộ 7 đặc trưng. [Báo cáo thăm dò](../milestone3/BAO_CAO_BAN_GIAO_M1_M3.md).

## Lời trình bày (khoảng 1–2 phút)

“Với bảy đặc trưng, mô hình đưa cả 291 mục có đáp án lên hạng nhất trên test đã khóa. Vì sao tụi mình giữ bộ gọn như vậy? Mỗi đặc trưng trả lời một câu hỏi cụ thể về dữ liệu trích dẫn.

Với tiêu đề, tụi mình đo mức trùng từ và mức trùng các cụm ba ký tự. Điểm ba ký tự vẫn nhận ra phần giống nhau khi hai nguồn tách từ khác nhau. Với tác giả, Jaccard chia số khóa chung cho số khóa phân biệt của cả hai bên, còn coverage chia cho số khóa ở bên ngắn hơn. Coverage vì thế vẫn cao nếu một nguồn chỉ ghi một phần danh sách. Hai cờ báo thiếu cho mô hình biết lúc nào điểm tương đồng bằng 0 do thiếu dữ liệu. Nếu BibTeX có đúng một arXiv ID, ID trùng cho +1 và ID khác cho −1. Khi thiếu ID hoặc có nhiều ID xung đột, điểm là 0.

Ở ví dụ bài về graphene, parser cũ đặt tên bài vào trường tạp chí. Khi khôi phục đúng tiêu đề từ nguồn, hai điểm tiêu đề đều đạt 1 ở cặp đúng, dù mục BibTeX thiếu arXiv ID. Trong gói cuối, ứng viên đúng đứng đầu 56 ứng viên của mục train này.

Trên toàn bộ 428 mục test có nhãn, gồm cả các mục NO_MATCH, Logistic Regression và baseline cùng đạt MRR@5 là 0,679907.”

## Bàn giao poster chung

- Dùng `(2602.03378, CaNeGui09)` để nối phần sửa metadata M2 với Bảng 2. Khi ghép phần Khang, thống nhất dùng số của gói rebuild đã khóa. [Số liệu gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#53-test-cuối-có-bao-nhiêu-mục-đúng-và-điểm-tính-thế-nào).
- [ ] Đưa phần “Nội dung đặt lên poster” vào bố cục chung và kiểm bản PPTX A2 dọc 420 × 594 mm. Bước này cần file poster chung, hiện chưa tìm thấy trong checkout hoặc thư mục Drive đã kiểm.
