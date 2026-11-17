# Task Khang — Luồng nhập nhãn, selection/split và đánh giá chính thức M3

Ngày 17/11/2026. Phân công mới nhất: Khang phối hợp Khánh để hoàn tất M3;
Khang phụ trách nhập nhãn, selection/split, model và đánh giá chính thức.
Đây là công việc cần làm, chưa phải danh sách đã nghiệm thu. Không bao gồm viết
báo cáo/poster và không yêu cầu Khang tự gán hết nhãn tay của nhóm.

## Phối hợp với Khánh — thay phương án làm độc lập trước đó

Khang sở hữu selection/split manifest, công cụ nhập/ghép nhãn và quá trình
train/validation/final evaluation. Khánh sở hữu corpus thật, nội dung/chất lượng
nhãn, automatic rules, audit và quota; Khánh điều phối cả nhóm gán manual.
Danh + AI hoàn thiện hạ tầng tích hợp, hỗ trợ lỗi API và nghiệm thu/xuất 6 bảng
cuối; không chuyển trách nhiệm chạy đánh giá chính thức của Khang sang Danh.

Hai bạn làm song song giai đoạn đầu: Khánh gom nguồn, Khang làm công cụ/tests bằng
fixtures. Sau đó phối hợp đúng ba mốc, không chờ nhau ở mọi thao tác:

| Mốc | Khánh bàn giao/làm | Khang bàn giao/làm | Điều kiện qua mốc |
|---|---|---|---|
| 1. Khóa snapshot và selection/split | Corpus đã verify, inventory, bài đủ điều kiện và entry/candidate counts | Chọn pools cùng Khánh; tạo và khóa manifest với version/hash/seed | Hai bạn xác nhận cùng snapshot/selection; đủ quota thiết kế; chưa chọn theo điểm model |
| 2. Freeze automatic rules | Thử/audit rule trên development/manual train; giao config/version/hash | Kiểm ranh giới train/valid/test và nguy cơ leakage; ghi nhận rule freeze | Freeze trước tạo nhãn official held-out; không dùng test để tune |
| 3. Bàn giao nhãn để chạy chính thức | Files manual thật của nhóm, automatic labels, audit/coverage/quota và hashes | Import/validate/compose; kiểm quota lần cuối; train/valid chọn config, freeze rồi chạy final test | Nhãn/snapshot/split nhất quán, quota production đạt; giữ artifact lỗi nếu chưa đạt |

Nếu snapshot/selection/rules/labels thay đổi sau mốc đã khóa, người đổi phải báo
người còn lại, lưu version/hash/lý do và phần cần chạy lại; không sửa âm thầm.
Khánh không chỉnh model; Khang không tự sửa đáp án/candidate pool để tăng điểm.
Không dựng pipeline thứ hai hoặc đổi schema mà thiếu cập nhật consumers.

## Đọc và nhận đầu vào

Đọc phần M3 trong ARXIV_PROJECT_FULL.md, HOP_DONG_DU_LIEU_M3.md,
KHANG_MODEL_EVALUATION.md và TASK_KHANH_CHOT_M3_20261117.md cùng thư mục.
Dùng code hiện tại và fixtures sẵn có; không dựng pipeline thứ hai.

Đầu vào dùng ngay: data-M3/khang/F2_model, fixtures raw/labels và tests trong repo.
F2 là fixture interface, không giả đó là features thật từ raw. Khi demo full luồng
phải gọi implementation thật hoặc ghi rõ phạm vi interface đang kiểm.
Pack pilot thật hiện có dùng tùy chọn, không bắt buộc và không phải official test.
Nhận từ Khánh: snapshot/manifest corpus chung, inventory/blockers, bài đủ điều
kiện, automatic labels/rule/audit evidence và manual files người thật đã điền.
Fixtures đủ kiểm công cụ trước; nghiệm thu task toàn bộ vẫn cần Khang chạy trên
dữ liệu thật Khánh giao và xuất kết quả chính thức, không chỉ demo interface.

## KHANG-1. Luồng nhập nhãn tay dùng được từ đầu đến cuối

- [ ] Dùng lại load_label_file, create_manual_annotation_template, compose_labels
  và validate_labels; bổ sung wiring/validation còn thiếu, không viết bản sao.
- [ ] Tách rõ create template → import manual → validate → compose → run.
  Caller chỉ định CSV/JSONL đã điền; runner/notebook phải thật sự đọc file đó,
  không gọi manual_labels=None rồi bỏ qua file. Khang nối luồng import trên base
  hạ tầng Danh đã bàn giao; không ghi đè nhãn/template người đã làm.
- [ ] Xuất context annotation đi kèm: raw title/authors/ID của entry, danh sách
  candidate cùng publication, snapshot/selection ID; giữ file nhập theo LabelRow.
  Không cần UI mới. Người làm phải có đủ dữ liệu để quyết định MATCH/NO_MATCH.
- [ ] MATCH có ID trong pool; NO_MATCH là đã kiểm, groundtruth null; chưa chắc
  giữ PENDING. Không suy nhãn từ ô trống, không chép auto thành manual.
- [ ] Kiểm citation_key/publication, duplicate/conflict, label source, provenance,
  nhãn ngoài selection và snapshot/selection mismatch. Policy lọc master labels
  phải explicit có counts; mặc định file cho một run thì từ chối extras.
- [ ] Manual chỉ vào manual pool, automatic chỉ vào automatic pool. Giữ file
  nguồn; combined labels là artifact mới có hash và lineage. Không đè âm thầm.
- [ ] Rerun/force recompute model không tạo lại selection, xóa manual, hoặc ghi đè
  template người đã điền. Update nhãn làm invalidate model/metrics đúng lúc.
- [ ] Có bản hướng dẫn thao tác ngắn ngay trong CLI help/notebook: tạo template ở
  đâu, điền các trường nào, gọi import ra sao, lỗi xem ở đâu. Đây là hướng dẫn chạy,
  không phải nhiệm vụ viết báo cáo.

Nghiệm thu: tests gọi thật CSV/JSONL loader → compose → train → evaluate; kiểm
provenance/split không đổi và một ca sai candidate bị chặn. Demo bằng fixtures
ghi rõ synthetic, không bịa reviewer. Công cụ được kiểm trước bằng fixtures;
Khang chạy thêm manual thật khi nhóm bàn giao để nghiệm thu luồng thực tế.

## KHANG-2. Sở hữu selection/split và khóa model trước final test

- [ ] Khang sở hữu việc tạo/version/khóa selection/split. Cùng Khánh chọn pools
  từ corpus đủ điều kiện trước annotation chính thức/experiments, lưu snapshot ID,
  version/hash/seed/lý do chọn; manual/automatic không trùng, đủ quota thiết kế.
  Valid/test mỗi tập đúng 4 manual + 4 automatic, còn lại train. Không split theo
  pair/entry hoặc đổi bài theo score; Khánh dùng manifest này, không tự chia lại.
- [ ] Đánh dấu splits pilot đã xem điểm là development. Không gọi các điểm đó là
  final held-out; kiểm publication overlap khi thiết lập official test.
- [ ] Cùng Khánh xác nhận automatic rules chỉ được tune trên development/manual
  train và freeze trước tạo labels official held-out. Không dùng test để tune
  matcher/features/early stopping/chọn model. Lưu rule version/hash đã nhận.
- [ ] Fit model chỉ trên finalized train pairs. Validation để chọn cấu hình giữa
  các model đã có khi cần; không bắt buộc thêm model hoặc thắng baseline.
- [ ] Lưu cấu hình/model/dependency và input/label/split hashes đã freeze trước
  final evaluation. Khang chọn config bằng validation thật rồi freeze; nếu đã
  dùng test để chỉnh thì ghi nhận development và chốt lại protocol với Khánh/Danh,
  không giấu việc dùng lại test hoặc giả final test vẫn độc lập.

## KHANG-3. Chạy đánh giá chính thức và bàn giao kết quả

- [ ] Test/demo ngay bằng fixtures và pilot. Sau mốc 3, nhận nhãn/quota hợp lệ
  của Khánh và validator hạ tầng Danh, chạy preflight production rồi train/evaluate
  chính thức. Không dùng allow_pilot=True để vượt gate hoặc gọi demo là final.
- [ ] Score mọi entries thuộc selection, kể cả PENDING/không có candidate; chỉ
  finalized labels vào train/metric. Production automatic không còn PENDING.
- [ ] MRR@5 tính trên labeled entries, gồm NO_MATCH nhận 0; PENDING loại khỏi mẫu
  số; không có nhãn trả null/count0. Không thay bằng match-only hoặc trung bình
  theo bài để nâng điểm. Ground truth chỉ join sau scoring/ranking.
- [ ] Xuất metrics tổng, manual/automatic, baseline cùng split/candidates, numerator/
  denominator và coverage/status theo split; automatic có cảnh báo không độc lập.
- [ ] Xuất artifacts phân tích: nhóm lỗi top1/top5/miss/no-match, missing metadata,
  candidate count; so baseline/model và đóng góp features qua phân tích hoặc ablation
  trên train/valid nếu cần. Không dùng final test để chọn lại features/model.
- [ ] Nối metric/coverage/warnings vào notebook/generator đồng bộ trên base đã
  nhận từ Danh; pilot không hiển thị Test (Final), không đọc artifact cũ sau fail.
- [ ] Bàn giao model bundle, predictions, metrics, frozen manifest và lệnh tái lập
  cho Danh kiểm 6 bảng. Không tự publish hoặc ghi final acceptance thay validator.

## Phạm vi sửa và phối hợp

Owner chính: modeling.py, evaluation.py, selection/split, công cụ import và tests.
Danh sở hữu nền inputs/export/pipeline/schema; giao base/API trước khi Khang sửa
wiring splitting.py/runner/notebook/generator. Với file chung, chốt người sửa và
revision nền, gửi patch nhỏ, không sửa đồng thời hoặc ghi đè việc nhau. Khánh chủ
yếu giao artifacts dữ liệu/nhãn; sửa cleaning/labelling của mình nếu cần.
Không đổi schema/cleaning/rules/candidate pool thay Khánh hoặc thuật toán features
thay Nguyên. Hướng dẫn/test đã đúng giữ nguyên; không làm yếu assertion để pass.

## Điều kiện bàn giao

1. Luồng import chạy được, bảo toàn nhãn/split, có regression tests và demo thực.
2. Có snapshot/selection/rule/label hashes được hai bạn xác nhận ở ba mốc.
3. Khang đã chạy production/final evaluation đúng protocol trên dữ liệu thật và
   giao model/predictions/metrics/frozen manifest truy vết được. Nếu thiếu input,
   ghi TOOLS_VERIFIED và FINAL_REAL_EVALUATION_PENDING; chưa nghiệm thu toàn task.
4. Có artifacts phân tích để nhóm dùng sau, không yêu cầu viết tài liệu/poster.
