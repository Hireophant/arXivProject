# Task Khánh — Corpus chung, nhãn tự động và quota M3

Ngày 17/11/2026. Lead giao Khánh việc dữ liệu/quota. Đây là việc cần thực hiện,
không xác nhận dữ liệu toàn nhóm đã được nhận hay đủ quota. Không bao gồm viết
tài liệu báo cáo/poster; không bắt một mình Khánh gán hết nhãn manual của nhóm.

## Phối hợp với Khang — thay phương án làm độc lập trước đó

Khánh sở hữu corpus thật, nội dung/chất lượng nhãn, automatic rules, audit,
quota và điều phối cả nhóm gán manual. Khang sở hữu selection/split manifest,
công cụ nhập/ghép nhãn, train/validation và đánh giá chính thức. Danh + AI làm
hạ tầng tích hợp, hỗ trợ API và nghiệm thu/xuất dataset cuối; không chạy thay
phần đánh giá chính thức đã giao Khang. Không bắt một mình Khánh gán hết manual.

Làm song song ban đầu: Khánh gom/verify nguồn, Khang làm công cụ/tests bằng
fixtures. Hai bạn phối hợp tại ba mốc sau:

| Mốc | Khánh bàn giao/làm | Khang bàn giao/làm | Điều kiện qua mốc |
|---|---|---|---|
| 1. Khóa snapshot và selection/split | Corpus đã verify, inventory, bài đủ điều kiện và entry/candidate counts | Chọn pools cùng Khánh; tạo và khóa manifest với version/hash/seed | Hai bạn xác nhận cùng snapshot/selection; đủ quota thiết kế; chưa chọn theo điểm model |
| 2. Freeze automatic rules | Thử/audit rule trên development/manual train; giao config/version/hash | Kiểm ranh giới train/valid/test và nguy cơ leakage; ghi nhận rule freeze | Freeze trước tạo nhãn official held-out; không dùng test để tune |
| 3. Bàn giao nhãn để chạy chính thức | Files manual thật của nhóm, automatic labels, audit/coverage/quota và hashes | Import/validate/compose; kiểm quota lần cuối; train/valid chọn config, freeze rồi chạy final test | Nhãn/snapshot/split nhất quán, quota production đạt; giữ artifact lỗi nếu chưa đạt |

Khánh dùng selection/split do Khang khóa, không tự chia lại. Nếu snapshot/rules/
labels thay đổi sau freeze, báo Khang, lưu version/hash/lý do và phần cần chạy lại.
Khang không tự sửa đáp án/candidate pool để tăng điểm; Khánh không chỉnh model.
Có thể bàn giao từng phần corpus/automatic/manual với trạng thái rõ khi còn chờ
nguồn/người gán, nhưng chưa nghiệm thu toàn bộ quota nếu manual chưa đủ.

## Hiểu đúng việc gom dữ liệu

Gom đầu ra M1 và M2 của cả 4 người/12 acc thành một corpus logic có schema chung.
M1 cung cấp papers và references; M2 cung cấp elements, hierarchy, bibtex.
Không cần gộp raw ZIP thành một ZIP khổng lồ. Giữ archives/snapshots gốc bất biến,
lưu sharded Parquet + manifest/provenance của corpus đã chuẩn hóa.

Ghép theo publication ID canonical; candidates chỉ là arXiv-keyed references
của đúng publication. Giữ mọi reference raw local nhưng bảng references công bố
chỉ chứa reference có arXiv ID. Không lấy references bài khác bù vào pool.
Dataset cuối chứa corpus đã xử lý; predictions chỉ chứa các bài thuộc selection
train/valid/test. Không bắt matching đủ cả 20.000 bài.

Đọc ARXIV_PROJECT_FULL.md phần M3 và schema M1/M2, HOP_DONG_DU_LIEU_M3.md,
KHANH_CLEANING_LABELLING.md và TASK_KHANG_CHOT_M3_20261117.md cùng thư mục.

## Cách nhận 3 link/người cho thuận tiện — cập nhật sau khi xem Drive

Nhóm có 4 người, mỗi người 3 acc: nhận 12 nguồn, mỗi nguồn là một acc.
Không coi 3 acc là 3 snapshots thay thế của cùng một corpus. Mỗi nguồn có thể
chứa nhiều lần backup/rerun; phải chọn bản hoàn tất đúng phạm vi, không cộng mọi run.

Ngày 17/11 đã đọc cấu trúc và các file thống kê/receipt nhỏ trong
`G:\My Drive\arXivProject`, thấy:

```text
arXivProject/
  Milestone1/                 # nhiều backup/run UUID và các folder trạng thái
  preparationM2/transport/
    Danh-<snapshot>-<suffix>.zip
    Danh-<snapshot>-<suffix>.zip.receipt.json
  Milestone2/Danh/<snapshot>/full/
    full.tar.gz
    m2_stats.json
    Danh_m2_report.txt
```

Trong root đã xem chỉ thấy một cặp transport/M2 của Danh; chưa xác nhận root này
ứng với acc nào trong 3 acc và chưa nhận/xác minh 11 nguồn còn lại. Không suy
14 thư mục UUID trong Milestone1 là 14 acc: chúng có thể là các lần chạy/backup.
Lượt này chưa giải nén hoặc hash lại toàn bộ archives, chưa kiểm nội dung Parquet.

**Mẫu đã thấy:** snapshot
`f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9`.
Receipt transport ghi 1.667 bài, 2.226 versions, papers_pending=0,
remote_verified=true và SHA-256. `m2_stats.json` ghi run
`m2-20261117070054-8f46173e`, parser_schema_version=21, processed=1.667,
export_ready=1.596. Chênh 71 bài cần đối chiếu inventory/markers trong archive;
không tự kết luận tất cả 71 bài là lỗi vĩnh viễn hoặc âm thầm loại khỏi phạm vi.
Các số này là thông tin file báo cáo, chưa phải số đếm độc lập sau verify.

### KHANH-0. Lấy danh sách link trước, xử lý từng acc sau

- [ ] Dùng `NGUON_12_ACC_M3.csv` cùng thư mục làm danh sách nhận nguồn.
  Có sẵn 12 slot (Danh/Khánh/Khang/Nguyên x acc01/02/03), chưa có nguồn nào
  được tự đánh dấu VERIFIED. Nhờ từng người điền đúng 3 dòng của mình.
- [ ] Mỗi dòng cần: mã acc ổn định, phạm vi bài/count được giao, link chia sẻ
  thư mục arXivProject của acc đó, và người liên hệ. Dùng link share có quyền đọc;
  `G:\My Drive\...` chỉ là đường dẫn local trên máy chủ nguồn, không phải link
  mà máy Khánh tự truy cập được. Không cần gửi mật khẩu hay đăng nhập 12 acc.
- [ ] Owner cung cấp thêm relative paths/tên file chính xác tới transport ZIP +
  receipt và M2 full.tar.gz + stats của snapshot muốn bàn giao. Khánh kiểm lại
  bằng manifest; không tin tên thư mục hoặc chọn file mới nhất theo mtime.
- [ ] Với nguồn giống mẫu trên, ưu tiên M1 đã chuẩn bị trong preparationM2/transport
  thay vì đọc lại toàn bộ Milestone1. Verify ZIP với receipt, metadata/reference
  receipts và identity bên trong. Dùng Milestone1 để phục hồi/đối chiếu khi
  transport thiếu hoặc không hợp lệ; giữ backup_receipt cạnh corpus.zip.
- [ ] Ghép M1 transport với M2 theo nguồn/assignment và preparation snapshot ID.
  M2 rerun có thể vẫn cùng preparation snapshot nhưng đổi nội dung: lưu thêm
  M2 run_id, parser/schema version, manifest digest và content hashes.
  Không reuse pack pilot cũ chỉ vì tên snapshot giống nhau.
- [ ] Máy Khánh tạo một nơi làm việc cục bộ, ví dụ
  `data-M3/workspace/accounts/<owner>/<acc>/`; tải/copy từng nguồn vào đó hoặc
  cấu hình mount đã kiểm quyền. Không đổi tên/di chuyển file trong Drive của owner.
  Lưu link gốc + local path + hashes trong inventory, không commit link riêng tư
  hay dữ liệu thật vào repo public.
- [ ] Chạy theo từng acc: kiểm nguồn -> stage/verify -> ghi receipt/counts ->
  checkpoint. Nguồn lỗi ghi BLOCKED, các nguồn độc lập khác vẫn làm tiếp;
  final corpus chưa được nghiệm thu khi còn nguồn thiếu/chưa giải quyết.
- [ ] Chỉ hợp nhất các packs đã verify. Thử lại một acc không cần tải/giải nén
  lại 11 acc khác nếu content hashes/config/schema không thay đổi.

**Tối ưu dung lượng, không phải yêu cầu owner làm lại M2:** mẫu full.tar.gz
khoảng 1,06 GB, trong khi stats ghi Parquet khoảng 67,8 MB (đơn vị thập phân).
Ưu tiên đường bàn giao archive hiện có để không chặn công việc. Nếu tải chậm,
Danh chuẩn bị lệnh xuất pack nhẹ từ output đã có, gồm đúng các Parquet shards,
manifest, assignment/inventory/exclusions/export-readiness và provenance cần thiết;
không chỉ gửi ba file Parquet rồi bỏ evidence. Verify tương đương với bản gốc trước
khi dùng; không bắt owner chạy parser lại. Reader hiện có có thể cần được bổ sung
để nhận pack nhẹ, không mặc định chỉ đổi path là chạy được. Raw sources và full
archive vẫn được owner giữ để phục hồi.

Thứ tự nên làm: nhận đủ 12 dòng link -> pilot một cặp nguồn thật -> stage từng
acc có checkpoint -> kiểm đủ/trùng/thiếu toàn nhóm -> khóa snapshot chung ->
cùng Khang khóa selection/split -> freeze rules -> automatic/audit/quota ->
bàn giao Khang chạy đánh giá chính thức -> Danh nghiệm thu/xuất cuối.

## KHANH-1. Kiểm kê và gom nguồn cả nhóm

- [ ] Nhận đường dẫn/read access đến M1 receipts/metadata/references và M2 Parquet/
  manifest/export-ready evidence của từng người, từng acc và snapshot/version.
  Làm theo KHANH-0 và danh sách 12 nguồn; không mặc định một acc Danh là đủ corpus
  toàn nhóm. Ưu tiên transport M1 đã chuẩn bị nếu hợp lệ, không mặc định tải lại M1.
- [ ] Lập inventory machine-readable: owner/acc, source path/hash/snapshot,
  assigned IDs/counts, received/included/excluded/missing, lý do và người xử lý.
  Phân biệt M2 excluded với chưa nhận nguồn hoặc parse fail.
- [ ] Đối chiếu phạm vi đã chốt 4 x 5.000 = 20.000 bài; kiểm unique IDs, khoảng
  thiếu/trùng, version coverage và consistency M1–M2, không chỉ cộng row counts.
- [ ] Dùng adapter/validator Danh cung cấp để stage từng nguồn và hợp nhất;
  giữ identity/mapping element/hierarchy, duplicate giống nhau có lineage,
  duplicate khác nội dung phải báo conflict, không last-write-wins.
- [ ] Kiểm readiness: READY/READY_EMPTY có receipts hợp lệ, identity đúng và
  pagination complete; MISSING_M1/incomplete là blocker, không đổi thành empty.
  Inventory giữ cả bài 0 entries/0 arXiv candidates và các bài bị excluded.
- [ ] Chạy verify toàn corpus, hashes/keys/FKs/counts; xuất snapshot manifest
  chung. Nếu thiếu nguồn, bàn giao bảng thiếu cụ thể; không giảm corpus N âm thầm.

Nghiệm thu: có inventory cho đủ 12 acc và một corpus snapshot truy nguồn được;
phần chưa đạt ghi BLOCKED rõ ràng. Code merge nhiều nguồn nếu còn thiếu do Danh
triển khai theo prompt; Khánh cung cấp cases thật và chạy nghiệm thu dữ liệu.

## KHANH-2. Chuẩn bị pools và hoàn tất automatic labels

- [ ] Giao Khang corpus manifest, inventory, bài đủ điều kiện và entry/candidate
  counts; cùng chọn manual/automatic pools trước annotation/experiments. Khang
  tạo/version/khóa selection/split, Khánh xác nhận snapshot/hash rồi dùng đúng
  manifest đó. Manual mỗi bài >=20 entries có thể gán; không chọn theo score,
  giữ đủ entries/candidates, pools không trùng; valid/test mỗi tập 4 manual +
  4 automatic, còn lại train. Bài pilot đã xem điểm chỉ là development.
- [ ] Chuẩn bị phân công manual cho cả nhóm (dự kiến 5 bài/người, mỗi bài >=20
  entries) và dữ liệu annotation theo template/LabelRow. Khang xuất template/context
  theo selection đã khóa, nhập file nhóm đã điền và nối vào runner/notebook.
  Tổng nhóm >=20 bài và >=400 finalized manual entries; ghi người thực sự làm.
- [ ] Chốt policy matcher trên development/manual train: ID conflicts, thiếu năm,
  fuzzy ambiguity, unmatched/PENDING/NO_MATCH, version/threshold/evidence.
  Freeze rule/config với hash/version và bàn giao Khang xác nhận ranh giới/leakage
  trước sinh nhãn official held-out. Không tune bằng test. Policy còn thiếu mà
  dữ liệu/contract chưa giải đáp thì cùng Khang báo Danh chốt, không tự bịa.
- [ ] Chạy automatic trên pool không trùng manual, với quota
  A >= max(8, ceil(0.10 * (N - M))). Với N=20.000, M=20 thì A>=1.998.
  Nếu M thay đổi tính lại; không lấy N bằng số bài sample/received/READY.
- [ ] Mỗi bài automatic phải có nhãn cho mọi BibTeX entry; không có sàn 20 entries
  cho bài automatic. Bài zero-entry ghi rõ counts, không dùng để né coverage.
- [ ] PENDING giữ trong review queue, không vào train/metric. Hoàn tất các ca
  chưa chắc trước khi tính publication đó đạt automatic quota; không ép tất cả
  thành NO_MATCH và không đổi provenance thành manual chỉ vì có người audit.
- [ ] Audit nhãn automatic bằng mẫu có seed/keys, gồm MATCH/NO_MATCH/rule/ca khó.
  Ghi kết quả thực tế, lỗi và correction/version; mục tiêu 98% trong đề xuất cũ
  không phải kết quả đã đạt hoặc bắt buộc đề bài. Audit không làm lộ test cho
  việc tune model/matcher; nếu sửa rule sau freeze thì báo Khang và Danh, lưu
  version/ảnh hưởng và kiểm lại protocol trước dùng kết quả chính thức.
- [ ] Rà diagnostics cleaning/tên tác giả: raw giữ nguyên, các trường bị mask có
  evidence/queue. Không tự sửa tên khó bằng phỏng đoán hoặc bỏ record để đạt quota.

## KHANH-3. Kiểm quota và bàn giao chạy chính thức

- [ ] Chạy validator production và xuất quota/coverage summary bằng máy:
  N assigned/received/processed/blocked/excluded, M/A, label counts/status/source,
  manual floor từng bài, automatic coverage từng bài, split theo pool.
- [ ] Kiểm valid và test mỗi tập đúng 4 manual + 4 automatic; còn lại train.
  Nếu đúng minimum M=20, A=1.998 thì train có 12 manual + 1.990 automatic.
- [ ] Manual tính quota phải là file người thật đã điền và được validator kiểm;
  không tính PENDING/synthetic/duplicate/auto giả manual. Giao files nguồn nguyên
  vẹn cho Khang import/validate/compose, giải quyết lỗi nội dung nhãn khi được trả về.
- [ ] Bàn giao immutable corpus pack/shards, inventory, selection version/hash,
  automatic labels/hash/rule config/audit evidence, manual files và blockers.
  Giao Khang, đồng thời cung cấp Danh đường dẫn/manifests; có lệnh kiểm và trạng
  thái riêng corpus/automatic/manual. Khang kiểm import/quota rồi train/evaluate;
  Khánh xử lý vấn đề dữ liệu được phát hiện, không tự tune model.
- [ ] Giao entry registry, candidate pool, source counts và selection mapping để
  Khang và Danh đối chiếu predictions cuối; không gọi staging sample là dataset
  toàn nhóm. Phần corpus/labels có thể nghiệm thu trước, không chờ score model.

## Điều kiện bàn giao

1. Nguồn cả nhóm được kiểm kê, ghép đúng identity/schema và truy xuất nguồn gốc.
2. Quota trên phạm vi thật đạt bằng finalized labels, không hạ mẫu số.
3. Không còn PENDING ở automatic publications được tính hoàn tất; manual đủ sàn.
4. Khang import/chạy được từ snapshot/labels/selection đã thống nhất; có xác nhận
   bàn giao ở ba mốc. Danh nhận được provenance để nghiệm thu dataset cuối.
5. Chỉ đánh dấu hoàn thành khi có logs/manifests/counts thật. Thiếu quyền/nguồn
   thì chỉ rõ owner/acc/artifact cần nhận; không giả đã gom đủ.
