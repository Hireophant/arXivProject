# Nguyên — NG1/NG2: feature engineering

**Trạng thái 14/11/2026:** code/tests và kiểm tay NG1–NG2 của Nguyên xong. Nguyên đã gửi log tự chạy 22/22 tests M3 pass, ba dòng demo API khớp expected, ID sai báo đúng `ValueError`, và artifact 23 rows đúng hash bên dưới. Sẵn sàng commit/push để bàn giao; chờ Khang review columns/types và artifact, Khánh review cách dùng clean fields sau khi nhận code. Contract `m3-contract-1.0`. Đầu vào là `CleanEntry`/`CleanReference` từ Khánh; lúc phát triển dùng pack synthetic `data-M3/nguyen/F1_clean` (snapshot `25a7a0ea57a11c8cfbee5cf547697def17b587f16995a780fa811c1ba1950085`). `real_train` vẫn là raw, chưa dùng để nghiệm thu NG3. Python 3.11+; NG1/NG2 chỉ dùng thư viện chuẩn.

`build_features(entries, references)` trong `src/matching/features.py` trả `list[FeatureRow]` theo khóa `(arxiv_id,citation_key,ref_arxiv_id)` tăng dần. Mỗi entry ghép **mọi** candidate cùng publication, kể cả điểm 0; bài không có candidate không tạo feature row. Registry entry rỗng do pipeline giữ. Hàm kiểm schema đầu vào/đầu ra và không sửa input. Không dùng label, partition hay ground truth.

| Cột | Công thức |
|---|---|
| `title_jaccard` | Giao/hợp tập từ Unicode chữ/số, lowercase từ `title_clean`; giữ số và stop words. |
| `author_jaccard` | Giao/hợp tập `author_keys`; tác giả lặp chỉ tính một lần. |
| `arxiv_id_signal` | Một cited ID trùng candidate: `+1`; một ID khác: `-1`; không có hoặc nhiều ID xung đột: `0`. Không so ID publication. |
| `title_missing`, `authors_missing` | OR cờ thiếu ở hai phía, đổi thành `0`/`1`. |
| `title_char_3gram` | Bỏ ký tự không phải chữ/số trong `title_clean`, lấy tập cửa sổ 3 ký tự rồi tính Jaccard. |
| `author_coverage` | Số author keys chung / kích thước tập tác giả ngắn hơn. |

Tập rỗng trả điểm 0. Thiếu title làm cả hai điểm title bằng 0; thiếu authors làm cả hai điểm tác giả bằng 0. ID xung đột cần diagnostic riêng của cleaning/caller, không thêm feature thứ tám. F1 synthetic chỉ chứng minh công thức và interface, chưa chứng minh chất lượng matching hay MRR. NG3 cần cleaner thật, F3 và nhãn train được xác minh; chưa đo hiệu năng, ablation hay kết quả corpus.

## Nguyên tự kiểm tay

Từ repo root `D:\PROJECT\arXivProject`, chạy:

```powershell
python -m unittest discover -s tests -p test_m3_features.py -v
```

Đã chạy bằng Python 3.13.5: **5 tests, OK**. Kiểm pack đầu vào bằng `python -m unittest discover -s tests -p test_m3_inputs.py -v`: **17 tests, OK**. Trong môi trường hiện tại chưa cài `pytest`, nên dùng `unittest` có sẵn.

Chạy chính API trên bản copy trong bộ nhớ của F1; output in ra terminal, không ghi đè pack:

```powershell
python -c "from copy import deepcopy; from pathlib import Path; from src.matching.inputs import read_pack_table; from src.matching.contracts import FEATURE_COLUMNS; from src.matching.features import build_features; p=Path('data-M3/nguyen/F1_clean'); e=deepcopy(read_pack_table(p,'clean_entries')[0]); r=deepcopy(read_pack_table(p,'clean_references')[0]); e['author_keys']=['nguyen a','le b']; r['title_clean']='beta alpha'; show=lambda name: print(name,[build_features([e],[r])[0][col] for col in FEATURE_COLUMNS]); show('normal'); e['title_clean']=''; e['title_missing']=True; show('missing title'); e['cited_arxiv_ids']=['2101.00027']; show('matching ID')"
```

Theo thứ tự `FEATURE_COLUMNS`, expected tính tay và actual đã chạy:

```text
normal [1.0, 0.5, 0.0, 0, 0, 0.5555555555555556, 1.0]
missing title [0.0, 0.5, 0.0, 1, 0, 0.0, 1.0]
matching ID [0.0, 0.5, 1.0, 1, 0, 0.0, 1.0]
```

`Alpha Beta`/`Beta Alpha` có title Jaccard 1 nhưng 3-gram Jaccard `5/9`. Hai author keys so với một key có Jaccard `1/2`, coverage `1`. Khi xóa `title_clean` và bật cờ thiếu, hai điểm title về 0 và flag thành 1. Khi thêm cited ID trùng candidate, signal đổi từ 0 thành +1. Đây là ba thao tác trên record copy, không phải nhãn đúng/sai.

Thử lỗi input: lệnh sau **phải** báo `ValueError: Invalid arxiv_id: 'bad'` thay vì sinh features:

```powershell
python -c "from pathlib import Path; from src.matching.inputs import read_pack_table; from src.matching.features import build_features; p=Path('data-M3/nguyen/F1_clean'); e=read_pack_table(p,'clean_entries')[0]; r=read_pack_table(p,'clean_references')[0]; e['arxiv_id']='bad'; build_features([e],[r])"
```

Đã chạy, nhận đúng `ValueError`. Trên toàn F1, actual là **23 pairs**, khóa duy nhất và đúng publication; bài pool rỗng không có feature row. Test không dùng F2 làm đáp án cho F1.

Để bàn giao bảng feature cho Khang trong checkout này, đã tạo `data-M3/runs/nguyen/features_from_F1.jsonl`: **23 rows**, SHA-256 `45a2980dfef1d4ce0365bca114d4c20214c2b6dfb11fad43bd2ea6d06aafb5a4`. Đã đọc lại và `validate_records('features', rows)` thành công. File run được Git ignore; Khang có thể tạo lại sau khi nhận code bằng lệnh sau từ repo root. Đây là output thật của `build_features` trên **F1 synthetic**, không phải F2 fixture hay dữ liệu corpus.

```powershell
python -c "from pathlib import Path; import json,hashlib; from src.matching.inputs import read_pack_table; from src.matching.features import build_features; from src.matching.contracts import validate_records; root=Path('data-M3/nguyen/F1_clean'); rows=build_features(read_pack_table(root,'clean_entries'),read_pack_table(root,'clean_references')); validate_records('features',rows); data=b''.join((json.dumps(row,ensure_ascii=False,separators=(',',':')).encode('utf-8')+bytes([10])) for row in rows); output=Path('data-M3/runs/nguyen/features_from_F1.jsonl'); output.parent.mkdir(parents=True,exist_ok=True); output.write_bytes(data); print(output, 'rows',len(rows),'sha256',hashlib.sha256(data).hexdigest())"
```

Bạn chạy lại các bước trên và xem output có khớp expected không. Nếu lỗi, gửi lệnh, traceback/output và môi trường (bỏ secrets); mình sẽ sửa rồi hướng dẫn kiểm lại.

## Đối chiếu tín hiệu trên snapshot đã khóa

Phép kiểm dùng lại nhãn và pool ứng viên của lần chạy nhóm ngày 26/11/2026. Validation có 315 entry đã gán nhãn, gồm 140 match và 175 no-match. Test có 248 entry, gồm 146 match và 102 no-match. Mỗi hàng dưới đây xếp hạng trên cùng ứng viên. MRR@5 dùng toàn bộ nhãn, với mỗi no-match đóng góp 0.

| Cách xếp hạng | Validation top-1 | Validation MRR@5 | Test top-1 | Test MRR@5 |
|---|---:|---:|---:|---:|
| Model đã khóa trên Drive | 140/140 | 0,444444 | 145/146 | 0,584677 |
| `blob_partial` so title ứng viên với chuỗi thô `title + journal + authors` | 140/140 | 0,444444 | 146/146 | 0,588710 |
| `tfidf_cos` trên cùng chuỗi ghép | 140/140 | 0,444444 | 146/146 | 0,588710 |
| `title_contain` | 139/140 | 0,442857 | 144/146 | 0,584677 |
| `auth_hit` | 124/140 | 0,417460 | 134/146 | 0,557594 |
| Model đã khóa, dùng `blob_partial` chỉ khi tất cả ứng viên có cùng vector bảy feature | 140/140 | 0,444444 | 146/146 | 0,588710 |

Biến thể phá hòa đổi thứ tự 10 entry Test, gồm một match và chín no-match. Match ở `2606.18172 / Büyükçolaka` có tiêu đề bị lẫn vào `authors`. Chuỗi thô đưa đáp án `2512.12231` từ hạng 11 lên hạng 1. MRR không phản ánh việc đổi thứ tự chín entry no-match, nên điểm tăng ở đây đo được đúng một ca xếp hạng.

Kết quả được ghi ở `data/group8-improvements/m3-feature-experiment.json` trong workspace, cùng script đối chiếu `compare_m3.py`. Test này đã được xem trước khi chọn biến thể. Pipeline chính tiếp tục dùng bảy feature và split đã khóa. Để đánh giá có nên áp dụng tín hiệu phá hòa, cần đo trên tập gán tay độc lập, báo số ca cứu được, số ca tụt hạng, chi phí tạo đặc trưng và sự thay đổi ở nhóm no-match.
