# Khang — Modeling và evaluation M3

> **Cập nhật 01/12/2026.** Bên dưới là bàn giao KG1–KG4 và kết quả demo F2. Gói cuối dùng split đã khóa với 90.423 mục train, 448 mục validation và 428 mục test. LR và baseline cùng đạt MRR@5 = 0,679907 trên test. [Kết quả gói READY](../KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

KG1–KG2 có code và test tự động trên F2. KG3 đã chạy cả ba loại model trên F2. KG4 đã chạy thử luồng ghi cấu hình, lưu model và đánh giá sau khi khóa cấu hình trên split tổng hợp. Khang còn kiểm tay theo hướng dẫn bên dưới. So sánh model, ablation và phân tích lỗi cho báo cáo cuối cần features, nhãn đã audit và split thật từ nhóm. [Phân công KG1–KG4](../PHAN_CONG_MILESTONE_3_4_NGUOI.md#8-khang--modeling-và-evaluation)

## 1. API bàn giao cho Danh

| API | Đầu vào và đầu ra |
|---|---|
| `baseline_scores(rows)` | `FeatureRow` → `ScoreRow`, giữ thứ tự cặp. Công thức `2 × (arxiv_id_signal == 1) + 0.7 × title_jaccard + 0.3 × author_jaccard`. |
| `fit_model(train, config)` | `TrainingRow` của tập train → `ModelBundle` gồm estimator, danh sách feature theo thứ tự, cấu hình đã áp dụng và contract version. |
| `score_pairs(model, rows)` | `FeatureRow` → `ScoreRow`. Classifier trả xác suất lớp 1, LambdaMART trả điểm xếp hạng. Mỗi cặp đầu vào có đúng một điểm hữu hạn. |
| `save_model_bundle(model, path)` / `load_model_bundle(path)` | Lưu và nạp file `.joblib` chứa cả model và cấu hình. Chỉ nạp artifacts tin cậy do nhóm tạo và dùng cùng phiên bản thư viện đã ghi trong run manifest. |
| `rank_candidates(scores, entries, partition_by_id)` | Trả một `PredictionRow` cho mỗi entry trong registry, kể cả bài đã xác minh có 0 ứng viên. Điểm giảm dần, hòa điểm theo ID chuẩn hóa tăng dần, điền `null` đến đủ 5 vị trí. |
| `evaluate_mrr(predictions, labels, test_ids)` | Tính cho các bài được chỉ định. Metric gồm MRR@5, số mục và tổng reciprocal rank, có kết quả riêng `manual` và `automatic`. Dùng cùng API cho validation với tập ID validation. |

Danh ghép features với nhãn theo khóa cặp `(arxiv_id, citation_key, ref_arxiv_id)` và lọc split trước khi gọi model. `MATCH` tạo một positive, `NO_MATCH` tạo các cặp negative, `PENDING` được loại khỏi train và metric. Khi tích hợp, lấy `FeatureRow` từ `build_features` của Nguyên sau cleaning. F2 dùng cho unit test của Khang. Producer kiểm coverage candidate và M1 readiness. `rank_candidates` giữ `groundtruth_arxiv_id=None` để pipeline điền sau khi xếp hạng. `evaluate_mrr` đọc nhãn trực tiếp để phân biệt `NO_MATCH` và `PENDING`. [Hợp đồng dữ liệu M3](../HOP_DONG_DU_LIEU_M3.md#6-model-scores-ranking-và-metric)

MRR@5 lấy tổng `1/rank` của các `MATCH` nằm trong top 5 chia cho số mục đã gán nhãn. `NO_MATCH` và đáp án ngoài top 5 góp 0. Mẫu số 0 trả `null` với count 0. Mục đã gán nhãn mà thiếu prediction báo lỗi kèm khóa.

| `ModelConfig.kind` | Cấu hình thử và cách học |
|---|---|
| `logistic_regression` | Log loss theo cặp, `solver='lbfgs'`, `C=1.0`, `max_iter=1000`, thử `None` và `balanced` cho `class_weight`. Dùng các feature đã có cùng miền điểm nhỏ, fit trực tiếp trên train. |
| `xgboost_classifier` | `binary:logistic` theo cặp. Nếu bật `class_weight='balanced'`, trọng số được tính từ nhãn train. |
| `lambdamart` | `rank:ndcg`, chia query theo `(arxiv_id, citation_key)`. Các cặp được sắp theo query trước khi fit. Query toàn negative được giữ nguyên và không sinh cặp so thứ tự. Nếu toàn bộ train không có query chứa cả positive và negative, hàm báo lỗi rõ. |

Hai model cây dùng CPU, `hist`, 50 cây, `max_depth=3`, `learning_rate=0.1`, `n_jobs=1` ở cấu hình thử. Demo F2 đặt `min_child_weight=0.0` để cây có thể tách trên 6 cặp train. Mọi cấu hình demo dùng seed 42. Đây là các cấu hình thử để kiểm API. Báo Danh bộ dependency đã chạy ở mục 2 để khóa môi trường chung trước khi nghiệm thu tích hợp. [Tài liệu Learning to Rank của XGBoost](https://xgboost.readthedocs.io/en/release_3.1.0/tutorials/learning_to_rank.html)

## 2. Chạy demo bàn giao

Chạy PowerShell từ repo root. Máy hiện tại đã có Python 3.13.9, `scikit-learn==1.7.2`, `joblib==1.5.2`, `numpy==2.2.1`, `pytest==8.4.2` và `xgboost-cpu==3.1.3` cài cục bộ ở `.venv/m3-khang-packages`. Dùng Python 3.11 trở lên. Demo đã được kiểm trên Windows CPU với Python 3.13.9. Môi trường Colab còn chờ smoke test của nhóm.

```powershell
$env:PYTHONPATH = (Resolve-Path .venv/m3-khang-packages).Path
python -m pytest -q tests -k m3
python -m tests.m3_khang_demo
```

Trên máy khác, cài dependency vào môi trường đang dùng rồi chạy hai lệnh Python ở trên. Dòng đặt `PYTHONPATH` dành cho máy cài XGBoost vào thư mục cục bộ như trên.

```powershell
python -m pip install scikit-learn==1.7.2 joblib==1.5.2 numpy==2.2.1 pytest==8.4.2 xgboost-cpu==3.1.3
```

Input là `data-M3/khang/F2_model`, pack `m3-jsonl-pack-1.0`, contract `m3-contract-1.0`. Demo in thư mục `data-M3/runs/khang/demo-...` của mỗi lần chạy. Mở các file JSON ở đó hoặc chạy lệnh sau trong PowerShell để xem bản gần nhất.

```powershell
$run = Get-ChildItem data-M3/runs/khang -Directory | Sort-Object LastWriteTime -Descending | Select-Object -First 1
Get-Content (Join-Path $run.FullName 'test_demo.json')
```

| Task | Kết quả mong đợi từ F2 | Đã thấy khi chạy |
|---|---|---|
| KG1 | 10 dòng prediction. `2606.10001/shared` có đáp án `2101.00027` ở hạng 2 theo scores minh họa. `2606.10002` có 5 vị trí `null`. Test thêm ca hạng 2, hạng 6 và no-match cho `(0.5 + 0 + 0) / 3 = 1/6`. | Khớp. Xem `fixture_ranking.json` và `test_rank_cap_mrr_by_entry_source_and_pending`. |
| KG2 | 1 cặp positive, 5 negative. Hai cấu hình trọng số đều fit. Scores của model trước và sau khi nạp file trùng nhau. | Khớp. `validation.json` ghi config và cảnh báo hội tụ nếu có. Trong lần chạy tham chiếu, hai cấu hình LR đều không phát cảnh báo. |
| KG3 | XGBoost Classifier và LambdaMART trả đúng một score hữu hạn cho mỗi cặp. Test nhóm `NO_MATCH` toàn negative và `citation_key` trùng ở hai bài. | Khớp. Các model và bước thử 1, 2, 5, 6, 7 features đều có MRR@5 = 1.0 vì validation F2 chỉ có một mục đã gán với một ứng viên. `lr-unweighted` là cấu hình đủ 7 cột. |
| KG4 | Ghi `frozen_demo.json` trước bước đo test demo. Test có một mục MATCH duy nhất ở hạng 1 và một NO_MATCH, nên MRR@5 = 0.5 với 2 mục. | Baseline và LR đều khớp. `test_demo.json` ghi cả metric lẫn predictions, `automatic.labeled_entries=0`, và scores giữ nguyên sau khi nạp model. |

Lần chạy tham chiếu có **32 test M3 pass**. `frozen_demo.json` chứa SHA-256 của input và model, phiên bản thư viện, split theo bài và cấu hình. `validation.json` có thời gian từng lần fit và chấm điểm, gồm cả chi phí import ở lần dùng đầu tiên. Phần đo RAM và so thời gian giữa model sẽ thực hiện với dữ liệu thật. File model của lần chạy `demo-g1wqkoh4` có SHA-256 `91a3ff88af973845d42e82025fd97dda5ae63fb6755dc0b8a57da7d6f66d89c7`.

### Thử thay một điểm và kiểm tra lỗi train một lớp

Đoạn sau thử trên bản sao dữ liệu trong bộ nhớ. `cand_1` phải đổi từ `2201.00001` sang `2101.00027` khi điểm ứng viên đó tăng từ `0.8` lên `0.95`. Ca biên phải in `ValueError: Training requires both classes (labels 0 and 1)`.

```powershell
@'
from pathlib import Path
from src.matching.inputs import read_pack_table
from src.matching.evaluation import rank_candidates
from src.matching.contracts import ModelConfig
from src.matching.modeling import fit_model
p = Path('data-M3/khang/F2_model')
key = ('2606.10001', 'shared')
entry = [r for r in read_pack_table(p, 'bibtex') if (r['arxiv_id'], r['citation_key']) == key]
scores = [r for r in read_pack_table(p, 'scores') if (r['arxiv_id'], r['citation_key']) == key]
parts = {key[0]: 'train'}
print('before:', rank_candidates(scores, entry, parts)[0]['cand_1'])
updated = [dict(r, score=0.95) if r['ref_arxiv_id'] == '2101.00027' else r for r in scores]
print('after:', rank_candidates(updated, entry, parts)[0]['cand_1'])
try:
    negatives = [r for r in read_pack_table(p, 'training') if r['label'] == 0]
    fit_model(negatives, ModelConfig())
except ValueError as error:
    print(type(error).__name__ + ':', error)
else:
    raise AssertionError('One-class training should fail')
'@ | python -
```

Đã chạy đoạn trên và nhận đúng hai ID cùng thông báo lỗi dự kiến. Bạn chạy lại các bước trên và xem output có khớp expected không. Nếu lỗi, gửi lệnh, traceback/output và môi trường (bỏ secrets), mình sẽ sửa rồi hướng dẫn kiểm lại.

## 3. Khi dữ liệu thật sẵn sàng

Danh bàn giao splits theo publication, registry, cặp features của Nguyên và version nhãn đã được Khánh audit. Chạy baseline và các cấu hình đã lên kế hoạch trên cùng ứng viên và cùng validation. So MRR@5 chung, theo nguồn nhãn và theo từng nhóm cột, kèm số mục, thời gian và RAM nếu đã đo. Chọn theo validation rồi lưu model và khóa config, split, nhãn, feature columns và công thức baseline vào manifest trước khi chạy test cuối. Trong demo, LR mặc định được định trước để minh họa trình tự bàn giao.

Từ test cuối, ghi lỗi theo nhóm thiếu title/authors, title gần nhau nhưng khác tác giả, ID thiếu/xung đột và no-match. Giữ riêng số đo theo nhãn tay và nhãn tự động vì nhãn tự động có thể lặp lỗi của matcher. Bảng kết quả và ví dụ cho poster sẽ lấy từ run đã khóa. [Kế hoạch chọn cấu hình và test cuối](../PHAN_CONG_MILESTONE_3_4_NGUOI.md#kg4-chọn-cấu-hình-đóng-băng-và-test-cuối)
