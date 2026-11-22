# M3.2 — Khánh chốt nhãn automatic

Khánh phụ trách chính lỗi M3, gồm cleaning, matcher, runner, audit và chốt nhãn automatic. Nguyên tự rà pool automatic để phát hiện và xử lý lỗi dữ liệu M1/M2, rồi bàn giao bản đã kiểm cho Khánh chạy lại nhãn. Khánh vẫn gửi danh sách lỗi M3 để hai bên đối chiếu theo key. Nhãn tay đã được nhóm gán và là đầu vào cho Khang. Khang cùng xác nhận freeze và giữ split. [Hợp đồng dữ liệu M3](../HOP_DONG_DU_LIEU_M3.md) · [Task Khang](khang_task_2211.md) · [Task Nguyên](nguyen_task_2211.md)

## Hiện trạng và hồ sơ kiểm

| Bản | Bài chốt mọi citation | Citation `PENDING` | Trạng thái |
|---|---:|---:|---|
| v1 | 504/1.998 | 39.827 | Đã freeze và chạy đủ 1.998 bài |
| v2.2 | 1.745/1.998 | 1.507 trên 253 bài train | `AWAITING_APPROVAL`. Valid/test chỉ là kết quả thử nghiệm |

v2.2 có 90.000 khóa citation theo corpus hiện hành. Khi so trước–sau, đối chiếu theo `(arxiv_id, citation_key)`, không chỉ so tổng. [Manifest v1](../../../data-M3/handoff/khanh-20261121/frozen-v1/manifest.json) · [Manifest v2.2](../../../data-M3/handoff/khanh-20261121/automatic-v2.2-final-manifest.json) · [Chỉ mục truy vết 1.507 citation](../../../data-M3/workspace/pending-v2.2-trace/case-index.md) · [Hồ sơ theo key](../../../data-M3/workspace/pending-v2.2-trace/citation-trace.jsonl)

Bộ truy vết nằm trong workspace dữ liệu của nhóm. Khi giao task, dùng kèm thư mục `pending-v2.2-trace/` từ kênh chia sẻ nội bộ để người nhận có thể mở các hồ sơ theo key.

## Ca cụ thể đã truy vết

| Bài / citation key | Bằng chứng hiện có | Việc cần làm |
|---|---|---|
| `2606.16216 / AAP04` | `\bibitem` gốc ghi rõ nhan đề. Bảng M2 thiếu `title`. | **Nguyên** chạy lại M2 trên đúng nguồn, xác định nhan đề mất khi parser đọc `\bibitem`, khi chọn một lần xuất hiện của citation, hay khi xuất bảng. Sửa và kiểm lại đúng key. |
| `2606.16304 / ref-24` | Nguồn ghi Li, Hu, Beirami và Smith. Bảng M2 xuất `authors` rỗng. | **Nguyên** so kết quả trích xuất từng lần xuất hiện của citation với hàng M2 đã xuất, sửa đúng bước làm mất tên rồi bàn giao Khánh chạy lại. |
| `2606.16427 / SM`, `2606.16942 / Aidelsburger2015` | `SM` là ghi chú tài liệu bổ sung. `Aidelsburger2015` có tác giả và DOI nhưng đoạn `.bbl` không ghi nhan đề. | **Nguyên** xác minh loại mục và đối chiếu DOI. **Khánh** dùng bằng chứng nguồn và candidate pool để chốt nhãn. |
| `2606.16942 / GomezLeon2024anomalousfloquet` | Nguồn thiếu title nhưng có tác giả và DOI. Bảng M2 thiếu cả title lẫn authors. | **Nguyên** khôi phục tác giả tại bước M2 bị lỗi và dùng DOI để kiểm nhan đề. **Khánh** chạy lại nhãn trên đầu vào đã kiểm. |
| `2602.00056 / llama3modelcard` | Bảng M2 có tác giả tổ chức `AI@Meta`, nhưng cleaner M3 từ chối tên này. | Xác minh tên tổ chức, sửa cleaning và test để tránh gộp nhầm các tổ chức hoặc người khác. |
| `2606.16361 / RW25`, `2609.04386 / Behnke:2013xla` | `RW25` có ID dẫn sang công trình khác, còn title/authors khớp ứng viên `2504.20931`. `Behnke:2013xla` dẫn Volume 1, ứng viên trong pool là Volume 4. | Xác định công trình thực sự được trích dẫn và lưu bằng chứng. Kiểm volume trước khi chốt nhãn cho `Behnke:2013xla`. |
| `2606.18112 / astranavworld` | Nhan đề, tác giả và URL không thống nhất. Audit chưa chốt. | Đọc đoạn trích dẫn trong bài và đối chiếu hai công trình trước khi ghi quyết định mới. |

[Hồ sơ nguồn gốc](../../../data-M3/workspace/pending-v2.2-trace/confirmed-source-findings.jsonl) · [Hồ sơ xung đột ID](../../../data-M3/workspace/pending-v2.2-trace/id-conflicts.jsonl)

## Việc cần làm

- [ ] **Gửi danh sách lỗi để đối chiếu với kết quả Nguyên tự rà.** Khánh tiếp tục xuất danh sách key và diagnostics từ M3, rồi cùng Nguyên so các ca trùng và ca chỉ một bên phát hiện. Trong 1.307 citation thiếu trường trước khi vào M3, 1.056 thiếu title, 162 thiếu authors và 89 thiếu cả hai. Trong 62 đoạn đã đối chiếu với nguồn khớp hash, 37 có thông tin nhưng thiếu trong bảng M2, 24 thiếu ngay ở đoạn gốc và 1 thiếu title ở nguồn nhưng mất authors khi M2 xuất. Nguyên tự rà cả 1.998 bài, xác định và xử lý lỗi M1/M2. Khánh nhận kết quả theo key để chạy lại nhãn. Với 19 ca vừa thiếu trường đầu vào vừa lỗi cleaning, Nguyên kiểm nguồn còn Khánh sửa cleaning song song. [Nguồn theo key](../../../data-M3/workspace/pending-v2.2-trace/source-keys-to-verify.md) · [62 ca đã đối chiếu](../../../data-M3/workspace/pending-v2.2-trace/confirmed-source-findings.jsonl)
- [ ] **Sửa cleaning M3 làm mất tác giả.** Có 164 ca đầu vào có đủ title/authors nhưng mất toàn bộ `author_keys`, và 19 ca trong nhóm M2 ở trên vừa thiếu title từ đầu vừa mất tác giả. Rà lỗi tên đơn, tổ chức như `AI@Meta`, họ ghép, chữ viết tắt, hậu tố và encoding theo diagnostics từng key. Giữ tên hợp lệ khi tên khác bị lỗi. Nếu không đọc được tác giả đầu, tín hiệu họ tác giả đầu là chưa biết. Thêm hồi quy để bảo toàn các ca `T.`, `’t Hooft`, `van der Linde`, danh sách 500 tác giả và tránh gộp hai người khác nhau. [Cleaner](../../../src/matching/cleaning.py)
- [ ] **Sửa runner bỏ qua ứng viên cạnh tranh.** Hiện runner chỉ kiểm ứng viên bị cleaner từ chối khi kết quả tạm là `NO_MATCH`. Ca hai ứng viên cùng title/authors, một record lỗi schema, vẫn cho `MATCH` sớm. Xét khả năng là đích của ứng viên lỗi trước khi chốt cả `MATCH` và `NO_MATCH`. Chỉ coi pool rỗng khi readiness/receipt xác nhận. Kiểm ca đối thủ còn khả năng khớp, đối thủ đã loại được bằng chứng và bất biến khi đảo thứ tự ứng viên. Dùng chung logic cho train và release. [Runner](../../../src/matching/labelling.py#L324)
- [ ] **Phân xử 35 ca ID xung đột và 1 ca audit còn mở.** Có 34 ID ngoài pool, 1 ID trong pool nhưng text chỉ ứng viên khác và ca `astranavworld` cần kiểm văn cảnh. Kiểm DOI, title, authors và bản nộp hoặc phần báo cáo. Ví dụ `RW25` có ứng viên đúng theo title/authors dù ID ghi khác, còn `Behnke:2013xla` là khác volume. Kiểm lại ID sai định dạng `2506.0745`, `2024.18661` từ bibliography. Với `MATCH`, lưu ID đích trong pool cùng bằng chứng định danh. Kiểm M1 khi có bằng chứng ứng viên bị thiếu. Trong 253 bài, inventory đều ghi `M1 READY`, nên ID ngoài pool tự nó chưa chứng minh M1 thu thập thiếu. [Hồ sơ 36 ca](../../../data-M3/workspace/pending-v2.2-trace/id-conflicts.jsonl)
- [ ] **Audit các nhãn rule đã chốt bằng tín hiệu yếu.** Trong v2.2 còn 700 nhãn theo nhánh tác giả không giao nhau, 591 theo nhánh `non_arxiv_reference` và 171 theo nhánh ID ngoài pool. Bổ sung bằng chứng loại trừ theo từng ca trước khi giữ `NO_MATCH`. Điểm 0 do thiếu metadata, URL/DOI có mặt hoặc loại `misc` chưa đủ để chốt. Đối chiếu cả 104 khóa audit cũ, so cả status và ID đích, giữ regression cho `Sou17 → 1610.06873` và trạng thái review của `astranavworld`. Lấy mẫu train có seed, ẩn gợi ý rule khi review và lưu quyết định cùng bằng chứng.
- [ ] **Chạy lại train và freeze bản mới.** So trước–sau theo key, lý do, ID đích, số bài đủ nhãn và thời gian chạy. Tái dùng tín hiệu đã clean trong từng bài và chạy đủ test M3. Khi test fail hoặc audit phát hiện nhãn sai, truy nguyên, sửa, thêm regression cần thiết rồi chạy lại. Sửa điều kiện release đang chấp nhận `AWAITING_APPROVAL`. Cùng Khang xác nhận version, hash corpus/split/code/config/nhãn và review, kiểm việc held-out từng được xem, rồi mới sinh nhãn valid/test chính thức. Ghi lần chạy mới vào artifact riêng. [Điều kiện release](../../../scripts/release_m3_frozen_labels.py#L74)

## Cách xử lý khi một bài hoặc citation có dữ liệu bị mất

- [ ] **Giữ nguyên tập bài và dùng một sổ truy vết chung.** Nguyên ghi bằng chứng và kết quả sửa phía M1/M2. Khánh ghi dữ liệu trước/sau cleaning, lý do matcher chưa chốt, quyết định review và kết quả chạy nhãn. Mỗi hồ sơ có bài/key, trường bị mất, bước cuối còn dữ liệu, bước đầu tiên mất, bản sửa đã thử và kết quả kiểm lại.
- [ ] **Chủ động sửa và chạy lại theo phần phụ trách.** Nguyên xử lý đầu vào M1/M2, bàn giao diff, bằng chứng và gói đã kiểm. Khánh xử lý cleaning, matcher và rule M3, audit lại ca ảnh hưởng và chạy nhãn trên đầu vào đã sửa. Thêm regression cho lỗi tái hiện được.
- [ ] **Chỉ nhờ nhóm khi đã thử các cách có thể mà vẫn vướng.** Gửi đúng bài/key, owner/account, archive/version hoặc quyền truy cập còn thiếu, bằng chứng đang có, những cách đã thử và quyết định cụ thể cần nhóm hỗ trợ. Ca chưa gỡ được giữ `BLOCKED`. Khi chưa có đủ nguồn, ghi nơi phát hiện đầu tiên và phần chưa xác minh thay vì quy lỗi cho M1 hoặc M2.

## Phối hợp với Khang và Nguyên

Ba người bắt đầu song song. Nguyên truy và sửa lỗi nguồn M1/M2, đồng thời chuẩn bị validator export và dataset card. Khánh sửa lỗi M3 và xử lý các ca đã đủ bằng chứng trong lúc Nguyên kiểm nguồn. Khang kiểm file nhãn tay đã gán, tách validation khỏi final test và kiểm bằng fixture. Nếu cần đổi interface truyền nhãn vào export, Khang và Nguyên thống nhất tên trường và manifest trước khi nối runner.

Đối với ca phải sửa đầu vào, **Nguyên bàn giao phần M1/M2 đã sửa → Khánh chạy lại nhãn của các bài liên quan**. Sau khi kiểm đủ dữ liệu, **Khánh + Khang xác nhận freeze nhãn → Khánh bàn giao nhãn đã chốt → Khang chấm valid, khóa model, chấm test và xuất predictions → Nguyên nghiệm thu gói cuối và đăng Hugging Face**. Khi bản sửa nguồn làm đổi snapshot/hash, Nguyên và Khánh báo Khang để ba phần dùng cùng phiên bản.

## Điều kiện tick hoàn thành

- [ ] Production chạy ổn trên dữ liệu thật, validator quota và test liên quan pass. Mọi citation thuộc automatic selection cuối có đúng một `MATCH` hoặc `NO_MATCH` có căn cứ. `PENDING = 0`, thiếu/thừa/trùng key bằng 0 và `MATCH` ngoài pool bằng 0.
- [ ] **Giữ đủ 100% của 1.998 bài automatic ban đầu.** Đối chiếu đúng tập ID với locked selection và đủ citation theo registry của từng bài. Baseline hiện có 90.000 citation. Nếu kiểm nguồn phát hiện registry bị mất hoặc sai, ghi rõ từng key và bằng chứng sửa, sau đó đối chiếu lại với registry đã xác minh. Bài chưa chốt đủ nhãn vẫn nằm trong selection và được ghi `BLOCKED` cho đến khi xử lý xong.
- [ ] Bàn giao Khang bộ nhãn automatic đã chốt, manifest và hashes, xác nhận freeze, log test/validator, báo cáo audit trước–sau, bảng truy vết và lệnh tái lập. Gửi Nguyên cùng manifest để export kiểm quota. Chỉ tick khi đủ **1.998/1.998 bài ban đầu, 0 `PENDING` và không thiếu citation**.
