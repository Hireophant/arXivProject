# M3.3 — Khang chạy model và đánh giá chính thức

> **Mốc bàn giao 22/11/2026.** Selection và đầu vào bên dưới thuộc đợt bàn giao trước rebuild. [Split và kết quả gói READY ngày 30/11](../KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

Khang phụ trách nhận nhãn, chạy train, **chấm validation để chọn model tốt nhất**, khóa model rồi mới chấm test. Nhãn tay đã được nhóm gán. Khang dùng các file đã điền làm đầu vào, kiểm import và quota. Nhận nhãn automatic cùng freeze từ Khánh và bàn giao kết quả model cho Nguyên. [Task Khánh](khanh_task_2211.md) · [Task Nguyên](nguyen_task_2211.md)

## Đầu vào và vấn đề hiện tại

Locked selection có **2.018 bài**, gồm **20 manual** và **1.998 automatic**. Train có 12 manual + 1.990 automatic. Valid và test mỗi tập có 4 manual + 4 automatic. Giữ các phiên bản cùng một bài trong cùng split. [Manifest split](https://github.com/Hireophant/arXivProject/blob/d746ccd5db7d6008c5555219a777064deb5125db/data-M3/handoff/khang-20261120/locked/selection_manifest.json)

Notebook hiện có đường rơi về pack mẫu khi thiếu nguồn. Pipeline hiện gọi đánh giá valid và test trong cùng lượt. Trước khi chạy chính thức, phải làm cho lệnh chọn model dừng sau validation và lệnh final chỉ chạy với model đã khóa. [Notebook](../../../src/notebooks/milestone3.ipynb) · [Pipeline đánh giá](../../../src/matching/pipeline.py#L546)

## Việc cần làm

- [ ] **Kiểm đầu vào trên dữ liệu thật.** Đối chiếu snapshot, selection/split hash, rule freeze và label hash. Import nhãn manual theo key từ file đã điền, kiểm nguồn nhãn, reviewer theo phân công, tối thiểu 20 finalized entries/bài và tổng ít nhất 400. Nhận đủ nhãn automatic đã chốt, kiểm quota và `PENDING = 0` với pool này. Giữ nguyên file manual nguồn và ghi combined labels riêng có provenance. Khi production thiếu nguồn hoặc sai hash, dừng với lỗi chỉ rõ đầu vào sai. Dùng pack mẫu trong chế độ demo riêng.
- [ ] **Tách hai lượt chạy.** Lượt chọn cấu hình chỉ fit trên train và chỉ chấm validation. Lượt final yêu cầu manifest model đã khóa, xác minh hash và load đúng model đã chọn trước khi chấm test. Chặn chấm test từ lệnh chọn model. Kiểm hồi quy cho hai đường chạy và trường hợp thiếu pack hoặc manifest freeze. Nếu từng xem kết quả held-out khi thử nghiệm, ghi rõ phạm vi và phối hợp lead xác nhận protocol trước khi báo điểm chính thức.
- [ ] **Chấm valid và chọn model tốt nhất.** So baseline và các cấu hình/model được thử trên cùng valid split, cùng candidate pool và metric. Lưu MRR@5, số labeled entries được chấm và cấu hình cho từng lượt. Chọn model có MRR@5 validation cao nhất trong các model đã thử. Ghi cách xử lý hòa nếu có. Khóa model artifact, feature set, cấu hình, seed, dependency và hashes của inputs trước khi chạy test.
- [ ] **Chấm test với model đã khóa.** Báo MRR@5 tổng, manual và automatic riêng, kèm số mẫu, tử số và mẫu số. Theo hợp đồng M3, một `MATCH` trong top 5 nhận `1/rank`, ngoài top 5 hoặc `NO_MATCH` nhận 0. Dùng các entry đã chốt nhãn làm mẫu số. Báo `null` và count 0 nếu nhóm không có mẫu. Giữ báo cáo baseline trên cùng test theo giao thức đã khóa. Không dùng kết quả test để chọn lại model, feature hoặc ngưỡng. [Hợp đồng MRR@5](../HOP_DONG_DU_LIEU_M3.md#6-model-scores-ranking-và-metric)
- [ ] **Xuất predictions cho cả ba split.** Tạo một dòng cho mỗi BibTeX entry của mọi bài trong selection, gồm cả entry ngoài tập mục manual đã gán và entry không có ứng viên. Rank trước, join ground truth sau. Top 5 đúng thứ tự, không trùng, và ID thuộc pool của cùng bài. Bài không có candidate có top 5 null. So chính xác tập khóa `(arxiv_id, citation_key)` và partition với registry/split. [Đề M3 về predictions](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/matching/#requirement)

## Điều kiện tick hoàn thành

- [ ] Chạy production trên corpus thật, pass preflight và test liên quan, dùng đúng nhãn/split đã khóa. Có log cho thấy **chấm valid → chọn model → khóa model → chấm test**.
- [ ] Bàn giao Nguyên và nhóm **model bundle**, **MRR@5 valid/test** và bảng chọn model, **manifest** có snapshot/split/label/model/predictions hashes, **`predictions.parquet`** và lệnh tái lập. Thiếu đầu vào production thì ghi rõ blocker và giữ bằng chứng test công cụ.

## Bản chạy thử trên corpus thật · 25/11/2026

Đã chạy selection khóa 2.018 bài với 400 nhãn manual và 90.000 nhãn automatic v3. Xem kết quả, model và lệnh tái lập (`data-M3/handoff/khang-model/README.md` trong thư mục lưu ngoài repo). Manifest bàn giao cho Nguyên (`data-M3/handoff/khang-model/run_manifest.json` trong thư mục lưu ngoài repo) đi cùng file predictions trong thư mục này. Nhóm cần xác nhận snapshot và việc dùng lại split test trước khi ghi điểm chính thức.
